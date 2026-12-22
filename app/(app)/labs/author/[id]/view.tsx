"use client";

/*
 * One authoring session (roadmap M9): Prepare -> Capture unsolved -> Solve ->
 * Capture solved -> Build the rubric -> Save. The VM's connection sits at the
 * top; the page posts a heartbeat every 5 minutes while it is visible so the
 * idle pass leaves the session alone.
 */

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowCounterClockwise, ArrowSquareOut, Camera, CaretDown, CaretRight, CheckCircle, Play, Trash } from "@phosphor-icons/react";
import { Topbar } from "@/components/shell/topbar";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { StateBadge } from "@/components/ui/state-badge";
import { LoadFailed, Loading } from "@/components/ui/async";
import { useToast } from "@/components/ui/toast";
import { ConnectHelp } from "@/components/lab/ConnectHelp";
import { api, ApiError } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import { cn } from "@/lib/utils";
import { STATE_BADGE } from "../view";
import type {
  AssignmentOut,
  AuthoringCandidate,
  AuthoringSaveIn,
  AuthoringSessionOut,
  CandidateContentOut,
  CourseOut,
  GradingSchemeOut,
  QuestionOut,
} from "@/lib/api/types";

const HEARTBEAT_MS = 5 * 60 * 1000;
const STEPS = ["Prepare", "Capture unsolved", "Solve", "Capture solved", "Build the rubric", "Save"];

const err = (e: unknown, f: string) => (e instanceof ApiError ? e.message : f);
type Path = `/api/v1/${string}`;

/** Split a command line into tokens, honouring double quotes ("Failed password"). */
function splitTokens(line: string): string[] {
  const out: string[] = [];
  const re = /"([^"]*)"|(\S+)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(line))) out.push(m[1] ?? m[2]!);
  return out;
}
const joinTokens = (argv: string[]) => argv.map((t) => (/\s/.test(t) ? `"${t}"` : t)).join(" ");
const slugify = (t: string) => t.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 48) || "lab";

export function AuthorSessionView({ sessionId }: { sessionId: string }) {
  const base = `/api/v1/authoring/sessions/${sessionId}` as Path;
  const session = useApi<AuthoringSessionOut>(base);
  const s = session.data;
  const refetch = session.refetch;

  // Follow the VM while it starts or a save runs.
  useEffect(() => {
    if (!s || !["provisioning", "saving"].includes(s.state)) return;
    const id = setInterval(() => void refetch(), 3000);
    return () => clearInterval(id);
  }, [s, refetch]);

  // Heartbeat while the tab is visible (decision D6).
  useEffect(() => {
    if (s?.state !== "active") return;
    const beat = () => {
      if (document.visibilityState === "visible") void api.post(`${base}/heartbeat` as Path).catch(() => {});
    };
    beat();
    const id = setInterval(beat, HEARTBEAT_MS);
    document.addEventListener("visibilitychange", beat);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", beat);
    };
  }, [s?.state, base]);

  const step = !s ? 0 : s.state === "saved" ? 6 : s.has_solved ? 4 : s.has_unsolved ? 2 : 0;

  return (
    <>
      <Topbar title={s?.title ?? "Lab authoring"} />
      <div className="mx-auto max-w-6xl space-y-6 p-4 sm:p-6">
        <Link href="/labs/author" className="text-[13px] text-muted hover:text-foreground">← All sessions</Link>
        {session.loading && !s && <Loading label="loading session" />}
        {session.error && <LoadFailed error={session.error} retry={refetch} />}
        {s && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-[28px] font-bold tracking-tight">{s.title}</h2>
              <Badge variant={STATE_BADGE[s.state].variant}>{STATE_BADGE[s.state].label}</Badge>
            </div>
            <ol className="flex flex-wrap gap-2" aria-label="Progress">
              {STEPS.map((t, i) => (
                <li
                  key={t}
                  aria-current={i === step ? "step" : undefined}
                  className={cn(
                    "flex items-center gap-2 rounded-full border px-3 py-1.5 text-[12px]",
                    i < step ? "border-running/40 text-running" : i === step ? "border-accent bg-accent-soft text-foreground" : "border-border text-faint"
                  )}
                >
                  {i < step ? <CheckCircle size={13} weight="fill" /> : <span className="font-mono">{i + 1}</span>}
                  {t}
                </li>
              ))}
            </ol>
            <MachinePanel s={s} base={base} onChanged={() => void refetch()} />
            <CapturePanel s={s} base={base} onChanged={() => void refetch()} />
            {s.has_solved && s.state !== "saved" && <RubricBuilder s={s} base={base} onSaved={() => void refetch()} />}
            {s.state === "saved" && s.scheme_id && s.lab_template_id && <AfterSave s={s} base={base} onChanged={() => void refetch()} />}
          </>
        )}
      </div>
    </>
  );
}

function MachinePanel({ s, base, onChanged }: { s: AuthoringSessionOut; base: Path; onChanged: () => void }) {
  const toast = useToast();
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const inst = s.instance;
  const running = inst?.state === "running";
  const endpoint = running && inst?.host ? (inst.access_mode === "gui" ? `${inst.proto}://${inst.host}:${inst.port}` : `ssh student@${inst.host} -p ${inst.port}`) : null;

  async function act(name: string, fn: () => Promise<unknown>, after?: () => void) {
    setBusy(name);
    try {
      await fn();
      after ? after() : onChanged();
    } catch (e) {
      toast.error(`Could not ${name}`, err(e, "Try again."));
    } finally {
      setBusy(null);
    }
  }
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
        <div>
          <CardTitle>The authoring VM</CardTitle>
          <CardDescription>No time limit. After 12 hours with no activity it is snapshotted and shut down; files are kept, running programs are not.</CardDescription>
        </div>
        <div className="flex gap-2">
          {(s.state === "idle_stopped" || s.state === "saved") && (
            <Button size="sm" onClick={() => act("start the VM", () => api.post(`${base}/resume` as Path))} loading={busy === "start the VM"} loadingLabel="Starting">
              <Play size={14} weight="fill" /> {s.state === "saved" ? "Reopen to revise" : "Resume"}
            </Button>
          )}
          <Button
            size="sm"
            variant="ghost"
            disabled={s.state === "saving"}
            onClick={() => {
              if (window.confirm("Delete this session and destroy its VM? Saved lab templates are kept.")) void act("delete the session", () => api.del(base), () => router.push("/labs/author"));
            }}
          >
            <Trash size={14} /> Delete
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          {inst ? <StateBadge state={inst.state} /> : <Badge variant="neutral">no VM</Badge>}
          <span className="font-mono text-xs text-muted">{inst?.id}</span>
        </div>
        <div className="flex flex-wrap items-center gap-3 rounded-(--radius-input) border border-border bg-surface-2 px-3.5 py-2.5">
          <code className="min-w-0 flex-1 truncate font-mono text-[13px]">
            {endpoint ?? (s.state === "provisioning" ? "Starting the VM…" : "The VM is not running.")}
          </code>
          <ConnectHelp endpoint={endpoint} />
          {inst && (
            <Link href={`/labs/${inst.id}`} className="inline-flex items-center gap-1 text-[13px] text-accent hover:underline">
              Logs <ArrowSquareOut size={13} />
            </Link>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function CapturePanel({ s, base, onChanged }: { s: AuthoringSessionOut; base: Path; onChanged: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const active = s.state === "active";
  async function run(label: string, path: string, confirmText?: string) {
    if (confirmText && !window.confirm(confirmText)) return;
    setBusy(label);
    try {
      await api.post(`${base}/${path}` as Path);
      toast.success(label === "reset" ? "Back at the unsolved snapshot" : "Captured");
      onChanged();
    } catch (e) {
      toast.error("That didn't work", err(e, "Try again."));
    } finally {
      setBusy(null);
    }
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><Camera size={17} /> Captures</CardTitle>
        <CardDescription>
          {!s.has_unsolved
            ? "Set the lab up the way students should find it, then capture it."
            : !s.has_solved
              ? "Now solve the lab in the VM, exactly as a student should. Then capture the solved state."
              : "Both captures are in. Build the rubric below, or redo the solve from the unsolved snapshot."}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2">
        <Button
          variant={s.has_unsolved ? "secondary" : "primary"}
          disabled={!active || busy !== null}
          loading={busy === "unsolved"}
          loadingLabel="Capturing"
          onClick={() => run("unsolved", "capture/unsolved", s.has_unsolved ? "Retake the unsolved capture? The solved capture and the rubric candidates are cleared." : undefined)}
        >
          {s.has_unsolved ? "Retake unsolved" : "Capture unsolved"}
        </Button>
        <Button
          variant={s.has_unsolved && !s.has_solved ? "primary" : "secondary"}
          disabled={!active || !s.has_unsolved || busy !== null}
          loading={busy === "solved"}
          loadingLabel="Capturing"
          onClick={() => run("solved", "capture/solved")}
        >
          {s.has_solved ? "Retake solved" : "Capture solved"}
        </Button>
        <Button
          variant="ghost"
          disabled={!active || !s.has_unsolved || busy !== null}
          loading={busy === "reset"}
          loadingLabel="Rolling back"
          onClick={() => run("reset", "reset-to-unsolved", "Roll the VM back to the unsolved snapshot? Everything since is discarded.")}
        >
          <ArrowCounterClockwise size={14} /> Redo from unsolved
        </Button>
      </CardContent>
    </Card>
  );
}

type Pick = { on: boolean; weight: string; argv: string; match: "subset" | "exact" };

function RubricBuilder({ s, base, onSaved }: { s: AuthoringSessionOut; base: Path; onSaved: () => void }) {
  const cands = useApi<AuthoringCandidate[]>(`${base}/candidates` as Path);
  const toast = useToast();
  const [picks, setPicks] = useState<Record<string, Pick>>({});
  const [open, setOpen] = useState<string | null>(null);
  const [form, setForm] = useState({ title: s.title, name: slugify(s.title), cpu: 1, ram_gb: 1, ttl: 90, ttlMax: 240 });
  const [busy, setBusy] = useState(false);

  const pick = useCallback(
    (c: AuthoringCandidate): Pick => picks[c.id] ?? { on: false, weight: "", argv: c.kind === "command" ? joinTokens(c.argv) : "", match: "subset" },
    [picks]
  );
  const total = useMemo(
    () => (cands.data ?? []).reduce((t, c) => t + (pick(c).on ? Number(pick(c).weight) || 0 : 0), 0),
    [cands.data, pick]
  );
  const set = (c: AuthoringCandidate, change: Partial<Pick>) => setPicks((p) => ({ ...p, [c.id]: { ...pick(c), ...change } }));
  const chosen = (cands.data ?? []).filter((c) => pick(c).on);
  const valid = chosen.length > 0 && total > 0 && total <= 100 && chosen.every((c) => Number(pick(c).weight) >= 1);

  async function save() {
    const body: AuthoringSaveIn = {
      title: form.title.trim(),
      name: form.name,
      cpu: form.cpu,
      ram_gb: form.ram_gb,
      ttl_minutes_default: form.ttl,
      ttl_minutes_max: form.ttlMax,
      selected: chosen.map((c) => {
        const p = pick(c);
        return c.kind === "command"
          ? { candidate_id: c.id, weight_percent: Number(p.weight), argv: splitTokens(p.argv), match: p.match }
          : { candidate_id: c.id, weight_percent: Number(p.weight) };
      }),
    };
    setBusy(true);
    try {
      await api.post(`${base}/save` as Path, body);
      toast.success("Saving", "Building the student template; this can take a few minutes.");
      onSaved();
    } catch (e) {
      toast.error("Could not save", err(e, "Try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3">
        <div>
          <CardTitle>Build the rubric</CardTitle>
          <CardDescription>Everything your solve introduced. Nothing is ticked by default: tick what counts and give it a percentage.</CardDescription>
        </div>
        <div className="text-right">
          <span className={cn("rounded-full px-3 py-1 font-mono text-sm tabular-nums", total > 100 ? "bg-expired-soft text-expired" : "bg-accent-soft text-foreground")}>{total}%</span>
          <p className="mt-1 text-[12px] text-muted">{total <= 100 ? `${100 - total}% left for quiz questions` : "over 100%"}</p>
        </div>
      </CardHeader>
      <CardContent className="space-y-5">
        {cands.loading && !cands.data && <Loading label="loading candidates" />}
        {cands.error && <LoadFailed error={cands.error} retry={cands.refetch} />}
        {cands.data && cands.data.length === 0 && <p className="text-[13px] text-muted">The solve changed nothing outside the noise list. Redo it from unsolved.</p>}
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-[12px] text-muted">
                <th className="w-10 py-2 font-medium"><span className="sr-only">Use</span></th>
                <th className="py-2 font-medium">Rubric item</th>
                <th className="w-24 py-2 text-right font-medium">%</th>
              </tr>
            </thead>
            <tbody>
              {(cands.data ?? []).map((c) => {
                const p = pick(c);
                return (
                  <tr key={c.id} className={cn("border-b border-border align-top", p.on && "bg-accent-soft/30")}>
                    <td className="py-2.5">
                      <input type="checkbox" className="mt-1 accent-[var(--accent)]" aria-label="Use this item" checked={p.on} onChange={(e) => set(c, { on: e.target.checked })} />
                    </td>
                    <td className="py-2.5 pr-3">
                      {c.kind === "file" ? (
                        <FileRow c={c} base={base} open={open === c.id} onToggle={() => setOpen(open === c.id ? null : c.id)} />
                      ) : (
                        <div className="space-y-2">
                          <p className="font-mono text-[13px]">{joinTokens(c.argv)}</p>
                          {p.on && (
                            <div className="flex flex-wrap items-center gap-2">
                              <Input aria-label="Tokens to require" value={p.argv} onChange={(e) => set(c, { argv: e.target.value })} className="h-8 min-w-[16rem] flex-1 font-mono text-[12px]" />
                              <select
                                aria-label="Match mode"
                                value={p.match}
                                onChange={(e) => set(c, { match: e.target.value as Pick["match"] })}
                                className="h-8 rounded-(--radius-input) border border-border-strong bg-surface px-2 text-[12px]"
                              >
                                <option value="subset">these tokens, in order (extra flags OK)</option>
                                <option value="exact">exactly this command</option>
                              </select>
                            </div>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 text-right">
                      <Input
                        aria-label="Weight in percent"
                        type="number"
                        min={1}
                        max={100}
                        disabled={!p.on}
                        value={p.weight}
                        onChange={(e) => set(c, { weight: e.target.value })}
                        className="ml-auto h-8 w-20 text-right font-mono"
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="grid gap-3 border-t border-border pt-4 sm:grid-cols-2 lg:grid-cols-6">
          <div className="grid gap-1.5 lg:col-span-2">
            <Label htmlFor="lab-title">Lab title</Label>
            <Input id="lab-title" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          </div>
          <div className="grid gap-1.5 lg:col-span-2">
            <Label htmlFor="lab-name">Template name</Label>
            <Input id="lab-name" value={form.name} onChange={(e) => setForm({ ...form, name: slugify(e.target.value) })} className="font-mono" />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="lab-cpu">vCPU / RAM GB</Label>
            <div className="flex gap-2">
              <Input id="lab-cpu" type="number" min={1} max={16} value={form.cpu} onChange={(e) => setForm({ ...form, cpu: Number(e.target.value) })} className="font-mono" />
              <Input aria-label="RAM in GB" type="number" min={1} max={64} value={form.ram_gb} onChange={(e) => setForm({ ...form, ram_gb: Number(e.target.value) })} className="font-mono" />
            </div>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="lab-ttl">TTL min (default / max)</Label>
            <div className="flex gap-2">
              <Input id="lab-ttl" type="number" min={15} value={form.ttl} onChange={(e) => setForm({ ...form, ttl: Number(e.target.value) })} className="font-mono" />
              <Input aria-label="Maximum TTL in minutes" type="number" min={15} value={form.ttlMax} onChange={(e) => setForm({ ...form, ttlMax: Number(e.target.value) })} className="font-mono" />
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={save} loading={busy || s.state === "saving"} loadingLabel="Saving" disabled={!valid || !form.title.trim() || form.name.length < 3}>
            {s.state === "saving" ? "Building the student VM. This takes a minute or two" : "Save lab"}
          </Button>
          <p className="text-[12px] text-muted">
            Students get the unsolved state, sealed: your commands and shell history are wiped and the student account has no sudo.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}

function FileRow({ c, base, open, onToggle }: { c: Extract<AuthoringCandidate, { kind: "file" }>; base: Path; open: boolean; onToggle: () => void }) {
  const content = useApi<CandidateContentOut>(open ? (`${base}/candidates/${c.id}/content` as Path) : null);
  const label = { added: "added", changed: "changed", deleted: "deleted" }[c.change];
  return (
    <div className="space-y-2">
      <button type="button" onClick={onToggle} className="flex items-center gap-2 text-left" aria-expanded={open}>
        {open ? <CaretDown size={13} /> : <CaretRight size={13} />}
        <span className="font-mono text-[13px]">{c.path}</span>
        <Badge variant={c.change === "deleted" ? "expired" : c.change === "added" ? "running" : "provisioning"}>{label}</Badge>
      </button>
      {open && (
        <div className="rounded-(--radius-input) border border-border bg-surface-2 p-3">
          {content.loading && <Loading label="reading the file" />}
          {content.error && <LoadFailed error={content.error} retry={content.refetch} />}
          {content.data &&
            (content.data.text != null ? (
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap font-mono text-[12px]">{content.data.text}</pre>
            ) : (
              <p className="font-mono text-[12px] text-muted">
                {content.data.note ?? (content.data.binary ? "binary" : "too large to preview")}, {content.data.size ?? "?"} bytes
                {content.data.sha256 ? `, sha256 ${content.data.sha256.slice(0, 16)}…` : ""}
              </p>
            ))}
        </div>
      )}
    </div>
  );
}

function AfterSave({ s, base, onChanged }: { s: AuthoringSessionOut; base: Path; onChanged: () => void }) {
  const scheme = useApi<GradingSchemeOut>(`/api/v1/grading/schemes/${s.scheme_id}` as Path);
  const courses = useApi<CourseOut[]>("/api/v1/courses");
  const toast = useToast();
  const router = useRouter();
  const [courseId, setCourseId] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const target = scheme.data?.target_percent ?? 100;

  async function publish() {
    setBusy("publish");
    try {
      await api.post(`/api/v1/grading/schemes/${s.scheme_id}/publish` as Path);
      toast.success("Rubric published", "Students' labs are graded against it from now on.");
      void scheme.refetch();
      onChanged();
    } catch (e) {
      toast.error("Could not publish", err(e, "Try again."));
    } finally {
      setBusy(null);
    }
  }

  async function useInAssignment() {
    const course = (courses.data ?? []).find((c) => c.id === courseId);
    if (!course) return;
    setBusy("assign");
    try {
      const a = await api.post<AssignmentOut>(`/api/v1/courses/${course.id}/assignments`, { title: s.title, kind: "lab", lab_template_id: s.lab_template_id });
      const questions: Partial<QuestionOut>[] = [{ kind: "lab", lab_template_id: s.lab_template_id, weight_percent: target, graded: true, prompt_md: "" }];
      if (target < 100) questions.push({ kind: "text", weight_percent: 100 - target, graded: true, prompt_md: "Quiz: replace this with your questions." });
      await api.put(`/api/v1/courses/${course.id}/assignments/${a.id}/questions`, { questions });
      router.push(`/courses/${course.id}/assignments/${a.id}?edit=1`);
    } catch (e) {
      toast.error("Could not create the assignment", err(e, "Try again."));
      setBusy(null);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><CheckCircle size={17} weight="fill" className="text-running" /> Lab saved</CardTitle>
        <CardDescription>
          The student template is built and the rubric totals {target}%.{" "}
          {scheme.data?.status === "published" ? "The rubric is published." : "Publish the rubric to turn grading on."}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {scheme.data?.status !== "published" && (
          <Button onClick={publish} loading={busy === "publish"} loadingLabel="Publishing">Publish rubric</Button>
        )}
        <div className="flex flex-wrap items-end gap-3 border-t border-border pt-4">
          <div className="grid min-w-[14rem] gap-1.5">
            <Label htmlFor="course">Use in an assignment</Label>
            <select id="course" value={courseId} onChange={(e) => setCourseId(e.target.value)} className="h-10 rounded-(--radius-input) border border-border-strong bg-surface px-3 text-sm">
              <option value="">Choose a course…</option>
              {(courses.data ?? []).map((c) => <option key={c.id} value={c.id}>{c.code} · {c.title}</option>)}
            </select>
          </div>
          <Button variant="secondary" disabled={!courseId} onClick={useInAssignment} loading={busy === "assign"} loadingLabel="Creating">
            Create the assignment
          </Button>
          <p className="w-full text-[12px] text-muted">
            It gets a lab question worth {target}%{target < 100 ? ` and a ${100 - target}% placeholder for your quiz questions` : ""}, then opens in the editor.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}
