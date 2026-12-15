import React, { useEffect, useRef } from "react";
import * as THREE from "three";
import { useTheme } from "../../context/ThemeContext";

const STATE_COLORS = {
  idle: { core: "#38bdf8", ring: "#818cf8", speed: 1.0, amp: 0.04 },
  listening: { core: "#10b981", ring: "#22d3ee", speed: 2.3, amp: 0.14 },
  thinking: { core: "#a855f7", ring: "#38bdf8", speed: 3.4, amp: 0.11 },
  speaking: { core: "#f59e0b", ring: "#ec4899", speed: 2.7, amp: 0.16 }
};

/**
 * Living 3D WebGL Holographic AI Orb reacting smoothly to idle / listening / thinking / speaking states.
 */
export default function AiOrb3D({ state = "idle", size = 44, className = "" }) {
  const { fx3d } = useTheme();
  const mountRef = useRef(null);
  const stateRef = useRef(state);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  useEffect(() => {
    if (!fx3d || !mountRef.current) return undefined;

    const container = mountRef.current;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      return undefined;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(size, size);
    renderer.setClearColor(0x000000, 0);
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 30);
    camera.position.z = 4.6;

    const ambient = new THREE.AmbientLight(0xffffff, 0.9);
    scene.add(ambient);
    const pointLight = new THREE.PointLight(0xffffff, 2.2, 20);
    pointLight.position.set(2.8, 3, 3.5);
    scene.add(pointLight);

    // Core crystalline orb
    const coreGeo = new THREE.IcosahedronGeometry(1.05, 1);
    const coreMat = new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x38bdf8,
      emissiveIntensity: 0.55,
      roughness: 0.18,
      metalness: 0.45,
      flatShading: true
    });
    const coreMesh = new THREE.Mesh(coreGeo, coreMat);
    scene.add(coreMesh);

    // Outer holographic wireframe cage
    const cageGeo = new THREE.IcosahedronGeometry(1.36, 1);
    const cageMat = new THREE.MeshBasicMaterial({
      color: 0xffffff,
      wireframe: true,
      transparent: true,
      opacity: 0.34
    });
    const cageMesh = new THREE.Mesh(cageGeo, cageMat);
    scene.add(cageMesh);

    // Dual energy orbital rings
    const ring1Geo = new THREE.TorusGeometry(1.62, 0.04, 10, 56);
    const ring1Mat = new THREE.MeshBasicMaterial({
      color: 0x818cf8,
      transparent: true,
      opacity: 0.8
    });
    const ring1 = new THREE.Mesh(ring1Geo, ring1Mat);
    ring1.rotation.x = Math.PI * 0.34;
    scene.add(ring1);

    const ring2Geo = new THREE.TorusGeometry(1.78, 0.03, 10, 56);
    const ring2Mat = new THREE.MeshBasicMaterial({
      color: 0x22d3ee,
      transparent: true,
      opacity: 0.55
    });
    const ring2 = new THREE.Mesh(ring2Geo, ring2Mat);
    ring2.rotation.y = Math.PI * 0.42;
    scene.add(ring2);

    const currentCore = new THREE.Color(STATE_COLORS.idle.core);
    const currentRing = new THREE.Color(STATE_COLORS.idle.ring);
    const targetCore = new THREE.Color();
    const targetRing = new THREE.Color();

    let rafId = 0;
    const t0 = performance.now();

    const animate = (now) => {
      rafId = requestAnimationFrame(animate);
      if (document.hidden) return;

      const t = (now - t0) / 1000;
      const cfg = STATE_COLORS[stateRef.current] || STATE_COLORS.idle;

      targetCore.set(cfg.core);
      targetRing.set(cfg.ring);
      currentCore.lerp(targetCore, 0.08);
      currentRing.lerp(targetRing, 0.08);

      coreMat.color.copy(currentCore);
      coreMat.emissive.copy(currentCore);
      ring1Mat.color.copy(currentRing);
      ring2Mat.color.copy(currentCore);

      const pulse = 1 + Math.sin(t * 4.2 * cfg.speed) * cfg.amp;
      coreMesh.scale.setScalar(pulse);
      cageMesh.scale.setScalar(1 + Math.cos(t * 3.4 * cfg.speed) * (cfg.amp * 0.7));

      coreMesh.rotation.y += 0.015 * cfg.speed;
      coreMesh.rotation.x += 0.008 * cfg.speed;
      cageMesh.rotation.y -= 0.01 * cfg.speed;
      ring1.rotation.z += 0.022 * cfg.speed;
      ring1.rotation.x = Math.PI * 0.34 + Math.sin(t * 1.4) * 0.2;
      ring2.rotation.z -= 0.018 * cfg.speed;
      ring2.rotation.y = Math.PI * 0.42 + Math.cos(t * 1.2) * 0.25;

      renderer.render(scene, camera);
    };

    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      coreGeo.dispose();
      coreMat.dispose();
      cageGeo.dispose();
      cageMat.dispose();
      ring1Geo.dispose();
      ring1Mat.dispose();
      ring2Geo.dispose();
      ring2Mat.dispose();
      renderer.dispose();
      if (renderer.domElement && renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [fx3d, size]);

  if (!fx3d) {
    return (
      <div
        className={`rounded-full bg-gradient-to-br from-cyan-400 via-blue-500 to-fuchsia-500 shadow-inner shrink-0 ${className}`}
        style={{ width: size, height: size }}
      />
    );
  }

  return (
    <div
      ref={mountRef}
      style={{ width: size, height: size }}
      className={`shrink-0 ${className}`}
      aria-hidden="true"
    />
  );
}
