"use client";

/*
 * Lab authoring, the list (roadmap M9): start a session, see your sessions.
 * A session is a VM you set a lab up in, capture, solve, capture again, and
 * turn into a graded lab (docs/roadmap-authoring-and-courses.md §3.6).
 */

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { CaretRight, Flask, Plus } from "@phosphor-icons/react";
import { Topbar } from "@/components/shell/topbar";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Empty, LoadFailed, Loading } from "@/components/ui/async";
import { useToast } from "@/components/ui/toast";
import { api, ApiError } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import type { AuthoringSessionOut, AuthoringState } from "@/lib/api/types";

export const STATE_BADGE: Record<AuthoringState, { label: string; variant: BadgeProps["variant"] }> = {
  provisioning: { label: "Starting", variant: "provisioning" },
  active: { label: "Running", variant: "running" },
  idle_stopped: { label: "Stopped (idle)", variant: "stopped" },
  saving: { label: "Saving", variant: "provisioning" },
  saved: { label: "Saved", variant: "accent" },
  failed: { label: "Failed", variant: "expired" },
};

const STEPS = [
  ["Prepare", "Set the lab up the way students should find it."],
  ["Capture unsolved", "A snapshot of the starting point."],
  ["Solve", "Do the lab yourself, in the same VM."],
  ["Capture solved", "Every file you changed and command you ran is listed."],
  ["Build the rubric", "Tick what counts and weight it."],
  ["Save", "A sealed student template and a draft rubric."],
];

export function AuthorListView() {
  const sessions = useApi<AuthoringSessionOut[]>("/api/v1/authoring/sessions");
  const router = useRouter();
  const toast = useToast();
  const [title, setTitle] = useState("");
  const [gui, setGui] = useState(false);
  const [busy, setBusy] = useState(false);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim()) return;
    setBusy(true);
    try {
      const s = await api.post<AuthoringSessionOut>("/api/v1/authoring/sessions", { title: title.trim(), access_mode: gui ? "gui" : "no-gui" });
      router.push(`/labs/author/${s.id}`);
    } catch (err) {
      toast.error("Could not start a session", err instanceof ApiError ? err.message : "Try again.");
      setBusy(false);
    }
  }

  return (
    <>
      <Topbar title="Lab authoring" />
      <div className="mx-auto max-w-5xl space-y-6 p-4 sm:p-6">
        <div>
          <h2 className="text-[28px] font-bold tracking-tight">Build a lab by doing it</h2>
          <p className="mt-2 max-w-[62ch] text-[15px] text-muted">
            You get a VM with no time limit. Set the lab up, capture it, solve it, capture again: every file you changed and
            every command you ran becomes a rubric item you can tick and weight.
          </p>
        </div>

        <ol className="grid gap-px overflow-hidden rounded-(--radius-card) border border-border bg-border sm:grid-cols-3 lg:grid-cols-6">
          {STEPS.map(([t, d], i) => (
            <li key={t} className="bg-surface px-4 py-3">
              <p className="font-mono text-[11px] text-faint">0{i + 1}</p>
              <p className="mt-1 text-sm font-semibold">{t}</p>
              <p className="mt-1 text-[12px] leading-snug text-muted">{d}</p>
            </li>
          ))}
        </ol>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><Plus size={16} /> New session</CardTitle>
            <CardDescription>The VM starts from the authoring image. After 12 hours without activity it is snapshotted and shut down: files are kept, running programs are not.</CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={start} className="flex flex-wrap items-end gap-3">
              <div className="grid min-w-[16rem] flex-1 gap-1.5">
                <Label htmlFor="title">Lab title</Label>
                <Input id="title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Harden SSH on a web server" />
              </div>
              <label className="flex h-10 items-center gap-2 text-[13px]">
                <input type="checkbox" className="accent-[var(--accent)]" checked={gui} onChange={(e) => setGui(e.target.checked)} />
                Desktop (noVNC)
              </label>
              <Button type="submit" loading={busy} loadingLabel="Starting" disabled={!title.trim()}>
                <Flask size={15} weight="bold" /> Start session
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Your sessions</CardTitle>
          </CardHeader>
          <CardContent>
            {sessions.loading && !sessions.data && <Loading label="loading sessions" />}
            {sessions.error && <LoadFailed error={sessions.error} retry={sessions.refetch} />}
            {sessions.data && sessions.data.length === 0 && <Empty title="No sessions yet" hint="Start one above." />}
            <ul className="divide-y divide-border">
              {(sessions.data ?? []).map((s) => (
                <li key={s.id}>
                  <Link href={`/labs/author/${s.id}`} className="group flex items-center gap-4 py-3">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium group-hover:text-accent">{s.title}</p>
                      <p className="mt-0.5 font-mono text-[12px] text-muted">
                        {s.instance?.id ?? "no VM"} · started {new Date(s.created_at).toLocaleDateString()}
                      </p>
                    </div>
                    <Badge variant={STATE_BADGE[s.state].variant}>{STATE_BADGE[s.state].label}</Badge>
                    <CaretRight size={14} className="text-faint group-hover:text-accent" />
                  </Link>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
    </>
  );
}
