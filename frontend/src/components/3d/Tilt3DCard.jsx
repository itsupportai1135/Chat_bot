import React, { useRef, useState } from "react";
import { useTheme } from "../../context/ThemeContext";

/**
 * Interactive GPU-accelerated 3D perspective tilt wrapper with dynamic cursor spotlight glare.
 */
export default function Tilt3DCard({
  children,
  className = "",
  maxTilt = 6,
  scale = 1.015,
  glowColor = "rgba(59, 130, 246, 0.14)",
  shimmer = true,
  topBeamClass = "",
  style = undefined
}) {
  const { fx3d } = useTheme();
  const cardRef = useRef(null);
  const [tilt, setTilt] = useState({ rx: 0, ry: 0, gx: 50, gy: 50, active: false });

  function handleMouseMove(e) {
    if (!fx3d || !cardRef.current) return;
    const rect = cardRef.current.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const px = (e.clientX - rect.left) / rect.width;
    const py = (e.clientY - rect.top) / rect.height;
    const ry = (px - 0.5) * (maxTilt * 2);
    const rx = (0.5 - py) * (maxTilt * 2);
    setTilt({
      rx: Number(rx.toFixed(2)),
      ry: Number(ry.toFixed(2)),
      gx: Math.round(px * 100),
      gy: Math.round(py * 100),
      active: true
    });
  }

  function handleMouseLeave() {
    if (!tilt.active) return;
    setTilt({ rx: 0, ry: 0, gx: 50, gy: 50, active: false });
  }

  const transformStyle =
    fx3d && tilt.active
      ? `perspective(1100px) rotateX(${tilt.rx}deg) rotateY(${tilt.ry}deg) scale3d(${scale}, ${scale}, 1)`
      : "perspective(1100px) rotateX(0deg) rotateY(0deg) scale3d(1, 1, 1)";

  return (
    <div
      ref={cardRef}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      style={fx3d ? { ...style, transform: transformStyle } : style}
      className={`relative tilt-3d-shell ${className}`}
    >
      {(topBeamClass || (fx3d && shimmer)) && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 rounded-[inherit] overflow-hidden z-0"
        >
          {topBeamClass && <div className={`erp-top-beam ${topBeamClass}`} />}
          {fx3d && shimmer && <div className="erp-sheen-beam" />}
        </div>
      )}
      {fx3d && tilt.active && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 rounded-[inherit] z-10 transition-opacity duration-200"
          style={{
            background: `radial-gradient(circle at ${tilt.gx}% ${tilt.gy}%, ${glowColor}, transparent 62%)`
          }}
        />
      )}
      {children}
    </div>
  );
}
