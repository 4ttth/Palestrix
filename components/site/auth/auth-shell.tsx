import Link from "next/link";
import { Brand } from "../brand";

/* Split auth screen: artwork left (a compact band on phones), the form right. */
export function AuthShell({ art, caption, top, children }: {
  art: React.ReactNode;
  caption: { title: string; body: string };
  top: { prompt: string; href: string; label: string };
  children: React.ReactNode;
}) {
  return (
    <>
      <aside className="auth-art" aria-hidden="true">
        <Brand />
        {art}
        <div className="art-caption"><b>{caption.title}</b><p>{caption.body}</p></div>
      </aside>
      <main className="auth-main">
        <div className="auth-top">
          <Brand mark={false} />
          <span>{top.prompt}</span>
          <Link className="btn btn-ghost btn-small" href={top.href}>{top.label}</Link>
        </div>
        <section className="auth-panel">{children}</section>
      </main>
    </>
  );
}

export function Field({ id, label, hint, error, valid, children }: {
  id: string; label: string; hint?: string; error?: string; valid?: boolean; children: React.ReactNode;
}) {
  return (
    <div className={`field${error ? " invalid" : ""}${valid && !error ? " valid" : ""}`}>
      <label htmlFor={id}>{label}</label>
      <div className="control">
        {children}
        <svg className="ok" viewBox="0 0 18 18" fill="none" stroke="#3fdc98" strokeWidth="2" aria-hidden="true"><path d="M4 9.5l3 3 7-7" /></svg>
      </div>
      {hint && <span className="hint" id={`${id}-hint`}>{hint}</span>}
      <span className="err" id={`${id}-err`} role="alert">{error}</span>
    </div>
  );
}

export function Spinner() {
  return <span className="spin" aria-hidden="true" />;
}
