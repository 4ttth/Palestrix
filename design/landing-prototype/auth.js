/* Sign-in and create-account prototype. Demo behaviour: nothing leaves the page; any valid input succeeds. */
gsap.registerPlugin(DrawSVGPlugin, SplitText);
const NS = "http://www.w3.org/2000/svg";
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const $ = (s, r = document) => r.querySelector(s);
const el = (tag, attrs = {}, parent) => { const n = document.createElementNS(NS, tag); for (const k in attrs) n.setAttribute(k, attrs[k]); if (parent) parent.appendChild(n); return n; };
const C = { line: "#323a4d", accent: "#8f9bff", run: "#3fdc98", exp: "#f2698c", prov: "#5cc9ef", muted: "#a1a8b8", faint: "#7a8296", ink1: "#0c0e13", ink2: "#12151c", text: "#e9ebf1" };
const wait = ms => new Promise(r => setTimeout(r, ms));

/* ---------- ambient dot field (same as the landing page) ---------- */
(() => {
  const c = $("#field"); if (!c) return; const x = c.getContext("2d");
  let w, h, dpr, px = -999, py = -999, q = false;
  const size = () => { dpr = Math.min(devicePixelRatio || 1, 2); w = c.width = innerWidth * dpr; h = c.height = innerHeight * dpr; c.style.width = innerWidth + "px"; c.style.height = innerHeight + "px"; draw(); };
  const draw = () => { q = false; x.clearRect(0, 0, w, h); const g = 26 * dpr;
    for (let yy = g / 2; yy < h; yy += g) for (let xx = g / 2; xx < w; xx += g) { const d = Math.hypot(xx - px * dpr, yy - py * dpr) / (240 * dpr);
      x.fillStyle = `rgba(143,155,255,${0.05 + Math.max(0, 1 - d) ** 2 * 0.35})`; x.fillRect(xx, yy, 1.4 * dpr, 1.4 * dpr); } };
  addEventListener("resize", size);
  if (!REDUCED) addEventListener("pointermove", e => { px = e.clientX; py = e.clientY; if (!q) { q = true; requestAnimationFrame(draw); } });
  size();
})();

/* ---------- fingerprint ridges: broken elliptical arcs, authored in code ---------- */
function ridges(g, cx, cy, n, gap, cls = "ridge", seed = 3) {
  let s = seed; const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647;
  const out = [];
  for (let i = 0; i < n; i++) {
    const ry = 6 + i * gap, rx = ry * .8;
    let a = -Math.PI * (.55 + rnd() * .2);
    const end = Math.PI * (i < 3 ? 1.5 : 1.15 + rnd() * .25);
    while (a < end) {
      const len = .5 + rnd() * 1.3, b = Math.min(end, a + len);
      const p = t => `${(cx + rx * Math.cos(t)).toFixed(1)} ${(cy + ry * Math.sin(t) * (t > 0 && t < Math.PI ? 1.12 : 1)).toFixed(1)}`;
      let d = `M${p(a)}`; for (let t = a + .08; t < b; t += .08) d += `L${p(t)}`; d += `L${p(b)}`;
      out.push(el("path", { d, class: cls }, g));
      a = b + .14 + rnd() * .3;
    }
  }
  return out;
}

/* ---------- shared form helpers ---------- */
function fieldState(id, ok, msg) {
  const f = $("#" + id); f.classList.toggle("invalid", !ok); f.classList.toggle("valid", ok);
  if (!ok && msg) f.querySelector(".err").textContent = msg;
  const input = f.querySelector("input"); input.setAttribute("aria-invalid", String(!ok));
  if (!ok && !REDUCED) gsap.fromTo(f.querySelector(".control"), { x: -6 }, { x: 0, duration: .5, ease: "elastic.out(1,0.35)" });
  return ok;
}
const clearState = id => { const f = $("#" + id); f.classList.remove("invalid"); };
document.querySelectorAll("[data-reveal]").forEach(b => b.addEventListener("click", () => {
  const i = $("#" + b.dataset.reveal), show = i.type === "password"; i.type = show ? "text" : "password"; b.textContent = show ? "Hide" : "Show";
}));
const EMAIL = /^\S+@\S+\.\S+$/, HANDLE = /^[a-z0-9_-]{3,20}$/;
function setBusy(btn, busy, label) {
  btn.disabled = busy;
  if (busy) { btn.dataset.label = btn.innerHTML; btn.innerHTML = `<span class="spin" aria-hidden="true"></span><span>${label}</span>`; }
  else if (btn.dataset.label) btn.innerHTML = btn.dataset.label;
}
function revealHeading(h) {
  if (REDUCED) return;
  const s = new SplitText(h, { type: "lines", mask: "lines" });
  gsap.from(s.lines, { yPercent: 105, duration: .9, ease: "expo.out", stagger: .07, onComplete: () => s.revert() });
}

/* =====================================================================
   SIGN IN
   ===================================================================== */
if (document.body.dataset.page === "signin") {
  const scene = $("#scene");
  const cx = 350, cy = 410;
  el("circle", { cx, cy, r: 250, fill: "none", stroke: C.line, "stroke-dasharray": "2 6" }, scene);
  el("circle", { cx, cy, r: 300, fill: "none", stroke: "#1a1e28" }, scene);
  const base = el("g", {}, scene), lit = el("g", { "clip-path": "url(#band)" }, scene);
  const defs = el("defs", {}, scene), cp = el("clipPath", { id: "band" }, defs);
  const band = el("rect", { x: 0, y: 120, width: 700, height: 70 }, cp);
  const baseR = ridges(base, cx, cy, 15, 13, "ridge");
  ridges(lit, cx, cy, 15, 13, "ridge").forEach(p => { p.style.stroke = C.accent; });
  const scan = el("line", { x1: 150, x2: 550, y1: 190, y2: 190, stroke: C.accent, "stroke-width": 1, opacity: .7 }, scene);
  const tag = (x, y, t, anchor = "start") => { const n = el("text", { x, y, "text-anchor": anchor, "font-family": "JetBrains Mono, monospace", "font-size": 12, fill: C.faint }, scene); n.textContent = t; return n; };
  const tags = [tag(70, 170, "webauthn · platform authenticator"), tag(630, 660, "origin-bound · phishing-resistant", "end"), tag(70, 700, "private key never leaves this device")];
  let scanTl;
  if (!REDUCED) {
    gsap.from(baseR, { drawSVG: 0, duration: 1.4, ease: "power2.inOut", stagger: { each: .012, from: "random" } });
    gsap.from(tags, { opacity: 0, duration: 1, stagger: .15, delay: .8 });
    scanTl = gsap.timeline({ repeat: -1, repeatDelay: .8, delay: 1.2 })
      .fromTo(band, { attr: { y: 150 } }, { attr: { y: 610 }, duration: 2.4, ease: "sine.inOut" })
      .fromTo(scan, { attr: { y1: 185, y2: 185 } }, { attr: { y1: 645, y2: 645 }, duration: 2.4, ease: "sine.inOut" }, 0)
      .fromTo(scan, { opacity: 0 }, { opacity: .7, duration: .3, yoyo: true, repeat: 1, repeatDelay: 1.8 }, 0);
  }
  revealHeading($("#si-h"));

  const email = $("#email"), pw = $("#pw"), status = $("#status"), pkBtn = $("#passkey-btn");
  email.addEventListener("input", () => { clearState("f-email"); if (EMAIL.test(email.value)) $("#f-email").classList.add("valid"); else $("#f-email").classList.remove("valid"); });
  const success = async () => {
    status.className = "status good"; status.textContent = "Signed in. Opening your dashboard...";
    if (scanTl) scanTl.pause();
    gsap.to(band, { attr: { y: 0, height: 900 }, duration: .6, ease: "power2.out" });
    gsap.to(lit.querySelectorAll("path"), { stroke: C.run, duration: .5 });
    gsap.to(scan, { opacity: 0, duration: .2 });
    await wait(1400); location.href = "index.html";
  };
  pkBtn.addEventListener("click", async () => {
    status.className = "status"; status.textContent = "";
    if (!fieldState("f-email", EMAIL.test(email.value), "Enter your email first so we can find your passkeys.")) { email.focus(); return; }
    setBusy(pkBtn, true, "Waiting for your passkey...");
    await wait(1300); setBusy(pkBtn, false); success();
  });
  const fb = $("#fallback"), tg = $("#fb-toggle");
  tg.addEventListener("click", () => {
    const open = tg.getAttribute("aria-expanded") !== "true"; tg.setAttribute("aria-expanded", String(open));
    gsap.to(fb, { height: open ? "auto" : 0, duration: REDUCED ? 0 : .5, ease: "expo.out", onComplete: () => open && pw.focus() });
  });
  $("#signin").addEventListener("submit", async e => {
    e.preventDefault(); status.className = "status"; status.textContent = "";
    const a = fieldState("f-email", EMAIL.test(email.value), "Enter the email on your enrollment record.");
    const b = fieldState("f-pw", pw.value.length > 0, "Enter your password, or use a passkey instead.");
    if (!a || !b) return;
    const btn = e.submitter || fb.querySelector("button[type=submit]");
    setBusy(btn, true, "Signing in..."); await wait(900); setBusy(btn, false); success();
  });
}

/* =====================================================================
   CREATE ACCOUNT: five steps, and the scene builds your node as you go
   ===================================================================== */
if (document.body.dataset.page === "signup") {
  const GLYPHS = {
    soc: `<circle cx="24" cy="24" r="18"/><circle cx="24" cy="24" r="10"/><path d="M24 24 L37 11"/><path d="M24 6v4M24 38v4M6 24h4M38 24h4"/><circle cx="31" cy="29" r="1.6"/>`,
    web: `<rect x="5" y="9" width="38" height="30" rx="3"/><path d="M5 16h38"/><path d="M17 23l-5 4 5 4M31 23l5 4-5 4M26 21l-4 12"/>`,
    net: `<path d="M10 12 L24 24 L38 12 M10 36 L24 24 L38 36 M10 12 V36"/><circle cx="10" cy="12" r="3"/><circle cx="38" cy="12" r="3"/><circle cx="24" cy="24" r="3"/><circle cx="10" cy="36" r="3"/><circle cx="38" cy="36" r="3"/><path d="M31 5 V43" stroke-dasharray="2 3"/>`,
    dfir: `<circle cx="20" cy="21" r="15"/><circle cx="20" cy="21" r="3.5"/><path d="M8 17a13 13 0 0 1 9-8"/><circle cx="33" cy="33" r="7"/><path d="M38 38 L44 44"/>`,
  };
  const PATHS = [["soc", "SOC Analyst", "Alerts, triage and the life of an incident", "5 modules"], ["web", "Web Exploitation", "Find and fix the bugs behind web apps", "4 modules"],
                 ["net", "Network Defense", "Segment, filter and watch a network", "3 modules"], ["dfir", "Digital Forensics", "Disks, memory and logs", "3 modules"]];
  const CAPS = [
    ["Your identity on the range.", "Each step adds a piece. By the end you're a node on the network with your own labs."],
    ["Your name in the arena.", "Your handle is what classmates see on the board when you take a first blood."],
    ["A key for a borrowed machine.", "The fallback password guards the account when your passkey isn't with you."],
    ["Bound to this device.", "A passkey is a key pair: the private half stays here, PalestrIX only ever sees the public half."],
    ["Plugged into the range.", "Your first path lights up on the dashboard. Teacher courses appear as soon as you're enrolled in a section."],
  ];

  /* scene */
  const S = $("#scene"), cx = 350, cy = 430;
  const g = { back: el("g", {}, S), links: el("g", {}, S), ring: el("g", { opacity: 0 }, S), node: el("g", {}, S), pk: el("g", { opacity: 0 }, S), paths: el("g", {}, S) };
  const net = el("rect", { x: 60, y: 100, width: 580, height: 680, rx: 24, fill: "none", stroke: "#1f2430", "stroke-dasharray": "5 6" }, g.back);
  const netLabel = el("text", { x: 84, y: 130, "font-family": "JetBrains Mono, monospace", "font-size": 12, fill: C.faint, opacity: 0 }, g.back); netLabel.textContent = "range · your labs will run in your section's network";
  // the ring (password)
  const ring = el("circle", { cx, cy, r: 175, fill: "none", stroke: C.line, "stroke-width": 1.4, "stroke-dasharray": "3 7" }, g.ring);
  const lock = el("g", { transform: `translate(${cx - 13} ${cy - 175 - 16})` }, g.ring);
  el("rect", { x: 0, y: 12, width: 26, height: 20, rx: 4, fill: C.ink1, stroke: C.run, "stroke-width": 1.6 }, lock);
  el("path", { d: "M6 12V8a7 7 0 0 1 14 0v4", fill: "none", stroke: C.run, "stroke-width": 1.6 }, lock);
  const ringLabel = el("text", { x: cx + 26, y: cy - 182, "font-family": "JetBrains Mono, monospace", "font-size": 12, fill: C.faint }, g.ring); ringLabel.textContent = "fallback password";
  // the node
  el("rect", { x: cx - 130, y: cy - 66, width: 260, height: 132, rx: 18, fill: C.ink2, stroke: C.line, "stroke-width": 1.4 }, g.node);
  const dot = el("circle", { cx: cx + 106, cy: cy - 42, r: 5, fill: C.prov }, g.node);
  const tName = el("text", { x: cx - 104, y: cy - 16, "font-family": "Schibsted Grotesk, sans-serif", "font-size": 22, "font-weight": 600, fill: C.text }, g.node); tName.textContent = "Your name";
  const tHandle = el("text", { x: cx - 104, y: cy + 14, "font-family": "JetBrains Mono, monospace", "font-size": 15, fill: C.accent }, g.node); tHandle.textContent = "@handle";
  const tMail = el("text", { x: cx - 104, y: cy + 40, "font-family": "JetBrains Mono, monospace", "font-size": 12, fill: C.faint }, g.node); tMail.textContent = "school email";
  // passkey badge
  el("circle", { cx: cx + 130, cy: cy - 66, r: 30, fill: C.ink1, stroke: C.accent, "stroke-width": 1.4 }, g.pk);
  const pkR = el("g", {}, g.pk); ridges(pkR, cx + 130, cy - 66, 5, 4.2, "ridge", 9).forEach(p => { p.style.stroke = C.accent; p.style.strokeWidth = 1.3; });
  const pkLabel = el("text", { x: cx + 168, y: cy - 62, "font-family": "JetBrains Mono, monospace", "font-size": 12, fill: C.faint }, g.pk); pkLabel.textContent = "passkey";
  // the four paths
  const spots = [[150, 200], [550, 200], [150, 680], [550, 680]];
  const pathNodes = PATHS.map(([k], i) => {
    const [x, y] = spots[i];
    const link = el("path", { d: `M${cx} ${cy} C${cx} ${(cy + y) / 2} ${x} ${(cy + y) / 2} ${x} ${y}`, fill: "none", stroke: C.line, "stroke-width": 1.3 }, g.links);
    const n = el("g", { opacity: 0 }, g.paths);
    el("circle", { cx: x, cy: y, r: 36, fill: C.ink1, stroke: C.line, "stroke-width": 1.3 }, n);
    const gl = el("g", { transform: `translate(${x - 18} ${y - 18}) scale(.75)`, fill: "none", stroke: C.muted, "stroke-width": 1.6, "stroke-linecap": "round", "stroke-linejoin": "round" }, n);
    gl.innerHTML = GLYPHS[k];
    return { link, n, gl, circle: n.firstChild };
  });
  gsap.set(pathNodes.map(p => p.link), { drawSVG: 0 });
  if (!REDUCED) gsap.from(g.node, { opacity: 0, scale: .9, transformOrigin: "50% 50%", duration: 1, ease: "expo.out" });

  /* live mirroring from the form into the node */
  const name = $("#name"), email = $("#email"), handle = $("#handle"), pw = $("#pw");
  name.addEventListener("input", () => { clearState("f-name"); tName.textContent = name.value.trim() || "Your name"; $("#f-name").classList.toggle("valid", name.value.trim().length >= 2); });
  email.addEventListener("input", () => { clearState("f-email"); const v = email.value.trim(); tMail.textContent = v ? v.replace(/^[^@]*/, m => m.slice(0, 1) + "•••") : "school email"; $("#f-email").classList.toggle("valid", EMAIL.test(v)); });
  handle.addEventListener("input", () => {
    handle.value = handle.value.toLowerCase().replace(/\s/g, "");
    clearState("f-handle"); const v = handle.value; tHandle.textContent = "@" + (v || "handle"); $("#pv-handle").textContent = "@" + (v || "you");
    $("#f-handle").classList.toggle("valid", HANDLE.test(v));
  });
  pw.addEventListener("input", () => {
    clearState("f-pw"); const v = pw.value;
    const s = v.length === 0 ? 0 : v.length < 12 ? 1 : (v.length >= 16 || / /.test(v)) && /[A-Za-z]/.test(v) ? (v.length >= 20 ? 4 : 3) : 2;
    $("#strength").dataset.s = s;
  });

  /* steps */
  let step = 1; const total = 5;
  const bars = [...document.querySelectorAll(".stepper b")];
  const stepEls = [...document.querySelectorAll(".step")];
  function scene(n) {
    const d = REDUCED ? 0 : 1;
    gsap.to(g.ring, { opacity: n >= 3 ? 1 : 0, duration: .6 * d });
    if (n >= 3) gsap.to(ring, { attr: { "stroke-dasharray": n >= 3.5 ? "0" : "3 7" }, stroke: C.run, duration: .6 * d });
    gsap.to(g.pk, { opacity: n >= 4.5 ? 1 : 0, duration: .5 * d });
    gsap.to(netLabel, { opacity: n >= 5 ? 1 : 0, duration: .6 * d });
    gsap.to(net, { stroke: n >= 5 ? C.line : "#1f2430", duration: .6 * d });
    gsap.to(dot, { attr: { fill: n >= 5 ? C.run : C.prov }, duration: .4 * d });
    pathNodes.forEach((p, i) => {
      gsap.to(p.link, { drawSVG: n >= 5 ? "100%" : 0, duration: .9 * d, delay: i * .08 * d, ease: "power2.inOut" });
      gsap.to(p.n, { opacity: n >= 5 ? 1 : 0, duration: .5 * d, delay: (.3 + i * .08) * d });
    });
    const [t, p] = CAPS[Math.min(4, Math.floor(n) - 1)];
    $("#cap-t").textContent = t; $("#cap-p").textContent = p;
  }
  function go(n, dir = 1) {
    const from = stepEls[step - 1], to = stepEls[n - 1];
    const enter = () => {
      from.classList.remove("active"); to.classList.add("active");
      $("#step-meta").textContent = `Step ${n} of ${total}`;
      bars.forEach((b, i) => gsap.to(b, { scaleX: i < n - 1 ? 1 : i === n - 1 ? .5 : 0, duration: REDUCED ? 0 : .6, ease: "expo.out" }));
      const h = to.querySelector("h1"); h.focus({ preventScroll: true });
      if (!REDUCED) { gsap.fromTo(to, { x: 28 * dir, opacity: 0 }, { x: 0, opacity: 1, duration: .6, ease: "expo.out" }); revealHeading(h); }
      const first = to.querySelector("input, .choice"); if (first && matchMedia("(min-width:1001px)").matches) setTimeout(() => first.focus({ preventScroll: true }), 250);
      step = n; scene(n);
    };
    if (REDUCED) return enter();
    gsap.to(from, { x: -20 * dir, opacity: 0, duration: .22, ease: "power2.in", onComplete: enter });
  }
  async function next() {
    if (step === 1) {
      const a = fieldState("f-name", name.value.trim().length >= 2, "Enter your full name as enrolled.");
      const b = fieldState("f-email", EMAIL.test(email.value.trim()), "Use your school email so we can match your enrollment.");
      if (a && b) go(2); else (a ? email : name).focus();
    } else if (step === 2) {
      if (fieldState("f-handle", HANDLE.test(handle.value), "3 to 20 characters: lowercase letters, digits, - or _.")) go(3); else handle.focus();
    } else if (step === 3) {
      if (!fieldState("f-pw", pw.value.length >= 12, "At least 12 characters. A passphrase works well.")) return pw.focus();
      const btn = $("#create-btn"), st = $("#status3");
      setBusy(btn, true, "Creating your account..."); scene(3.5);
      await wait(1000); setBusy(btn, false);
      st.className = "status good"; st.textContent = "Account created.";
      await wait(350); go(4);
    }
  }
  document.querySelectorAll("[data-next]").forEach(b => b.addEventListener("click", next));
  document.querySelectorAll("[data-back]").forEach(b => b.addEventListener("click", () => go(step - 1, -1)));
  $("#signup").addEventListener("keydown", e => { if (e.key === "Enter" && e.target.tagName === "INPUT") { e.preventDefault(); next(); } });

  /* passkey step */
  const pk = $("#pk"), pkBase = el("g", {}, pk);
  const pkPaths = ridges(pkBase, 84, 80, 9, 7.6, "ridge", 5);
  el("circle", { cx: 84, cy: 84, r: 80, fill: "none", stroke: C.line, "stroke-dasharray": "2 5" }, pk);
  const pkBtn = $("#pk-btn"), st4 = $("#status4");
  pkBtn.addEventListener("click", async () => {
    setBusy(pkBtn, true, "Waiting for your device..."); st4.className = "status"; st4.textContent = "";
    if (!REDUCED) await gsap.fromTo(pkPaths, { drawSVG: "0%", stroke: C.line }, { drawSVG: "100%", stroke: C.accent, duration: .9, ease: "power2.inOut", stagger: { each: .02, from: "center" } });
    await wait(300);
    gsap.to(pkPaths, { stroke: C.run, duration: .4 });
    setBusy(pkBtn, false); pkBtn.disabled = true; pkBtn.textContent = "Passkey saved";
    st4.className = "status good"; st4.textContent = "Passkey saved on this device."; scene(4.5);
    await wait(900); go(5);
  });
  $("#pk-skip").addEventListener("click", () => { st4.className = "status"; st4.textContent = "No problem. You can add a passkey later in Settings."; setTimeout(() => go(5), 700); });

  /* path choice: a real radiogroup with arrow keys */
  const choices = $("#choices");
  PATHS.forEach(([k, t, d, m], i) => {
    const b = document.createElement("button"); b.type = "button"; b.className = "choice"; b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", String(i === 0)); b.tabIndex = i === 0 ? 0 : -1; b.dataset.i = i;
    b.innerHTML = `<svg class="glyph" viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${GLYPHS[k]}</svg><span><b>${t}</b><small>${d} · ${m}</small></span><span class="radio" aria-hidden="true"></span>`;
    choices.appendChild(b);
  });
  const all = [...choices.children];
  function pick(i, focus) {
    all.forEach((b, j) => { b.setAttribute("aria-checked", String(i === j)); b.tabIndex = i === j ? 0 : -1; });
    if (focus) all[i].focus();
    pathNodes.forEach((p, j) => {
      gsap.to(p.link, { stroke: i === j ? C.accent : C.line, duration: .3 });
      gsap.to(p.circle, { attr: { stroke: i === j ? C.accent : C.line }, duration: .3 });
      gsap.to(p.gl, { attr: { stroke: i === j ? C.accent : C.muted }, duration: .3 });
    });
    if (!REDUCED) gsap.fromTo(pathNodes[i].n, { scale: .9, transformOrigin: `${spots[i][0]}px ${spots[i][1]}px` }, { scale: 1, duration: .6, ease: "back.out(2.5)" });
    $("#finish").href = "index.html#academy";
  }
  all.forEach((b, i) => b.addEventListener("click", () => pick(i)));
  choices.addEventListener("keydown", e => {
    const cur = all.findIndex(b => b.getAttribute("aria-checked") === "true");
    if (["ArrowDown", "ArrowRight"].includes(e.key)) { e.preventDefault(); pick((cur + 1) % all.length, true); }
    if (["ArrowUp", "ArrowLeft"].includes(e.key)) { e.preventDefault(); pick((cur + all.length - 1) % all.length, true); }
  });
  pick(0);
  bars.forEach((b, i) => gsap.set(b, { scaleX: i === 0 ? .5 : 0 }));
  revealHeading($("#su-h"));
  scene(1);
}
