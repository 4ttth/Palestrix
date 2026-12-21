"use client";

import { useEffect, useRef } from "react";

/* Ambient dot grid that brightens only near the pointer. Static under reduced motion. */
export function DotField() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current!;
    const x = c.getContext("2d")!;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0, h = 0, dpr = 1, px = -999, py = -999, queued = false;
    const GAP = 26, R = 240;
    const draw = () => {
      queued = false;
      x.clearRect(0, 0, w, h);
      const g = GAP * dpr;
      for (let yy = g / 2; yy < h; yy += g)
        for (let xx = g / 2; xx < w; xx += g) {
          const d = Math.hypot(xx - px * dpr, yy - py * dpr) / (R * dpr);
          x.fillStyle = `rgba(143,155,255,${0.05 + Math.max(0, 1 - d) ** 2 * 0.35})`;
          x.fillRect(xx, yy, 1.4 * dpr, 1.4 * dpr);
        }
    };
    const size = () => {
      dpr = Math.min(devicePixelRatio || 1, 2);
      w = c.width = innerWidth * dpr;
      h = c.height = innerHeight * dpr;
      c.style.width = innerWidth + "px";
      c.style.height = innerHeight + "px";
      draw();
    };
    const move = (e: PointerEvent) => {
      px = e.clientX; py = e.clientY;
      if (!queued) { queued = true; requestAnimationFrame(draw); }
    };
    size();
    addEventListener("resize", size);
    if (!reduced) addEventListener("pointermove", move);
    return () => { removeEventListener("resize", size); removeEventListener("pointermove", move); };
  }, []);
  return <canvas id="field" ref={ref} aria-hidden="true" />;
}
