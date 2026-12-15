import React, { useEffect, useRef, useState } from "react";
import { useTheme } from "../../context/ThemeContext";

/**
 * Interactive 3D two-sided flip card combining 180deg Y-axis rotation with responsive cursor perspective tilt.
 */
export default function Flip3DCard({
  flipped = false,
  front,
  back,
  delayMs = 0,
  maxTilt = 4,
  glowColor = "rgba(59, 130, 246, 0.16)",
  className = ""
}) {
  const { fx3d } = useTheme();
  const sceneRef = useRef(null);
  const mountedRef = useRef(false);
  const [entered, setEntered] = useState(false);
  const [isFlipping, setIsFlipping] = useState(false);
  const [tilt, setTilt] = useState({ rx: 0, ry: 0, gx: 50, gy: 50, active: false });

  useEffect(() => {
    if (!mountedRef.current) {
      mountedRef.current = true;
      return;
    }
    setIsFlipping(true);
    const timer = setTimeout(() => setIsFlipping(false), 820);
    return () => clearTimeout(timer);
  }, [flipped]);

  function handleMouseMove(e) {
    if (!fx3d || !sceneRef.current) return;
    const rect = sceneRef.current.getBoundingClientRect();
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

  if (!fx3d) {
    return (
      <div className={`relative h-full ${className}`}>
        <div className="h-full">{flipped ? back : front}</div>
      </div>
    );
  }

  const baseY = flipped ? 180 : 0;
  const hoverRx = tilt.active && !isFlipping ? (flipped ? -tilt.rx : tilt.rx) : 0;
  const hoverRy = tilt.active && !isFlipping ? tilt.ry : 0;
  const hoverScale = tilt.active ? 1.014 : 1;

  return (
    <div
      ref={sceneRef}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      onAnimationEnd={() => setEntered(true)}
      style={!entered ? { animationDelay: `${delayMs}ms` } : undefined}
      className={`flip-3d-scene ${!entered ? "animate-3d-flip-in" : ""} h-full ${className}`}
    >
      <div
        className="flip-3d-inner"
        style={{
          transitionDuration: isFlipping ? "780ms" : "180ms",
          transform: `rotateY(${baseY + hoverRy}deg) rotateX(${hoverRx}deg) scale3d(${hoverScale}, ${hoverScale}, 1)`
        }}
      >
        <div
          aria-hidden={flipped}
          className={`flip-3d-face flip-3d-front relative h-full ${
            flipped ? "pointer-events-none" : "pointer-events-auto"
          }`}
        >
          {tilt.active && !flipped && (
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 rounded-3xl z-20 transition-opacity duration-200"
              style={{
                background: `radial-gradient(circle at ${tilt.gx}% ${tilt.gy}%, ${glowColor}, transparent 60%)`
              }}
            />
          )}
          {front}
        </div>

        <div
          aria-hidden={!flipped}
          className={`flip-3d-face flip-3d-back h-full ${
            flipped ? "pointer-events-auto" : "pointer-events-none"
          }`}
        >
          {tilt.active && flipped && (
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 rounded-3xl z-20 transition-opacity duration-200"
              style={{
                background: `radial-gradient(circle at ${100 - tilt.gx}% ${tilt.gy}%, ${glowColor}, transparent 60%)`
              }}
            />
          )}
          {back}
        </div>
      </div>
    </div>
  );
}
