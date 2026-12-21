"use client";

/*
 * Login gateway, live against POST /api/v1/auth/login and the WebAuthn
 * ceremony (lib/api/passkeys.ts). Passkey-first: the button runs
 * options -> navigator.credentials.get() -> verify and needs only the
 * email; the password form is the fallback, revealed on request. Full
 * states: inline validation, loading, and a contextual status (aria-live).
 */

import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { DEMO } from "@/lib/demo/api";
import { api, ApiError, writeToken } from "@/lib/api/client";
import { passkeyLogin } from "@/lib/api/passkeys";
import type { TokenOut } from "@/lib/api/types";
import { AuthShell, Field, Spinner } from "@/components/site/auth/auth-shell";
import { FingerprintArt } from "@/components/site/auth/fingerprint-art";
import { gsap, riseLines, useGSAP } from "@/components/site/gsap";

/* useSearchParams (the ?next= redirect) requires a Suspense boundary when prerendered. */
export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}

const EMAIL = /^\S+@\S+\.\S+$/;

function LoginForm() {
  const router = useRouter();
  const search = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [open, setOpen] = useState(false);
  const [errors, setErrors] = useState<{ email?: string; password?: string }>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [submitting, setSubmitting] = useState<"password" | "passkey" | null>(null);
  const scope = useRef<HTMLDivElement>(null);
  const fallback = useRef<HTMLDivElement>(null);
  const pwInput = useRef<HTMLInputElement>(null);

  /* LTI handoff (Phase 8): an LTI launch validated by the backend redirects
   * here with a ready session token — store it and continue, no ceremony. */
  const ltiToken = search.get("lti_token");
  useEffect(() => {
    if (!ltiToken) return;
    writeToken(ltiToken);
    const next = search.get("next");
    router.replace(next && next.startsWith("/") ? next : "/dashboard");
  }, [ltiToken, search, router]);

  useGSAP(() => {
    gsap.matchMedia().add("(prefers-reduced-motion: no-preference)", () => {
      const h = scope.current?.querySelector("h1");
      if (h) riseLines(h);
    });
  }, { scope });

  useGSAP(() => {
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    gsap.to(fallback.current, {
      height: open ? "auto" : 0, duration: reduced ? 0 : 0.5, ease: "expo.out",
      onComplete: () => { if (open) pwInput.current?.focus(); },
    });
  }, { dependencies: [open] });

  function shake(field: "email" | "password") {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const el = scope.current?.querySelector(`#${field === "email" ? "email" : "pw"}`)?.closest(".control");
    if (el) gsap.fromTo(el, { x: -6 }, { x: 0, duration: 0.5, ease: "elastic.out(1,0.35)" });
  }

  function finish(token: TokenOut) {
    writeToken(token.access_token);
    setDone(true);
    const next = search.get("next");
    setTimeout(() => router.replace(next && next.startsWith("/") ? next : "/dashboard"), 900);
  }

  function fail(err: unknown, fallbackMsg: string) {
    if (err instanceof ApiError && err.status === 401) setFailure("Those credentials didn't match. Check the email and try again.");
    else if (err instanceof ApiError) setFailure(err.message);
    else if (err instanceof Error && err.name === "NotAllowedError") setFailure("Passkey prompt was dismissed. Try again, or use your password.");
    else setFailure(fallbackMsg);
  }

  async function onPasskey() {
    setFailure(null);
    if (!EMAIL.test(email)) {
      setErrors({ email: "Enter your email first so we can find your passkeys." });
      shake("email");
      return;
    }
    setErrors({});
    setSubmitting("passkey");
    try {
      finish(await passkeyLogin(email));
    } catch (err) {
      fail(err, "Passkey sign-in failed. Use your password instead.");
      setOpen(true);
    } finally {
      setSubmitting(null);
    }
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setFailure(null);
    const next: typeof errors = {};
    if (!EMAIL.test(email)) next.email = "Enter the email on your enrollment record.";
    if (password.length === 0) next.password = "Enter your password, or use a passkey instead.";
    setErrors(next);
    if (next.email) shake("email");
    if (next.password) shake("password");
    if (Object.keys(next).length > 0) return;
    setSubmitting("password");
    try {
      finish(await api.post<TokenOut>("/api/v1/auth/login", { email, password }));
    } catch (err) {
      fail(err, "Sign-in failed. Try again in a moment.");
    } finally {
      setSubmitting(null);
    }
  }

  if (ltiToken) {
    return (
      <AuthShell art={<FingerprintArt state="success" />} caption={CAPTION} top={TOP}>
        <div role="status" aria-label="Signing you in from your LMS">
          <h1>One moment.</h1>
          <p className="sub">Signing you in from your learning platform...</p>
        </div>
      </AuthShell>
    );
  }

  return (
    <AuthShell art={<FingerprintArt state={done ? "success" : submitting === "passkey" ? "scanning" : "idle"} />} caption={CAPTION} top={TOP}>
      <div ref={scope}>
        <h1>Welcome back.</h1>
        <p className="sub">Sign in to reach your labs, your courses and the arena.</p>
        {DEMO && <p className="demo-note">Demo with sample data: any email and password sign you in.</p>}

        <form onSubmit={onSubmit} noValidate>
          <Field id="email" label="School email" hint="The address your institution registered for you." error={errors.email} valid={EMAIL.test(email)}>
            <input id="email" type="email" autoComplete="email webauthn" placeholder="you@hau.edu.ph" value={email}
              onChange={(e) => { setEmail(e.target.value); setErrors((x) => ({ ...x, email: undefined })); }}
              aria-invalid={!!errors.email} aria-describedby="email-hint email-err" />
          </Field>

          <button type="button" className="btn btn-primary btn-block" onClick={onPasskey} disabled={submitting !== null || done}>
            {submitting === "passkey" ? <><Spinner /><span>Waiting for your passkey...</span></> : <><PasskeyIcon /><span>Sign in with a passkey</span></>}
          </button>

          <div className="divider">or</div>
          <button type="button" className="fallback-toggle" aria-expanded={open} aria-controls="fallback" onClick={() => setOpen((o) => !o)}>
            Use your password instead
            <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M2.5 4.5L6 8l3.5-3.5" /></svg>
          </button>
          <div className="fallback" id="fallback" ref={fallback}>
            <Field id="pw" label="Password" error={errors.password}>
              <input id="pw" ref={pwInput} type={showPw ? "text" : "password"} autoComplete="current-password" value={password}
                onChange={(e) => { setPassword(e.target.value); setErrors((x) => ({ ...x, password: undefined })); }}
                aria-invalid={!!errors.password} aria-describedby="pw-err" tabIndex={open ? 0 : -1} />
              <button type="button" className="suffix" onClick={() => setShowPw((s) => !s)} tabIndex={open ? 0 : -1}>{showPw ? "Hide" : "Show"}</button>
            </Field>
            <button type="submit" className="btn btn-ghost btn-block" disabled={submitting !== null || done} tabIndex={open ? 0 : -1}>
              {submitting === "password" ? <><Spinner /><span>Signing in...</span></> : "Sign in with password"}
            </button>
          </div>

          <p className={`status${failure ? " bad" : done ? " good" : ""}`} aria-live="polite">
            {failure ?? (done ? "Signed in. Opening your dashboard..." : "")}
          </p>
        </form>

        <p className="alt">Signing in from Canvas? Open PalestrIX from your course and you&apos;ll land here signed in.</p>
      </div>
    </AuthShell>
  );
}

const CAPTION = { title: "Passkeys first.", body: "Your device proves it's you with a key that never leaves it. Nothing to phish, nothing to reuse, nothing to forget." };
const TOP = { prompt: "New to the range?", href: "/register", label: "Create account" };

function PasskeyIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
      <path d="M12 3a7 7 0 0 0-7 7v2M19 12v-2a7 7 0 0 0-11-5.7" />
      <path d="M8.5 21c.6-2 1-4.3 1-6.5V11a2.5 2.5 0 0 1 5 0v1.5" />
      <path d="M12 11v3.5c0 2.7-.6 5-1.6 7M15 15.5c0 2-.3 3.7-.9 5.2M5 15.5c.3 1.6.3 3 0 4.5" />
    </svg>
  );
}
