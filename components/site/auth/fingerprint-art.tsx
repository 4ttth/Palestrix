"use client";

import { useRef } from "react";
import { C, MONO, gsap, svgEl, useGSAP } from "../gsap";
import { ridges } from "./ridges";

/*
 * Sign-in artwork: a fingerprint drawn in code. A scan band sweeps it while idle, speeds up while
 * the passkey prompt is open, and floods green on success.
 */
export function FingerprintArt({ state }: { state: "idle" | "scanning" | "success" }) {
  const svg = useRef<SVGSVGElement>(null);
  const api = useRef<{ band: SVGRectElement; lit: SVGGElement; scan: SVGLineElement; tl?: gsap.core.Timeline } | null>(null);

  useGSAP(() => {
    const s = svg.current!;
    s.replaceChildren();
    const cx = 350, cy = 410;
    svgEl("circle", { cx, cy, r: 250, fill: "none", stroke: C.line, "stroke-dasharray": "2 6" }, s);
    svgEl("circle", { cx, cy, r: 300, fill: "none", stroke: C.ink3 }, s);
    const defs = svgEl("defs", {}, s), cp = svgEl("clipPath", { id: "fp-band" }, defs);
    const band = svgEl("rect", { x: 0, y: 120, width: 700, height: 70 }, cp);
    const base = svgEl("g", {}, s), lit = svgEl("g", { "clip-path": "url(#fp-band)" }, s);
    const baseR = ridges(base, cx, cy, 15, 13);
    ridges(lit, cx, cy, 15, 13).forEach((p) => { p.style.stroke = C.accent; });
    const scan = svgEl("line", { x1: 150, x2: 550, y1: 190, y2: 190, stroke: C.accent, "stroke-width": 1, opacity: 0 }, s);
    const tag = (x: number, y: number, t: string, anchor = "start") => {
      const n = svgEl("text", { x, y, "text-anchor": anchor, "font-family": MONO, "font-size": 12, fill: C.faint }, s); n.textContent = t; return n;
    };
    const tags = [tag(70, 170, "webauthn · platform authenticator"), tag(630, 660, "origin-bound · phishing-resistant", "end"), tag(70, 700, "private key never leaves this device")];
    api.current = { band, lit, scan };

    gsap.matchMedia().add("(prefers-reduced-motion: no-preference)", () => {
      gsap.from(baseR, { drawSVG: 0, duration: 1.4, ease: "power2.inOut", stagger: { each: 0.012, from: "random" } });
      gsap.from(tags, { opacity: 0, duration: 1, stagger: 0.15, delay: 0.8 });
      api.current!.tl = gsap.timeline({ repeat: -1, repeatDelay: 0.8, delay: 1.2 })
        .fromTo(band, { attr: { y: 150 } }, { attr: { y: 610 }, duration: 2.4, ease: "sine.inOut" })
        .fromTo(scan, { attr: { y1: 185, y2: 185 } }, { attr: { y1: 645, y2: 645 }, duration: 2.4, ease: "sine.inOut" }, 0)
        .fromTo(scan, { opacity: 0 }, { opacity: 0.7, duration: 0.3, yoyo: true, repeat: 1, repeatDelay: 1.8 }, 0);
    });
  }, { scope: svg });

  useGSAP(() => {
    const a = api.current;
    if (!a) return;
    if (state === "scanning") a.tl?.timeScale(2.2);
    if (state === "idle") a.tl?.timeScale(1);
    if (state === "success") {
      a.tl?.pause();
      gsap.to(a.band, { attr: { y: 0, height: 900 }, duration: 0.6, ease: "power2.out" });
      gsap.to(a.lit.querySelectorAll("path"), { stroke: C.run, duration: 0.5 });
      gsap.to(a.scan, { opacity: 0, duration: 0.2 });
    }
  }, { dependencies: [state] });

  return <svg className="scene" ref={svg} viewBox="0 0 700 900" preserveAspectRatio="xMidYMid slice" />;
}
