"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";
import { Arrow } from "../site-chrome";
import { Glyph, PATHS } from "../data";
import { C, Flip, MONO, SANS, ScrollTrigger, gsap, riseLines, useGSAP } from "../gsap";

/* Section headings rise out of a mask as they arrive; the page's other moments are their own. */
export function useHeadingRise(scope: React.RefObject<HTMLElement | null>) {
  useGSAP(() => {
    gsap.matchMedia().add("(prefers-reduced-motion: no-preference)", () => {
      scope.current?.querySelectorAll("h2").forEach((h) => {
        ScrollTrigger.create({ trigger: h, start: "top 85%", once: true, onEnter: () => riseLines(h, { duration: 1.1 }) });
      });
    });
  }, { scope });
}

/* ---------- Proof: the terminal types itself, the checks tick, the Palestras roll ---------- */
const TERM: ["c" | "o", string][] = [
  ["c", "ssh student@10.24.7.31 -p 2211"],
  ["o", "Welcome to log-triage. This lab expires in 87 min."],
  ["c", 'grep -c "Failed password" ~/auth.log'],
  ["o", "412"],
  ["c", "awk '/Failed/{print $11}' ~/auth.log | sort | uniq -c | sort -rn | head -3"],
  ["o", "    388 203.0.113.9\n     17 198.51.100.4\n      7 10.24.7.12"],
  ["c", "sudo ufw deny from 203.0.113.9"],
  ["o", "Rule added"],
  ["c", "palestrix check"],
];
const CHECKS = [["brute-force source identified", "40%"], ["firewall rule in place", "30%"], ["incident note in ~/report.md", "30%"]];

export function Proof() {
  const scope = useRef<HTMLElement>(null);
  useHeadingRise(scope);
  useGSAP(() => {
    const root = scope.current!;
    const lines = [...root.querySelectorAll<HTMLElement>(".term-body > div")];
    const cols = [...root.querySelectorAll<HTMLElement>(".odo .col")];
    const land = () => cols.forEach((c) => gsap.set(c, { y: -(+c.dataset.t! + 10) * 64 }));
    const mm = gsap.matchMedia();
    mm.add("(prefers-reduced-motion: reduce)", () => {
      lines.forEach((l) => { l.style.opacity = "1"; l.classList.add("done"); const c = l.querySelector<HTMLElement>(".c"); if (c) c.textContent = c.dataset.t!; });
      land();
    });
    mm.add("(prefers-reduced-motion: no-preference)", () => {
      lines.forEach((l) => { l.style.opacity = "0"; const c = l.querySelector<HTMLElement>(".c"); if (c) c.textContent = ""; });
      const tt = gsap.timeline({ paused: true });
      lines.forEach((line) => {
        const c = line.querySelector<HTMLElement>(".c");
        if (c) tt.set(line, { opacity: 1 }).to(c, { text: { value: c.dataset.t! }, duration: c.dataset.t!.length * 0.022, ease: "none" }).to({}, { duration: 0.25 });
        else if (line.classList.contains("check"))
          tt.set(line, { opacity: 1 }).fromTo(line.querySelector(".tick"), { drawSVG: 0 }, { drawSVG: "100%", duration: 0.35, ease: "power2.out", onComplete: () => line.classList.add("done") }).to({}, { duration: 0.2 });
        else tt.to(line, { opacity: 1, duration: 0.15 }).to({}, { duration: 0.2 });
      });
      tt.to(cols, { y: (_i, c: HTMLElement) => -(+c.dataset.t! + 10) * 64, duration: 1.1, ease: "back.out(1.7)", stagger: 0.12 }, "+=.1");
      ScrollTrigger.create({ trigger: root.querySelector(".term"), start: "top 70%", once: true, onEnter: () => { tt.play(); } });
    });
  }, { scope });

  return (
    <section className="wrap" aria-labelledby="proof-h" ref={scope}>
      <div className="proof">
        <div className="proof-copy">
          <h2 id="proof-h">Graded by the machine, <span className="soft">not by attendance.</span></h2>
          <p className="section-lede">
            Each lab ships with checks that read the real system state. Find the brute-force source, write the firewall rule,
            file the report: the grader confirms it on the box, and the Palestras land when it does.
          </p>
          <div className="award">
            <span className="odo" aria-label="120 Palestras">
              <span aria-hidden="true">+</span>
              {"120".split("").map((d, i) => (
                <span className="col" data-t={d} key={i} aria-hidden="true">
                  {Array.from({ length: 20 }, (_, k) => <span key={k}>{k % 10}</span>)}
                </span>
              ))}
            </span>
            <small>Palestras for log triage, credited to aster_vyn</small>
          </div>
        </div>
        <div className="term mono" aria-label="Example lab session">
          <div className="term-bar"><i /><i /><i /><span>student@lab-3427 · log-triage</span></div>
          <div className="term-body">
            {TERM.map(([k, s], i) =>
              k === "c" ? (
                <div key={i}><span className="p">$</span> <span className="c" data-t={s}>{s}</span></div>
              ) : (
                <div key={i}><span className="o" style={{ whiteSpace: "pre" }}>{s}</span></div>
              ),
            )}
            {CHECKS.map(([n, w]) => (
              <div className="check" key={n}>
                <svg viewBox="0 0 16 16" fill="none" strokeWidth="1.6" aria-hidden="true">
                  <circle cx="8" cy="8" r="7" stroke={C.line} />
                  <path className="tick" d="M4.5 8.2l2.3 2.3 4.7-5" stroke={C.run} />
                </svg>
                <span>{n}</span><span style={{ marginLeft: "auto" }}>{w}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

/* ---------- Academy: four paths, glyphs draw themselves on arrival and on hover ---------- */
export function Paths() {
  const scope = useRef<HTMLElement>(null);
  useHeadingRise(scope);
  useGSAP((_c, contextSafe) => {
    gsap.matchMedia().add("(prefers-reduced-motion: no-preference)", () => {
      scope.current!.querySelectorAll<HTMLElement>(".path").forEach((p) => {
        const parts = p.querySelectorAll(".glyph *");
        gsap.from(parts, { drawSVG: 0, duration: 1.2, ease: "power2.inOut", stagger: 0.06, scrollTrigger: { trigger: p, start: "top 85%" } });
        gsap.from(p.querySelectorAll(".route b"), { scale: 0, duration: 0.5, ease: "back.out(2)", stagger: 0.03, scrollTrigger: { trigger: p, start: "top 85%" } });
        const redraw = contextSafe!(() => gsap.fromTo(parts, { drawSVG: "0%" }, { drawSVG: "100%", duration: 0.7, ease: "power2.out", stagger: 0.04 }));
        p.addEventListener("pointerenter", redraw);
      });
    });
  }, { scope });

  return (
    <section id="academy" className="wrap" aria-labelledby="ac-h" ref={scope}>
      <h2 id="ac-h">Four paths that end <span className="soft">in a practical exam.</span></h2>
      <p className="section-lede">Modules unlock in order, mid-path lessons are gated on a real lab, and every path closes on a capstone a teacher signs off.</p>
      <div className="paths">
        {PATHS.map((p) => (
          <div className="path" key={p.key}>
            <Glyph k={p.key} className="glyph" size={52} />
            <div><h3>{p.title}</h3><p>{p.blurb}</p></div>
            <div className="route" aria-label={`${p.modules - 1} modules, then the capstone`}>
              {Array.from({ length: p.modules - 1 }, (_, i) => (
                <span key={i} style={{ display: "contents" }}><b className={i === 0 ? "d" : ""} /><i /></span>
              ))}
              <b className="cap" title="Capstone" />
            </div>
            <div className="meta mono">{p.modules} modules · ~{p.hours} h</div>
          </div>
        ))}
      </div>
    </section>
  );
}

/* ---------- Arena: a live board that reorders with Flip while it is on screen ---------- */
const PLAYERS: [string, number, number][] = [["ella_dfir", 1500, 3], ["jun_r00t", 1300, 2], ["kiko_sec", 1100, 1], ["bea_hex", 700, 1], ["mara.dev", 600, 1]];
const CHALL = ["Stack smash 101", "Small e, big problem", "Login without knocking", "Carve it out", "robots.txt remembers", "Cookie monster", "Dorm Wi-Fi", "Lost in the logs"];

export function Arena() {
  const scope = useRef<HTMLElement>(null);
  const clock = useRef<HTMLSpanElement>(null);
  useHeadingRise(scope);

  useEffect(() => {
    let left = 119 * 3600 + 59 * 60 + 58;
    const id = setInterval(() => {
      left--;
      if (clock.current) clock.current.textContent = `${Math.floor(left / 3600)}:${String(Math.floor((left % 3600) / 60)).padStart(2, "0")}:${String(left % 60).padStart(2, "0")}`;
    }, 1000);
    return () => clearInterval(id);
  }, []);

  useGSAP((_c, contextSafe) => {
    const root = scope.current!;
    const rows = root.querySelector<HTMLElement>(".rows")!, feed = root.querySelector<HTMLElement>(".feed")!;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const tick = contextSafe!(() => {
      const list = [...rows.children] as HTMLElement[];
      const r = list[Math.floor(Math.random() ** 1.4 * list.length)];
      const gain = [100, 200, 300][Math.floor(Math.random() * 3)], first = Math.random() < 0.45;
      const ch = CHALL[Math.floor(Math.random() * CHALL.length)];
      const from = +r.dataset.pts!, to = from + gain;
      r.dataset.pts = String(to);
      if (first) { r.dataset.fb = String(+r.dataset.fb! + 1); r.querySelector(".fb")!.textContent = `FB ${r.dataset.fb}`; }
      const pts = r.querySelector(".pts")!, o = { v: from };
      gsap.to(o, { v: to, duration: reduced ? 0 : 0.9, ease: "power2.out", onUpdate: () => { pts.textContent = Math.round(o.v).toLocaleString(); } });
      feed.innerHTML = first ? `<b>first blood</b> · ${r.dataset.handle} on ${ch} · +${gain}` : `${r.dataset.handle} solved ${ch} · +${gain}`;
      const state = Flip.getState(list);
      list.sort((a, b) => +b.dataset.pts! - +a.dataset.pts!).forEach((n, i) => { rows.appendChild(n); n.querySelector(".rk")!.textContent = String(i + 1); });
      if (!reduced) Flip.from(state, { duration: 0.8, ease: "power3.inOut" });
      r.classList.add("flash");
      gsap.delayedCall(1.2, () => r.classList.remove("flash"));
    });
    let timer: ReturnType<typeof setInterval> | undefined;
    ScrollTrigger.create({
      trigger: root.querySelector(".board"), start: "top 85%", end: "bottom 15%",
      onToggle: (s) => { clearInterval(timer); if (s.isActive) { tick(); timer = setInterval(tick, reduced ? 6000 : 3200); } },
    });
    return () => clearInterval(timer);
  }, { scope });

  return (
    <section id="arena" className="wrap" aria-labelledby="ar-h" ref={scope}>
      <div className="arena">
        <div className="arena-copy">
          <h2 id="ar-h">A CTF arena <span className="soft">that never closes.</span></h2>
          <p className="section-lede">Jeopardy-style events with first bloods, writeups and a live board. Points and Palestras come from the same ledger as the coursework, so practice counts.</p>
        </div>
        <div className="board">
          <div className="board-head"><span>CLCTF Practice Round · sample</span><span className="mono" ref={clock}>119:59:58</span></div>
          <div className="rows" suppressHydrationWarning>
            {PLAYERS.map(([h, p, fb], i) => (
              <div className="row" key={h} data-handle={h} data-pts={p} data-fb={fb}>
                <span className="rk mono">{i + 1}</span><span>{h}</span>
                <span className="pts mono">{p.toLocaleString("en-US")}</span><span className="fb mono">FB {fb}</span>
              </div>
            ))}
          </div>
          <div className="feed mono" aria-live="polite" />
        </div>
      </div>
    </section>
  );
}

/* ---------- Infrastructure: drawn declaratively, wired left to right on arrival ---------- */
function Box({ x, y, w, h, title, sub, dashed }: { x: number; y: number; w: number; h: number; title: string; sub: string; dashed?: boolean }) {
  return (
    <g className="ibox">
      <rect x={x} y={y} width={w} height={h} rx="12" fill={dashed ? "none" : C.ink1} stroke={C.line} strokeDasharray={dashed ? "5 5" : undefined} />
      <text x={x + 18} y={y + (dashed ? 26 : 30)} className="hd">{title}</text>
      <text x={x + 18} y={y + (dashed ? 46 : 52)} className="lb">{sub}</text>
    </g>
  );
}

export function Infra() {
  const scope = useRef<HTMLElement>(null);
  useHeadingRise(scope);
  useGSAP(() => {
    gsap.matchMedia().add("(prefers-reduced-motion: no-preference)", () => {
      gsap.from(".ibox", { opacity: 0, y: 12, duration: 0.7, stagger: 0.07, ease: "expo.out", scrollTrigger: { trigger: "#infra-svg", start: "top 80%" } });
      gsap.from(".idraw", { drawSVG: 0, duration: 1, stagger: 0.08, ease: "power2.inOut", scrollTrigger: { trigger: "#infra-svg", start: "top 75%" } });
    });
  }, { scope });
  const wires = ["M98 85 C180 85 200 150 290 150", "M98 150 H290", "M98 215 C180 215 200 150 290 150", "M520 150 H600",
    "M820 150 C880 150 880 60 940 60", "M820 150 H940", "M820 150 C880 150 880 240 940 240", "M405 110 V72"];
  return (
    <section id="infra" className="wrap infra" aria-labelledby="in-h" ref={scope}>
      <h2 id="in-h">Runs on hardware <span className="soft">your school owns.</span></h2>
      <p className="section-lede">
        One Proxmox workstation can host the whole range. Every class section is its own tenant, with its own network, quota and
        air gap, and students reach it through a NetBird overlay instead of the open internet.
      </p>
      <svg id="infra-svg" viewBox="0 0 1200 300" role="img" style={{ fontFamily: SANS }}
        aria-label="Architecture: student laptops connect over NetBird to the PalestrIX platform, which provisions labs on a Proxmox host into one isolated network per class section.">
        {[70, 135, 200].map((y) => (
          <g className="ibox" key={y} fill="none" stroke={C.muted} strokeWidth="1.4">
            <rect x="40" y={y} width="46" height="30" rx="3" /><path d={`M32 ${y + 36}h62`} />
          </g>
        ))}
        <text x="40" y="270" className="lb" style={{ fontFamily: MONO }}>student laptops</text>
        {wires.map((d) => <path key={d} d={d} className="ln idraw" />)}
        <text x="150" y="128" className="lb" style={{ fill: C.prov, fontFamily: MONO }}>netbird overlay</text>
        <Box x={290} y={112} w={230} h={76} title="PalestrIX platform" sub="FastAPI · Next.js · Postgres" />
        <Box x={300} y={8} w={210} h={64} title="Canvas LMS" sub="LTI 1.3 grade passback" />
        <Box x={600} y={112} w={220} h={76} title="Proxmox VE host" sub="labs, sandbox, templates" />
        {([["hau-bscs-3a", 30], ["hau-bsit-2b", 120], ["hau-bscs-4a", 210]] as const).map(([n, y]) => (
          <Box key={n} x={940} y={y} w={230} h={60} title={n} sub="own vnet · egress deny-all" dashed />
        ))}
      </svg>
      <div className="roles">
        <div><b>Students</b><span>learn, launch labs and compete.</span></div>
        <div><b>Teachers</b><span>publish courses and labs, and grade.</span></div>
        <div><b>Administrators</b><span>run the range, quotas and capacity.</span></div>
        <div><b>Superadministrators</b><span>own the platform and its plugins.</span></div>
      </div>
      <div className="stack mono">
        <b>Built on</b>
        {["Proxmox VE", "Docker", "PostgreSQL", "Redis", "FastAPI", "Next.js", "NetBird", "Garage S3", "Canvas LTI 1.3"].map((s) => <span key={s}>{s}</span>)}
      </div>
    </section>
  );
}

export function Close() {
  const scope = useRef<HTMLElement>(null);
  useHeadingRise(scope);
  return (
    <section className="close" aria-labelledby="cl-h" ref={scope}>
      <h2 id="cl-h">Your first lab is <span className="soft">one click away.</span></h2>
      <div className="hero-actions">
        <Link className="btn btn-primary" href="/register">Create your account <Arrow /></Link>
        <Link className="link" href="/docs">Read the deployment guide</Link>
      </div>
    </section>
  );
}
