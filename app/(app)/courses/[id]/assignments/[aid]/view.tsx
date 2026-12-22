"use client";

/*
 * The assignment as a page (roadmap M3). One screen for the student: the
 * teacher's content, every attachment, the questions with their draft
 * answers, an inline lab launch, then Turn in. The teacher sees the same
 * page with the answer keys, a submissions panel for per-answer grading, and
 * an Edit mode for content, attachments and questions.
 *
 * Content is Markdown end to end (rendered by components/ui/markdown.tsx, so
 * no raw HTML reaches the DOM). The editor is a textarea with a formatting
 * toolbar and a live preview, the lighter of the two editors roadmap D8
 * allows; it adds no dependency to the bundle.
 */

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  ArrowSquareOut,
  CheckCircle,
  DownloadSimple,
  FileArrowUp,
  Flask,
  ListChecks,
  PencilSimple,
  Plus,
  TextAa,
  Trash,
  UploadSimple,
} from "@phosphor-icons/react";
import { Topbar } from "@/components/shell/topbar";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Markdown } from "@/components/ui/markdown";
import { StateBadge } from "@/components/ui/state-badge";
import { Empty, LoadFailed, Loading } from "@/components/ui/async";
import { useToast } from "@/components/ui/toast";
import { Countdown } from "@/components/lab/Countdown";
import { ConnectHelp } from "@/components/lab/ConnectHelp";
import { GradingCard } from "@/components/lab/GradingCard";
import { API_ORIGIN, api, ApiError, readToken } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import { useSession } from "@/lib/api/session";
import { DEMO } from "@/lib/demo/api";
import { labEndpoint } from "@/lib/endpoint";
import { cn } from "@/lib/utils";
import type {
  AnswerOut,
  AssignmentPageOut,
  AttachmentOut,
  GradebookRowOut,
  InstanceOut,
  LabTemplateOut,
  QuestionIn,
  QuestionKind,
  QuestionOut,
  SubmissionDetailOut,
} from "@/lib/api/types";

/** Matches the API's default PALESTRIX_COURSE_FILE_MAX_MB; the server enforces the real cap. */
const MAX_FILE_MB = 200;
const KIND_LABEL: Record<QuestionKind, string> = { text: "Written answer", file: "File upload", lab: "Live lab", choice: "Multiple choice" };

function fmtSize(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

function errText(err: unknown, fallback: string) {
  return err instanceof ApiError ? err.message : fallback;
}

/** Downloads carry the bearer token, so they go through fetch -> blob, not a plain link. */
async function download(path: string, filename: string) {
  if (DEMO) throw new ApiError(400, "Files aren't downloadable in this demo.");
  const resp = await fetch(`${API_ORIGIN}${path}`, { headers: { Authorization: `Bearer ${readToken() ?? ""}` } });
  if (!resp.ok) throw new ApiError(resp.status, resp.status === 404 ? "That file is no longer available." : "Download failed.");
  const url = URL.createObjectURL(await resp.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function tooBig(files: File[]) {
  return files.find((f) => f.size > MAX_FILE_MB * 1024 * 1024);
}

// =============================================================================

export function AssignmentView({ courseId, assignmentId }: { courseId: string; assignmentId: string }) {
  const { user } = useSession();
  const isStudent = user.role === "student";
  const base = `/api/v1/courses/${courseId}/assignments/${assignmentId}` as const;
  const page = useApi<AssignmentPageOut>(base);
  const [editing, setEditing] = useState(false);
  // ?edit=1 opens straight into the editor (e.g. from lab authoring's "use in an assignment").
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("edit") === "1") setEditing(true);
  }, []);

  const title = page.data?.assignment.title ?? "Assignment";
  return (
    <>
      <Topbar title={title} />
      <div className="mx-auto max-w-5xl space-y-6 p-4 sm:p-6">
        <Link href="/courses" className="inline-flex items-center gap-1.5 text-[13px] text-muted hover:text-foreground">
          <ArrowLeft size={14} /> Courses
        </Link>
        {page.loading && !page.data && <Loading label="loading assignment" />}
        {page.error && <LoadFailed error={page.error} retry={page.refetch} />}
        {page.data && (
          <>
            <Header page={page.data} isStudent={isStudent} editing={editing} onToggleEdit={() => setEditing((e) => !e)} />
            {editing && !isStudent ? (
              <TeacherEditor base={base} page={page.data} onSaved={() => void page.refetch()} onDone={() => setEditing(false)} />
            ) : (
              <>
                <ContentAndFiles page={page.data} isStudent={isStudent} />
                {isStudent ? (
                  <StudentQuestions base={base} page={page.data} onChanged={() => void page.refetch()} />
                ) : (
                  <>
                    <TeacherQuestions page={page.data} />
                    <SubmissionsPanel base={base} page={page.data} />
                  </>
                )}
              </>
            )}
          </>
        )}
      </div>
    </>
  );
}

function Header({ page, isStudent, editing, onToggleEdit }: { page: AssignmentPageOut; isStudent: boolean; editing: boolean; onToggleEdit: () => void }) {
  const a = page.assignment;
  const sub = page.submission;
  const graded = page.questions.filter((q) => q.graded);
  return (
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <h2 className="text-[28px] font-bold leading-tight tracking-tight">{a.title}</h2>
        <p className="mt-2 flex flex-wrap items-center gap-2 text-[13px] text-muted">
          <Badge variant={a.status === "open" ? "accent" : "neutral"}>{a.status}</Badge>
          {a.due_at && (
            <span>
              Due <span className="font-mono text-foreground">{new Date(a.due_at).toLocaleString()}</span>
            </span>
          )}
          <span>
            {page.questions.length} question{page.questions.length === 1 ? "" : "s"}
            {graded.length !== page.questions.length && `, ${graded.length} graded`}
          </span>
        </p>
      </div>
      {isStudent && sub && (
        <div className="text-right">
          <p className="text-[12px] text-muted">{sub.status === "draft" ? "Draft saved" : "Turned in"}</p>
          <p className="font-mono text-2xl font-semibold tabular-nums">
            {sub.grade !== null ? `${sub.grade}%` : sub.provisional !== null && sub.status === "submitted" ? `${sub.provisional}% so far` : "—"}
          </p>
        </div>
      )}
      {!isStudent && (
        <Button variant={editing ? "secondary" : "primary"} size="sm" onClick={onToggleEdit}>
          <PencilSimple size={15} /> {editing ? "Back to page" : "Edit page"}
        </Button>
      )}
    </div>
  );
}

function ContentAndFiles({ page, isStudent }: { page: AssignmentPageOut; isStudent: boolean }) {
  const toast = useToast();
  if (!page.body_md.trim() && page.attachments.length === 0) {
    return isStudent ? null : (
      <Empty title="No content yet" hint="Use Edit page to add instructions and files for your students." />
    );
  }
  return (
    <Card>
      <CardContent className="space-y-5 pt-5">
        {page.body_md.trim() && (
          <div className="max-w-[72ch] text-[15px] leading-relaxed">
            <Markdown source={page.body_md} />
          </div>
        )}
        {page.attachments.length > 0 && (
          <div>
            <p className="mb-2 font-mono text-[11px] uppercase tracking-wider text-faint">Files</p>
            <ul className="divide-y divide-border rounded-(--radius-input) border border-border">
              {page.attachments.map((f) => (
                <li key={f.id} className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-sm">
                  <span className="min-w-0 truncate">{f.filename}</span>
                  <span className="flex shrink-0 items-center gap-3">
                    <span className="font-mono text-xs text-muted">{fmtSize(f.size)}</span>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => download(f.download_path, f.filename).catch((e) => toast.error("Download failed", errText(e, "Try again.")))}
                    >
                      <DownloadSimple size={15} /> Download
                    </Button>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// -- student ------------------------------------------------------------------

function StudentQuestions({ base, page, onChanged }: { base: string; page: AssignmentPageOut; onChanged: () => void }) {
  const toast = useToast();
  const sub = page.submission;
  const locked = (sub && sub.status !== "draft") || page.assignment.status !== "open";
  const answers = useMemo(() => new Map((sub?.answers ?? []).map((a) => [a.question_id, a])), [sub]);
  const [turning, setTurning] = useState(false);

  async function turnIn() {
    setTurning(true);
    try {
      const out = await api.post<SubmissionDetailOut>(`${base}/submission/turn-in` as `/api/v1/${string}`);
      toast.success("Turned in", out.grade !== null ? `Scored ${out.grade}%.` : "Your teacher grades the written parts next.");
      onChanged();
    } catch (err) {
      toast.error("Could not turn in", errText(err, "Try again."));
    } finally {
      setTurning(false);
    }
  }

  return (
    <div className="space-y-4">
      {page.questions.map((q, i) => (
        <QuestionCard key={q.id} index={i} q={q} answer={answers.get(q.id) ?? null} locked={!!locked} base={base} instance={page.labs[q.id] ?? null} onChanged={onChanged} />
      ))}
      <Card>
        <CardContent className="flex flex-wrap items-center justify-between gap-4 pt-5">
          <p className="text-[13px] text-muted">
            {page.assignment.status !== "open"
              ? `This assignment is ${page.assignment.status}.`
              : sub?.status === "submitted"
                ? `Turned in${sub.turned_in_at ? ` ${new Date(sub.turned_in_at).toLocaleString()}` : ""}. Answers are locked.`
                : "Answers save as you go. Turning in locks them and scores what can be scored right away."}
          </p>
          {!locked && (
            <Button onClick={turnIn} loading={turning} loadingLabel="Turning in">
              <CheckCircle size={16} weight="bold" /> Turn in
            </Button>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function QuestionShell({ index, q, answer, children }: { index: number; q: QuestionOut; answer: AnswerOut | null; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="font-mono text-[11px] uppercase tracking-wider text-faint">
            Question {index + 1} · {KIND_LABEL[q.kind]}
          </p>
          {q.prompt_md.trim() && (
            <div className="mt-2 text-[15px] leading-relaxed">
              <Markdown source={q.prompt_md} />
            </div>
          )}
        </div>
        <span className="shrink-0 text-right">
          {q.graded ? (
            <Badge variant={answer?.awarded_percent != null ? "running" : "neutral"} className="font-mono">
              {answer?.awarded_percent != null ? `${answer.awarded_percent}/${q.weight_percent}` : `${q.weight_percent} pts`}
            </Badge>
          ) : (
            <Badge variant="neutral">ungraded</Badge>
          )}
        </span>
      </CardHeader>
      <CardContent className="space-y-3">
        {children}
        {answer?.feedback && (
          <div className="rounded-(--radius-input) border border-border bg-surface-2 px-3.5 py-2.5 text-[13px]">
            <p className="mb-1 font-mono text-[11px] uppercase tracking-wider text-faint">Teacher feedback</p>
            <Markdown source={answer.feedback} />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function QuestionCard(props: { index: number; q: QuestionOut; answer: AnswerOut | null; locked: boolean; base: string; instance: InstanceOut | null; onChanged: () => void }) {
  const { q } = props;
  return (
    <QuestionShell index={props.index} q={q} answer={props.answer}>
      {q.kind === "text" && <TextAnswer {...props} />}
      {q.kind === "choice" && <ChoiceAnswer {...props} />}
      {q.kind === "file" && <FileAnswer {...props} />}
      {q.kind === "lab" && <LabAnswer {...props} />}
    </QuestionShell>
  );
}

type AnswerProps = { q: QuestionOut; answer: AnswerOut | null; locked: boolean; base: string; instance: InstanceOut | null; onChanged: () => void };

function useSaver(base: string, q: QuestionOut, onChanged: () => void) {
  const toast = useToast();
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  async function save(body: { text?: string; choice_ids?: string[] }) {
    setState("saving");
    try {
      await api.put(`${base}/submission/answers/${q.id}` as `/api/v1/${string}`, body);
      setState("saved");
      onChanged();
    } catch (err) {
      setState("idle");
      toast.error("Answer not saved", errText(err, "Try again."));
    }
  }
  return { state, save };
}

function SaveState({ state }: { state: "idle" | "saving" | "saved" }) {
  if (state === "idle") return null;
  return <span className="text-[12px] text-muted" aria-live="polite">{state === "saving" ? "Saving..." : "Saved"}</span>;
}

function TextAnswer({ q, answer, locked, base, onChanged }: AnswerProps) {
  const [text, setText] = useState(answer?.text ?? "");
  const { state, save } = useSaver(base, q, onChanged);
  const dirty = text !== (answer?.text ?? "");
  return (
    <div className="space-y-2">
      <textarea
        aria-label="Your answer"
        value={text}
        disabled={locked}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => dirty && !locked && save({ text })}
        rows={6}
        className="w-full rounded-(--radius-input) border border-border-strong bg-surface px-3.5 py-3 text-sm leading-relaxed text-foreground placeholder:text-faint hover:border-faint focus-visible:border-accent focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-accent/20 disabled:opacity-70"
        placeholder="Write your answer. It saves when you click away."
      />
      <div className="flex items-center gap-3">
        {!locked && (
          <Button size="sm" variant="secondary" disabled={!dirty} onClick={() => save({ text })}>
            Save answer
          </Button>
        )}
        <SaveState state={state} />
      </div>
    </div>
  );
}

function ChoiceAnswer({ q, answer, locked, base, onChanged }: AnswerProps) {
  const picked = new Set(answer?.choice_ids ?? []);
  const { state, save } = useSaver(base, q, onChanged);
  function toggle(id: string) {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    void save({ choice_ids: q.choices.map((c) => c.id).filter((c) => next.has(c)) });
  }
  return (
    <fieldset className="space-y-2" disabled={locked}>
      <legend className="sr-only">Choices</legend>
      <p className="text-[12px] text-muted">Select every answer that applies.</p>
      {q.choices.map((c) => (
        <label
          key={c.id}
          className={cn(
            "flex cursor-pointer items-start gap-3 rounded-(--radius-input) border px-3.5 py-2.5 text-sm transition-colors",
            picked.has(c.id) ? "border-accent/60 bg-accent-soft/50" : "border-border hover:bg-surface-2",
            locked && "cursor-default"
          )}
        >
          <input type="checkbox" className="mt-0.5 accent-[var(--accent)]" checked={picked.has(c.id)} onChange={() => toggle(c.id)} />
          <span>{c.label}</span>
        </label>
      ))}
      <SaveState state={state} />
    </fieldset>
  );
}

function FileAnswer({ q, answer, locked, base, onChanged }: AnswerProps) {
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  async function upload(file: File) {
    if (tooBig([file])) {
      toast.error("File too large", `Files can be up to ${MAX_FILE_MB} MB.`);
      return;
    }
    const form = new FormData();
    form.append("file", file);
    setBusy(true);
    try {
      await api.putForm(`${base}/submission/answers/${q.id}/file` as `/api/v1/${string}`, form);
      toast.success("File uploaded", file.name);
      onChanged();
    } catch (err) {
      toast.error("Upload failed", errText(err, "Try again."));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-3">
      {answer?.filename ? (
        <span className="inline-flex items-center gap-2 text-sm">
          <FileArrowUp size={16} className="text-running" /> {answer.filename}
        </span>
      ) : (
        <span className="text-[13px] text-muted">No file yet. Up to {MAX_FILE_MB} MB.</span>
      )}
      {!locked && (
        <>
          <input ref={input} type="file" className="sr-only" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} aria-label="Choose a file to upload" />
          <Button size="sm" variant="secondary" loading={busy} loadingLabel="Uploading" onClick={() => input.current?.click()}>
            <UploadSimple size={15} /> {answer?.filename ? "Replace file" : "Upload file"}
          </Button>
        </>
      )}
    </div>
  );
}

function LabAnswer({ q, answer, locked, instance, onChanged }: AnswerProps) {
  const toast = useToast();
  const [launching, setLaunching] = useState(false);
  async function launch() {
    if (!q.lab_template_id) return;
    setLaunching(true);
    try {
      await api.post<InstanceOut>("/api/v1/instances", { template_id: q.lab_template_id });
      toast.success("Lab launching", "The address appears here when it is ready.");
      onChanged();
    } catch (err) {
      toast.error("Could not launch the lab", errText(err, "Launch failed."));
    } finally {
      setLaunching(false);
    }
  }
  // While a lab provisions, poll the page so the address appears on its own.
  useEffect(() => {
    if (!instance || !["requested", "provisioning"].includes(instance.state)) return;
    const id = setInterval(onChanged, 4000);
    return () => clearInterval(id);
  }, [instance, onChanged]);

  if (!instance) {
    return (
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-[13px] text-muted">
          {answer?.awarded_percent != null
            ? "Graded from your last run of this lab."
            : "Launch the lab here. Your work is checked when you hand it in, stop it, or it times out."}
        </p>
        {!locked && (
          <Button size="sm" onClick={launch} loading={launching} loadingLabel="Launching">
            <Flask size={15} weight="bold" /> Launch lab
          </Button>
        )}
      </div>
    );
  }
  const running = instance.state === "running";
  const endpoint = labEndpoint(instance);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="flex items-center gap-3">
          <StateBadge state={instance.state} />
          <span className="font-mono text-xs text-muted">{instance.id}</span>
        </span>
        {instance.expires_at && (
          <span className="text-[12px] text-muted">
            TTL <Countdown until={instance.expires_at} className="text-sm" />
          </span>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-3 rounded-(--radius-input) border border-border bg-surface-2 px-3.5 py-2.5">
        <code className="min-w-0 flex-1 truncate font-mono text-[13px]">{endpoint?.text ?? "The connection appears once provisioning finishes."}</code>
        {endpoint?.href && (
          <a href={endpoint.href} target="_blank" rel="noreferrer noopener" className="text-[13px] text-accent hover:underline">
            Open lab
          </a>
        )}
        <ConnectHelp endpoint={endpoint} />
        <Link href={`/labs/${instance.id}`} className="inline-flex items-center gap-1 text-[13px] text-accent hover:underline">
          Full lab view <ArrowSquareOut size={13} />
        </Link>
      </div>
      {running && <GradingCard instanceId={instance.id} running={running} />}
    </div>
  );
}

// -- teacher: read view -------------------------------------------------------

function TeacherQuestions({ page }: { page: AssignmentPageOut }) {
  const templates = useApi<LabTemplateOut[]>(page.questions.some((q) => q.kind === "lab") ? "/api/v1/labs/templates" : null);
  const titleOf = (id: string | null) => templates.data?.find((t) => t.id === id)?.title ?? id ?? "no lab chosen";
  return (
    <div className="space-y-4">
      {page.questions.map((q, i) => (
        <QuestionShell key={q.id} index={i} q={q} answer={null}>
          {q.kind === "choice" && (
            <ul className="space-y-1.5 text-sm">
              {q.choices.map((c) => (
                <li key={c.id} className="flex items-center gap-2">
                  {q.correct?.includes(c.id) ? <CheckCircle size={15} weight="fill" className="text-running" /> : <span className="inline-block size-[15px]" />}
                  {c.label}
                </li>
              ))}
            </ul>
          )}
          {q.kind === "lab" && (
            <p className="flex items-center gap-2 text-sm text-muted">
              <Flask size={15} /> {titleOf(q.lab_template_id)}
            </p>
          )}
          {q.id === "virtual" && (
            <p className="text-[12px] text-muted">Derived from the assignment type. Edit the page to write your own questions.</p>
          )}
        </QuestionShell>
      ))}
    </div>
  );
}

function SubmissionsPanel({ base, page }: { base: string; page: AssignmentPageOut }) {
  const rows = useApi<GradebookRowOut[]>(`${base}/submissions` as `/api/v1/${string}`);
  const [selected, setSelected] = useState<string | null>(null);
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><ListChecks size={17} /> Submissions</CardTitle>
        <CardDescription>Pick a student to read their answers and grade each one. The total posts when every graded question has a score.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4 lg:grid-cols-[16rem_1fr]">
        <div className="min-w-0">
          {rows.loading && <Loading label="loading submissions" />}
          {rows.error && <LoadFailed error={rows.error} retry={rows.refetch} />}
          {rows.data && rows.data.length === 0 && <p className="text-[13px] text-muted">No submissions yet.</p>}
          <ul className="space-y-1">
            {(rows.data ?? []).map((r) => (
              <li key={r.submission_id}>
                <button
                  type="button"
                  onClick={() => setSelected(r.submission_id)}
                  className={cn(
                    "flex w-full items-center justify-between gap-2 rounded-(--radius-input) px-3 py-2 text-left text-[13px] transition-colors",
                    selected === r.submission_id ? "bg-accent-soft text-foreground" : "text-muted hover:bg-surface-2 hover:text-foreground"
                  )}
                >
                  <span className="truncate">{r.handle}</span>
                  <span className="shrink-0 font-mono text-xs tabular-nums">
                    {r.grade !== null ? `${r.grade}%` : r.status === "draft" ? "draft" : r.provisional != null ? `${r.provisional}…` : "—"}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
        <div className="min-w-0">
          {selected ? (
            <GradeSubmission key={selected} base={base} page={page} submissionId={selected} onGraded={() => void rows.refetch()} />
          ) : (
            <p className="text-[13px] text-muted">Select a submission.</p>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function GradeSubmission({ base, page, submissionId, onGraded }: { base: string; page: AssignmentPageOut; submissionId: string; onGraded: () => void }) {
  const detail = useApi<SubmissionDetailOut>(`${base}/submissions/${submissionId}` as `/api/v1/${string}`);
  const toast = useToast();
  if (detail.loading && !detail.data) return <Loading label="loading answers" />;
  if (detail.error) return <LoadFailed error={detail.error} retry={detail.refetch} />;
  const sub = detail.data!;
  const answers = new Map(sub.answers.map((a) => [a.question_id, a]));
  return (
    <div className="space-y-4">
      <p className="text-[13px] text-muted">
        {sub.status === "draft" ? "Still a draft." : "Turned in."}{" "}
        Total: <span className="font-mono text-foreground">{sub.grade !== null ? `${sub.grade}%` : sub.provisional !== null ? `${sub.provisional}% so far` : "—"}</span>
      </p>
      {page.questions.map((q, i) => (
        <GradeRow
          key={q.id}
          index={i}
          q={q}
          answer={answers.get(q.id) ?? null}
          base={base}
          submissionId={sub.id}
          onSaved={() => {
            void detail.refetch();
            onGraded();
          }}
          onError={(m) => toast.error("Grade not saved", m)}
        />
      ))}
    </div>
  );
}

function GradeRow({ index, q, answer, base, submissionId, onSaved, onError }: { index: number; q: QuestionOut; answer: AnswerOut | null; base: string; submissionId: string; onSaved: () => void; onError: (m: string) => void }) {
  const [award, setAward] = useState(answer?.awarded_percent?.toString() ?? "");
  const [feedback, setFeedback] = useState(answer?.feedback ?? "");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  async function save() {
    setBusy(true);
    try {
      await api.post(`${base}/submissions/${submissionId}/answers/${q.id}/grade` as `/api/v1/${string}`, {
        awarded_percent: Number(award),
        feedback: feedback.trim() || null,
      });
      onSaved();
    } catch (err) {
      onError(errText(err, "Try again."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="rounded-(--radius-input) border border-border p-3.5">
      <p className="font-mono text-[11px] uppercase tracking-wider text-faint">
        Q{index + 1} · {KIND_LABEL[q.kind]} · {q.graded ? `${q.weight_percent} pts` : "ungraded"}
      </p>
      <div className="mt-2 text-sm">
        {q.kind === "text" && (answer?.text ? <Markdown source={answer.text} /> : <span className="text-muted">No answer.</span>)}
        {q.kind === "choice" && (
          <span>{(answer?.choice_ids ?? []).map((id) => q.choices.find((c) => c.id === id)?.label ?? id).join(", ") || <span className="text-muted">No answer.</span>}</span>
        )}
        {q.kind === "file" &&
          (answer?.filename ? (
            <Button
              variant="ghost"
              size="sm"
              onClick={() =>
                download(`${base}/submissions/${submissionId}/answers/${q.id}/file`, answer.filename!).catch((e) => toast.error("Download failed", errText(e, "Try again.")))
              }
            >
              <DownloadSimple size={15} /> {answer.filename}
            </Button>
          ) : (
            <span className="text-muted">No file.</span>
          ))}
        {q.kind === "lab" && (
          <span className="text-muted">
            {answer?.awarded_percent == null
              ? "Not graded yet. The checker scores it when the student hands the lab in, or you can score it here."
              : answer.grade_check_id
                ? `Checker scored ${answer.awarded_percent} of ${q.weight_percent}.`
                : `Scored ${answer.awarded_percent} of ${q.weight_percent} by hand.`}
          </span>
        )}
      </div>
      {q.graded && (
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor={`award-${q.id}`}>Points</Label>
            <Input id={`award-${q.id}`} type="number" min={0} max={q.weight_percent} value={award} onChange={(e) => setAward(e.target.value)} className="w-24 font-mono" />
          </div>
          <div className="grid min-w-[14rem] flex-1 gap-1.5">
            <Label htmlFor={`fb-${q.id}`}>Feedback</Label>
            <Input id={`fb-${q.id}`} value={feedback} onChange={(e) => setFeedback(e.target.value)} placeholder="Optional" />
          </div>
          <Button size="sm" onClick={save} loading={busy} loadingLabel="Saving" disabled={award === "" || Number(award) < 0 || Number(award) > q.weight_percent}>
            Save grade
          </Button>
        </div>
      )}
    </div>
  );
}

// -- teacher: edit mode ---------------------------------------------------------

function TeacherEditor({ base, page, onSaved, onDone }: { base: string; page: AssignmentPageOut; onSaved: () => void; onDone: () => void }) {
  return (
    <div className="space-y-6">
      <ContentEditor base={base} initial={page.body_md} onSaved={onSaved} />
      <AttachmentsEditor base={base} attachments={page.attachments} onChanged={onSaved} />
      <QuestionsEditor base={base} questions={page.questions} onSaved={() => { onSaved(); onDone(); }} />
    </div>
  );
}

function ContentEditor({ base, initial, onSaved }: { base: string; initial: string; onSaved: () => void }) {
  const toast = useToast();
  const [text, setText] = useState(initial);
  const [preview, setPreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);

  function wrap(before: string, after = before, placeholder = "text") {
    const el = area.current;
    if (!el) return;
    const { selectionStart: s, selectionEnd: e } = el;
    const sel = text.slice(s, e) || placeholder;
    const next = text.slice(0, s) + before + sel + after + text.slice(e);
    setText(next);
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(s + before.length, s + before.length + sel.length);
    });
  }
  function linePrefix(prefix: string) {
    const el = area.current;
    if (!el) return;
    const start = text.lastIndexOf("\n", el.selectionStart - 1) + 1;
    setText(text.slice(0, start) + prefix + text.slice(start));
    requestAnimationFrame(() => el.focus());
  }

  async function save() {
    setBusy(true);
    try {
      await api.patch(base as `/api/v1/${string}`, { body_md: text });
      toast.success("Content saved");
      onSaved();
    } catch (err) {
      toast.error("Content not saved", errText(err, "Try again."));
    } finally {
      setBusy(false);
    }
  }

  const tools: [string, () => void][] = [
    ["Heading", () => linePrefix("## ")],
    ["Bold", () => wrap("**")],
    ["Italic", () => wrap("_")],
    ["Code", () => wrap("`")],
    ["Code block", () => wrap("\n```\n", "\n```\n", "command")],
    ["List", () => linePrefix("- ")],
    ["Link", () => wrap("[", "](https://)", "link text")],
  ];
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between gap-3">
        <div>
          <CardTitle className="flex items-center gap-2"><TextAa size={17} /> Content</CardTitle>
          <CardDescription>Markdown. Students see the rendered version.</CardDescription>
        </div>
        <div className="flex gap-1 rounded-full border border-border p-0.5 text-[12px]">
          {(["Write", "Preview"] as const).map((m) => (
            <button key={m} type="button" onClick={() => setPreview(m === "Preview")} className={cn("rounded-full px-3 py-1", (m === "Preview") === preview ? "bg-surface-3 text-foreground" : "text-muted")}>
              {m}
            </button>
          ))}
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {preview ? (
          <div className="min-h-48 max-w-[72ch] rounded-(--radius-input) border border-border px-4 py-3 text-[15px] leading-relaxed">
            {text.trim() ? <Markdown source={text} /> : <p className="text-muted">Nothing to preview.</p>}
          </div>
        ) : (
          <>
            <div className="flex flex-wrap gap-1" role="toolbar" aria-label="Formatting">
              {tools.map(([label, fn]) => (
                <Button key={label} type="button" variant="ghost" size="sm" onClick={fn}>{label}</Button>
              ))}
            </div>
            <textarea
              ref={area}
              aria-label="Assignment content"
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={14}
              className="w-full rounded-(--radius-input) border border-border-strong bg-surface px-3.5 py-3 font-mono text-[13px] leading-relaxed text-foreground hover:border-faint focus-visible:border-accent focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-accent/20"
              placeholder={"## What to do\n\nInstructions, links and code blocks..."}
            />
          </>
        )}
        <Button onClick={save} loading={busy} loadingLabel="Saving" disabled={text === initial}>Save content</Button>
      </CardContent>
    </Card>
  );
}

function AttachmentsEditor({ base, attachments, onChanged }: { base: string; attachments: AttachmentOut[]; onChanged: () => void }) {
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  async function upload(list: FileList) {
    const files = Array.from(list);
    const big = tooBig(files);
    if (big) {
      toast.error("File too large", `${big.name} is over ${MAX_FILE_MB} MB.`);
      return;
    }
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    setBusy(true);
    try {
      await api.postForm(`${base}/attachments` as `/api/v1/${string}`, form);
      toast.success(files.length === 1 ? "File attached" : `${files.length} files attached`);
      onChanged();
    } catch (err) {
      toast.error("Upload failed", errText(err, "Try again."));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  async function remove(a: AttachmentOut) {
    try {
      await api.del(`${base}/attachments/${a.id}` as `/api/v1/${string}`);
      onChanged();
    } catch (err) {
      toast.error("Could not remove the file", errText(err, "Try again."));
    }
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><FileArrowUp size={17} /> Files</CardTitle>
        <CardDescription>Students download these from the page. Up to {MAX_FILE_MB} MB each.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {attachments.length > 0 && (
          <ul className="divide-y divide-border rounded-(--radius-input) border border-border">
            {attachments.map((a) => (
              <li key={a.id} className="flex items-center justify-between gap-3 px-3.5 py-2 text-sm">
                <span className="min-w-0 truncate">{a.filename} <span className="font-mono text-xs text-muted">{fmtSize(a.size)}</span></span>
                <Button variant="ghost" size="sm" onClick={() => remove(a)} aria-label={`Remove ${a.filename}`}><Trash size={15} /></Button>
              </li>
            ))}
          </ul>
        )}
        <input ref={input} type="file" multiple className="sr-only" aria-label="Choose files to attach" onChange={(e) => e.target.files?.length && upload(e.target.files)} />
        <Button variant="secondary" size="sm" loading={busy} loadingLabel="Uploading" onClick={() => input.current?.click()}>
          <UploadSimple size={15} /> Attach files
        </Button>
      </CardContent>
    </Card>
  );
}

type Draft = QuestionIn & { key: string };

function toDraft(q: QuestionOut, i: number): Draft {
  return {
    key: `${q.id}-${i}`,
    id: q.id === "virtual" ? undefined : q.id,
    kind: q.kind,
    prompt_md: q.prompt_md,
    weight_percent: q.weight_percent,
    graded: q.graded,
    lab_template_id: q.lab_template_id,
    choices: q.choices,
    correct: q.correct ?? [],
  };
}

function QuestionsEditor({ base, questions, onSaved }: { base: string; questions: QuestionOut[]; onSaved: () => void }) {
  const toast = useToast();
  const templates = useApi<LabTemplateOut[]>("/api/v1/labs/templates");
  const [drafts, setDrafts] = useState<Draft[]>(() => questions.map(toDraft));
  const [busy, setBusy] = useState(false);
  const total = drafts.filter((d) => d.graded).reduce((s, d) => s + (Number(d.weight_percent) || 0), 0);

  const patch = (key: string, change: Partial<Draft>) => setDrafts((ds) => ds.map((d) => (d.key === key ? { ...d, ...change } : d)));
  const add = (kind: QuestionKind) =>
    setDrafts((ds) => [
      ...ds,
      {
        key: `new-${Date.now()}`,
        kind,
        prompt_md: "",
        weight_percent: 0,
        graded: true,
        lab_template_id: null,
        choices: kind === "choice" ? [{ id: "a", label: "" }, { id: "b", label: "" }] : [],
        correct: [],
      },
    ]);
  const move = (i: number, by: number) =>
    setDrafts((ds) => {
      const next = [...ds];
      const [it] = next.splice(i, 1);
      next.splice(Math.max(0, Math.min(next.length, i + by)), 0, it!);
      return next;
    });

  async function save(force = false) {
    setBusy(true);
    try {
      await api.put(`${base}/questions${force ? "?force=true" : ""}` as `/api/v1/${string}`, {
        questions: drafts.map(({ key: _key, ...q }) => ({ ...q, weight_percent: q.graded ? Number(q.weight_percent) || 0 : 0 })),
      });
      toast.success("Questions saved");
      onSaved();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 && !force) {
        if (window.confirm(`${err.message}\n\nDelete those answers and save anyway?`)) return save(true);
      } else {
        toast.error("Questions not saved", errText(err, "Try again."));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between gap-3">
        <div>
          <CardTitle>Questions</CardTitle>
          <CardDescription>Graded questions must total 100. Ungraded ones never count.</CardDescription>
        </div>
        <span className={cn("rounded-full px-3 py-1 font-mono text-sm tabular-nums", total === 100 ? "bg-running-soft text-running" : "bg-expired-soft text-expired")} aria-live="polite">
          {total}/100
        </span>
      </CardHeader>
      <CardContent className="space-y-4">
        {drafts.map((d, i) => (
          <div key={d.key} className="space-y-3 rounded-(--radius-input) border border-border p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="font-mono text-[11px] uppercase tracking-wider text-faint">Question {i + 1} · {KIND_LABEL[d.kind]}</p>
              <div className="flex items-center gap-1">
                <Button variant="ghost" size="sm" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up"><ArrowUp size={14} /></Button>
                <Button variant="ghost" size="sm" disabled={i === drafts.length - 1} onClick={() => move(i, 1)} aria-label="Move down"><ArrowDown size={14} /></Button>
                <Button variant="ghost" size="sm" onClick={() => setDrafts((ds) => ds.filter((x) => x.key !== d.key))} aria-label="Remove question"><Trash size={15} /></Button>
              </div>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor={`p-${d.key}`}>Prompt (Markdown)</Label>
              <textarea
                id={`p-${d.key}`}
                rows={3}
                value={d.prompt_md}
                onChange={(e) => patch(d.key, { prompt_md: e.target.value })}
                className="w-full rounded-(--radius-input) border border-border-strong bg-surface px-3.5 py-2.5 text-sm text-foreground hover:border-faint focus-visible:border-accent focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-accent/20"
              />
            </div>
            {d.kind === "lab" && (
              <div className="grid gap-1.5">
                <Label htmlFor={`t-${d.key}`}>Lab template</Label>
                <select
                  id={`t-${d.key}`}
                  value={d.lab_template_id ?? ""}
                  onChange={(e) => patch(d.key, { lab_template_id: e.target.value || null })}
                  className="h-9 rounded-(--radius-input) border border-border-strong bg-surface px-3 text-[13px] text-foreground"
                >
                  <option value="">Choose a lab…</option>
                  {(templates.data ?? []).map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
                </select>
              </div>
            )}
            {d.kind === "choice" && (
              <div className="space-y-2">
                <p className="text-[12px] text-muted">Tick the correct answers. Scoring is all or nothing.</p>
                {(d.choices ?? []).map((c, ci) => (
                  <div key={c.id} className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      aria-label={`Choice ${ci + 1} is correct`}
                      className="accent-[var(--accent)]"
                      checked={(d.correct ?? []).includes(c.id)}
                      onChange={(e) =>
                        patch(d.key, { correct: e.target.checked ? [...(d.correct ?? []), c.id] : (d.correct ?? []).filter((x) => x !== c.id) })
                      }
                    />
                    <Input
                      aria-label={`Choice ${ci + 1}`}
                      value={c.label}
                      onChange={(e) => patch(d.key, { choices: (d.choices ?? []).map((x) => (x.id === c.id ? { ...x, label: e.target.value } : x)) })}
                      placeholder={`Choice ${ci + 1}`}
                    />
                    <Button
                      variant="ghost"
                      size="sm"
                      aria-label={`Remove choice ${ci + 1}`}
                      disabled={(d.choices ?? []).length <= 2}
                      onClick={() => patch(d.key, { choices: (d.choices ?? []).filter((x) => x.id !== c.id), correct: (d.correct ?? []).filter((x) => x !== c.id) })}
                    >
                      <Trash size={14} />
                    </Button>
                  </div>
                ))}
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    const used = new Set((d.choices ?? []).map((c) => c.id));
                    let n = (d.choices ?? []).length;
                    let id = String.fromCharCode(97 + n);
                    while (used.has(id)) id = `c${++n}`;
                    patch(d.key, { choices: [...(d.choices ?? []), { id, label: "" }] });
                  }}
                >
                  <Plus size={14} /> Add choice
                </Button>
              </div>
            )}
            <div className="flex flex-wrap items-center gap-4">
              <label className="flex items-center gap-2 text-[13px]">
                <input type="checkbox" className="accent-[var(--accent)]" checked={d.graded} onChange={(e) => patch(d.key, { graded: e.target.checked })} />
                Graded
              </label>
              {d.graded && (
                <label className="flex items-center gap-2 text-[13px]">
                  Weight
                  <Input
                    type="number"
                    min={0}
                    max={100}
                    value={d.weight_percent}
                    onChange={(e) => patch(d.key, { weight_percent: Number(e.target.value) })}
                    className="w-20 font-mono"
                    aria-label={`Question ${i + 1} weight`}
                  />
                </label>
              )}
            </div>
          </div>
        ))}
        <div className="flex flex-wrap gap-2">
          {(Object.keys(KIND_LABEL) as QuestionKind[]).map((k) => (
            <Button key={k} variant="secondary" size="sm" onClick={() => add(k)}>
              <Plus size={14} /> {KIND_LABEL[k]}
            </Button>
          ))}
        </div>
        <div className="flex items-center gap-3 border-t border-border pt-4">
          <Button onClick={() => save()} loading={busy} loadingLabel="Saving" disabled={total !== 100 || drafts.length === 0}>
            Save questions
          </Button>
          {total !== 100 && <p className="text-[13px] text-expired">Graded weights total {total}, not 100.</p>}
        </div>
      </CardContent>
    </Card>
  );
}
