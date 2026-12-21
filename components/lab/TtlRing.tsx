"use client";

/*
 * The lab's remaining lifetime as a ring that drains from full (just launched) to empty (reaped).
 * Same server-authoritative inputs as <Countdown>: the instance's created_at and expires_at.
 * Turns rose in the last ten minutes, matching the countdown's warning colour.
 */

import { useEffect, useState } from "react";
import { cn } from "@/lib/utils";

export function TtlRing({
  createdAt,
  expiresAt,
  size = 52,
  className,
  children,
}: {
  createdAt: string;
  expiresAt: string;
  size?: number;
  className?: string;
  children?: React.ReactNode;
}) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const start = new Date(createdAt).getTime();
  const end = new Date(expiresAt).getTime();
  const span = Math.max(1, end - start);
  const left = Math.max(0, end - now);
  const frac = Math.min(1, left / span);
  const low = left < 10 * 60 * 1000;
  const r = size / 2 - 3;
  const c = 2 * Math.PI * r;

  return (
    <span className={cn("relative inline-grid shrink-0 place-items-center", className)} style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden className="absolute inset-0 -rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" className="stroke-surface-3" strokeWidth="3" />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          strokeWidth="3"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - frac)}
          className={cn("transition-[stroke-dashoffset] duration-1000 ease-linear", low ? "stroke-expired" : "stroke-running")}
        />
      </svg>
      {children}
    </span>
  );
}
