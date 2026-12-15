import React, { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { RotateCcw } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { getStagePalette } from "./stagePalettes";

const DEFAULT_COLORS = ["#3b82f6", "#14b8a6", "#f59e0b", "#8b5cf6", "#f43f5e", "#10b981"];

/**
 * Interactive Three.js 3D Isometric Pillar Chart with drag-to-orbit, rise animation, and raycast hover.
 */
export default function Chart3DShowcase({
  items = [],
  colors = DEFAULT_COLORS,
  valueFormatter = (v) => Number(v || 0).toLocaleString("en-IN"),
  metricLabel = "value",
  height = 290
}) {
  const { themeId } = useTheme();
  const stage = getStagePalette(themeId);
  const mountRef = useRef(null);
  const hoveredIdxRef = useRef(null);
  const resetCamRef = useRef(null);

  const [hoveredIdx, setHoveredIdx] = useState(null);
  const [webglError, setWebglError] = useState(false);

  const safeItems = useMemo(() => (items || []).slice(0, 8), [items]);
  const canvasHeight = Math.max(height - 50, 235);
  const maxVal = useMemo(
    () => Math.max(...safeItems.map((it) => Number(it.value || 0)), 1),
    [safeItems]
  );

  useEffect(() => {
    hoveredIdxRef.current = hoveredIdx;
  }, [hoveredIdx]);

  useEffect(() => {
    if (!mountRef.current || safeItems.length === 0) return undefined;

    const container = mountRef.current;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      setWebglError(true);
      return undefined;
    }

    setWebglError(false);
    const width = Math.max(container.clientWidth, 1);
    const ch = Math.max(container.clientHeight, canvasHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, ch);
    renderer.setClearColor(0x000000, 0);
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(42, width / ch, 0.1, 100);

    // Camera orbit angles
    const orbit = { theta: 0.48, phi: 0.45, radius: 11.6, autoDrift: true };
    const defaultOrbit = { theta: 0.48, phi: 0.45, radius: 11.6 };
    resetCamRef.current = () => {
      orbit.theta = defaultOrbit.theta;
      orbit.phi = defaultOrbit.phi;
      orbit.radius = defaultOrbit.radius;
      orbit.autoDrift = true;
    };

    // Studio Lighting for Executive Specular Highlights
    const ambient = new THREE.AmbientLight(0xffffff, stage.ambientIntensity);
    scene.add(ambient);

    const keyLight = new THREE.DirectionalLight(0xffffff, stage.isDark ? 1.35 : 1.15);
    keyLight.position.set(7, 12, 8);
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight(stage.ribbonColor, stage.isDark ? 0.75 : 0.45);
    rimLight.position.set(-8, 6, -7);
    scene.add(rimLight);

    // Isometric Reflective Grid Base
    const gridHelper = new THREE.GridHelper(13, 14, stage.gridPrimary, stage.gridSecondary);
    gridHelper.material.transparent = true;
    gridHelper.material.opacity = stage.gridOpacity;
    gridHelper.position.y = -1.75;
    scene.add(gridHelper);

    const floorGeo = new THREE.PlaneGeometry(13, 8.5);
    const floorMat = new THREE.MeshBasicMaterial({
      color: stage.floorColor,
      transparent: true,
      opacity: stage.floorOpacity,
      side: THREE.DoubleSide
    });
    const floorMesh = new THREE.Mesh(floorGeo, floorMat);
    floorMesh.rotation.x = -Math.PI / 2;
    floorMesh.position.y = -1.76;
    scene.add(floorMesh);

    const barsGroup = new THREE.Group();
    scene.add(barsGroup);

    const count = safeItems.length;
    const spacing = count <= 4 ? 1.85 : count <= 6 ? 1.55 : 1.28;
    const startX = -((count - 1) * spacing) / 2;
    const maxHeight = 4.2;
    const disposables = [];
    const barEntries = [];

    safeItems.forEach((item, idx) => {
      const ratio = Math.max(0.08, Number(item.value || 0) / maxVal);
      const targetH = Math.max(0.38, ratio * maxHeight);
      const hex = colors[idx % colors.length];
      const baseColor = new THREE.Color(hex);

      const xPos = startX + idx * spacing;

      // Pedestal ring under each bar
      const padGeo = new THREE.CylinderGeometry(0.56, 0.62, 0.1, 24);
      const padMat = new THREE.MeshStandardMaterial({
        color: stage.padColor,
        emissive: baseColor,
        emissiveIntensity: stage.isDark ? 0.22 : 0.12,
        metalness: stage.isDark ? 0.6 : 0.25,
        roughness: 0.35
      });
      const padMesh = new THREE.Mesh(padGeo, padMat);
      padMesh.position.set(xPos, -1.7, 0);
      barsGroup.add(padMesh);
      disposables.push(padGeo, padMat);

      // 3D Pillar with pivot at bottom (geometry translated upward by +0.5)
      const colGeo = new THREE.BoxGeometry(0.84, 1, 0.84);
      colGeo.translate(0, 0.5, 0);
      const colMat = new THREE.MeshStandardMaterial({
        color: baseColor,
        emissive: baseColor,
        emissiveIntensity: stage.isDark ? 0.22 : 0.12,
        metalness: stage.isDark ? 0.25 : 0.14,
        roughness: 0.22
      });
      const barMesh = new THREE.Mesh(colGeo, colMat);
      barMesh.position.set(xPos, -1.65, 0);
      barMesh.scale.y = 0.01;
      barMesh.userData = { idx };

      // Crisp specular edge highlight
      const edgesGeo = new THREE.EdgesGeometry(colGeo);
      const edgesMat = new THREE.LineBasicMaterial({
        color: 0xffffff,
        transparent: true,
        opacity: 0.32
      });
      const edges = new THREE.LineSegments(edgesGeo, edgesMat);
      barMesh.add(edges);

      barsGroup.add(barMesh);
      disposables.push(colGeo, colMat, edgesGeo, edgesMat);
      barEntries.push({ barMesh, colMat, edgesMat, targetH, idx });
    });

    // Raycaster + Pointer Drag Orbit Controls
    const raycaster = new THREE.Raycaster();
    const pointerNdc = new THREE.Vector2(99, 99);
    const drag = { active: false, lastX: 0, lastY: 0 };

    const handlePointerDown = (e) => {
      drag.active = true;
      drag.lastX = e.clientX;
      drag.lastY = e.clientY;
      orbit.autoDrift = false;
    };

    const handlePointerMove = (e) => {
      const rect = renderer.domElement.getBoundingClientRect();
      if (rect.width && rect.height) {
        pointerNdc.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointerNdc.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
      }
      if (drag.active) {
        const dx = e.clientX - drag.lastX;
        const dy = e.clientY - drag.lastY;
        drag.lastX = e.clientX;
        drag.lastY = e.clientY;
        orbit.theta -= dx * 0.008;
        orbit.phi = Math.max(0.18, Math.min(1.12, orbit.phi - dy * 0.006));
      }
    };

    const handlePointerUp = () => {
      drag.active = false;
    };

    const handlePointerLeave = () => {
      drag.active = false;
      pointerNdc.set(99, 99);
      setHoveredIdx(null);
    };

    const domEl = renderer.domElement;
    domEl.addEventListener("pointerdown", handlePointerDown);
    domEl.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", handlePointerUp);
    domEl.addEventListener("pointerleave", handlePointerLeave);

    let isVisible = true;
    const visObserver = new IntersectionObserver(
      (entries) => {
        isVisible = entries[0]?.isIntersecting ?? true;
      },
      { threshold: 0.05 }
    );
    visObserver.observe(container);

    const resizeObserver = new ResizeObserver(() => {
      const w = Math.max(container.clientWidth, 1);
      const h = Math.max(container.clientHeight, canvasHeight);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    resizeObserver.observe(container);

    const startTime = performance.now();
    let rafId = 0;

    const animate = (now) => {
      rafId = requestAnimationFrame(animate);
      if (!isVisible || document.hidden) return;

      const elapsedSec = (now - startTime) / 1000;

      // Gentle ambient camera breathing when idle
      if (orbit.autoDrift && !drag.active && hoveredIdxRef.current === null) {
        orbit.theta = defaultOrbit.theta + Math.sin(elapsedSec * 0.45) * 0.14;
      }

      const camX = Math.sin(orbit.theta) * Math.cos(orbit.phi) * orbit.radius;
      const camY = Math.sin(orbit.phi) * orbit.radius - 0.1;
      const camZ = Math.cos(orbit.theta) * Math.cos(orbit.phi) * orbit.radius;
      camera.position.set(camX, camY, camZ);
      camera.lookAt(0, 0.35, 0);

      // Raycast hover detection
      if (!drag.active && pointerNdc.x <= 1 && pointerNdc.y <= 1) {
        raycaster.setFromCamera(pointerNdc, camera);
        const hits = raycaster.intersectObjects(
          barEntries.map((b) => b.barMesh),
          false
        );
        const hitIdx = hits.length > 0 ? hits[0].object.userData.idx : null;
        if (hitIdx !== hoveredIdxRef.current) {
          setHoveredIdx(hitIdx);
        }
      }

      // Rise-up animation + hover emissive pulse
      const activeIdx = hoveredIdxRef.current;
      barEntries.forEach(({ barMesh, colMat, edgesMat, targetH, idx }) => {
        const delay = idx * 0.08;
        const p = Math.max(0, Math.min(1, (elapsedSec - delay) / 0.72));
        const eased = 1 - Math.pow(1 - p, 3);
        const isHot = activeIdx === idx;
        const targetScale = targetH * eased * (isHot ? 1.05 : 1);
        barMesh.scale.y += (Math.max(0.02, targetScale) - barMesh.scale.y) * 0.22;

        const targetEmissive = isHot ? 0.58 : activeIdx !== null ? 0.1 : 0.22;
        colMat.emissiveIntensity += (targetEmissive - colMat.emissiveIntensity) * 0.18;
        edgesMat.opacity += ((isHot ? 0.85 : 0.3) - edgesMat.opacity) * 0.18;
      });

      renderer.render(scene, camera);
    };

    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      domEl.removeEventListener("pointerdown", handlePointerDown);
      domEl.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
      domEl.removeEventListener("pointerleave", handlePointerLeave);
      visObserver.disconnect();
      resizeObserver.disconnect();
      gridHelper.geometry.dispose();
      gridHelper.material.dispose();
      floorGeo.dispose();
      floorMat.dispose();
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
      if (domEl.parentNode === container) {
        container.removeChild(domEl);
      }
    };
  }, [safeItems, colors, maxVal, canvasHeight, themeId]);

  const activeItem = hoveredIdx !== null ? safeItems[hoveredIdx] : safeItems[0];

  if (webglError) {
    return (
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-500 text-center">
        3D WebGL stage unavailable on this device — switch to 2D Bar view above.
      </div>
    );
  }

  return (
    <div className="space-y-2.5">
      <div
        className={`relative w-full rounded-2xl overflow-hidden border shadow-inner select-none ${stage.wrapClass}`}
      >
        {/* Top HUD Inspection Bar (positioned cleanly above the 3D stage so bars stay unobstructed) */}
        <div className={`px-3 py-2 border-b flex items-center justify-between gap-2 ${stage.footerClass}`}>
          {activeItem ? (
            <div className={`min-w-0 flex-1 rounded-xl border px-2.5 py-1.5 ${stage.hudClass}`}>
              <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] leading-snug">
                <span className={`inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider shrink-0 ${stage.hudAccentClass}`}>
                  <span
                    className="w-2 h-2 rounded-full shrink-0"
                    style={{
                      backgroundColor:
                        colors[(hoveredIdx !== null ? hoveredIdx : 0) % colors.length]
                    }}
                  />
                  {hoveredIdx !== null ? `Focused #${hoveredIdx + 1}` : "Top #1 Leader"}
                </span>
                <span className="text-xs font-bold truncate max-w-[180px] sm:max-w-[230px]">
                  {activeItem.name}
                </span>
                <span className="tabular-nums shrink-0">
                  <span className="font-extrabold">{valueFormatter(activeItem.value)}</span>{" "}
                  <span className={stage.hudSubClass}>
                    ({metricLabel} • {Number(activeItem.records || 0).toLocaleString("en-IN")} rows)
                  </span>
                </span>
              </div>
            </div>
          ) : (
            <span className="text-[11px] font-medium">Drag to Orbit 3D</span>
          )}

          <button
            type="button"
            onClick={() => resetCamRef.current?.()}
            title="Reset 3D camera angle"
            className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-[10px] font-semibold transition shrink-0 ${stage.btnClass}`}
          >
            <RotateCcw className="w-3 h-3" />
            Reset View
          </button>
        </div>

        <div
          ref={mountRef}
          className="w-full cursor-grab active:cursor-grabbing"
          style={{ height: `${canvasHeight}px` }}
        />

        <div className={`px-3 py-1.5 border-t flex items-center justify-between gap-2 text-[10px] ${stage.footerClass}`}>
          <span>Hover pillars or chips below to inspect</span>
          <span className={`font-semibold shrink-0 ${stage.footerAccentClass}`}>Drag to Orbit 3D</span>
        </div>
      </div>

      {/* Synchronized Interactive Legend Chips */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
        {safeItems.map((it, idx) => {
          const isHot = hoveredIdx === idx;
          return (
            <button
              key={`${it.name}-${idx}`}
              type="button"
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
              className={`flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-xl border text-left text-[11px] transition ${
                isHot
                  ? "border-blue-400 bg-blue-50/80 shadow-xs"
                  : "border-slate-200 bg-slate-50/70 hover:bg-white"
              }`}
            >
              <span className="flex items-center gap-1.5 min-w-0">
                <span
                  className="w-2.5 h-2.5 rounded-sm shrink-0"
                  style={{ backgroundColor: colors[idx % colors.length] }}
                />
                <span className="font-semibold text-slate-700 truncate">
                  {idx + 1}. {it.name}
                </span>
              </span>
              <span className="font-bold text-slate-900 tabular-nums shrink-0">
                {valueFormatter(it.value)}
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
