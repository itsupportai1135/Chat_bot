import React, { useEffect, useRef } from "react";
import * as THREE from "three";
import { useTheme } from "../../context/ThemeContext";

/**
 * Procedural 3D Engine Parts & Metallic Coating Booth WebGL Scene for Alfa Cotec Industries.
 * Renders an articulating piston-crankshaft cylinder block, mathematically meshed timing gears,
 * a high-speed turbo impeller rotor, curing laser rings, and swirling metallic coating mist.
 */
export default function AutoCoat3DScene({ variant = "auth", className = "" }) {
  const { theme, fx3d } = useTheme();
  const mountRef = useRef(null);

  useEffect(() => {
    if (!fx3d || !mountRef.current) return undefined;

    const container = mountRef.current;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      return undefined;
    }

    const width = Math.max(container.clientWidth, 1);
    const height = Math.max(container.clientHeight, 1);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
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

    const isHero = variant === "hero";
    const isBranches = variant === "branches";

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(46, width / height, 0.1, 100);
    camera.position.z = isHero ? 8.2 : isBranches ? 12.2 : 11.4;

    // Studio spray-booth lighting to highlight polished chrome and satin coatings
    const ambient = new THREE.AmbientLight(0xffffff, 1.05);
    scene.add(ambient);
    const keyLight = new THREE.PointLight(0xbae6fd, 3.6, 45);
    keyLight.position.set(5, 7, 9);
    scene.add(keyLight);
    const rimLight = new THREE.PointLight(0xf9a8d4, 2.8, 45);
    rimLight.position.set(-6, -3, 7);
    scene.add(rimLight);

    const basePrimary = new THREE.Color(theme.chartPrimary || "#38bdf8");
    const baseSecondary = new THREE.Color(theme.chartSecondary || "#a78bfa");
    const iceCyan = new THREE.Color("#38bdf8");
    const pearlSilver = new THREE.Color("#e2e8f0");

    const coatedBlockMat = trackMat(
      new THREE.MeshStandardMaterial({
        color: iceCyan.clone(),
        emissive: basePrimary.clone(),
        emissiveIntensity: 0.3,
        metalness: 0.72,
        roughness: 0.16,
        transparent: true,
        opacity: isHero ? 0.54 : 0.48
      })
    );
    const coatedGearMat = trackMat(
      new THREE.MeshStandardMaterial({
        color: baseSecondary.clone().lerp(pearlSilver, 0.35),
        emissive: baseSecondary.clone(),
        emissiveIntensity: 0.28,
        metalness: 0.78,
        roughness: 0.14,
        transparent: true,
        opacity: isHero ? 0.68 : 0.62
      })
    );
    const machinedSteelMat = trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xf1f5f9,
        emissive: 0x38bdf8,
        emissiveIntensity: 0.28,
        metalness: 0.88,
        roughness: 0.12
      })
    );
    // Satin Indigo-Chrome (replaces jarring flat dark-charcoal discs/cogs)
    const darkAlloyMat = trackMat(
      new THREE.MeshStandardMaterial({
        color: 0xcbd5e1,
        emissive: baseSecondary.clone().lerp(iceCyan, 0.5),
        emissiveIntensity: 0.24,
        metalness: 0.86,
        roughness: 0.18,
        transparent: true,
        opacity: 0.88
      })
    );
    const cyanEdgeMat = trackMat(
      new THREE.LineBasicMaterial({
        color: 0xe0f2fe,
        transparent: true,
        opacity: isHero ? 0.72 : 0.78
      })
    );
    const tealEdgeMat = trackMat(
      new THREE.LineBasicMaterial({
        color: 0xf5d0fe,
        transparent: true,
        opacity: isHero ? 0.7 : 0.76
      })
    );

    // Helper: mathematically accurate extruded 3D spur gear with central shaft bore
    const buildSpurGear = (teeth, moduleSize, thickness, fillMat, edgeMat) => {
      const pitchR = (moduleSize * teeth) / 2;
      const outerR = pitchR + moduleSize * 0.44;
      const rootR = Math.max(pitchR - moduleSize * 0.54, 0.2);
      const step = (Math.PI * 2) / teeth;

      const shape = new THREE.Shape();
      for (let i = 0; i < teeth; i += 1) {
        const a0 = i * step;
        const t1 = a0 - step * 0.26;
        const t2 = a0 - step * 0.13;
        const t3 = a0 + step * 0.13;
        const t4 = a0 + step * 0.26;
        const t5 = a0 + step * 0.5;

        const p1x = Math.cos(t1) * rootR;
        const p1y = Math.sin(t1) * rootR;
        if (i === 0) shape.moveTo(p1x, p1y);
        else shape.lineTo(p1x, p1y);

        shape.lineTo(Math.cos(t2) * outerR, Math.sin(t2) * outerR);
        shape.lineTo(Math.cos(t3) * outerR, Math.sin(t3) * outerR);
        shape.lineTo(Math.cos(t4) * rootR, Math.sin(t4) * rootR);
        shape.lineTo(Math.cos(t5) * rootR, Math.sin(t5) * rootR);
      }
      shape.closePath();

      const borePath = new THREE.Path();
      borePath.absarc(0, 0, rootR * 0.34, 0, Math.PI * 2, true);
      shape.holes.push(borePath);

      const gearGeo = trackGeo(
        new THREE.ExtrudeGeometry(shape, {
          depth: thickness,
          bevelEnabled: true,
          bevelThickness: 0.03,
          bevelSize: 0.02,
          bevelSegments: 2
        })
      );
      gearGeo.translate(0, 0, -thickness / 2);

      const gearGroup = new THREE.Group();
      gearGroup.add(new THREE.Mesh(gearGeo, fillMat));
      gearGroup.add(new THREE.LineSegments(trackGeo(new THREE.EdgesGeometry(gearGeo, 22)), edgeMat));

      // Center bearing collar
      const collarGeo = trackGeo(new THREE.CylinderGeometry(rootR * 0.44, rootR * 0.44, thickness * 1.45, 20));
      collarGeo.rotateX(Math.PI / 2);
      gearGroup.add(new THREE.Mesh(collarGeo, machinedSteelMat));

      return { group: gearGroup, pitchR };
    };

    // 1. Articulating 3D Engine Piston + Finned Cylinder Block + Crankshaft Assembly
    const pistonUnits = [];
    const buildEngineBlockAssembly = () => {
      const group = new THREE.Group();

      // Twin-cylinder or single Hero cutaway cylinder liner + cooling fins
      const barrelRadius = 0.64;
      const barrelGeo = trackGeo(new THREE.CylinderGeometry(barrelRadius, barrelRadius, 1.45, 24, 1, true));
      const barrelWire = trackGeo(new THREE.EdgesGeometry(barrelGeo, 12));
      const barrelLines = new THREE.LineSegments(barrelWire, cyanEdgeMat);
      barrelLines.position.y = 0.55;
      group.add(barrelLines);

      // Machined Cylinder Cooling Fins (5 stacked metallic coating fins)
      for (let f = 0; f < 5; f += 1) {
        const finGeo = trackGeo(new THREE.TorusGeometry(0.76, 0.028, 8, 32));
        const fin = new THREE.Mesh(finGeo, f % 2 === 0 ? coatedBlockMat : machinedSteelMat);
        fin.rotation.x = Math.PI / 2;
        fin.position.y = 0.08 + f * 0.24;
        group.add(fin);
      }

      // Cylinder Head Crown Cap
      const headGeo = trackGeo(new THREE.CylinderGeometry(0.74, 0.74, 0.2, 24));
      const headMesh = new THREE.Mesh(headGeo, darkAlloyMat);
      headMesh.position.y = 1.32;
      group.add(headMesh);
      group.add(
        (() => {
          const e = new THREE.LineSegments(trackGeo(new THREE.EdgesGeometry(headGeo, 20)), cyanEdgeMat);
          e.position.y = 1.32;
          return e;
        })()
      );

      // Articulating Coated Piston Head + Compression Rings
      const pistonGroup = new THREE.Group();
      const pistonGeo = trackGeo(new THREE.CylinderGeometry(0.54, 0.54, 0.58, 22));
      pistonGroup.add(new THREE.Mesh(pistonGeo, coatedBlockMat));
      pistonGroup.add(new THREE.LineSegments(trackGeo(new THREE.EdgesGeometry(pistonGeo, 20)), cyanEdgeMat));

      for (let r = 0; r < 2; r += 1) {
        const ringGeo = trackGeo(new THREE.TorusGeometry(0.555, 0.02, 8, 28));
        const pRing = new THREE.Mesh(ringGeo, machinedSteelMat);
        pRing.rotation.x = Math.PI / 2;
        pRing.position.y = 0.14 - r * 0.1;
        pistonGroup.add(pRing);
      }
      group.add(pistonGroup);

      // Articulating Connecting Rod (I-beam)
      const rodLength = 1.05;
      const rodGroup = new THREE.Group();
      const rodGeo = trackGeo(new THREE.BoxGeometry(0.14, rodLength, 0.12));
      rodGroup.add(new THREE.Mesh(rodGeo, machinedSteelMat));
      rodGroup.add(new THREE.LineSegments(trackGeo(new THREE.EdgesGeometry(rodGeo, 18)), cyanEdgeMat));
      group.add(rodGroup);

      // Rotating Crankshaft Counterweight Wheel
      const crankGroup = new THREE.Group();
      crankGroup.position.set(0, -0.78, 0);
      const webGeo = trackGeo(new THREE.CylinderGeometry(0.58, 0.58, 0.18, 24));
      webGeo.rotateX(Math.PI / 2);
      crankGroup.add(new THREE.Mesh(webGeo, darkAlloyMat));
      crankGroup.add(new THREE.LineSegments(trackGeo(new THREE.EdgesGeometry(webGeo, 22)), cyanEdgeMat));

      const crankRadius = 0.34;
      const pinGeo = trackGeo(new THREE.CylinderGeometry(0.08, 0.08, 0.34, 14));
      pinGeo.rotateX(Math.PI / 2);
      const crankPin = new THREE.Mesh(pinGeo, coatedGearMat);
      crankPin.position.set(0, crankRadius, 0);
      crankGroup.add(crankPin);
      group.add(crankGroup);

      // Curing laser base ring
      const baseRingGeo = trackGeo(new THREE.TorusGeometry(1.45, 0.02, 10, 56));
      const baseRing = new THREE.Mesh(
        baseRingGeo,
        trackMat(new THREE.MeshBasicMaterial({ color: basePrimary, transparent: true, opacity: 0.3 }))
      );
      baseRing.rotation.x = Math.PI / 2;
      baseRing.position.y = -1.48;
      group.add(baseRing);

      pistonUnits.push({
        crankGroup,
        pistonGroup,
        rodGroup,
        crankY: -0.78,
        crankRadius,
        rodLength
      });

      return group;
    };

    // 2. Interlocking 3D Engine Timing Gears + Turbo Impeller Rotor Assembly
    const gearDrives = [];
    const turbineRotors = [];
    const buildTimingAndTurboAssembly = () => {
      const group = new THREE.Group();
      const mod = 0.14;

      // Primary Flywheel Spur Gear (16 teeth)
      const g1 = buildSpurGear(16, mod, 0.24, coatedGearMat, tealEdgeMat);
      g1.group.position.set(-0.35, -0.1, 0);
      group.add(g1.group);

      // Meshed Cam Gear (10 teeth) along +X
      const g2 = buildSpurGear(10, mod, 0.24, coatedBlockMat, cyanEdgeMat);
      const dist12 = g1.pitchR + g2.pitchR;
      g2.group.position.set(-0.35 + dist12, -0.1, 0);
      // Offset half a tooth pitch so teeth visibly mesh cleanly
      g2.group.rotation.z = Math.PI / 10;
      group.add(g2.group);

      // Meshed Pinion Gear (8 teeth) angled upper-left above G1
      const g3 = buildSpurGear(8, mod, 0.22, darkAlloyMat, tealEdgeMat);
      const angle13 = Math.PI * 0.75;
      const dist13 = g1.pitchR + g3.pitchR;
      g3.group.position.set(-0.35 + Math.cos(angle13) * dist13, -0.1 + Math.sin(angle13) * dist13, 0.02);
      g3.group.rotation.z = Math.PI / 8;
      group.add(g3.group);

      gearDrives.push({
        g1: g1.group,
        g2: g2.group,
        g3: g3.group,
        baseRot2: g2.group.rotation.z,
        baseRot3: g3.group.rotation.z
      });

      // Turbocharger Impeller Rotor mounted neatly beside/front-right of gears
      const turboGroup = new THREE.Group();
      turboGroup.position.set(1.15, 0.85, 0.18);

      const housingGeo = trackGeo(new THREE.TorusGeometry(0.56, 0.065, 10, 32));
      turboGroup.add(new THREE.Mesh(housingGeo, darkAlloyMat));
      turboGroup.add(new THREE.LineSegments(trackGeo(new THREE.EdgesGeometry(housingGeo, 20)), tealEdgeMat));

      const rotorSpin = new THREE.Group();
      const noseGeo = trackGeo(new THREE.ConeGeometry(0.16, 0.28, 16));
      noseGeo.rotateX(Math.PI / 2);
      rotorSpin.add(new THREE.Mesh(noseGeo, machinedSteelMat));

      const bladeGeo = trackGeo(new THREE.BoxGeometry(0.42, 0.07, 0.03));
      for (let b = 0; b < 8; b += 1) {
        const blade = new THREE.Mesh(bladeGeo, coatedGearMat);
        const angle = (b * Math.PI * 2) / 8;
        blade.position.set(Math.cos(angle) * 0.26, Math.sin(angle) * 0.26, 0);
        blade.rotation.z = angle;
        blade.rotation.x = 0.45;
        rotorSpin.add(blade);
      }
      turboGroup.add(rotorSpin);
      group.add(turboGroup);
      turbineRotors.push(rotorSpin);

      // Inspection laser ring
      const ringGeo = trackGeo(new THREE.TorusGeometry(1.78, 0.02, 10, 56));
      const ring = new THREE.Mesh(
        ringGeo,
        trackMat(new THREE.MeshBasicMaterial({ color: baseSecondary, transparent: true, opacity: 0.28 }))
      );
      ring.rotation.x = Math.PI / 2;
      ring.position.y = -1.45;
      group.add(ring);

      return group;
    };

    const engineBlock = buildEngineBlockAssembly();
    const timingAssembly = buildTimingAndTurboAssembly();

    // Dynamic viewport bounds in world coordinates so wide screens stay filled outside center cards
    const getViewBounds = () => {
      const hh = Math.tan(THREE.MathUtils.degToRad(23)) * camera.position.z;
      return { hw: hh * camera.aspect, hh };
    };
    let viewBounds = getViewBounds();

    // Free-roaming coated engine part satellites (gears, turbo blades, piston rings) across the whole canvas
    const roamingParts = [];
    {
      const makeRotorSat = (radius, blades, fillMat, edgeMat) => {
        const sat = new THREE.Group();
        const ringGeo = trackGeo(new THREE.TorusGeometry(radius, 0.045, 10, 28));
        sat.add(new THREE.Mesh(ringGeo, darkAlloyMat));
        sat.add(new THREE.LineSegments(trackGeo(new THREE.EdgesGeometry(ringGeo, 18)), edgeMat));
        const bGeo = trackGeo(new THREE.BoxGeometry(radius * 1.45, 0.06, 0.03));
        for (let i = 0; i < blades; i += 1) {
          const b = new THREE.Mesh(bGeo, fillMat);
          b.rotation.z = (i * Math.PI) / blades;
          b.rotation.x = 0.35;
          sat.add(b);
        }
        return sat;
      };

      const satDefs = [
        {
          mesh: buildSpurGear(10, 0.11, 0.16, coatedGearMat, tealEdgeMat).group,
          rxFactor: 0.84,
          ryFactor: 0.72,
          speedX: 0.28,
          speedY: 0.39,
          phase: 0.3,
          zBase: isHero ? -1.4 : -2.2,
          zAmp: isHero ? 0.5 : 1.1,
          spinZ: 0.9,
          spinY: 0.45
        },
        {
          mesh: buildSpurGear(8, 0.11, 0.15, coatedBlockMat, cyanEdgeMat).group,
          rxFactor: 0.86,
          ryFactor: 0.68,
          speedX: 0.24,
          speedY: 0.34,
          phase: 2.2,
          zBase: isHero ? -1.6 : -2.6,
          zAmp: isHero ? 0.5 : 1.2,
          spinZ: -1.1,
          spinY: 0.5
        },
        {
          mesh: makeRotorSat(0.48, 4, coatedGearMat, cyanEdgeMat),
          rxFactor: 0.8,
          ryFactor: 0.74,
          speedX: 0.31,
          speedY: 0.27,
          phase: 4.1,
          zBase: isHero ? -1.5 : -2.4,
          zAmp: isHero ? 0.5 : 1.0,
          spinZ: 2.2,
          spinY: 0.6
        },
        {
          mesh: buildSpurGear(12, 0.095, 0.14, darkAlloyMat, cyanEdgeMat).group,
          rxFactor: 0.88,
          ryFactor: 0.65,
          speedX: 0.21,
          speedY: 0.43,
          phase: 5.4,
          zBase: -3.0,
          zAmp: 0.9,
          spinZ: 0.75,
          spinY: -0.55
        },
        {
          mesh: makeRotorSat(0.4, 3, coatedBlockMat, tealEdgeMat),
          rxFactor: 0.76,
          ryFactor: 0.76,
          speedX: 0.35,
          speedY: 0.25,
          phase: 1.4,
          zBase: -2.1,
          zAmp: 1.1,
          spinZ: -2.0,
          spinY: 0.4
        }
      ];

      const activeDefs = isHero ? satDefs.slice(0, 3) : satDefs;
      activeDefs.forEach((def) => {
        if (isHero) def.mesh.scale.setScalar(1.25);
        scene.add(def.mesh);
        roamingParts.push(def);
      });
    }

    if (isHero) {
      // Hero banners: bold engine gears & piston gliding across banner height cleanly behind z-10 text
      timingAssembly.position.set(Math.min(5.2, viewBounds.hw * 0.45), 0.0, 0);
      timingAssembly.scale.setScalar(1.42);
      timingAssembly.rotation.set(0.16, -0.35, 0);
      scene.add(timingAssembly);

      engineBlock.position.set(1.2, -0.08, -0.8);
      engineBlock.scale.setScalar(1.28);
      engineBlock.rotation.set(0.12, 0.35, 0);
      scene.add(engineBlock);
    } else if (isBranches) {
      engineBlock.position.set(-Math.max(5.2, viewBounds.hw * 0.64), 1.6, -1.2);
      engineBlock.scale.setScalar(0.9);
      engineBlock.rotation.set(0.15, 0.42, 0);
      scene.add(engineBlock);

      timingAssembly.position.set(Math.max(5.4, viewBounds.hw * 0.66), -1.5, -1.2);
      timingAssembly.scale.setScalar(0.9);
      timingAssembly.rotation.set(0.14, -0.42, 0);
      scene.add(timingAssembly);
    } else {
      // Auth (Login & Register): position clearly outside center card across full outer canvas
      engineBlock.position.set(-Math.max(5.1, viewBounds.hw * 0.62), 0.0, 0);
      engineBlock.scale.setScalar(0.98);
      engineBlock.rotation.set(0.16, 0.44, 0);
      scene.add(engineBlock);

      timingAssembly.position.set(Math.max(5.6, viewBounds.hw * 0.65), 0.0, 0);
      timingAssembly.scale.setScalar(0.94);
      timingAssembly.rotation.set(0.14, -0.44, 0);
      scene.add(timingAssembly);
    }

    // 3. Swirling Automotive Paint / Surface-Coating Spray Mist Droplets across full screen width
    const dropletCount = isHero ? 75 : 155;
    const dropletPositions = new Float32Array(dropletCount * 3);
    const dropletSpeeds = [];
    const spreadX = Math.max(20, viewBounds.hw * 2.2);
    const spreadY = isHero ? 5.5 : 10;

    for (let i = 0; i < dropletCount; i += 1) {
      dropletPositions[i * 3] = (Math.random() - 0.5) * spreadX;
      dropletPositions[i * 3 + 1] = (Math.random() - 0.5) * spreadY;
      dropletPositions[i * 3 + 2] = (Math.random() - 0.5) * 6;
      dropletSpeeds.push({
        vx: (Math.random() - 0.5) * 0.013,
        vy: 0.004 + Math.random() * 0.007,
        phase: Math.random() * Math.PI * 2
      });
    }

    const makeMistTexture = () => {
      const c = document.createElement("canvas");
      c.width = 64;
      c.height = 64;
      const ctx = c.getContext("2d");
      if (ctx) {
        const g = ctx.createRadialGradient(32, 32, 2, 32, 32, 30);
        g.addColorStop(0, "rgba(255,255,255,1)");
        g.addColorStop(0.35, "rgba(224,242,254,0.65)");
        g.addColorStop(1, "rgba(255,255,255,0)");
        ctx.fillStyle = g;
        ctx.fillRect(0, 0, 64, 64);
      }
      const tex = new THREE.CanvasTexture(c);
      return tex;
    };
    const mistTex = makeMistTexture();

    const dropletsGeo = trackGeo(new THREE.BufferGeometry());
    dropletsGeo.setAttribute("position", new THREE.BufferAttribute(dropletPositions, 3));
    const dropletsMat = trackMat(
      new THREE.PointsMaterial({
        color: 0xffffff,
        map: mistTex,
        size: isHero ? 0.24 : 0.28,
        transparent: true,
        opacity: isHero ? 0.6 : 0.72,
        blending: THREE.AdditiveBlending,
        depthWrite: false
      })
    );
    const coatingMist = new THREE.Points(dropletsGeo, dropletsMat);
    scene.add(coatingMist);

    const pointer = { x: 0, y: 0 };
    const handlePointerMove = (e) => {
      pointer.x = (e.clientX / Math.max(window.innerWidth, 1) - 0.5) * 1.1;
      pointer.y = (0.5 - e.clientY / Math.max(window.innerHeight, 1)) * 0.7;
    };
    window.addEventListener("pointermove", handlePointerMove, { passive: true });

    let isVisible = true;
    const visibilityObserver = new IntersectionObserver(
      (entries) => {
        isVisible = entries[0]?.isIntersecting ?? true;
      },
      { threshold: 0.05 }
    );
    visibilityObserver.observe(container);

    const resizeObserver = new ResizeObserver(() => {
      const w = Math.max(container.clientWidth, 1);
      const h = Math.max(container.clientHeight, 1);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
      viewBounds = getViewBounds();
    });
    resizeObserver.observe(container);

    let rafId = 0;
    const startTs = performance.now();

    const animate = (now) => {
      rafId = requestAnimationFrame(animate);
      if (!isVisible || document.hidden) return;

      const t = (now - startTs) * 0.001;

      if (isHero) {
        engineBlock.position.set(
          1.2 + Math.sin(t * 0.5) * 0.75,
          Math.sin(t * 0.8) * 0.28,
          -0.8
        );
        timingAssembly.position.set(
          Math.min(5.2, viewBounds.hw * 0.45) + Math.cos(t * 0.46) * 0.7,
          Math.cos(t * 0.75) * 0.28,
          0
        );
        engineBlock.rotation.y = 0.35 + Math.sin(t * 0.55) * 0.38;
        timingAssembly.rotation.y = -0.35 + Math.cos(t * 0.5) * 0.36;
      } else if (isBranches) {
        const leftAnchor = -Math.max(5.2, viewBounds.hw * 0.65);
        const rightAnchor = Math.max(5.4, viewBounds.hw * 0.67);
        engineBlock.position.set(
          leftAnchor + Math.sin(t * 0.45) * 0.9,
          1.45 + Math.cos(t * 0.7) * 0.95,
          -1.2 + Math.sin(t * 0.5) * 0.6
        );
        timingAssembly.position.set(
          rightAnchor + Math.cos(t * 0.42) * 0.9,
          -1.35 + Math.sin(t * 0.68) * 0.95,
          -1.2 + Math.cos(t * 0.5) * 0.6
        );
        engineBlock.rotation.y = 0.42 + Math.sin(t * 0.55) * 0.38;
        timingAssembly.rotation.y = -0.42 + Math.cos(t * 0.5) * 0.36;
      } else {
        // Auth screens: glide smoothly across the full outer wings well outside the center card
        const leftAnchor = -Math.max(5.2, viewBounds.hw * 0.64);
        const rightAnchor = Math.max(5.7, viewBounds.hw * 0.67);
        const swayX = Math.min(1.25, viewBounds.hw * 0.14);
        engineBlock.position.set(
          leftAnchor + Math.sin(t * 0.52) * swayX,
          Math.sin(t * 0.85) * 1.45,
          Math.cos(t * 0.52) * 0.95
        );
        timingAssembly.position.set(
          rightAnchor + Math.cos(t * 0.48) * swayX,
          Math.cos(t * 0.78) * 1.45,
          Math.sin(t * 0.48) * 0.95
        );
        engineBlock.rotation.y = 0.44 + Math.sin(t * 0.62) * 0.42;
        timingAssembly.rotation.y = -0.44 + Math.cos(t * 0.56) * 0.4;
      }

      // Free-roaming engine gear & rotor satellites sweeping across the entire screen
      roamingParts.forEach((sat) => {
        sat.mesh.position.set(
          Math.sin(t * sat.speedX + sat.phase) * (viewBounds.hw * sat.rxFactor),
          Math.cos(t * sat.speedY + sat.phase * 1.3) * (viewBounds.hh * sat.ryFactor),
          sat.zBase + Math.sin(t * 0.45 + sat.phase) * sat.zAmp
        );
        sat.mesh.rotation.z = t * sat.spinZ;
        sat.mesh.rotation.y = t * sat.spinY;
        sat.mesh.rotation.x = Math.sin(t * 0.4 + sat.phase) * 0.45;
      });

      // Crankshaft + Connecting Rod + Piston kinematics
      const crankAngle = t * 3.1;
      pistonUnits.forEach((u) => {
        u.crankGroup.rotation.z = crankAngle;
        const pinX = -Math.sin(crankAngle) * u.crankRadius;
        const pinY = u.crankY + Math.cos(crankAngle) * u.crankRadius;
        const wristY = pinY + Math.sqrt(Math.max(u.rodLength * u.rodLength - pinX * pinX, 0.01));
        u.pistonGroup.position.y = wristY;
        u.rodGroup.position.set(pinX * 0.5, (pinY + wristY) * 0.5, 0);
        u.rodGroup.rotation.z = Math.atan2(pinX, wristY - pinY);
      });

      // Exact meshed gear ratios (16T : 10T : 8T)
      const g1Angle = t * 1.1;
      gearDrives.forEach((gd) => {
        gd.g1.rotation.z = g1Angle;
        gd.g2.rotation.z = gd.baseRot2 - g1Angle * (16 / 10);
        gd.g3.rotation.z = gd.baseRot3 - g1Angle * (16 / 8);
      });

      // High-speed turbo impeller
      turbineRotors.forEach((rotor) => {
        rotor.rotation.z = t * 5.2;
      });

      // Smooth theme-synchronized metallic sheen cycle (Chrome Silver <-> Ice Cyan <-> Theme Accent)
      const wave1 = 0.5 + 0.5 * Math.sin(t * 0.75);
      const wave2 = 0.5 + 0.5 * Math.cos(t * 0.65);
      const tintA = iceCyan.clone().lerp(basePrimary.clone().lerp(pearlSilver, 0.25), wave1);
      const tintB = pearlSilver.clone().lerp(baseSecondary.clone().lerp(iceCyan, 0.35), wave2);

      coatedBlockMat.color.copy(tintA);
      coatedBlockMat.emissive.copy(tintA).multiplyScalar(0.45);
      coatedGearMat.color.copy(tintB);
      coatedGearMat.emissive.copy(tintB).multiplyScalar(0.42);
      dropletsMat.color.copy(iceCyan.clone().lerp(pearlSilver, wave1 * 0.6));

      // Orbiting metallic coating mist
      const posAttr = dropletsGeo.attributes.position;
      const arr = posAttr.array;
      for (let i = 0; i < dropletCount; i += 1) {
        const idx = i * 3;
        const s = dropletSpeeds[i];
        arr[idx] += s.vx + Math.sin(t * 1.6 + s.phase) * 0.004;
        arr[idx + 1] += s.vy;
        if (arr[idx] > spreadX * 0.5) arr[idx] = -spreadX * 0.5;
        if (arr[idx] < -spreadX * 0.5) arr[idx] = spreadX * 0.5;
        if (arr[idx + 1] > spreadY * 0.5) arr[idx + 1] = -spreadY * 0.5;
      }
      posAttr.needsUpdate = true;

      camera.position.x += (pointer.x - camera.position.x) * 0.035;
      camera.position.y += (pointer.y - camera.position.y) * 0.035;
      camera.lookAt(0, 0, 0);

      renderer.render(scene, camera);
    };
    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("pointermove", handlePointerMove);
      visibilityObserver.disconnect();
      resizeObserver.disconnect();
      geometries.forEach((g) => g.dispose());
      materials.forEach((m) => m.dispose());
      mistTex.dispose();
      renderer.dispose();
      if (renderer.domElement && renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [fx3d, variant, theme.chartPrimary, theme.chartSecondary]);

  if (!fx3d) return null;

  return (
    <div
      ref={mountRef}
      aria-hidden="true"
      className={`pointer-events-none absolute inset-0 overflow-hidden ${className}`}
    />
  );
}
