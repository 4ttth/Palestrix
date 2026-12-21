"use client";

import Link from "next/link";
import { useRef } from "react";
import { Arrow } from "../site-chrome";
import { C, MONO, gsap, svgEl, useGSAP, SplitText } from "../gsap";

/*
 * Hero: a live map of the range. A Proxmox host feeds three class-section tenants; lab traffic
 * rides the wires, the student's NetBird session arrives from outside, and any lab that tries to
 * reach the internet is dropped at the egress wall. Sample data from the demo fixtures.
 */

type St = "run" | "prov" | "stop" | "exp";
const STATE: Record<St, string> = { run: C.run, prov: C.prov, stop: C.stop, exp: C.exp };
const TENANTS: { id: string; cidr: string; quota: string; y: number; vms: [string, St][] }[] = [
  { id: "hau-bscs-3a", cidr: "10.24.7.0/24", quota: "2/3", y: 40, vms: [["lab-3427", "run"], ["lab-3431", "run"], ["lab-3440", "prov"]] },
  { id: "hau-bsit-2b", cidr: "10.24.8.0/24", quota: "2/3", y: 235, vms: [["lab-2201", "run"], ["lab-2209", "stop"], ["lab-2214", "run"]] },
  { id: "hau-bscs-4a", cidr: "10.24.9.0/24", quota: "1/3", y: 430, vms: [["lab-4102", "run"], ["lab-4107", "exp"]] },
];
const TICKER = [
  `<b>09:14:02</b> queue: job accepted (hau-bscs-3a, quota 2/3)`,
  `<b>09:14:09</b> proxmox: linked clone of template 8001 → vm 9031`,
  `<b>09:14:15</b> <span class="ok">healthcheck passed</span> · qemu agent up`,
  `<b>09:14:21</b> lab-3427 running · ssh exposed on 10.24.7.31:2211`,
  `<b>09:16:40</b> <span class="ok">check passed</span> brute-force source identified · +40%`,
  `<b>09:18:05</b> first blood · jun_r00t · Stack smash 101`,
  `<b>09:20:11</b> reaper: lab-4107 expired · quota released (hau-bscs-4a)`,
];

export function Hero() {
  const scope = useRef<HTMLElement>(null);
  const map = useRef<SVGSVGElement>(null);
  const ticker = useRef<HTMLDivElement>(null);

  useGSAP((_ctx, contextSafe) => {
    const svg = map.current!;
    svg.replaceChildren();
    const gWire = svgEl("g", {}, svg), gEnc = svgEl("g", {}, svg), gNodes = svgEl("g", {}, svg), gPk = svgEl("g", {}, svg);
    const label = (attrs: Record<string, string | number>, text: string, parent: Element) => { const t = svgEl("text", attrs, parent); t.textContent = text; return t; };

    const host = svgEl("g", { class: "host" }, gNodes);
    svgEl("rect", { x: 30, y: 250, width: 92, height: 150, rx: 10 }, host);
    for (let i = 0; i < 6; i++) {
      svgEl("rect", { x: 44, y: 266 + i * 20, width: 64, height: 10, rx: 2, fill: C.ink1, stroke: C.line1 }, host);
      svgEl("circle", { cx: 100, cy: 271 + i * 20, r: 1.8, fill: i % 3 === 2 ? C.prov : C.run }, host);
    }
    label({ x: 76, y: 424, "text-anchor": "middle" }, "proxmox ve", host);
    label({ x: 76, y: 440, "text-anchor": "middle", fill: C.faint }, "pve-node-01·02", host);

    const wall = svgEl("line", { x1: 812, y1: 18, x2: 812, y2: 622, class: "wall" }, gWire);
    label({ x: 812, y: 640, "text-anchor": "middle", class: "wall-label" }, "EGRESS · DENY-ALL", gWire);
    label({ x: 862, y: 330, "text-anchor": "middle", class: "enclosure-label", transform: "rotate(-90 862 330)", opacity: 0.55 }, "public internet", gWire);

    const trunks: SVGPathElement[] = [], encl: SVGGElement[] = [], vms: SVGGElement[] = [];
    const links: { link: SVGPathElement; trunk: SVGPathElement; st: St; vx: number; cy: number }[] = [];
    const egress: { from: number; y: number; name: string; tenant: string }[] = [];
    TENANTS.forEach((t) => {
      const sx = 282, sy = t.y + 95;
      const trunk = svgEl("path", { d: `M122 325 C200 325 200 ${sy} ${sx - 9} ${sy}`, class: "trunk" }, gWire);
      trunks.push(trunk);
      const enc = svgEl("g", {}, gEnc);
      svgEl("rect", { x: 250, y: t.y, width: 530, height: 172, rx: 16, class: "enclosure" }, enc);
      label({ x: 270, y: t.y + 26, class: "enclosure-label" }, `${t.id} · ${t.cidr} · quota ${t.quota}`, enc);
      svgEl("circle", { cx: sx, cy: sy, r: 9, class: "switch" }, enc);
      svgEl("path", { d: `M${sx - 4} ${sy}h8M${sx} ${sy - 4}v8`, stroke: C.faint, "stroke-width": 1.2 }, enc);
      encl.push(enc);
      t.vms.forEach(([name, st], i) => {
        const vx = 352 + i * 140, vy = t.y + 72, cy = vy + 23;
        const link = svgEl("path", { d: `M${sx + 9} ${sy} C${sx + 40} ${sy} ${vx - 30} ${cy} ${vx} ${cy}`, class: "link-line" }, gWire);
        links.push({ link, trunk, st, vx, cy });
        const vm = svgEl("g", { class: "vm" }, gNodes);
        svgEl("rect", { x: vx, y: vy, width: 112, height: 46, rx: 9 }, vm);
        svgEl("circle", { cx: vx + 16, cy, r: 4, fill: STATE[st] }, vm);
        label({ x: vx + 28, y: cy + 4 }, name, vm);
        vms.push(vm);
        if (st === "run") egress.push({ from: vx + 112, y: cy, name, tenant: t.id });
      });
    });
    const first = links[0];
    const session = svgEl("path", { d: `M900 -30 C880 40 760 10 ${first.vx + 56} ${first.cy - 23}`, fill: "none", stroke: C.prov, "stroke-width": 1.2, "stroke-dasharray": "2 5", opacity: 0.8 }, gWire);
    const nb = label({ x: 600, y: 22, class: "enclosure-label" }, "netbird · aster_vyn → ssh :2211", gWire);
    nb.style.fill = C.prov;

    const tick = ticker.current!;
    const push = (html: string) => {
      const s = document.createElement("span"); s.innerHTML = html; tick.appendChild(s);
      if (tick.children.length > 30) tick.firstChild?.remove();
    };
    tick.replaceChildren();
    TICKER.concat(TICKER).forEach(push);

    const mm = gsap.matchMedia();
    mm.add("(prefers-reduced-motion: no-preference)", () => {
      const packet = (cls = "") => svgEl("circle", { r: 3, class: "pkt " + cls, opacity: 0 }, gPk);
      const fire = contextSafe!(() => {
        const live = links.filter((l) => l.st === "run" || l.st === "prov");
        const l = live[Math.floor(Math.random() * live.length)];
        const p = packet();
        gsap.timeline({ onComplete: () => p.remove() })
          .set(p, { opacity: 1 })
          .to(p, { duration: 1.1, ease: "none", motionPath: { path: l.trunk, align: l.trunk, alignOrigin: [0.5, 0.5] } })
          .to(p, { duration: 0.8, ease: "power1.out", motionPath: { path: l.link, align: l.link, alignOrigin: [0.5, 0.5] } })
          .to(p, { opacity: 0, duration: 0.2 });
      });
      const sessionPkt = contextSafe!(() => {
        const p = packet("session");
        gsap.timeline({ onComplete: () => p.remove() }).set(p, { opacity: 1 })
          .to(p, { duration: 1.6, ease: "power2.inOut", motionPath: { path: session, align: session, alignOrigin: [0.5, 0.5] } })
          .to(p, { opacity: 0, duration: 0.2 });
      });
      const deny = contextSafe!(() => {
        const e = egress[Math.floor(Math.random() * egress.length)];
        const p = packet(); p.style.fill = C.exp;
        const flash = svgEl("g", { opacity: 0 }, gPk);
        svgEl("line", { x1: 812, x2: 812, y1: e.y - 22, y2: e.y + 22, stroke: C.exp, "stroke-width": 2.4 }, flash);
        label({ x: 802, y: e.y - 28, "text-anchor": "end", class: "wall-label" }, "DROP", flash);
        gsap.timeline({ onComplete: () => { p.remove(); flash.remove(); } })
          .set(p, { attr: { cx: e.from, cy: e.y }, opacity: 1 })
          .to(p, { attr: { cx: 806 }, duration: 0.9, ease: "power2.in" })
          .to(flash, { opacity: 1, duration: 0.08 }, ">-0.02")
          .to(p, { attr: { r: 7 }, opacity: 0, duration: 0.35 }, "<")
          .to(flash, { opacity: 0, duration: 0.8, ease: "power2.out" }, "+=.4");
        push(`<span class="deny">drop</span> ${e.name} → 93.184.216.34:443 (${e.tenant} egress deny-all)`);
      });
      const startTraffic = contextSafe!(() => {
        gsap.timeline({ repeat: -1 }).call(fire).to({}, { duration: 0.45 });
        gsap.timeline({ repeat: -1, repeatDelay: 0.6 }).call(sessionPkt).to({}, { duration: 1.8 });
        gsap.timeline({ repeat: -1, delay: 2 }).call(deny).to({}, { duration: 4.2 });
      });

      const split = new SplitText("#hero-h", { type: "lines", mask: "lines" });
      gsap.timeline({ defaults: { ease: "expo.out" } })
        .from(split.lines, { yPercent: 110, duration: 1.2, stagger: 0.12 })
        .from(".fade-in", { y: 18, opacity: 0, duration: 1, stagger: 0.1 }, "-=0.8")
        .from(host, { opacity: 0, x: -20, duration: 0.8 }, "-=1")
        .from(trunks, { drawSVG: 0, duration: 1, stagger: 0.12, ease: "power3.inOut" }, "-=0.7")
        .from(encl, { opacity: 0, scale: 0.96, transformOrigin: "0% 50%", duration: 0.9, stagger: 0.12 }, "-=0.7")
        .from(links.map((l) => l.link), { drawSVG: 0, duration: 0.7, stagger: 0.04, ease: "power2.inOut" }, "-=0.6")
        .from(vms, { opacity: 0, y: 8, duration: 0.6, stagger: 0.04 }, "-=0.6")
        .from([wall, session], { opacity: 0, duration: 0.8 }, "-=0.3")
        .add(startTraffic);

      const qx = gsap.quickTo(svg, "x", { duration: 1.2, ease: "power3.out" });
      const qy = gsap.quickTo(svg, "y", { duration: 1.2, ease: "power3.out" });
      const move = (e: PointerEvent) => { qx((e.clientX / innerWidth - 0.5) * -14); qy((e.clientY / innerHeight - 0.5) * -10); };
      addEventListener("pointermove", move);
      gsap.to(tick, { xPercent: -50, duration: 60, ease: "none", repeat: -1 });
      return () => { removeEventListener("pointermove", move); split.revert(); };
    });
  }, { scope });

  return (
    <section className="hero" aria-labelledby="hero-h" ref={scope}>
      <div className="hero-copy">
        <h1 id="hero-h">Real machines, <span className="soft">not slides.</span></h1>
        <p className="lede fade-in">
          Every student gets an <strong>ephemeral lab</strong> on real hardware, a CTF arena, and a path to mastery, each class
          sealed in its own network. Built on open source, run on machines your school owns.
        </p>
        <div className="hero-actions fade-in">
          <Link className="btn btn-primary" href="/register">Create your account <Arrow /></Link>
          <a className="link" href="#life">See a lab run, start to finish</a>
        </div>
      </div>
      <div className="hero-map" role="img" aria-label="Live map of the range: three class networks, each isolated, with student labs running and outbound traffic blocked at the egress wall.">
        <svg ref={map} viewBox="0 0 900 640" preserveAspectRatio="xMinYMid meet" style={{ fontFamily: MONO }} />
      </div>
      <div className="telemetry mono" aria-hidden="true"><div className="track" ref={ticker} /></div>
    </section>
  );
}
