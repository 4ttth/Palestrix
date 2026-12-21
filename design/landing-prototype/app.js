/* PalestrIX landing prototype. All artwork is authored SVG built here; GSAP drives every moment. */
gsap.registerPlugin(ScrollTrigger, DrawSVGPlugin, MotionPathPlugin, SplitText, TextPlugin, Flip);

const NS = "http://www.w3.org/2000/svg";
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = (s, r = document) => r.querySelector(s);
const el = (tag, attrs = {}, parent) => {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
};
const STATE = { run: "#3fdc98", prov: "#5cc9ef", stop: "#8d94a6", exp: "#f2698c" };

/* ---------- ambient dot field: lit only near the pointer ---------- */
(() => {
  const c = $("#field"), x = c.getContext("2d");
  let w, h, dpr, px = -999, py = -999, queued = false;
  const GAP = 26, R = 240;
  const size = () => {
    dpr = Math.min(devicePixelRatio || 1, 2);
    w = c.width = innerWidth * dpr; h = c.height = innerHeight * dpr;
    c.style.width = innerWidth + "px"; c.style.height = innerHeight + "px";
    draw();
  };
  const draw = () => {
    queued = false;
    x.clearRect(0, 0, w, h);
    const g = GAP * dpr;
    for (let yy = g / 2; yy < h; yy += g) for (let xx = g / 2; xx < w; xx += g) {
      const d = Math.hypot(xx - px * dpr, yy - py * dpr) / (R * dpr);
      const a = 0.05 + Math.max(0, 1 - d) ** 2 * 0.35;
      x.fillStyle = `rgba(143,155,255,${a})`;
      x.fillRect(xx, yy, 1.4 * dpr, 1.4 * dpr);
    }
  };
  addEventListener("resize", size);
  if (!REDUCED) addEventListener("pointermove", e => { px = e.clientX; py = e.clientY; if (!queued) { queued = true; requestAnimationFrame(draw); } });
  size();
})();

/* ---------- hero range map ---------- */
const TENANTS = [
  { id: "hau-bscs-3a", cidr: "10.24.7.0/24", quota: "2/3", y: 40, vms: [["lab-3427", "run"], ["lab-3431", "run"], ["lab-3440", "prov"]] },
  { id: "hau-bsit-2b", cidr: "10.24.8.0/24", quota: "2/3", y: 235, vms: [["lab-2201", "run"], ["lab-2209", "stop"], ["lab-2214", "run"]] },
  { id: "hau-bscs-4a", cidr: "10.24.9.0/24", quota: "1/3", y: 430, vms: [["lab-4102", "run"], ["lab-4107", "exp"]] },
];
const map = $("#map");
const L = { trunks: [], links: [], egress: [], encl: [], vms: [] };
(() => {
  const layer = n => el("g", {}, map);
  const gWire = layer(), gEnc = layer(), gNodes = layer(), gPk = layer();
  L.gPk = gPk;
  // host rack
  const host = el("g", { class: "host" }, gNodes);
  el("rect", { x: 30, y: 250, width: 92, height: 150, rx: 10 }, host);
  for (let i = 0; i < 6; i++) {
    el("rect", { x: 44, y: 266 + i * 20, width: 64, height: 10, rx: 2, fill: "#0c0e13", stroke: "#222734" }, host);
    el("circle", { cx: 100, cy: 271 + i * 20, r: 1.8, fill: i % 3 === 2 ? STATE.prov : STATE.run }, host);
  }
  const t1 = el("text", { x: 76, y: 424, "text-anchor": "middle" }, host); t1.textContent = "proxmox ve";
  const t2 = el("text", { x: 76, y: 440, "text-anchor": "middle", fill: "#7a8296" }, host); t2.textContent = "pve-node-01·02";
  L.host = host;
  // egress wall + outside
  L.wall = el("line", { x1: 812, y1: 18, x2: 812, y2: 622, class: "wall" }, gWire);
  const wl = el("text", { x: 812, y: 640, "text-anchor": "middle", class: "wall-label" }, gWire); wl.textContent = "EGRESS · DENY-ALL";
  const out = el("text", { x: 862, y: 330, "text-anchor": "middle", class: "enclosure-label", transform: "rotate(-90 862 330)", opacity: .55 }, gWire); out.textContent = "public internet";
  TENANTS.forEach(t => {
    const sx = 282, sy = t.y + 95;
    const trunk = el("path", { d: `M122 325 C200 325 200 ${sy} ${sx - 9} ${sy}`, class: "trunk" }, gWire);
    L.trunks.push(trunk);
    const enc = el("g", {}, gEnc);
    el("rect", { x: 250, y: t.y, width: 530, height: 172, rx: 16, class: "enclosure" }, enc);
    const lab = el("text", { x: 270, y: t.y + 26, class: "enclosure-label" }, enc);
    lab.textContent = `${t.id} · ${t.cidr} · quota ${t.quota}`;
    el("circle", { cx: sx, cy: sy, r: 9, class: "switch" }, enc);
    el("path", { d: `M${sx - 4} ${sy}h8M${sx} ${sy - 4}v8`, stroke: "#7a8296", "stroke-width": 1.2 }, enc);
    L.encl.push(enc);
    t.vms.forEach(([name, st], i) => {
      const vx = 352 + i * 140, vy = t.y + 72, cy = vy + 23;
      const link = el("path", { d: `M${sx + 9} ${sy} C${sx + 40} ${sy} ${vx - 30} ${cy} ${vx} ${cy}`, class: "link-line" }, gWire);
      L.links.push({ link, trunk, st, vx, cy, tenant: t });
      const vm = el("g", { class: "vm" }, gNodes);
      el("rect", { x: vx, y: vy, width: 112, height: 46, rx: 9 }, vm);
      el("circle", { cx: vx + 16, cy, r: 4, fill: STATE[st] }, vm);
      const tx = el("text", { x: vx + 28, y: cy + 4 }, vm); tx.textContent = name;
      L.vms.push(vm);
      if (st === "run") L.egress.push({ from: vx + 112, y: cy, name, tenant: t.id });
    });
  });
  // NetBird student session into the first lab
  const first = L.links[0];
  L.session = el("path", { d: `M900 -30 C880 40 760 10 ${first.vx + 56} ${first.cy - 23}`, fill: "none", stroke: STATE.prov, "stroke-width": 1.2, "stroke-dasharray": "2 5", opacity: .8 }, gWire);
  const nb = el("text", { x: 600, y: 22, class: "enclosure-label", fill: STATE.prov }, gWire); nb.textContent = "netbird · aster_vyn → ssh :2211";
  nb.style.fill = STATE.prov;
})();

const packet = cls => el("circle", { r: 3, class: "pkt " + (cls || ""), opacity: 0 }, L.gPk);

function lifePackets() {
  // lab traffic: host -> switch -> vm
  const run = L.links.filter(l => l.st === "run" || l.st === "prov");
  const fire = () => {
    const l = run[Math.floor(Math.random() * run.length)];
    const p = packet();
    gsap.timeline({ onComplete: () => p.remove() })
      .set(p, { opacity: 1 })
      .to(p, { duration: 1.1, ease: "none", motionPath: { path: l.trunk, align: l.trunk, alignOrigin: [.5, .5] } })
      .to(p, { duration: .8, ease: "power1.out", motionPath: { path: l.link, align: l.link, alignOrigin: [.5, .5] } })
      .to(p, { opacity: 0, duration: .2 });
  };
  gsap.timeline({ repeat: -1 }).call(fire).to({}, { duration: .45 });
  // the student's session over NetBird
  gsap.timeline({ repeat: -1, repeatDelay: .6 }).add(() => {
    const p = packet("session");
    gsap.timeline({ onComplete: () => p.remove() }).set(p, { opacity: 1 })
      .to(p, { duration: 1.6, ease: "power2.inOut", motionPath: { path: L.session, align: L.session, alignOrigin: [.5, .5] } })
      .to(p, { opacity: 0, duration: .2 });
  });
  // a lab tries to reach the internet and the egress wall drops it
  const deny = () => {
    const e = L.egress[Math.floor(Math.random() * L.egress.length)];
    const p = packet(); p.style.fill = STATE.exp;
    const flash = el("g", { opacity: 0 }, L.gPk);
    el("line", { x1: 812, x2: 812, y1: e.y - 22, y2: e.y + 22, stroke: STATE.exp, "stroke-width": 2.4 }, flash);
    const t = el("text", { x: 802, y: e.y - 28, "text-anchor": "end", class: "wall-label" }, flash); t.textContent = "DROP";
    gsap.timeline({ onComplete: () => { p.remove(); flash.remove(); } })
      .set(p, { attr: { cx: e.from, cy: e.y }, opacity: 1 })
      .to(p, { attr: { cx: 806 }, duration: .9, ease: "power2.in" })
      .to(flash, { opacity: 1, duration: .08 }, ">-0.02")
      .to(p, { attr: { r: 7 }, opacity: 0, duration: .35 }, "<")
      .to(flash, { opacity: 0, duration: .8, ease: "power2.out" }, "+=.4");
    tickerPush(`<span class="deny">drop</span> ${e.name} → 93.184.216.34:443 (${e.tenant} egress deny-all)`);
  };
  gsap.timeline({ repeat: -1, delay: 2 }).call(deny).to({}, { duration: 4.2 });
}

/* ---------- telemetry ticker ---------- */
const ticker = $("#ticker");
const LINES = [
  `<b>09:14:02</b> queue: job accepted (hau-bscs-3a, quota 2/3)`,
  `<b>09:14:09</b> proxmox: linked clone of template 8001 → vm 9031`,
  `<b>09:14:15</b> <span class="ok">healthcheck passed</span> · qemu agent up`,
  `<b>09:14:21</b> lab-3427 running · ssh exposed on 10.24.7.31:2211`,
  `<b>09:16:40</b> <span class="ok">check passed</span> brute-force source identified · +40%`,
  `<b>09:18:05</b> first blood · jun_r00t · Stack smash 101`,
  `<b>09:20:11</b> reaper: lab-4107 expired · quota released (hau-bscs-4a)`,
];
function tickerPush(html) {
  const s = document.createElement("span"); s.innerHTML = html;
  ticker.appendChild(s);
  if (ticker.children.length > 30) ticker.firstChild.remove();
}
LINES.concat(LINES).forEach(tickerPush);

/* ---------- lifecycle stage helpers ---------- */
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
const steps = [...document.querySelectorAll("#steps li")];
const chip = $("#chip"), chipT = $("#chip-t"), quota = $("#quota"), logBox = $("#log"), ttlT = $("#ttl-t");
function setStage(p) {
  const idx = p < .14 ? 0 : p < .42 ? 1 : p < .56 ? 2 : p < .84 ? 3 : 4;
  steps.forEach((s, i) => s.classList.toggle("on", i === idx));
  const st = [["Queued", STATE.prov], ["Provisioning", STATE.prov], ["Running", STATE.run], ["Running", STATE.run], ["Expired", STATE.exp]][idx];
  chipT.textContent = st[0]; chip.style.color = st[1];
  quota.textContent = `quota ${idx === 4 && p > .9 ? "1" : "2"} / 3 · hau-bscs-3a`;
  const n = p < .14 ? 1 : p < .42 ? 1 + Math.ceil((p - .14) / .28 * 4) : p < .84 ? 7 : 8;
  logBox.innerHTML = LOG.slice(Math.max(0, n - 5), n).join("<br>");
  const left = Math.max(0, Math.min(1, 1 - (p - .58) / .26)) * 5400;
  const hh = String(Math.floor(left / 3600)).padStart(2, "0"), mm = String(Math.floor(left % 3600 / 60)).padStart(2, "0"), ss = String(Math.floor(left % 60)).padStart(2, "0");
  ttlT.textContent = `${hh}:${mm}:${ss}`;
}
// dust for the reap
const dust = $("#dust");
for (let i = 0; i < 90; i++) el("rect", { x: 60 + (i % 15) * 36 + Math.random() * 10, y: 40 + Math.floor(i / 15) * 46 + Math.random() * 10, width: 4, height: 4, fill: "#323a4d", opacity: 0, class: "d" }, dust);

/* ---------- academy ---------- */
const GLYPHS = {
  soc: `<circle cx="24" cy="24" r="18"/><circle cx="24" cy="24" r="10"/><path d="M24 24 L37 11"/><path d="M24 6v4M24 38v4M6 24h4M38 24h4"/><circle cx="31" cy="29" r="1.6"/>`,
  web: `<rect x="5" y="9" width="38" height="30" rx="3"/><path d="M5 16h38"/><path d="M17 23l-5 4 5 4M31 23l5 4-5 4M26 21l-4 12"/>`,
  net: `<path d="M10 12 L24 24 L38 12 M10 36 L24 24 L38 36 M10 12 V36"/><circle cx="10" cy="12" r="3"/><circle cx="38" cy="12" r="3"/><circle cx="24" cy="24" r="3"/><circle cx="10" cy="36" r="3"/><circle cx="38" cy="36" r="3"/><path d="M31 5 V43" stroke-dasharray="2 3"/>`,
  dfir: `<circle cx="20" cy="21" r="15"/><circle cx="20" cy="21" r="3.5"/><path d="M8 17a13 13 0 0 1 9-8"/><circle cx="33" cy="33" r="7"/><path d="M38 38 L44 44"/>`,
};
const PATHS = [
  ["soc", "SOC Analyst", "Tiers, shifts, and the life of an alert from SIEM to ticket.", 5, 2, "5 modules · ~38 h"],
  ["web", "Web Exploitation", "Find, exploit and fix the bugs behind real web applications.", 4, 1, "4 modules · ~30 h"],
  ["net", "Network Defense", "Segment, filter and watch a network while it is under pressure.", 3, 1, "3 modules · ~26 h"],
  ["dfir", "Digital Forensics", "Reconstruct what happened from disks, memory and logs.", 3, 0, "3 modules · ~32 h"],
];
const pathsBox = $("#paths");
PATHS.forEach(([g, name, desc, n, done, meta]) => {
  const d = document.createElement("div"); d.className = "path";
  let route = "";
  for (let i = 0; i < n; i++) route += `<b class="${i < done ? "d" : ""}"></b><i></i>`;
  route += `<b class="cap" title="Capstone"></b>`;
  d.innerHTML = `<svg class="glyph" viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${GLYPHS[g]}</svg>
    <div><h3>${name}</h3><p>${desc}</p></div><div class="route" aria-label="${done} of ${n} modules done, then the capstone">${route}</div><div class="meta mono">${meta}</div>`;
  pathsBox.appendChild(d);
});

/* ---------- arena ---------- */
const PLAYERS = [["ella_dfir", 1500, 3], ["jun_r00t", 1300, 2], ["kiko_sec", 1100, 1], ["bea_hex", 700, 1], ["mara.dev", 600, 1]];
const CHALL = ["Stack smash 101", "Small e, big problem", "Login without knocking", "Carve it out", "robots.txt remembers", "Cookie monster", "Dorm Wi-Fi", "Lost in the logs"];
const rows = $("#rows");
PLAYERS.forEach(([h, p, fb], i) => {
  const r = document.createElement("div"); r.className = "row"; r.dataset.flip = h; r.dataset.pts = p; r.dataset.fb = fb;
  r.innerHTML = `<span class="rk mono">${i + 1}</span><span>${h}</span><span class="pts mono">${p.toLocaleString()}</span><span class="fb mono">FB ${fb}</span>`;
  rows.appendChild(r);
});
let arenaTimer = null;
function arenaTick() {
  const list = [...rows.children];
  const r = list[Math.floor(Math.random() ** 1.4 * list.length)];
  const gain = [100, 200, 300][Math.floor(Math.random() * 3)], first = Math.random() < .45;
  const ch = CHALL[Math.floor(Math.random() * CHALL.length)];
  const from = +r.dataset.pts, to = from + gain; r.dataset.pts = to;
  if (first) { r.dataset.fb = +r.dataset.fb + 1; r.querySelector(".fb").textContent = `FB ${r.dataset.fb}`; }
  const ptsEl = r.querySelector(".pts"), o = { v: from };
  gsap.to(o, { v: to, duration: .9, ease: "power2.out", onUpdate: () => ptsEl.textContent = Math.round(o.v).toLocaleString() });
  $("#feed").innerHTML = first ? `<b>first blood</b> · ${r.dataset.flip} on ${ch} · +${gain}` : `${r.dataset.flip} solved ${ch} · +${gain}`;
  const state = Flip.getState(list);
  list.sort((a, b) => b.dataset.pts - a.dataset.pts).forEach((n, i) => { rows.appendChild(n); n.querySelector(".rk").textContent = i + 1; });
  Flip.from(state, { duration: .8, ease: "power3.inOut" });
  r.classList.add("flash"); setTimeout(() => r.classList.remove("flash"), 1200);
}
let clock = 119 * 3600 + 59 * 60 + 58;
setInterval(() => { clock--; const c = clock; $("#clock").textContent = `${Math.floor(c / 3600)}:${String(Math.floor(c % 3600 / 60)).padStart(2, "0")}:${String(c % 60).padStart(2, "0")}`; }, 1000);

/* ---------- infrastructure diagram ---------- */
(() => {
  const s = $("#infra-svg");
  const box = (x, y, w, h, title, sub) => {
    const g = el("g", { class: "ibox" }, s);
    el("rect", { x, y, width: w, height: h, rx: 12, fill: "#0c0e13", stroke: "#323a4d" }, g);
    const t = el("text", { x: x + 18, y: y + 30, class: "hd" }, g); t.textContent = title;
    const u = el("text", { x: x + 18, y: y + 52, class: "lb" }, g); u.textContent = sub;
    return g;
  };
  const laptop = (x, y) => { const g = el("g", { fill: "none", stroke: "#a1a8b8", "stroke-width": 1.4, class: "ibox" }, s); el("rect", { x, y, width: 46, height: 30, rx: 3 }, g); el("path", { d: `M${x - 8} ${y + 36}h62` }, g); };
  laptop(40, 70); laptop(40, 135); laptop(40, 200);
  const lb = el("text", { x: 40, y: 270, class: "lb" }, s); lb.textContent = "student laptops";
  const lines = [
    "M98 85 C180 85 200 150 290 150", "M98 150 H290", "M98 215 C180 215 200 150 290 150",
    "M520 150 H600", "M820 150 C880 150 880 60 940 60", "M820 150 H940", "M820 150 C880 150 880 240 940 240", "M405 110 V72",
  ];
  lines.forEach(d => el("path", { d, class: "ln idraw" }, s));
  const nb = el("text", { x: 150, y: 128, class: "lb", fill: "#5cc9ef" }, s); nb.textContent = "netbird overlay"; nb.style.fill = "#5cc9ef";
  box(290, 112, 230, 76, "PalestrIX platform", "FastAPI · Next.js · Postgres");
  box(300, 8, 210, 64, "Canvas LMS", "LTI 1.3 grade passback");
  box(600, 112, 220, 76, "Proxmox VE host", "labs, sandbox, templates");
  [["hau-bscs-3a", 30], ["hau-bsit-2b", 120], ["hau-bscs-4a", 210]].forEach(([n, y]) => {
    const g = el("g", { class: "ibox" }, s);
    el("rect", { x: 940, y, width: 230, height: 60, rx: 12, fill: "none", stroke: "#323a4d", "stroke-dasharray": "5 5" }, g);
    const a = el("text", { x: 958, y: y + 26, class: "hd" }, g); a.textContent = n;
    const b = el("text", { x: 958, y: y + 46, class: "lb" }, g); b.textContent = "own vnet · egress deny-all";
  });
})();

/* ---------- odometer ---------- */
const odo = $("#odo");
const plus = document.createElement("span"); plus.textContent = "+"; odo.appendChild(plus);
"120".split("").forEach(dg => {
  const col = document.createElement("span"); col.className = "col"; col.dataset.t = dg;
  for (let k = 0; k <= 19; k++) { const s = document.createElement("span"); s.textContent = k % 10; col.appendChild(s); }
  odo.appendChild(col);
});

/* ---------- terminal script ---------- */
const TERM = [
  ["c", "ssh student@10.24.7.31 -p 2211"],
  ["o", "Welcome to log-triage. This lab expires in 87 min."],
  ["c", "grep -c \"Failed password\" ~/auth.log"],
  ["o", "412"],
  ["c", "awk '/Failed/{print $11}' ~/auth.log | sort | uniq -c | sort -rn | head -3"],
  ["o", "    388 203.0.113.9<br>     17 198.51.100.4<br>      7 10.24.7.12"],
  ["c", "sudo ufw deny from 203.0.113.9"],
  ["o", "Rule added"],
  ["c", "palestrix check"],
];
const CHECKS = [["brute-force source identified", "40%"], ["firewall rule in place", "30%"], ["incident note in ~/report.md", "30%"]];
const CHECK_SVG = `<svg viewBox="0 0 16 16" fill="none" stroke-width="1.6" aria-hidden="true"><circle cx="8" cy="8" r="7" stroke="#323a4d"/><path class="tick" d="M4.5 8.2l2.3 2.3 4.7-5" stroke="#3fdc98"/></svg>`;
function buildTerm(final) {
  const t = $("#term"); t.innerHTML = "";
  TERM.forEach(([k, s]) => {
    const d = document.createElement("div");
    d.innerHTML = k === "c" ? `<span class="p">$</span> <span class="c" data-t="${s.replace(/"/g, "&quot;")}">${final ? s : ""}</span>` : `<span class="o">${s}</span>`;
    if (!final) d.style.opacity = 0;
    t.appendChild(d);
  });
  CHECKS.forEach(([n, w]) => {
    const d = document.createElement("div"); d.className = "check" + (final ? " done" : "");
    d.innerHTML = `${CHECK_SVG}<span>${n}</span><span style="margin-left:auto">${w}</span>`;
    if (!final) d.style.opacity = 0;
    t.appendChild(d);
  });
}

/* ---------- reduced motion: final states, no scroll choreography ---------- */
if (REDUCED) {
  gsap.set("#vm-ghost", { opacity: 0 }); gsap.set("#vm-body, .layer, #expose", { opacity: 1 });
  setStage(.5); buildTerm(true);
  document.querySelectorAll("#odo .col").forEach(c => gsap.set(c, { y: -(+c.dataset.t + 10) * 64 }));
  setInterval(arenaTick, 4000);
} else {
  buildTerm(false);
  /* hero intro: the one authored entrance */
  const split = new SplitText("#hero-h", { type: "lines", mask: "lines", linesClass: "ln" });
  const intro = gsap.timeline({ defaults: { ease: "expo.out" } });
  intro.from(split.lines, { yPercent: 110, duration: 1.2, stagger: .12 })
    .from(".fade-in", { y: 18, opacity: 0, duration: 1, stagger: .1 }, "-=0.8")
    .from(L.host, { opacity: 0, x: -20, duration: .8 }, "-=1")
    .from(L.trunks, { drawSVG: 0, duration: 1, stagger: .12, ease: "power3.inOut" }, "-=0.7")
    .from(L.encl, { opacity: 0, scale: .96, transformOrigin: "0% 50%", duration: .9, stagger: .12 }, "-=0.7")
    .from(L.links.map(l => l.link), { drawSVG: 0, duration: .7, stagger: .04, ease: "power2.inOut" }, "-=0.6")
    .from(L.vms, { opacity: 0, y: 8, duration: .6, stagger: .04 }, "-=0.6")
    .from([L.wall, L.session], { opacity: 0, duration: .8 }, "-=0.3")
    .add(lifePackets);
  /* map parallax with the pointer */
  const qx = gsap.quickTo("#map", "x", { duration: 1.2, ease: "power3.out" }), qy = gsap.quickTo("#map", "y", { duration: 1.2, ease: "power3.out" });
  addEventListener("pointermove", e => { qx((e.clientX / innerWidth - .5) * -14); qy((e.clientY / innerHeight - .5) * -10); });
  /* ticker */
  gsap.to(ticker, { xPercent: -50, duration: 60, ease: "none", repeat: -1 });
  /* reading progress */
  gsap.to(".progress", { scaleX: 1, ease: "none", scrollTrigger: { start: 0, end: "max", scrub: .3 } });
  /* section headings rise out of a mask */
  document.querySelectorAll("h2").forEach(h => {
    const s = new SplitText(h, { type: "lines", mask: "lines" });
    gsap.from(s.lines, { yPercent: 105, duration: 1.1, ease: "expo.out", stagger: .08, scrollTrigger: { trigger: h, start: "top 85%" } });
  });

  setStage(0);
  const mm = gsap.matchMedia();
  /* lifecycle: pinned and scrubbed on wide screens */
  mm.add("(min-width: 1001px)", () => {
    const tl = gsap.timeline({
      defaults: { ease: "power2.inOut" },
      scrollTrigger: { trigger: ".life", pin: true, start: "top top", end: "+=3200", scrub: .6, onUpdate: s => setStage(s.progress) },
    });
    tl.to("#vm-ghost", { rotation: 0, strokeDashoffset: -48, duration: .14, ease: "none" })
      .to("#vm-ghost", { opacity: 0, duration: .04 })
      .to("#vm-body", { opacity: 1, duration: .04 }, "<")
      .fromTo(".layer", { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: .06, stagger: .055 }, "<")
      .to("#expose", { opacity: 1, duration: .02 }, .43)
      .from("#expose-line", { drawSVG: 0, duration: .1 }, .43)
      .to(".layer", { opacity: .18, duration: .04 }, .56)
      .to("#ttl", { opacity: 1, duration: .04 }, .56)
      .fromTo("#ttl-arc", { drawSVG: "0% 100%" }, { drawSVG: "0% 0%", duration: .26, ease: "none" }, .58)
      .to(["#ttl", "#expose", ".layer", "#vm-body"], { opacity: 0, duration: .03 }, .85)
      .fromTo("#dust .d", { opacity: .9 }, { immediateRender: false, opacity: 0, x: () => gsap.utils.random(-160, 160), y: () => gsap.utils.random(-120, 120), rotation: () => gsap.utils.random(-90, 90), duration: .12, ease: "power2.out", stagger: { each: .0008, from: "random" } }, .85);
    return () => {};
  });
  mm.add("(max-width: 1000px)", () => {
    gsap.set("#vm-ghost", { opacity: 0 }); gsap.set("#vm-body, .layer, #expose", { opacity: 1 }); setStage(.5);
    steps.forEach(s => s.classList.add("on"));
  });

  /* proof: the terminal types itself, the checks tick, the Palestras roll */
  const tt = gsap.timeline({ paused: true });
  [...$("#term").children].forEach(line => {
    const c = line.querySelector(".c");
    if (c) tt.set(line, { opacity: 1 }).to(c, { text: { value: c.dataset.t }, duration: c.dataset.t.length * .022, ease: "none" }).to({}, { duration: .25 });
    else if (line.classList.contains("check")) tt.set(line, { opacity: 1 }).fromTo(line.querySelector(".tick"), { drawSVG: 0 }, { drawSVG: "100%", duration: .35, ease: "power2.out", onComplete: () => line.classList.add("done") }).to({}, { duration: .2 });
    else tt.to(line, { opacity: 1, duration: .15 }).to({}, { duration: .2 });
  });
  tt.to("#odo .col", { y: (i, c) => -(+c.dataset.t + 10) * 64, duration: 1.1, ease: "back.out(1.7)", stagger: .12 }, "+=.1");
  ScrollTrigger.create({ trigger: ".term", start: "top 70%", once: true, onEnter: () => tt.play() });

  /* academy: each glyph draws itself as its row arrives, and again on hover */
  document.querySelectorAll(".path").forEach(p => {
    const parts = p.querySelectorAll(".glyph *");
    gsap.from(parts, { drawSVG: 0, duration: 1.2, ease: "power2.inOut", stagger: .06, scrollTrigger: { trigger: p, start: "top 85%" } });
    gsap.from(p.querySelectorAll(".route b"), { scale: 0, duration: .5, ease: "back.out(2)", stagger: .06, scrollTrigger: { trigger: p, start: "top 85%" } });
    p.addEventListener("pointerenter", () => gsap.fromTo(parts, { drawSVG: "0%" }, { drawSVG: "100%", duration: .7, ease: "power2.out", stagger: .04 }));
  });

  /* arena: the board only moves while you can see it */
  ScrollTrigger.create({ trigger: ".board", start: "top 85%", end: "bottom 15%",
    onToggle: s => { clearInterval(arenaTimer); if (s.isActive) { arenaTick(); arenaTimer = setInterval(arenaTick, 3200); } } });

  /* infrastructure: wires draw left to right */
  gsap.from("#infra-svg .ibox", { opacity: 0, y: 12, duration: .7, stagger: .07, ease: "expo.out", scrollTrigger: { trigger: "#infra-svg", start: "top 80%" } });
  gsap.from("#infra-svg .idraw", { drawSVG: 0, duration: 1, stagger: .08, ease: "power2.inOut", scrollTrigger: { trigger: "#infra-svg", start: "top 75%" } });
}
ScrollTrigger.create({ start: 40, onToggle: s => document.querySelector("header").classList.toggle("scrolled", s.isActive) });
