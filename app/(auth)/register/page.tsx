"use client";

/*
 * Create-account onboarding, live against POST /api/v1/auth/register and the
 * passkey enrollment ceremony. Five steps: name and email, handle, fallback
 * password (the account is created here, with the same payload as before),
 * passkey (a bonus, never a blocker), and a starting path the academy opens on.
 */

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError, writeToken } from "@/lib/api/client";
import { DEMO } from "@/lib/demo/api";
import { enrollPasskey } from "@/lib/api/passkeys";
import type { TokenOut } from "@/lib/api/types";
import { AuthShell, Field, Spinner } from "@/components/site/auth/auth-shell";
import { IdentityArt } from "@/components/site/auth/identity-art";
import { ridges } from "@/components/site/auth/ridges";
import { Glyph, PATHS, START_PATH_KEY } from "@/components/site/data";
import { Arrow } from "@/components/site/site-chrome";
import { C, gsap, riseLines, useGSAP } from "@/components/site/gsap";

const EMAIL = /^\S+@\S+\.\S+$/;
const HANDLE = /^[a-z0-9_-]{3,20}$/;
const TOTAL = 5;
const CAPS = [
  ["Your identity on the range.", "Each step adds a piece. By the end you're a node on the network with your own labs."],
  ["Your name in the arena.", "Your handle is what classmates see on the board when you take a first blood."],
  ["A key for a borrowed machine.", "The fallback password guards the account when your passkey isn't with you."],
  ["Bound to this device.", "A passkey is a key pair: the private half stays here, PalestrIX only ever sees the public half."],
  ["Plugged into the range.", "Your first path opens in the Academy. Teacher courses appear as soon as you're enrolled in a section."],
];

type Form = { name: string; handle: string; email: string; password: string };

export default function RegisterPage() {
  const router = useRouter();
  const [step, setStep] = useState(1);
  const [dir, setDir] = useState(1);
  const [form, setForm] = useState<Form>({ name: "", handle: "", email: "", password: "" });
  const [errors, setErrors] = useState<Partial<Form>>({});
  const [showPw, setShowPw] = useState(false);
  const [busy, setBusy] = useState<null | "create" | "passkey">(null);
  const [status, setStatus] = useState<{ tone: "" | "good" | "bad"; text: string }>({ tone: "", text: "" });
  const [passkey, setPasskey] = useState(false);
  const [chosen, setChosen] = useState(0);
  const panel = useRef<HTMLDivElement>(null);
  const pkSvg = useRef<SVGGElement>(null);

  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement>) => {
    const v = k === "handle" ? e.target.value.toLowerCase().replace(/\s/g, "") : e.target.value;
    setForm((f) => ({ ...f, [k]: v }));
    setErrors((x) => ({ ...x, [k]: undefined }));
  };
  const strength = form.password.length === 0 ? 0 : form.password.length < 12 ? 1
    : (form.password.length >= 16 || / /.test(form.password)) && /[A-Za-z]/.test(form.password) ? (form.password.length >= 20 ? 4 : 3) : 2;

  /* entrance of each step: slide in, rise the heading, move focus to it */
  useGSAP(() => {
    const root = panel.current!;
    const cur = root.querySelector<HTMLElement>(`.step[data-step="${step}"]`)!;
    const h = cur.querySelector("h1")!;
    h.focus({ preventScroll: true });
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    gsap.utils.toArray<HTMLElement>(".stepper b", root).forEach((b, i) =>
      gsap.to(b, { scaleX: i < step - 1 ? 1 : i === step - 1 ? 0.5 : 0, duration: reduced ? 0 : 0.6, ease: "expo.out" }));
    if (!reduced) {
      gsap.fromTo(cur, { x: 28 * dir, opacity: 0 }, { x: 0, opacity: 1, duration: 0.6, ease: "expo.out" });
      riseLines(h, { duration: 0.9, stagger: 0.07 });
    }
    if (step === 4 && pkSvg.current && !pkSvg.current.childElementCount) ridges(pkSvg.current, 84, 80, 9, 7.6, "ridge", 5);
  }, { scope: panel, dependencies: [step] });

  function shake(ids: string[]) {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    ids.forEach((id) => {
      const c = panel.current?.querySelector(`#${id}`)?.closest(".control");
      if (c) gsap.fromTo(c, { x: -6 }, { x: 0, duration: 0.5, ease: "elastic.out(1,0.35)" });
    });
  }
  function go(n: number) { setDir(n > step ? 1 : -1); setStatus({ tone: "", text: "" }); setStep(n); }

  async function next() {
    if (step === 1) {
      const e: Partial<Form> = {};
      if (form.name.trim().length < 2) e.name = "Enter your full name as enrolled.";
      if (!EMAIL.test(form.email.trim())) e.email = "Use your school email so we can match your enrollment.";
      setErrors(e);
      if (Object.keys(e).length) return shake(Object.keys(e).map((k) => (k === "name" ? "name" : "email")));
      go(2);
    } else if (step === 2) {
      if (!HANDLE.test(form.handle)) { setErrors({ handle: "3 to 20 characters: lowercase letters, digits, - or _." }); return shake(["handle"]); }
      go(3);
    } else if (step === 3) {
      if (form.password.length < 12) { setErrors({ password: "At least 12 characters. A passphrase works well." }); return shake(["pw"]); }
      setBusy("create");
      setStatus({ tone: "", text: "" });
      try {
        const token = await api.post<TokenOut>("/api/v1/auth/register", { ...form, name: form.name.trim(), email: form.email.trim() });
        writeToken(token.access_token);
      } catch (err) {
        setBusy(null);
        if (err instanceof ApiError && err.status === 409) {
          setStatus({ tone: "bad", text: "That email or handle is already in use. Sign in instead, or go back and change your handle." });
        } else {
          setStatus({ tone: "bad", text: err instanceof ApiError ? err.message : "Registration failed. Try again." });
        }
        return;
      }
      setBusy(null);
      go(4);
    }
  }

  async function addPasskey() {
    setBusy("passkey");
    setStatus({ tone: "", text: "" });
    const paths = panel.current?.querySelectorAll("#pk-ridges path") ?? [];
    const draw = matchMedia("(prefers-reduced-motion: reduce)").matches ? null
      : gsap.fromTo(paths, { drawSVG: "0%", stroke: C.line }, { drawSVG: "100%", stroke: C.accent, duration: 0.9, ease: "power2.inOut", stagger: { each: 0.02, from: "center" }, repeat: -1, yoyo: true });
    try {
      await enrollPasskey();
      draw?.kill();
      gsap.to(paths, { drawSVG: "100%", stroke: C.run, duration: 0.4 });
      setPasskey(true);
      setStatus({ tone: "good", text: "Passkey saved on this device." });
      setTimeout(() => go(5), 900);
    } catch (err) {
      draw?.kill();
      gsap.to(paths, { drawSVG: "100%", stroke: C.line, duration: 0.3 });
      if (err instanceof Error && err.name === "NotAllowedError") setStatus({ tone: "bad", text: "The prompt was dismissed. Try again, or skip and keep your password." });
      else if (DEMO) setStatus({ tone: "bad", text: "Passkeys aren't available in this demo. Skip to keep your password." });
      else setStatus({ tone: "bad", text: err instanceof ApiError ? err.message : "Your browser couldn't create a passkey. You can add one later in Settings." });
    } finally {
      setBusy(null);
    }
  }

  function finish() {
    try { localStorage.setItem(START_PATH_KEY, PATHS[chosen].slug); } catch { /* storage blocked: the academy opens on its first path */ }
    router.replace("/academy");
  }

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && (e.target as HTMLElement).tagName === "INPUT") { e.preventDefault(); next(); }
  };
  const onRadioKey = (e: React.KeyboardEvent) => {
    const d = ["ArrowDown", "ArrowRight"].includes(e.key) ? 1 : ["ArrowUp", "ArrowLeft"].includes(e.key) ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const n = (chosen + d + PATHS.length) % PATHS.length;
    setChosen(n);
    panel.current?.querySelectorAll<HTMLElement>(".choice")[n]?.focus();
  };

  const [capT, capP] = CAPS[step - 1];
  const Back = () => (
    <button type="button" className="back" aria-label="Back" onClick={() => go(step - 1)} disabled={busy !== null}>
      <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M13 8H3M7 4L3 8l4 4" /></svg>
    </button>
  );
  const Status = () => <p className={`status ${status.tone}`} aria-live="polite">{status.text}</p>;

  return (
    <AuthShell
      art={<IdentityArt step={step} name={form.name} handle={form.handle} email={form.email} passkey={passkey} chosen={chosen} />}
      caption={{ title: capT, body: capP }}
      top={{ prompt: "Already enrolled?", href: "/login", label: "Sign in" }}
    >
      <div ref={panel}>
        <div className="stepper" aria-hidden="true">{Array.from({ length: TOTAL }, (_, i) => <i key={i}><b /></i>)}</div>
        <p className="step-meta" aria-live="polite">Step {step} of {TOTAL}</p>

        <form noValidate onKeyDown={onKey} onSubmit={(e) => e.preventDefault()}>
          {step === 1 && (
            <div className="step active" data-step="1">
              <h1 tabIndex={-1}>Let&apos;s get you on the range.</h1>
              <p className="sub">Use the name and email your school enrolled you with, so teachers can match you to their sections.</p>
              <Field id="name" label="Full name" error={errors.name} valid={form.name.trim().length >= 2}>
                <input id="name" autoComplete="name" placeholder="Aster Villanueva" value={form.name} onChange={set("name")} aria-invalid={!!errors.name} aria-describedby="name-err" />
              </Field>
              <Field id="email" label="School email" hint="We only use it to match your enrollment and recover your account." error={errors.email} valid={EMAIL.test(form.email.trim())}>
                <input id="email" type="email" autoComplete="email" placeholder="you@hau.edu.ph" value={form.email} onChange={set("email")} aria-invalid={!!errors.email} aria-describedby="email-hint email-err" />
              </Field>
              <div className="row-actions"><button type="button" className="btn btn-primary" onClick={next}>Continue</button></div>
            </div>
          )}

          {step === 2 && (
            <div className="step active" data-step="2">
              <h1 tabIndex={-1}>Pick your handle.</h1>
              <p className="sub">It&apos;s public: on leaderboards, first bloods and writeups. Everything else stays between you and your teachers.</p>
              <Field id="handle" label="Handle" hint="3 to 20 characters: lowercase letters, digits, - or _." error={errors.handle} valid={HANDLE.test(form.handle)}>
                <span className="prefix">@</span>
                <input id="handle" autoComplete="username" spellCheck={false} placeholder="amihan" value={form.handle} onChange={set("handle")} aria-invalid={!!errors.handle} aria-describedby="handle-hint handle-err" />
              </Field>
              <div className="preview mono" aria-label="Preview of the arena leaderboard with your handle">
                <div className="ph"><span>Arena leaderboard · preview</span><span>pts</span></div>
                <div className="pr"><span>1</span><span>ella_dfir</span><span>1,500</span></div>
                <div className="pr"><span>2</span><span>jun_r00t</span><span>1,300</span></div>
                <div className="pr you"><span>–</span><span>@{form.handle || "you"}</span><span>0</span></div>
              </div>
              <div className="row-actions"><Back /><button type="button" className="btn btn-primary" onClick={next}>Continue</button></div>
            </div>
          )}

          {step === 3 && (
            <div className="step active" data-step="3">
              <h1 tabIndex={-1}>Set a fallback password.</h1>
              <p className="sub">You&apos;ll sign in with a passkey day to day. This password is the backup for a new device or a borrowed lab PC.</p>
              <Field id="pw" label="Password" hint={'At least 12 characters. A passphrase like "kidlat sa tag-ulan" works well.'} error={errors.password}>
                <input id="pw" type={showPw ? "text" : "password"} autoComplete="new-password" value={form.password} onChange={set("password")} aria-invalid={!!errors.password} aria-describedby="pw-hint pw-err" />
                <button type="button" className="suffix" onClick={() => setShowPw((s) => !s)}>{showPw ? "Hide" : "Show"}</button>
              </Field>
              <div className="strength" data-s={strength} aria-hidden="true"><i /><i /><i /><i /></div>
              <Status />
              <div className="row-actions">
                <Back />
                <button type="button" className="btn btn-primary" onClick={next} disabled={busy !== null}>
                  {busy === "create" ? <><Spinner /><span>Creating your account...</span></> : "Create account"}
                </button>
              </div>
            </div>
          )}

          {step === 4 && (
            <div className="step active" data-step="4">
              <h1 tabIndex={-1}>Add a passkey.</h1>
              <p className="sub">Your account exists. One more tap makes sign-in instant on this device.</p>
              <div className="passkey-art">
                <svg viewBox="0 0 168 168" aria-hidden="true">
                  <g id="pk-ridges" ref={pkSvg} />
                  <circle cx="84" cy="84" r="80" fill="none" stroke={C.line} strokeDasharray="2 5" />
                </svg>
              </div>
              <ul className="passkey-list">
                <li><Check />Uses your fingerprint, face or device PIN. Nothing biometric leaves the device.</li>
                <li><Check />Bound to PalestrIX, so a look-alike site can&apos;t use it.</li>
              </ul>
              <Status />
              <button type="button" className="btn btn-primary btn-block" onClick={addPasskey} disabled={busy !== null || passkey}>
                {busy === "passkey" ? <><Spinner /><span>Waiting for your device...</span></> : passkey ? "Passkey saved" : "Create passkey"}
              </button>
              {!passkey && (
                <button type="button" className="skip" onClick={() => go(5)} disabled={busy !== null}>Skip for now, keep password only</button>
              )}
            </div>
          )}

          {step === 5 && (
            <div className="step active" data-step="5">
              <h1 tabIndex={-1}>Where do you want to start?</h1>
              <p className="sub">The Academy opens on this path. You can switch any time, and your teacher&apos;s courses show up on their own.</p>
              <div className="choices" role="radiogroup" aria-label="Starting path" onKeyDown={onRadioKey}>
                {PATHS.map((p, i) => (
                  <button key={p.key} type="button" role="radio" className="choice" aria-checked={chosen === i} tabIndex={chosen === i ? 0 : -1} onClick={() => setChosen(i)}>
                    <Glyph k={p.key} className="glyph" size={40} />
                    <span><b>{p.title}</b><small>{p.short} · {p.modules} modules</small></span>
                    <span className="radio" aria-hidden="true" />
                  </button>
                ))}
              </div>
              <div className="row-actions">
                <button type="button" className="btn btn-primary" onClick={finish}>Enter the range <Arrow /></button>
              </div>
            </div>
          )}
        </form>
      </div>
    </AuthShell>
  );
}

function Check() {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="#3fdc98" strokeWidth="1.8" aria-hidden="true"><path d="M2.5 7.5l3 3 6-6.5" /></svg>
  );
}
