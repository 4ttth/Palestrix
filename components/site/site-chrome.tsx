"use client";

import Link from "next/link";
import { Brand } from "./brand";
import { gsap, ScrollTrigger, useGSAP } from "./gsap";
import { useRef } from "react";

export function SiteHeader() {
  const ref = useRef<HTMLElement>(null);
  useGSAP(() => {
    ScrollTrigger.create({ start: 40, onToggle: (s) => ref.current?.classList.toggle("scrolled", s.isActive) });
    gsap.to(".progress", { scaleX: 1, ease: "none", scrollTrigger: { start: 0, end: "max", scrub: 0.3 } });
  });
  return (
    <>
      <div className="progress" aria-hidden="true" />
      <header ref={ref}>
        <Brand />
        <nav aria-label="Primary">
          <a href="#life">Labs</a>
          <a href="#academy">Academy</a>
          <a href="#arena">Arena</a>
          <a href="#infra">For schools</a>
        </nav>
        <div className="nav-right">
          <Link href="/login">Sign in</Link>
          <Link className="btn btn-primary btn-small" href="/register">Create account</Link>
        </div>
      </header>
    </>
  );
}

export function SiteFooter() {
  return (
    <footer>
      <span>PalestrIX is the software artifact of an undergraduate research study at Holy Angel University.</span>
      <Link href="/docs" className="link">Documentation</Link>
    </footer>
  );
}

export function Arrow() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={1.8} aria-hidden="true">
      <path d="M3 8h10M9 4l4 4-4 4" />
    </svg>
  );
}
