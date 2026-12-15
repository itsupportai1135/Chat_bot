import React, { useEffect, useRef } from "react";
import * as THREE from "three";
import { useTheme } from "../../context/ThemeContext";

/**
 * Interactive Three.js WebGL backdrop for Auth, Branch Portal, and Dashboard Hero surfaces.
 * Automatically pauses when offscreen or hidden, and degrades cleanly if WebGL is unavailable.
 */
export default function Scene3DBackdrop({ variant = "auth", className = "" }) {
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

    const isHero = variant === "hero";
    const isChat = variant === "chat";

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(50, width / height, 0.1, 100);
    camera.position.z = isHero ? 9 : isChat ? 10.5 : 11.5;

    const primaryColor = new THREE.Color(theme.chartPrimary || "#3b82f6");
    const secondaryColor = new THREE.Color(theme.chartSecondary || "#14b8a6");

    // 1. Floating Wireframe Polyhedron Core
    const coreGeo =
      variant === "branches"
        ? new THREE.OctahedronGeometry(2.3, 1)
        : isChat
        ? new THREE.OctahedronGeometry(2.1, 1)
        : isHero
        ? new THREE.IcosahedronGeometry(2.2, 1)
        : new THREE.IcosahedronGeometry(2.7, 1);
    const wireMat = new THREE.MeshBasicMaterial({
      color: primaryColor,
      wireframe: true,
      transparent: true,
      opacity: isHero ? 0.18 : isChat ? 0.22 : 0.24
    });
    const coreMesh = new THREE.Mesh(coreGeo, wireMat);
    if (isHero) {
      coreMesh.position.set(4.6, 0.1, -1.5);
    } else if (isChat) {
      coreMesh.position.set(3.8, -0.7, -1.2);
    }
    scene.add(coreMesh);

    // Optional secondary crystal for spacious chat backdrop
    const accentGeo = new THREE.IcosahedronGeometry(1.35, 0);
    const accentMat = new THREE.MeshBasicMaterial({
      color: secondaryColor,
      wireframe: true,
      transparent: true,
      opacity: isChat ? 0.18 : 0
    });
    const accentMesh = new THREE.Mesh(accentGeo, accentMat);
    accentMesh.position.set(-4.3, 1.4, -2);
    accentMesh.visible = isChat;
    scene.add(accentMesh);

    // 2. Orbital Holographic Torus Rings
    const ringGeo = new THREE.TorusGeometry(isHero ? 3.1 : isChat ? 2.9 : 3.9, 0.028, 12, 72);
    const ringMat = new THREE.MeshBasicMaterial({
      color: secondaryColor,
      transparent: true,
      opacity: isHero ? 0.24 : isChat ? 0.25 : 0.34
    });
    const ringMesh = new THREE.Mesh(ringGeo, ringMat);
    ringMesh.rotation.x = Math.PI * 0.36;
    ringMesh.rotation.y = Math.PI * 0.15;
    if (isHero) {
      ringMesh.position.set(4.6, 0.1, -1.5);
    } else if (isChat) {
      ringMesh.position.set(3.8, -0.7, -1.2);
    }
    scene.add(ringMesh);

    // 3. 3D Cloud of Glowing ERP Data Nodes
    const nodeCount = isHero ? 42 : isChat ? 56 : 70;
    const nodePositions = new Float32Array(nodeCount * 3);
    const nodeVelocities = [];
    const spreadX = isHero ? 14 : 15;
    const spreadY = isHero ? 5 : 9.5;

    for (let i = 0; i < nodeCount; i += 1) {
      nodePositions[i * 3] = (Math.random() - 0.5) * spreadX;
      nodePositions[i * 3 + 1] = (Math.random() - 0.5) * spreadY;
      nodePositions[i * 3 + 2] = (Math.random() - 0.5) * 6;
      nodeVelocities.push({
        vx: (Math.random() - 0.5) * (isChat ? 0.004 : 0.006),
        vy: (Math.random() - 0.5) * (isChat ? 0.004 : 0.006),
        vz: (Math.random() - 0.5) * 0.004
      });
    }

    const pointsGeo = new THREE.BufferGeometry();
    pointsGeo.setAttribute("position", new THREE.BufferAttribute(nodePositions, 3));
    const pointsMat = new THREE.PointsMaterial({
      color: isChat ? primaryColor : 0xffffff,
      size: isHero ? 0.11 : isChat ? 0.14 : 0.13,
      transparent: true,
      opacity: isHero ? 0.5 : isChat ? 0.55 : 0.72
    });
    const pointCloud = new THREE.Points(pointsGeo, pointsMat);
    scene.add(pointCloud);

    // 4. Dynamic Connecting Edges Between Nearby Nodes
    const maxSegments = nodeCount * 6;
    const linePositions = new Float32Array(maxSegments * 6);
    const lineGeo = new THREE.BufferGeometry();
    lineGeo.setAttribute("position", new THREE.BufferAttribute(linePositions, 3));
    lineGeo.setDrawRange(0, 0);
    const lineMat = new THREE.LineBasicMaterial({
      color: secondaryColor,
      transparent: true,
      opacity: isHero ? 0.14 : isChat ? 0.2 : 0.22
    });
    const lineSegments = new THREE.LineSegments(lineGeo, lineMat);
    scene.add(lineSegments);

    // Subtle pointer parallax
    const pointer = { x: 0, y: 0 };
    const handlePointerMove = (e) => {
      pointer.x = (e.clientX / Math.max(window.innerWidth, 1) - 0.5) * 1.4;
      pointer.y = (0.5 - e.clientY / Math.max(window.innerHeight, 1)) * 0.9;
    };
    window.addEventListener("pointermove", handlePointerMove, { passive: true });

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
      const h = Math.max(container.clientHeight, 1);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    resizeObserver.observe(container);

    let rafId = 0;
    const connectDistSq = 2.9 * 2.9;

    const animate = () => {
      rafId = requestAnimationFrame(animate);
      if (!isVisible || document.hidden) return;

      coreMesh.rotation.y += 0.0028;
      coreMesh.rotation.x += 0.0014;
      accentMesh.rotation.y -= 0.0034;
      accentMesh.rotation.z += 0.002;
      ringMesh.rotation.z -= 0.0032;

      camera.position.x += (pointer.x - camera.position.x) * 0.035;
      camera.position.y += (pointer.y - camera.position.y) * 0.035;
      camera.lookAt(0, 0, 0);

      const posAttr = pointsGeo.attributes.position;
      const arr = posAttr.array;
      for (let i = 0; i < nodeCount; i += 1) {
        const idx = i * 3;
        const v = nodeVelocities[i];
        arr[idx] += v.vx;
        arr[idx + 1] += v.vy;
        arr[idx + 2] += v.vz;
        if (Math.abs(arr[idx]) > spreadX * 0.5) v.vx *= -1;
        if (Math.abs(arr[idx + 1]) > spreadY * 0.5) v.vy *= -1;
        if (Math.abs(arr[idx + 2]) > 3) v.vz *= -1;
      }
      posAttr.needsUpdate = true;

      let ptr = 0;
      for (let i = 0; i < nodeCount && ptr < maxSegments * 6; i += 1) {
        const ax = arr[i * 3];
        const ay = arr[i * 3 + 1];
        const az = arr[i * 3 + 2];
        for (let j = i + 1; j < nodeCount && ptr < maxSegments * 6; j += 1) {
          const dx = ax - arr[j * 3];
          const dy = ay - arr[j * 3 + 1];
          const dz = az - arr[j * 3 + 2];
          if (dx * dx + dy * dy + dz * dz < connectDistSq) {
            linePositions[ptr++] = ax;
            linePositions[ptr++] = ay;
            linePositions[ptr++] = az;
            linePositions[ptr++] = arr[j * 3];
            linePositions[ptr++] = arr[j * 3 + 1];
            linePositions[ptr++] = arr[j * 3 + 2];
          }
        }
      }
      lineGeo.setDrawRange(0, ptr / 3);
      lineGeo.attributes.position.needsUpdate = true;

      renderer.render(scene, camera);
    };
    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("pointermove", handlePointerMove);
      observer.disconnect();
      resizeObserver.disconnect();
      coreGeo.dispose();
      wireMat.dispose();
      accentGeo.dispose();
      accentMat.dispose();
      ringGeo.dispose();
      ringMat.dispose();
      pointsGeo.dispose();
      pointsMat.dispose();
      lineGeo.dispose();
      lineMat.dispose();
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
