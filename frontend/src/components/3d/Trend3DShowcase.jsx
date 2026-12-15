import React, { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { RotateCcw } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { getStagePalette } from "./stagePalettes";

/**
 * Interactive Three.js 3D Holographic Wave Terrain with sculpted ribbon ridge,
 * levitating data orbs, sweeping timeline light pulse, peak beacon rings, and drag-to-orbit camera.
 */
export default function Trend3DShowcase({
  data = [],
  dataKey = "value",
  valueFormatter = (v) => Number(v || 0).toLocaleString("en-IN"),
  dateFormatter = (d) => String(d || ""),
  metricLabel = "Value",
  height = 285
}) {
  const { theme, themeId } = useTheme();
  const stage = getStagePalette(themeId);
  const mountRef = useRef(null);
  const hoveredIdxRef = useRef(null);
  const resetCamRef = useRef(null);

  const [hoveredIdx, setHoveredIdx] = useState(null);
  const [webglError, setWebglError] = useState(false);
  const canvasHeight = Math.max(height - 34, 248);

  const points = useMemo(() => {
    const raw = Array.isArray(data) ? data : [];
    if (raw.length <= 45) return raw;
    return raw.slice(-45);
  }, [data]);

  const { maxVal, avgVal, peakIdx } = useMemo(() => {
    let max = 1;
    let sum = 0;
    let pIdx = 0;
    points.forEach((pt, idx) => {
      const v = Number(pt?.[dataKey] || 0);
      sum += v;
      if (v >= max) {
        max = v;
        pIdx = idx;
      }
    });
    const avg = points.length > 0 ? sum / points.length : 0;
    return { maxVal: Math.max(max, 1), avgVal: avg, peakIdx: pIdx };
  }, [points, dataKey]);

  useEffect(() => {
    hoveredIdxRef.current = hoveredIdx;
  }, [hoveredIdx]);

  useEffect(() => {
    if (!mountRef.current || points.length === 0) return undefined;

    const container = mountRef.current;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      setWebglError(true);
      return undefined;
    }

    const width = Math.max(container.clientWidth, 1);
    const fov = 38;
    const defaultRadius = 8.6;
    const tanHalfFov = Math.tan(((fov / 2) * Math.PI) / 180);
    const computeSpan = (w) => {
      const asp = Math.max(w / canvasHeight, 1);
      const visW = 2 * defaultRadius * tanHalfFov * asp;
      return Math.min(21.0, Math.max(6.0, visW * 0.76));
    };

    const baseSpanWidth = computeSpan(width);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, canvasHeight);
    renderer.setClearColor(0x000000, 0);
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const geometries = [];
    const materials = [];
    const trackGeo = (g) => {
      geometries.push(g);
      return g;
    };
    const trackMat = (m) => {
      materials.push(m);
      return m;
    };

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(fov, width / canvasHeight, 0.1, 100);
    const defaultOrbit = { theta: 0.22, phi: 0.29, radius: defaultRadius, autoSway: true };
    const orbit = { ...defaultOrbit };
    const dragging = { active: false, lastX: 0, lastY: 0 };

    const updateCamera = () => {
      camera.position.x = orbit.radius * Math.sin(orbit.theta) * Math.cos(orbit.phi);
      camera.position.y = orbit.radius * Math.sin(orbit.phi) + 0.55;
      camera.position.z = orbit.radius * Math.cos(orbit.theta) * Math.cos(orbit.phi);
      camera.lookAt(0, 1.35, 0);
    };
    updateCamera();

    resetCamRef.current = () => {
      orbit.theta = defaultOrbit.theta;
      orbit.phi = defaultOrbit.phi;
      orbit.radius = defaultOrbit.radius;
      orbit.autoSway = true;
      updateCamera();
    };

    const ambient = new THREE.AmbientLight(0xffffff, stage.ambientIntensity + 0.1);
    scene.add(ambient);
    const keyLight = new THREE.DirectionalLight(0xffffff, stage.isDark ? 1.45 : 1.25);
    keyLight.position.set(6, 12, 9);
    scene.add(keyLight);
    const rimLight = new THREE.PointLight(stage.ribbonColor, stage.isDark ? 2.6 : 1.3, 38);
    rimLight.position.set(-7, 5, -5);
    scene.add(rimLight);

    const primaryColor = new THREE.Color(theme.chartPrimary || "#3b82f6");
    const secondaryColor = new THREE.Color(theme.chartSecondary || "#06b6d4");
    const peakColor = new THREE.Color("#f43f5e");

    const group = new THREE.Group();
    scene.add(group);

    // Wide architectural glass stage deck
    const deckW = baseSpanWidth + 1.8;
    const deckD = 2.9;
    const deckGeo = trackGeo(new THREE.PlaneGeometry(deckW, deckD));
    const deckMat = trackMat(
      new THREE.MeshBasicMaterial({
        color: stage.floorColor,
        transparent: true,
        opacity: stage.isDark ? 0.42 : 0.72,
        side: THREE.DoubleSide
      })
    );
    const deckMesh = new THREE.Mesh(deckGeo, deckMat);
    deckMesh.rotation.x = -Math.PI / 2;
    deckMesh.position.y = -0.02;
    group.add(deckMesh);

    const deckBorderGeo = trackGeo(new THREE.EdgesGeometry(deckGeo));
    const deckBorderMat = trackMat(
      new THREE.LineBasicMaterial({
        color: stage.gridPrimary,
        transparent: true,
        opacity: stage.isDark ? 0.5 : 0.62
      })
    );
    const deckBorder = new THREE.LineSegments(deckBorderGeo, deckBorderMat);
    deckBorder.rotation.x = -Math.PI / 2;
    deckBorder.position.y = -0.015;
    group.add(deckBorder);

    // Stage floor grid lines
    const gridVerts = [];
    const cols = Math.max(10, Math.round(deckW / 1.05));
    for (let i = 1; i < cols; i += 1) {
      const gx = -deckW / 2 + (deckW * i) / cols;
      gridVerts.push(gx, -0.01, -deckD / 2, gx, -0.01, deckD / 2);
    }
    const rows = 5;
    for (let j = 1; j < rows; j += 1) {
      const gz = -deckD / 2 + (deckD * j) / rows;
      gridVerts.push(-deckW / 2, -0.01, gz, deckW / 2, -0.01, gz);
    }
    const customGridGeo = trackGeo(new THREE.BufferGeometry());
    customGridGeo.setAttribute("position", new THREE.Float32BufferAttribute(gridVerts, 3));
    const customGridMat = trackMat(
      new THREE.LineBasicMaterial({
        color: stage.gridPrimary,
        transparent: true,
        opacity: stage.isDark ? 0.24 : 0.34
      })
    );
    group.add(new THREE.LineSegments(customGridGeo, customGridMat));

    // Prepare spline control points
    const maxH = 3.85;
    const count = points.length;
    const spacing = count > 1 ? baseSpanWidth / (count - 1) : 0.6;
    const startX = -((count - 1) * spacing) / 2;
    const waveNodes = [];
    const controlPts = [];

    points.forEach((pt, idx) => {
      const val = Number(pt?.[dataKey] || 0);
      const targetY = val > 0 ? Math.max((val / maxVal) * maxH, 0.16) : 0.08;
      const x = startX + idx * spacing;
      controlPts.push(new THREE.Vector3(x, targetY, 0));
      waveNodes.push({ x, targetY, idx, isPeak: idx === peakIdx });
    });

    // Build sculpted 3D Wave Mountain Mesh + Translucent Walls + Topographic Wireframe Ribs
    const waveGroup = new THREE.Group();
    waveGroup.scale.y = 0.02;
    group.add(waveGroup);

    let spline = null;
    const zHalf = 0.58;

    if (controlPts.length >= 2) {
      spline = new THREE.CatmullRomCurve3(controlPts, false, "catmullrom", 0.35);
      const segs = Math.max(count * 3, 72);
      const sampled = spline.getPoints(segs);

      const ridgePos = [];
      const ridgeCols = [];
      const wallPos = [];
      const wallCols = [];
      const ribVerts = [];
      const frontRailPts = [];
      const backRailPts = [];

      const pushColor = (arr, col, times = 1) => {
        for (let t = 0; t < times; t += 1) {
          arr.push(col.r, col.g, col.b);
        }
      };

      const sampleColor = (t) => {
        const base = primaryColor.clone().lerp(secondaryColor, t);
        if (count > 1) {
          const peakT = peakIdx / (count - 1);
          const dist = Math.abs(t - peakT);
          if (dist < 0.08) {
            base.lerp(peakColor, (1 - dist / 0.08) * 0.65);
          }
        }
        return base;
      };

      for (let i = 0; i < sampled.length - 1; i += 1) {
        const p0 = sampled[i];
        const p1 = sampled[i + 1];
        const t0 = i / (sampled.length - 1);
        const t1 = (i + 1) / (sampled.length - 1);
        const c0 = sampleColor(t0);
        const c1 = sampleColor(t1);

        const y0Edge = Math.max(0.06, p0.y * 0.82);
        const y1Edge = Math.max(0.06, p1.y * 0.82);

        // Back slope (z = -zHalf to 0)
        ridgePos.push(
          p0.x, y0Edge, -zHalf,
          p0.x, p0.y, 0,
          p1.x, p1.y, 0,
          p0.x, y0Edge, -zHalf,
          p1.x, p1.y, 0,
          p1.x, y1Edge, -zHalf
        );
        pushColor(ridgeCols, c0, 2);
        pushColor(ridgeCols, c1, 1);
        pushColor(ridgeCols, c0, 1);
        pushColor(ridgeCols, c1, 2);

        // Front slope (z = 0 to +zHalf)
        ridgePos.push(
          p0.x, p0.y, 0,
          p0.x, y0Edge, zHalf,
          p1.x, y1Edge, zHalf,
          p0.x, p0.y, 0,
          p1.x, y1Edge, zHalf,
          p1.x, p1.y, 0
        );
        pushColor(ridgeCols, c0, 2);
        pushColor(ridgeCols, c1, 1);
        pushColor(ridgeCols, c0, 1);
        pushColor(ridgeCols, c1, 2);

        // Front translucent side curtain
        wallPos.push(
          p0.x, 0, zHalf,
          p1.x, 0, zHalf,
          p1.x, y1Edge, zHalf,
          p0.x, 0, zHalf,
          p1.x, y1Edge, zHalf,
          p0.x, y0Edge, zHalf
        );
        pushColor(wallCols, c0, 1);
        pushColor(wallCols, c1, 2);
        pushColor(wallCols, c0, 1);
        pushColor(wallCols, c1, 1);
        pushColor(wallCols, c0, 1);

        // Back translucent side curtain
        wallPos.push(
          p0.x, 0, -zHalf,
          p1.x, 0, -zHalf,
          p1.x, y1Edge, -zHalf,
          p0.x, 0, -zHalf,
          p1.x, y1Edge, -zHalf,
          p0.x, y0Edge, -zHalf
        );
        pushColor(wallCols, c0, 1);
        pushColor(wallCols, c1, 2);
        pushColor(wallCols, c0, 1);
        pushColor(wallCols, c1, 1);
        pushColor(wallCols, c0, 1);
      }

      sampled.forEach((p, idx) => {
        const yEdge = Math.max(0.06, p.y * 0.82);
        frontRailPts.push(new THREE.Vector3(p.x, yEdge, zHalf));
        backRailPts.push(new THREE.Vector3(p.x, yEdge, -zHalf));
        if (idx % 3 === 0 || idx === sampled.length - 1) {
          ribVerts.push(p.x, 0, -zHalf, p.x, yEdge, -zHalf);
          ribVerts.push(p.x, yEdge, -zHalf, p.x, p.y, 0);
          ribVerts.push(p.x, p.y, 0, p.x, yEdge, zHalf);
          ribVerts.push(p.x, yEdge, zHalf, p.x, 0, zHalf);
        }
      });

      const ridgeGeo = trackGeo(new THREE.BufferGeometry());
      ridgeGeo.setAttribute("position", new THREE.Float32BufferAttribute(ridgePos, 3));
      ridgeGeo.setAttribute("color", new THREE.Float32BufferAttribute(ridgeCols, 3));
      ridgeGeo.computeVertexNormals();
      const ridgeMat = trackMat(
        new THREE.MeshStandardMaterial({
          vertexColors: true,
          transparent: true,
          opacity: stage.isDark ? 0.68 : 0.56,
          roughness: 0.25,
          metalness: stage.isDark ? 0.35 : 0.14,
          side: THREE.DoubleSide
        })
      );
      waveGroup.add(new THREE.Mesh(ridgeGeo, ridgeMat));

      const wallGeo = trackGeo(new THREE.BufferGeometry());
      wallGeo.setAttribute("position", new THREE.Float32BufferAttribute(wallPos, 3));
      wallGeo.setAttribute("color", new THREE.Float32BufferAttribute(wallCols, 3));
      const wallMat = trackMat(
        new THREE.MeshBasicMaterial({
          vertexColors: true,
          transparent: true,
          opacity: stage.isDark ? 0.22 : 0.16,
          side: THREE.DoubleSide,
          depthWrite: false
        })
      );
      waveGroup.add(new THREE.Mesh(wallGeo, wallMat));

      // Topographic contour ribs
      const ribGeo = trackGeo(new THREE.BufferGeometry());
      ribGeo.setAttribute("position", new THREE.Float32BufferAttribute(ribVerts, 3));
      const ribMat = trackMat(
        new THREE.LineBasicMaterial({
          color: 0xffffff,
          transparent: true,
          opacity: stage.isDark ? 0.26 : 0.42
        })
      );
      waveGroup.add(new THREE.LineSegments(ribGeo, ribMat));

      // Center crest glowing neon tube
      const crestTubeGeo = trackGeo(new THREE.TubeGeometry(spline, segs, 0.04, 8, false));
      const crestTubeMat = trackMat(
        new THREE.MeshBasicMaterial({
          color: stage.ribbonColor,
          transparent: true,
          opacity: 0.92
        })
      );
      waveGroup.add(new THREE.Mesh(crestTubeGeo, crestTubeMat));

      // Edge silhouette rails
      const edgeLineMat = trackMat(
        new THREE.LineBasicMaterial({
          color: stage.capColor,
          transparent: true,
          opacity: stage.isDark ? 0.55 : 0.45
        })
      );
      const frontRailGeo = trackGeo(new THREE.BufferGeometry().setFromPoints(frontRailPts));
      const backRailGeo = trackGeo(new THREE.BufferGeometry().setFromPoints(backRailPts));
      waveGroup.add(new THREE.Line(frontRailGeo, edgeLineMat));
      waveGroup.add(new THREE.Line(backRailGeo, edgeLineMat));
    }

    // Daily Average horizon line along the wave
    const avgY = Math.max((avgVal / maxVal) * maxH, 0.14);
    const avgLineGeo = trackGeo(new THREE.BufferGeometry());
    avgLineGeo.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(
        [-baseSpanWidth / 2 - 0.35, avgY, zHalf + 0.06, baseSpanWidth / 2 + 0.35, avgY, zHalf + 0.06],
        3
      )
    );
    const avgLineMat = trackMat(
      new THREE.LineBasicMaterial({
        color: stage.ribbonColor,
        transparent: true,
        opacity: stage.isDark ? 0.65 : 0.52
      })
    );
    const avgLine = new THREE.Line(avgLineGeo, avgLineMat);
    avgLine.scale.y = 0.02;
    group.add(avgLine);

    // Levitating Orbs + Vertical Laser Stems + Invisible Hit Columns
    const nodeEntries = [];
    const hitTargets = [];
    const orbRadius = Math.max(0.085, Math.min(0.15, spacing * 0.28));
    const hitGeo = trackGeo(new THREE.CylinderGeometry(Math.max(0.18, spacing * 0.48), Math.max(0.18, spacing * 0.48), maxH + 0.9, 8));
    const hitMat = trackMat(new THREE.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false }));

    let peakOrbHalo = null;
    let peakBaseRing = null;

    waveNodes.forEach(({ x, targetY, idx, isPeak }) => {
      const ratio = count > 1 ? idx / (count - 1) : 0;
      const colColor = isPeak ? peakColor.clone() : primaryColor.clone().lerp(secondaryColor, ratio);

      // Vertical laser stem
      const stemGeo = trackGeo(new THREE.CylinderGeometry(0.018, 0.024, 1, 8));
      stemGeo.translate(0, 0.5, 0);
      const stemMat = trackMat(
        new THREE.MeshBasicMaterial({
          color: colColor,
          transparent: true,
          opacity: isPeak ? 0.9 : stage.isDark ? 0.58 : 0.48
        })
      );
      const stem = new THREE.Mesh(stemGeo, stemMat);
      stem.position.set(x, 0, 0);
      stem.scale.y = 0.02;
      group.add(stem);

      // Floating glowing data orb
      const orbGeo = trackGeo(new THREE.SphereGeometry(isPeak ? orbRadius * 1.45 : orbRadius, 16, 16));
      const baseEmissive = isPeak ? 0.72 : stage.isDark ? 0.46 : 0.28;
      const orbMat = trackMat(
        new THREE.MeshStandardMaterial({
          color: colColor,
          emissive: colColor,
          emissiveIntensity: baseEmissive,
          roughness: 0.15,
          metalness: 0.2
        })
      );
      const orb = new THREE.Mesh(orbGeo, orbMat);
      orb.position.set(x, 0.14, 0);
      group.add(orb);

      if (isPeak) {
        const haloGeo = trackGeo(new THREE.TorusGeometry(orbRadius * 2.25, 0.022, 10, 32));
        const haloMat = trackMat(
          new THREE.MeshBasicMaterial({
            color: 0xf43f5e,
            transparent: true,
            opacity: 0.82
          })
        );
        peakOrbHalo = new THREE.Mesh(haloGeo, haloMat);
        peakOrbHalo.position.set(x, targetY + 0.16, 0);
        group.add(peakOrbHalo);

        const baseRingGeo = trackGeo(new THREE.RingGeometry(orbRadius * 1.6, orbRadius * 2.5, 28));
        const baseRingMat = trackMat(
          new THREE.MeshBasicMaterial({
            color: 0xf43f5e,
            transparent: true,
            opacity: 0.5,
            side: THREE.DoubleSide
          })
        );
        peakBaseRing = new THREE.Mesh(baseRingGeo, baseRingMat);
        peakBaseRing.rotation.x = -Math.PI / 2;
        peakBaseRing.position.set(x, 0.005, 0);
        group.add(peakBaseRing);
      }

      const hitMesh = new THREE.Mesh(hitGeo, hitMat);
      hitMesh.position.set(x, (maxH + 0.9) / 2, 0);
      hitMesh.userData = { idx };
      group.add(hitMesh);
      hitTargets.push(hitMesh);

      nodeEntries.push({ x, targetY, idx, isPeak, stem, stemMat, orb, orbMat, baseEmissive });
    });

    // Hover reticle ring that locks onto hovered orb
    const hoverRingGeo = trackGeo(new THREE.TorusGeometry(orbRadius * 2.0, 0.025, 10, 28));
    const hoverRingMat = trackMat(
      new THREE.MeshBasicMaterial({
        color: stage.ribbonColor,
        transparent: true,
        opacity: 0.9
      })
    );
    const hoverRing = new THREE.Mesh(hoverRingGeo, hoverRingMat);
    hoverRing.visible = false;
    group.add(hoverRing);

    // Sweeping Luminous Traveler Orb + Glow along the timeline wave
    const travelerGeo = trackGeo(new THREE.SphereGeometry(orbRadius * 0.95, 14, 14));
    const travelerMat = trackMat(
      new THREE.MeshBasicMaterial({
        color: 0xffffff
      })
    );
    const travelerOrb = new THREE.Mesh(travelerGeo, travelerMat);
    const travelerHaloGeo = trackGeo(new THREE.SphereGeometry(orbRadius * 1.9, 14, 14));
    const travelerHaloMat = trackMat(
      new THREE.MeshBasicMaterial({
        color: stage.ribbonColor,
        transparent: true,
        opacity: 0.38
      })
    );
    travelerOrb.add(new THREE.Mesh(travelerHaloGeo, travelerHaloMat));
    const travelerLight = new THREE.PointLight(stage.ribbonColor, stage.isDark ? 2.2 : 1.1, 4.5);
    travelerOrb.add(travelerLight);
    if (!spline) travelerOrb.visible = false;
    group.add(travelerOrb);

    // Floating subtle ambient energy motes over the terrain
    const particleCount = 24;
    const motePositions = new Float32Array(particleCount * 3);
    const moteSeeds = [];
    for (let i = 0; i < particleCount; i += 1) {
      const mx = (Math.random() - 0.5) * baseSpanWidth;
      const my = 0.25 + Math.random() * (maxH * 0.95);
      const mz = (Math.random() - 0.5) * 2.1;
      motePositions[i * 3] = mx;
      motePositions[i * 3 + 1] = my;
      motePositions[i * 3 + 2] = mz;
      moteSeeds.push({ baseX: mx, baseY: my, speed: 0.22 + Math.random() * 0.35, phase: Math.random() * Math.PI * 2 });
    }
    const moteGeo = trackGeo(new THREE.BufferGeometry());
    moteGeo.setAttribute("position", new THREE.BufferAttribute(motePositions, 3));
    const moteMat = trackMat(
      new THREE.PointsMaterial({
        color: stage.capColor,
        size: 0.08,
        transparent: true,
        opacity: stage.isDark ? 0.65 : 0.42
      })
    );
    const motes = new THREE.Points(moteGeo, moteMat);
    group.add(motes);

    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2(-99, -99);

    const onPointerDown = (e) => {
      dragging.active = true;
      dragging.lastX = e.clientX;
      dragging.lastY = e.clientY;
      orbit.autoSway = false;
    };
    const onPointerUp = () => {
      dragging.active = false;
    };
    const onPointerLeave = () => {
      dragging.active = false;
      setHoveredIdx(null);
    };
    const onPointerMove = (e) => {
      if (dragging.active) {
        const dx = e.clientX - dragging.lastX;
        const dy = e.clientY - dragging.lastY;
        dragging.lastX = e.clientX;
        dragging.lastY = e.clientY;
        orbit.theta = Math.max(-1.05, Math.min(1.05, orbit.theta - dx * 0.006));
        orbit.phi = Math.max(0.14, Math.min(0.95, orbit.phi + dy * 0.005));
        updateCamera();
      }
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((e.clientX - rect.left) / Math.max(rect.width, 1)) * 2 - 1;
      pointer.y = -((e.clientY - rect.top) / Math.max(rect.height, 1)) * 2 + 1;

      raycaster.setFromCamera(pointer, camera);
      const hits = raycaster.intersectObjects(hitTargets, false);
      if (hits.length > 0) {
        const hitIdx = hits[0].object.userData.idx;
        if (hitIdx !== hoveredIdxRef.current) setHoveredIdx(hitIdx);
        renderer.domElement.style.cursor = dragging.active ? "grabbing" : "pointer";
      } else {
        if (hoveredIdxRef.current !== null) setHoveredIdx(null);
        renderer.domElement.style.cursor = dragging.active ? "grabbing" : "grab";
      }
    };

    const dom = renderer.domElement;
    dom.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("pointerup", onPointerUp);
    dom.addEventListener("pointerleave", onPointerLeave);
    dom.addEventListener("pointermove", onPointerMove);

    let isVisible = true;
    const observer = new IntersectionObserver(
      (entries) => {
        isVisible = entries[0]?.isIntersecting ?? true;
      },
      { threshold: 0.05 }
    );
    observer.observe(container);

    const resizeObserver = new ResizeObserver(() => {
      const w = Math.max(container.clientWidth, 1);
      camera.aspect = w / canvasHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(w, canvasHeight);
      const targetSpan = computeSpan(w);
      group.scale.x = targetSpan / baseSpanWidth;
    });
    resizeObserver.observe(container);

    let rafId = 0;
    const startTs = performance.now();

    const animate = (now) => {
      rafId = requestAnimationFrame(animate);
      if (!isVisible || document.hidden) return;

      const elapsed = (now - startTs) / 1000;
      const t = Math.min(elapsed / 0.78, 1);
      const eased = 1 - Math.pow(1 - t, 3);

      // Gentle 3D camera sway when idle so parallax terrain depth stays visible
      if (orbit.autoSway && !dragging.active && hoveredIdxRef.current === null) {
        orbit.theta = defaultOrbit.theta + Math.sin(elapsed * 0.42) * 0.1;
        updateCamera();
      }

      waveGroup.scale.y = Math.max(eased, 0.02);
      avgLine.scale.y = Math.max(eased, 0.02);

      const hotIdx = hoveredIdxRef.current;
      let hotPos = null;

      nodeEntries.forEach((n) => {
        const levitate = Math.sin(elapsed * 2.3 - n.idx * 0.35) * 0.045 * eased;
        const orbY = n.targetY * eased + 0.12 + levitate;
        n.stem.scale.y = Math.max(orbY, 0.02);
        n.orb.position.y = orbY;

        const isHot = hotIdx === n.idx;
        const orbScale = isHot ? 1.55 : 1 + Math.sin(elapsed * 2.6 - n.idx * 0.4) * 0.06;
        n.orb.scale.setScalar(orbScale);
        n.orbMat.emissiveIntensity = isHot ? 1.0 : n.baseEmissive;
        n.stemMat.opacity = isHot ? 0.98 : n.isPeak ? 0.88 : stage.isDark ? 0.55 : 0.45;

        if (isHot) {
          hotPos = { x: n.x, y: orbY };
        }
        if (n.isPeak && peakOrbHalo && peakBaseRing) {
          peakOrbHalo.position.y = orbY;
          peakOrbHalo.rotation.x = elapsed * 1.4;
          peakOrbHalo.rotation.y = elapsed * 1.9;
          const pulse = 1 + Math.sin(elapsed * 3.2) * 0.12;
          peakOrbHalo.scale.setScalar(pulse);
          peakBaseRing.scale.setScalar(1 + Math.sin(elapsed * 2.8) * 0.16);
        }
      });

      if (hotPos) {
        hoverRing.visible = true;
        hoverRing.position.set(hotPos.x, hotPos.y, 0);
        hoverRing.rotation.x = elapsed * 2.1;
        hoverRing.rotation.y = elapsed * 1.6;
      } else {
        hoverRing.visible = false;
      }

      if (spline) {
        const u = (elapsed * 0.17) % 1;
        const pt = spline.getPointAt(u);
        travelerOrb.position.set(pt.x, pt.y * Math.max(eased, 0.02) + 0.06, 0);
      }

      // Drift ambient energy motes
      const posAttr = moteGeo.getAttribute("position");
      for (let i = 0; i < particleCount; i += 1) {
        const s = moteSeeds[i];
        const yOff = ((elapsed * s.speed + s.phase) % 1.4);
        posAttr.setY(i, 0.2 + ((s.baseY + yOff) % (maxH * 0.98)));
        posAttr.setX(i, s.baseX + Math.sin(elapsed * 0.7 + s.phase) * 0.12);
      }
      posAttr.needsUpdate = true;

      renderer.render(scene, camera);
    };
    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      dom.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointerup", onPointerUp);
      dom.removeEventListener("pointerleave", onPointerLeave);
      dom.removeEventListener("pointermove", onPointerMove);
      observer.disconnect();
      resizeObserver.disconnect();
      geometries.forEach((g) => g.dispose());
      materials.forEach((m) => m.dispose());
      renderer.dispose();
      if (dom && dom.parentNode === container) {
        container.removeChild(dom);
      }
    };
  }, [points, dataKey, maxVal, avgVal, peakIdx, canvasHeight, themeId, theme.chartPrimary, theme.chartSecondary]);

  if (webglError || points.length === 0) return null;

  const activePoint = hoveredIdx !== null ? points[hoveredIdx] : points[peakIdx];

  return (
    <div className={`relative rounded-2xl border overflow-hidden select-none shadow-inner ${stage.wrapClass}`}>
      <div className={`px-3 py-2 border-b flex flex-wrap items-center justify-between gap-2 ${stage.footerClass}`}>
        {activePoint ? (
          <div className={`inline-flex flex-wrap items-center gap-x-2 gap-y-0.5 px-3 py-1 rounded-xl border text-xs ${stage.hudClass}`}>
            <span className={`w-2 h-2 rounded-full shrink-0 ${hoveredIdx === null ? "bg-rose-500 animate-pulse" : "bg-cyan-500"}`} />
            <span className={`font-semibold ${stage.hudSubClass}`}>
              {hoveredIdx === null ? "Peak:" : "Date:"} {dateFormatter(activePoint.date)}
            </span>
            <span className={`font-extrabold tabular-nums ${stage.hudAccentClass}`}>
              {valueFormatter(activePoint[dataKey])}
            </span>
            <span className={`text-[10px] ${stage.hudSubClass}`}>
              ({Number(activePoint.records || 0).toLocaleString("en-IN")} txns)
            </span>
          </div>
        ) : (
          <span className={`text-[11px] px-2.5 py-1 rounded-lg border ${stage.hudClass}`}>
            Drag to orbit 3D wave • Hover nodes for values
          </span>
        )}
        <div className="flex items-center gap-2 ml-auto shrink-0">
          <span className={`hidden sm:inline text-[10px] font-medium ${stage.hudSubClass}`}>
            Live 3D Wave Terrain • Drag to orbit
          </span>
          <button
            type="button"
            onClick={() => resetCamRef.current?.()}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[10px] font-semibold transition ${stage.btnClass}`}
            title="Reset 3D camera angle"
          >
            <RotateCcw className="w-3 h-3" />
            Reset
          </button>
        </div>
      </div>

      <div ref={mountRef} style={{ height: canvasHeight }} className="w-full cursor-grab active:cursor-grabbing" />

      <div className={`px-3 py-2 border-t flex items-center justify-between text-[10px] ${stage.footerClass}`}>
        <span>{dateFormatter(points[0]?.date)}</span>
        <span className={`font-semibold ${stage.footerAccentClass}`}>
          3D {metricLabel} Wave Terrain • Sweeping Pulse &amp; Peak Beacon
        </span>
        <span>{dateFormatter(points[points.length - 1]?.date)}</span>
      </div>
    </div>
  );
}
