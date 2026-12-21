"use client";

/*
 * The student dashboard's "what is due" list (roadmap M4), in place of the lab
 * launcher: labs now launch from the Academy roadmap and from the assignment
 * page. Overdue work that hasn't been turned in stays on the list in the
 * danger colour until it is.
 */

import Link from "next/link";
import { CalendarBlank, CaretRight } from "@phosphor-icons/react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Empty, LoadFailed, Loading } from "@/components/ui/async";
import { useApi } from "@/lib/api/hooks";
import { cn } from "@/lib/utils";
import type { DeadlineOut, DeadlineState } from "@/lib/api/types";

const STATE: Record<DeadlineState, { label: string; variant: BadgeProps["variant"] }> = {
  not_started: { label: "Not started", variant: "neutral" },
  draft: { label: "Draft", variant: "provisioning" },
  submitted: { label: "Turned in", variant: "accent" },
  graded: { label: "Graded", variant: "running" },
};

const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

function relative(due: string, now: number) {
  const ms = new Date(due).getTime() - now;
  const abs = Math.abs(ms);
  const units: [Intl.RelativeTimeFormatUnit, number][] = [["day", 86_400_000], ["hour", 3_600_000], ["minute", 60_000]];
  for (const [unit, size] of units) {
    if (abs >= size || unit === "minute") return rtf.format(Math.round(ms / size), unit);
  }
  return "";
}

export function DeadlinesPanel() {
  const rows = useApi<DeadlineOut[]>("/api/v1/courses/deadlines");
  const now = Date.now();
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <CalendarBlank size={17} /> Due soon
        </CardTitle>
        <CardDescription>Overdue work, the next 30 days, and anything undated you haven&apos;t turned in.</CardDescription>
      </CardHeader>
      <CardContent>
        {rows.loading && !rows.data && <Loading label="loading deadlines" />}
        {rows.error && <LoadFailed error={rows.error} retry={rows.refetch} />}
        {rows.data && rows.data.length === 0 && (
          <Empty title="Nothing due" hint="When your teachers post assignments, they show up here with their due dates." />
        )}
        {rows.data && rows.data.length > 0 && (
          <ul className="plx-stagger divide-y divide-border">
            {rows.data.map((d, i) => {
              const overdue = !!d.due_at && new Date(d.due_at).getTime() < now && (d.state === "not_started" || d.state === "draft");
              const s = STATE[d.state];
              return (
                <li key={d.assignment_id} style={{ ["--plx-index" as string]: i }}>
                  <Link
                    href={`/courses/${d.course_id}/assignments/${d.assignment_id}`}
                    className="group flex items-center gap-4 py-3 transition-colors hover:bg-surface-2/50 sm:-mx-2 sm:rounded-(--radius-input) sm:px-2"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium group-hover:text-accent">{d.title}</p>
                      <p className="mt-0.5 text-[12px] text-muted">
                        <span className="font-mono">{d.course_code}</span> · {d.course_title}
                      </p>
                    </div>
                    <div className="shrink-0 text-right">
                      <p className={cn("text-[13px] tabular-nums", overdue ? "font-medium text-expired" : "text-muted")}>
                        {d.due_at ? (overdue ? `Overdue, due ${relative(d.due_at, now)}` : `Due ${relative(d.due_at, now)}`) : "No due date"}
                      </p>
                      <Badge variant={s.variant} className="mt-1">
                        {d.state === "graded" && d.grade !== null ? `${s.label} · ${d.grade}%` : s.label}
                      </Badge>
                    </div>
                    <CaretRight size={14} className="shrink-0 text-faint group-hover:text-accent" />
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
