"use client";

/* One place registers GSAP and its plugins (all free since 3.13) for the public site. */
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { DrawSVGPlugin } from "gsap/DrawSVGPlugin";
import { MotionPathPlugin } from "gsap/MotionPathPlugin";
import { SplitText } from "gsap/SplitText";
import { TextPlugin } from "gsap/TextPlugin";
import { Flip } from "gsap/Flip";
import { useGSAP } from "@gsap/react";

if (typeof window !== "undefined") {
  gsap.registerPlugin(ScrollTrigger, DrawSVGPlugin, MotionPathPlugin, SplitText, TextPlugin, Flip, useGSAP);
}

export { gsap, ScrollTrigger, DrawSVGPlugin, MotionPathPlugin, SplitText, TextPlugin, Flip, useGSAP };

export const NS = "http://www.w3.org/2000/svg";
export const MONO = "JetBrains Mono Variable, JetBrains Mono, monospace";
export const SANS = "Schibsted Grotesk Variable, Schibsted Grotesk, sans-serif";
export const C = {
  line: "#323a4d", line1: "#222734", accent: "#8f9bff", run: "#3fdc98", prov: "#5cc9ef", stop: "#8d94a6", exp: "#f2698c",
  muted: "#a1a8b8", faint: "#7a8296", ink0: "#07080b", ink1: "#0c0e13", ink2: "#12151c", ink3: "#1a1e28", text: "#e9ebf1",
};

/** Create an SVG element with attributes, optionally appending it. */
export function svgEl<K extends keyof SVGElementTagNameMap>(tag: K, attrs: Record<string, string | number> = {}, parent?: Element): SVGElementTagNameMap[K] {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, String(attrs[k]));
  if (parent) parent.appendChild(n);
  return n;
}

export const prefersReducedMotion = () =>
  typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Line-by-line masked rise for a heading; reverts the split when done so text stays plain. */
export function riseLines(el: Element, opts: gsap.TweenVars = {}) {
  const s = new SplitText(el, { type: "lines", mask: "lines" });
  return gsap.from(s.lines, { yPercent: 105, duration: 1, ease: "expo.out", stagger: 0.08, ...opts, onComplete: () => s.revert() });
}
