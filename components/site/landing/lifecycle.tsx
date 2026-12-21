"use client";

import { useRef } from "react";
import { C, MONO, gsap, svgEl, useGSAP } from "../gsap";

/* One lab, request to reap: pinned and scrubbed by scroll on wide screens, shown settled elsewhere. */

const STEPS = [
  ["Request", "A student opens a lab. The job joins the class queue and is checked against its quota."],
  ["Provision", "Proxmox clones a VM from the template, or Docker builds the container. Every log line streams to the browser."],
  ["Expose", "The lab gets an address inside the class network, reached over SSH or a browser console."],
  ["Count down", "A TTL clock runs where the student can see it. Extensions cost Palestras."],
  ["Reap", "At zero the reaper destroys the instance and hands the quota back."],
];
const LOG = [
  `09:14:02 queue: job accepted (tenant hau-bscs-3a, quota 2/3)`,
  `09:14:03 proxmox: linked clone of template 8001 → vm 9031`,
  `09:14:09 cloud-init: user student, sshd enabled`,
  `09:14:12 network: vnet hau-bscs-3a attached, egress deny-all`,
  `09:14:15 <span class="ok">healthcheck passed</span>, qemu agent up`,
  `09:14:21 <span class="ok">running</span> · ssh exposed on 10.24.7.31:2211`,
  `09:14:22 reaper armed · ttl 90 min`,
  `10:44:22 ttl expired · vm 9031 destroyed · quota 1/3`,
];
const LAYERS: [string, string, number][] = [
  ["disk", "linked clone of template 8001 · 20 GB", 246],
  ["os", "ubuntu 24.04 · user student · qemu agent", 190],
  ["net", "vnet hau-bscs-3a · egress deny-all", 134],
  ["task", "/home/student/auth.log · 3 checks armed", 78],
];

export function Lifecycle() {
  const scope = useRef<HTMLElement>(null);

  useGSAP(() => {
    const root = scope.current!;
    const q = <T extends Element>(s: string) => root.querySelector(s) as T;
    const steps = [...root.querySelectorAll(".life-steps li")];
    const chip = q<HTMLElement>("#chip"), chipT = q<HTMLElement>("#chip-t"), quota = q<HTMLElement>("#quota");
    const log = q<HTMLElement>("#life-log"), ttl = q<SVGTextElement>("#ttl-t");
    const dust = q<SVGGElement>("#dust");
    dust.replaceChildren();
    for (let i = 0; i < 90; i++)
      svgEl("rect", { x: 60 + (i % 15) * 36 + Math.random() * 10, y: 40 + Math.floor(i / 15) * 46 + Math.random() * 10, width: 4, height: 4, fill: C.line, opacity: 0, class: "d" }, dust);

    const setStage = (p: number) => {
      const idx = p < 0.14 ? 0 : p < 0.42 ? 1 : p < 0.56 ? 2 : p < 0.84 ? 3 : 4;
      steps.forEach((s, i) => s.classList.toggle("on", i === idx));
      const st = ([["Queued", C.prov], ["Provisioning", C.prov], ["Running", C.run], ["Running", C.run], ["Expired", C.exp]] as const)[idx];
      chipT.textContent = st[0]; chip.style.color = st[1];
      quota.textContent = `quota ${idx === 4 && p > 0.9 ? "1" : "2"} / 3 · hau-bscs-3a`;
      const n = p < 0.14 ? 1 : p < 0.42 ? 1 + Math.ceil(((p - 0.14) / 0.28) * 4) : p < 0.84 ? 7 : 8;
      log.innerHTML = LOG.slice(Math.max(0, n - 5), n).join("<br>");
      const left = Math.max(0, Math.min(1, 1 - (p - 0.58) / 0.26)) * 5400;
      const pad = (v: number) => String(Math.floor(v)).padStart(2, "0");
      ttl.textContent = `${pad(left / 3600)}:${pad((left % 3600) / 60)}:${pad(left % 60)}`;
    };

    const settled = () => {
      gsap.set("#vm-ghost", { opacity: 0 });
      gsap.set(["#vm-body", ".layer", "#expose"], { opacity: 1 });
      setStage(0.5);
      steps.forEach((s) => s.classList.add("on"));
    };

    const mm = gsap.matchMedia();
    mm.add({ wide: "(min-width: 1001px)", motion: "(prefers-reduced-motion: no-preference)" }, (ctx) => {
      const { wide, motion } = ctx.conditions as { wide: boolean; motion: boolean };
      if (!wide || !motion) { settled(); return; }
      setStage(0);
      gsap.timeline({
        defaults: { ease: "power2.inOut" },
        scrollTrigger: { trigger: ".life", pin: true, start: "top top", end: "+=3200", scrub: 0.6, onUpdate: (s) => setStage(s.progress) },
      })
        .to("#vm-ghost", { strokeDashoffset: -48, duration: 0.14, ease: "none" })
        .to("#vm-ghost", { opacity: 0, duration: 0.04 })
        .to("#vm-body", { opacity: 1, duration: 0.04 }, "<")
        .fromTo(".layer", { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.06, stagger: 0.055 }, "<")
        .to("#expose", { opacity: 1, duration: 0.02 }, 0.43)
        .from("#expose-line", { drawSVG: 0, duration: 0.1 }, 0.43)
        .to(".layer", { opacity: 0.18, duration: 0.04 }, 0.56)
        .to("#ttl", { opacity: 1, duration: 0.04 }, 0.56)
        .fromTo("#ttl-arc", { drawSVG: "0% 100%" }, { drawSVG: "0% 0%", duration: 0.26, ease: "none" }, 0.58)
        .to(["#ttl", "#expose", ".layer", "#vm-body"], { opacity: 0, duration: 0.03 }, 0.85)
        .fromTo("#dust .d", { opacity: 0.9 }, {
          immediateRender: false, opacity: 0, x: () => gsap.utils.random(-160, 160), y: () => gsap.utils.random(-120, 120),
          rotation: () => gsap.utils.random(-90, 90), duration: 0.12, ease: "power2.out", stagger: { each: 0.0008, from: "random" },
        }, 0.85);
    });
  }, { scope });

  return (
    <section id="life" aria-labelledby="life-h" ref={scope}>
      <div className="life">
        <div style={{ gridColumn: "1 / span 4" }}>
          <h2 id="life-h">One lab, <span className="soft">start to finish.</span></h2>
          <ol className="life-steps">
            {STEPS.map(([t, d], i) => (
              <li key={t} className={i === 0 ? "on" : ""}><b>{t}</b><span>{d}</span></li>
            ))}
          </ol>
        </div>
        <div className="life-stage">
          <div className="stage-head">
            <span className="chip" id="chip" style={{ color: C.prov }}><i /><span id="chip-t">Queued</span></span>
            <span className="mono" id="quota">quota 2 / 3 · hau-bscs-3a</span>
          </div>
          <svg viewBox="0 0 640 400" aria-hidden="true" style={{ fontFamily: MONO }}>
            <rect id="vm-ghost" x="40" y="20" width="560" height="300" rx="18" fill="none" stroke={C.line} strokeWidth="1.4" strokeDasharray="6 6" />
            <g id="vm-body" opacity="0">
              <rect x="40" y="20" width="560" height="300" rx="18" fill={C.ink1} stroke={C.line} strokeWidth="1.4" />
              <text x="68" y="60" fontSize="13" fill={C.muted}>lab-3427 · log-triage</text>
              <text x="572" y="60" textAnchor="end" fontSize="13" fill={C.faint}>pve-node-02</text>
            </g>
            <g fontSize="12.5">
              {LAYERS.map(([k, v, y]) => (
                <g className="layer" opacity="0" key={k}>
                  <rect x="68" y={y} width="504" height="46" rx="8" fill={C.ink2} stroke={C.line1} />
                  <text x="88" y={y + 28} fill={C.muted}>{k}</text>
                  <text x="552" y={y + 28} textAnchor="end" fill={C.faint}>{v}</text>
                </g>
              ))}
            </g>
            <g id="expose" opacity="0">
              <path id="expose-line" d="M600 170 H630 V360 H320 V320" fill="none" stroke={C.prov} strokeWidth="1.4" />
              <text x="320" y="388" textAnchor="middle" fontSize="13" fill={C.text}>ssh student@10.24.7.31 -p 2211</text>
            </g>
            <g id="ttl" opacity="0">
              <circle cx="320" cy="170" r="92" fill={C.ink0} stroke={C.line1} strokeWidth="6" />
              <circle id="ttl-arc" cx="320" cy="170" r="92" fill="none" stroke={C.run} strokeWidth="6" strokeLinecap="round" transform="rotate(-90 320 170)" />
              <text id="ttl-t" x="320" y="180" textAnchor="middle" fontSize="30" fontWeight="600" fill={C.text}>01:30:00</text>
              <text x="320" y="208" textAnchor="middle" fontSize="11" fill={C.faint}>TIME TO LIVE</text>
            </g>
            <g id="dust" />
          </svg>
          <div className="log mono" id="life-log" />
        </div>
      </div>
    </section>
  );
}
