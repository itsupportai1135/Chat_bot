import React, { useEffect, useRef, useState } from "react";
import { useTheme } from "../../context/ThemeContext";

/**
 * Smooth ease-out numerical counter for KPI totals and branch card telemetry.
 */
export default function AnimatedCounter({ value = 0, duration = 700, formatter }) {
  const { fx3d } = useTheme();
  const target = Number(value) || 0;
  const [displayVal, setDisplayVal] = useState(fx3d ? 0 : target);
  const prevValRef = useRef(fx3d ? 0 : target);

  useEffect(() => {
    if (!fx3d) {
      prevValRef.current = target;
      setDisplayVal(target);
      return;
    }

    const from = prevValRef.current;
    if (from === target) {
      setDisplayVal(target);
      return;
    }

    let rafId = 0;
    const startTs = performance.now();

    const tick = (now) => {
      const progress = Math.min((now - startTs) / duration, 1);
      // Cubic ease-out for crisp executive deceleration
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = from + (target - from) * eased;
      setDisplayVal(current);
      if (progress < 1) {
        rafId = requestAnimationFrame(tick);
      } else {
        prevValRef.current = target;
        setDisplayVal(target);
      }
    };

    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [target, duration, fx3d]);

  if (typeof formatter === "function") {
    return <>{formatter(displayVal)}</>;
  }
  return <>{Math.round(displayVal).toLocaleString("en-IN")}</>;
}
