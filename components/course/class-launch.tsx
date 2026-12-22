"use client";

/*
 * Start one lab for every enrolled student, ahead of an exam or a session
 * (POST /courses/{id}/launch). Each lab belongs to its student. The result is
 * listed per student, because one refusal must not hide behind a total.
 */

import { useState, type FormEvent } from "react";
import { RocketLaunch } from "@phosphor-icons/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { api, ApiError } from "@/lib/api/client";
import type { ClassLaunchRowOut, CourseOut, LabTemplateOut } from "@/lib/api/types";

const OUTCOME = {
  launched: { label: "Started", variant: "running" },
  already_running: { label: "Already open", variant: "neutral" },
  refused: { label: "Refused", variant: "expired" },
} as const;

export function ClassLaunch({ course, templates }: { course: CourseOut; templates: LabTemplateOut[] }) {
  const [templateId, setTemplateId] = useState("");
  const [minutes, setMinutes] = useState("");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [rows, setRows] = useState<ClassLaunchRowOut[] | null>(null);
  const template = templates.find((t) => t.id === templateId);

  async function launch(e: FormEvent) {
    e.preventDefault();
    if (!template) return;
    if (!window.confirm(`Start "${template.title}" for every student in ${course.code}? Their time starts now.`)) return;
    setBusy(true);
    setFailure(null);
    try {
      setRows(await api.post<ClassLaunchRowOut[]>(`/api/v1/courses/${course.id}/launch`, {
        template_id: template.id,
        ttl_minutes: minutes ? Number(minutes) : null,
      }));
    } catch (err) {
      setFailure(err instanceof ApiError ? err.message : "The labs could not be started.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <RocketLaunch size={15} className="text-accent" aria-hidden />
          Start a lab for the class
        </CardTitle>
        <CardDescription>
          Use this shortly before an exam or session, so every machine is ready when students arrive.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={launch} className="grid gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="class-lab">Lab</Label>
            <Select id="class-lab" value={templateId} required onChange={(e) => setTemplateId(e.target.value)}>
              <option value="">Choose a lab</option>
              {templates.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
            </Select>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="class-minutes">Minutes</Label>
            <Input id="class-minutes" type="number" min={15} max={template?.ttl_minutes_max ?? 480} value={minutes}
              placeholder={template ? String(template.ttl_minutes_default) : ""} onChange={(e) => setMinutes(e.target.value)}
              className="h-9 text-[13px]" />
          </div>
          <Button type="submit" size="sm" loading={busy} loadingLabel="Starting labs" className="justify-self-start">Start for everyone</Button>
        </form>
        {failure && <p role="alert" className="mt-3 text-[13px] text-danger">{failure}</p>}
        {rows && (
          <ul aria-live="polite" className="mt-4 divide-y divide-border border-t border-border text-[13px]">
            {rows.length === 0 && <li className="py-2 text-muted">Nobody is enrolled yet.</li>}
            {rows.map((r) => (
              <li key={r.user_id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2">
                <span>{r.handle}</span>
                <Badge variant={OUTCOME[r.outcome].variant}>{OUTCOME[r.outcome].label}</Badge>
                {r.reason && <span className="w-full text-xs text-muted">{r.reason}</span>}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
