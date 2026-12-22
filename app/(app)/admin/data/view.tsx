"use client";

/*
 * Data manager (Administrator / Superadministrator, data:manage). Every table
 * of the platform: browse, search, create, edit, delete. The rules come from
 * the API (backend/palestrix/data_admin.py): this screen draws whatever fields
 * and permissions the schema reports, and hides nothing it was told about.
 *
 * The open table, search, page and narrowing live in the URL, so a view can be
 * bookmarked, shared with a colleague, and survives the back button.
 */

import { Suspense, useCallback, useDeferredValue, useEffect, useId, useMemo, useRef, useState, type FormEvent } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  ArrowDown, ArrowUp, CaretLeft, CaretRight, LockSimple, MagnifyingGlass, Plus, Trash, WarningCircle, X,
} from "@phosphor-icons/react";
import { Topbar } from "@/components/shell/topbar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Empty, LoadFailed, Loading } from "@/components/ui/async";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useToast } from "@/components/ui/toast";
import { api, ApiError, type ApiPath } from "@/lib/api/client";
import { useApi } from "@/lib/api/hooks";
import { useSession } from "@/lib/api/session";
import type { DataField, DataImpact, DataPage, DataRow, DataSchema, DataTable } from "@/lib/api/types";
import { clock, dateOnly } from "@/lib/format";
import { cn } from "@/lib/utils";

const PAGE = 25;
const BASE = "/api/v1/admin/data";

const say = (err: unknown) => (err instanceof ApiError ? err.message : "The server could not be reached.");
const url = (path: string) => `${BASE}${path}` as ApiPath;

export function DataView() {
  const { user } = useSession();
  if (user.role !== "admin" && user.role !== "superadmin") {
    return (
      <>
        <Topbar title="Data" />
        <div className="p-4 sm:p-6">
          <Empty title="Administrators only" hint="Ask an administrator if you need a record changed." />
        </div>
      </>
    );
  }
  return (
    <>
      <Topbar title="Data" />
      <Suspense fallback={<Loading label="loading tables" />}>
        <Manager />
      </Suspense>
    </>
  );
}

function Manager() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const tables = useApi<DataTable[]>(BASE);
  const table = params.get("table") ?? "users";

  const go = useCallback(
    (next: Record<string, string | null>) => {
      const q = new URLSearchParams(next.table ? undefined : params);
      for (const [k, v] of Object.entries(next)) {
        if (v) q.set(k, v);
        else q.delete(k);
      }
      router.push(`${pathname}?${q}`, { scroll: false });
    },
    [params, pathname, router]
  );

  const groups = useMemo(() => {
    const out = new Map<string, DataTable[]>();
    for (const t of tables.data ?? []) out.set(t.group, [...(out.get(t.group) ?? []), t]);
    return [...out];
  }, [tables.data]);

  if (tables.error) return <div className="p-4 sm:p-6"><LoadFailed error={tables.error} retry={tables.refetch} /></div>;
  if (!tables.data) return <Loading label="loading tables" />;

  return (
    <div className="xl:grid xl:grid-cols-[13.5rem_minmax(0,1fr)]">
      <nav aria-label="Tables" className="hidden border-r border-border py-5 xl:block">
        {groups.map(([group, items]) => (
          <section key={group} className="mb-5 px-3">
            <h2 className="px-2.5 pb-1.5 text-[11px] font-medium text-muted">{group}</h2>
            <ul>
              {items.map((t) => (
                <li key={t.name}>
                  <button
                    type="button"
                    onClick={() => go({ table: t.name })}
                    aria-current={t.name === table ? "page" : undefined}
                    className={cn(
                      "flex w-full items-baseline justify-between gap-2 rounded-(--radius-input) px-2.5 py-1.5 text-left text-[13px] transition-colors",
                      t.name === table ? "bg-accent-soft text-accent" : "text-muted hover:bg-surface-2 hover:text-foreground"
                    )}
                  >
                    <span className="min-w-0 truncate">{t.label}</span>
                    <span className="font-mono text-[11px] tabular-nums opacity-80">{t.rows}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </nav>
      <div className="min-w-0 p-4 sm:p-6">
        <div className="mb-5 grid gap-1.5 xl:hidden">
          <Label htmlFor="data-table">Table</Label>
          <Select id="data-table" value={table} onChange={(e) => go({ table: e.target.value })}>
            {groups.map(([group, items]) => (
              <optgroup key={group} label={group}>
                {items.map((t) => (
                  <option key={t.name} value={t.name}>{`${t.label} (${t.rows})`}</option>
                ))}
              </optgroup>
            ))}
          </Select>
        </div>
        <Records key={table} table={table} go={go} onChanged={tables.refetch} />
      </div>
    </div>
  );
}

/** The columns worth a place in the list: the name, then what tells rows apart. */
function listColumns(schema: DataSchema): DataField[] {
  const rank = (f: DataField) => {
    if (f.name === schema.title) return 0;
    if (f.references) return 1;
    if (f.kind === "choice") return 2;
    if (f.kind === "text" && f.name !== schema.key && (f.max_length ?? 0) <= 256) return 3;
    if (f.kind === "integer" || f.kind === "boolean") return 4;
    if (f.kind === "datetime" || f.kind === "date") return 5;
    return 9;
  };
  const shown = schema.fields
    .filter((f) => !f.secret && rank(f) < 9 && !/_key$|_url$|sha256|signature/.test(f.name))
    .sort((a, b) => rank(a) - rank(b))
    .slice(0, 6);
  return shown.length ? shown : schema.fields.slice(0, 1);
}

function Records({ table, go, onChanged }: { table: string; go: (n: Record<string, string | null>) => void; onChanged: () => Promise<void> }) {
  const params = useSearchParams();
  const toast = useToast();
  const schema = useApi<DataSchema>(url(`/${table}/schema`));
  const [text, setText] = useState(params.get("q") ?? "");
  const search = useDeferredValue(text.trim());
  const sort = params.get("sort") ?? "";
  const descending = params.get("desc") === "1";
  const where = params.get("where") ?? "";
  const value = params.get("value") ?? "";
  const page = Math.max(0, Number(params.get("page") ?? 0) || 0);

  const [settled, setSettled] = useState(search);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(search), 250);
    return () => window.clearTimeout(timer);
  }, [search]);
  // A new search starts from its first page.
  const last = useRef(settled);
  useEffect(() => {
    if (last.current === settled) return;
    last.current = settled;
    go({ q: settled || null, page: null });
  }, [settled, go]);

  const query = new URLSearchParams({ limit: String(PAGE), offset: String(page * PAGE) });
  if (settled) query.set("q", settled);
  if (sort) query.set("sort", sort);
  if (descending) query.set("descending", "true");
  if (where) { query.set("where", where); query.set("value", value); }
  const rows = useApi<DataPage>(url(`/${table}?${query}`));

  const [open, setOpen] = useState<{ row: DataRow | null } | null>(null);
  const [doomed, setDoomed] = useState<DataRow | null>(null);

  const s = schema.data;
  const changed = useCallback(async () => {
    await Promise.all([rows.refetch(), onChanged()]);
  }, [rows, onChanged]);

  if (schema.error) return <LoadFailed error={schema.error} retry={schema.refetch} />;
  if (!s) return <Loading />;

  const columns = listColumns(s);
  const total = rows.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));
  const narrowed = where && s.fields.find((f) => f.name === where);
  const can = (action: string) => s.allow.includes(action);

  return (
    <>
      <header className="mb-4 flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0 max-w-[68ch]">
          <h1 className="text-lg font-semibold tracking-tight">{s.label}</h1>
          {s.note && <p className="mt-1 text-[13px] leading-relaxed text-muted">{s.note}</p>}
          {s.why && (
            <p className="mt-1 flex gap-1.5 text-[13px] leading-relaxed text-muted">
              <LockSimple size={14} className="mt-[3px] shrink-0" aria-hidden />
              {s.why}
            </p>
          )}
        </div>
        {can("create") && (
          <Button size="sm" onClick={() => setOpen({ row: null })}>
            <Plus size={14} weight="bold" aria-hidden />
            Add
          </Button>
        )}
      </header>

      <div className="mb-3 flex flex-wrap items-center gap-3">
        <div className="relative w-full sm:w-72">
          <MagnifyingGlass size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
          <Input
            type="search"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={`Search ${s.label.toLowerCase()}`}
            aria-label={`Search ${s.label.toLowerCase()}`}
            className="h-9 pl-8 text-[13px]"
          />
        </div>
        {narrowed && (
          <button
            type="button"
            onClick={() => go({ where: null, value: null, page: null })}
            className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-3 py-1 text-xs text-accent hover:bg-surface-3"
          >
            {narrowed.label}: {rows.data?.names[where]?.[value] ?? value}
            <X size={11} aria-hidden />
            <span className="sr-only">Remove this filter</span>
          </button>
        )}
        <p className="ml-auto text-xs tabular-nums text-muted" aria-live="polite">
          {rows.data ? `${total} ${total === 1 ? "record" : "records"}` : ""}
        </p>
      </div>

      {rows.error && <LoadFailed error={rows.error} retry={rows.refetch} />}
      {!rows.data && !rows.error && <Loading label="loading records" />}
      {rows.data && total === 0 && (
        <Empty
          title={settled || where ? "Nothing matches" : `No ${s.label.toLowerCase()} yet`}
          hint={settled || where ? "Try another search, or clear the filter." : can("create") ? "Add the first one." : s.why}
        />
      )}
      {rows.data && total > 0 && (
        <div className={cn("transition-opacity", rows.loading && "opacity-60")}>
          <Table>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                {columns.map((f) => (
                  <TableHead key={f.name} aria-sort={sort === f.name ? (descending ? "descending" : "ascending") : undefined}>
                    <button
                      type="button"
                      onClick={() => go({ sort: f.name, desc: sort === f.name && !descending ? "1" : null, page: null })}
                      className="inline-flex items-center gap-1 rounded hover:text-foreground"
                    >
                      {f.label}
                      {sort === f.name && (descending ? <ArrowDown size={11} aria-hidden /> : <ArrowUp size={11} aria-hidden />)}
                    </button>
                  </TableHead>
                ))}
                <TableHead><span className="sr-only">Actions</span></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.data.rows.map((row) => (
                <TableRow key={String(row[s.key])}>
                  {columns.map((f, i) => (
                    <TableCell key={f.name} className={cn("max-w-64 truncate", i === 0 && "font-medium")}>
                      {i === 0 ? (
                        <button
                          type="button"
                          onClick={() => setOpen({ row })}
                          className="max-w-full truncate text-left underline-offset-4 hover:text-accent hover:underline"
                        >
                          <Shown field={f} value={row[f.name]} names={rows.data!.names} fallback={String(row[s.key])} />
                        </button>
                      ) : (
                        <Shown field={f} value={row[f.name]} names={rows.data!.names} />
                      )}
                    </TableCell>
                  ))}
                  <TableCell className="w-10 text-right">
                    {can("delete") && (
                      <Button
                        variant="ghost"
                        size="icon"
                        className="size-8 text-muted hover:text-danger"
                        aria-label={`Delete ${String(row[s.title] ?? row[s.key])}`}
                        onClick={() => setDoomed(row)}
                      >
                        <Trash size={15} aria-hidden />
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {pages > 1 && (
            <nav aria-label="Pages" className="mt-4 flex items-center justify-end gap-2 text-xs tabular-nums text-muted">
              <Button variant="outline" size="icon" className="size-8" disabled={page === 0} aria-label="Previous page"
                onClick={() => go({ page: page > 1 ? String(page - 1) : null })}><CaretLeft size={13} aria-hidden /></Button>
              Page {page + 1} of {pages}
              <Button variant="outline" size="icon" className="size-8" disabled={page + 1 >= pages} aria-label="Next page"
                onClick={() => go({ page: String(page + 1) })}><CaretRight size={13} aria-hidden /></Button>
            </nav>
          )}
        </div>
      )}

      {open && (
        <RecordPanel
          schema={s}
          row={open.row}
          names={rows.data?.names ?? {}}
          onClose={() => setOpen(null)}
          onFollow={(t, field, key) => { setOpen(null); go({ table: t, where: field, value: key }); }}
          onDelete={can("delete") && open.row ? () => { setDoomed(open.row); setOpen(null); } : undefined}
          onSaved={async (created) => {
            setOpen(null);
            toast.success(created ? "Added" : "Saved");
            await changed();
          }}
        />
      )}
      {doomed && (
        <DeleteDialog
          table={s.name}
          rowKey={String(doomed[s.key])}
          onClose={() => setDoomed(null)}
          onDeleted={async (title, count) => {
            setDoomed(null);
            toast.success(`Deleted ${title}`, count > 1 ? `${count - 1} related records went with it.` : undefined);
            await changed();
          }}
        />
      )}
    </>
  );
}

function Shown({ field, value, names, fallback = "" }: { field: DataField; value: unknown; names: DataPage["names"]; fallback?: string }) {
  if (value === null || value === undefined || value === "") return <span className="text-faint">{fallback || "None"}</span>;
  if (field.references) return <>{names[field.name]?.[String(value)] ?? String(value)}</>;
  if (field.kind === "boolean") return <Badge variant={value ? "running" : "neutral"}>{value ? "Yes" : "No"}</Badge>;
  if (field.kind === "choice") return <Badge>{String(value)}</Badge>;
  if (field.kind === "datetime") return <span className="tabular-nums text-muted">{dateOnly(String(value))} {clock(String(value))}</span>;
  if (field.kind === "integer") return <span className="tabular-nums">{String(value)}</span>;
  if (field.kind === "json") return <code className="font-mono text-xs">{JSON.stringify(value)}</code>;
  return <>{String(value)}</>;
}

// -- one record ----------------------------------------------------------------

type Draft = Record<string, unknown>;

/** What a form control holds for a stored value: datetimes in local time,
 * JSON as text. The reverse happens in `toValue`. */
function toDraft(f: DataField, value: unknown): unknown {
  if (f.kind === "json") return JSON.stringify(value ?? null, null, 2);
  if (value === null || value === undefined) return f.kind === "boolean" ? false : "";
  if (f.kind === "datetime") return `${dateOnly(String(value))}T${clock(String(value))}`;
  return f.kind === "boolean" ? value : String(value);
}

function toValue(f: DataField, held: unknown): unknown {
  if (f.kind === "json") {
    try {
      return JSON.parse(String(held) || "null");
    } catch {
      throw new Error(`${f.label} is not valid JSON.`);
    }
  }
  if (held === "") return f.nullable ? null : "";
  if (f.kind === "integer") return Number(held);
  if (f.kind === "datetime") return new Date(String(held)).toISOString();
  return held;
}

function RecordPanel({ schema, row, names, onClose, onFollow, onDelete, onSaved }: {
  schema: DataSchema;
  row: DataRow | null;
  names: DataPage["names"];
  onClose: () => void;
  onFollow: (table: string, field: string, key: string) => void;
  onDelete?: () => void;
  onSaved: (created: boolean) => Promise<void>;
}) {
  const creating = row === null;
  const editable = useCallback((f: DataField) => (creating ? f.can_create : schema.allow.includes("update") && f.can_update), [creating, schema.allow]);
  const form = useMemo(() => schema.fields.filter(editable), [schema.fields, editable]);
  const facts = creating ? [] : schema.fields.filter((f) => !f.secret && !editable(f));
  const initial = useMemo<Draft>(
    () => Object.fromEntries(form.map((f) => [f.name, toDraft(f, creating ? f.default ?? (f.kind === "json" ? [] : null) : f.secret ? "" : row[f.name])])),
    [form, creating, row]
  );
  const [draft, setDraft] = useState<Draft>(initial);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const dirty = form.some((f) => draft[f.name] !== initial[f.name]);
  const formId = useId();

  function close() {
    if (dirty && !window.confirm("Close without saving your changes?")) return;
    onClose();
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFailure(null);
    try {
      const values: Draft = {};
      for (const f of form) {
        // Only what was touched: an untouched default is the server's to set,
        // and two people editing different fields do not undo each other.
        if (draft[f.name] !== initial[f.name] || (creating && f.required)) values[f.name] = toValue(f, draft[f.name]);
      }
      if (creating) await api.post(url(`/${schema.name}`), { values });
      else await api.patch(url(`/${schema.name}/${encodeURIComponent(String(row[schema.key]))}`), { values });
      await onSaved(creating);
    } catch (err) {
      setFailure(err instanceof Error && !(err instanceof ApiError) ? err.message : say(err));
      setBusy(false);
    }
  }

  const title = creating ? `Add to ${schema.label.toLowerCase()}` : String(row[schema.title] || row[schema.key]);
  return (
    <Panel title={title} onClose={close}>
      <div className="flex-1 space-y-6 overflow-y-auto px-5 py-5">
        {form.length > 0 && (
          <form id={formId} onSubmit={save} className="grid gap-4">
            {form.map((f) => (
              <Control key={f.name} field={f} value={draft[f.name]} creating={creating}
                name={f.references && row ? names[f.name]?.[String(row[f.name])] : undefined}
                onChange={(v) => setDraft((d) => ({ ...d, [f.name]: v }))} />
            ))}
          </form>
        )}
        {facts.length > 0 && (
          <section>
            <h3 className="mb-2 text-[13px] font-semibold">{form.length ? "Set by the platform" : "Details"}</h3>
            <dl className="divide-y divide-border text-[13px]">
              {facts.map((f) => (
                <div key={f.name} className="grid grid-cols-[9rem_minmax(0,1fr)] gap-3 py-2">
                  <dt className="text-muted">{f.label}</dt>
                  <dd className="max-h-60 overflow-auto whitespace-pre-wrap break-words">
                    {f.kind === "json"
                      ? <pre className="whitespace-pre-wrap font-mono text-xs">{JSON.stringify(row![f.name], null, 2)}</pre>
                      : <Shown field={f} value={row![f.name]} names={names} />}
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        )}
        {!creating && schema.referenced_by.length > 0 && (
          <section>
            <h3 className="mb-2 text-[13px] font-semibold">Related records</h3>
            <ul className="flex flex-wrap gap-2">
              {schema.referenced_by.map((r) => (
                <li key={`${r.table}.${r.field}`}>
                  <button type="button" onClick={() => onFollow(r.table, r.field, String(row[schema.key]))}
                    className="rounded-full border border-border-strong px-3 py-1 text-xs hover:border-muted hover:bg-surface-2">
                    {r.label}{r.as && <span className="text-muted"> as {r.as}</span>}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
      <footer className="border-t border-border px-5 py-4">
        {failure && (
          <p role="alert" className="mb-3 flex gap-2 text-[13px] leading-relaxed text-danger">
            <WarningCircle size={16} className="mt-0.5 shrink-0" aria-hidden />
            {failure}
          </p>
        )}
        <div className="flex items-center gap-2">
          {form.length > 0 && (
            <Button type="submit" form={formId} size="sm" loading={busy} loadingLabel="Saving" disabled={!creating && !dirty}>
              {creating ? "Add" : "Save changes"}
            </Button>
          )}
          <Button variant="ghost" size="sm" onClick={close}>{form.length ? "Cancel" : "Close"}</Button>
          {onDelete && (
            <Button variant="ghost" size="sm" className="ml-auto text-danger" onClick={onDelete}>
              <Trash size={14} aria-hidden />
              Delete
            </Button>
          )}
        </div>
      </footer>
    </Panel>
  );
}

/** Slides in from the right. <dialog> supplies the focus trap and Escape. */
function Panel({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const el = ref.current;
    if (el && !el.open) el.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onMouseDown={(e) => { if (e.target === ref.current) onClose(); }}
      className="plx-drawer m-0 ml-auto h-dvh max-h-none w-full max-w-lg bg-transparent p-0 text-foreground backdrop:bg-background/70"
    >
      <div className="flex h-full flex-col border-l border-border-strong bg-surface">
        <header className="flex items-center justify-between gap-3 border-b border-border px-5 py-4">
          <h2 id={id} className="min-w-0 truncate text-[15px] font-semibold">{title}</h2>
          <Button variant="ghost" size="icon" className="size-8" onClick={onClose} aria-label="Close"><X size={15} aria-hidden /></Button>
        </header>
        {children}
      </div>
    </dialog>
  );
}

const AREA =
  "w-full rounded-(--radius-input) border border-border-strong bg-surface px-3 py-2 text-[13px] leading-relaxed hover:border-faint focus-visible:border-accent focus-visible:outline-none";

function Control({ field: f, value, creating, name, onChange }: {
  field: DataField;
  value: unknown;
  creating: boolean;
  name?: string;
  onChange: (v: unknown) => void;
}) {
  const id = `f-${f.name}`;
  const required = f.required && (creating || !f.secret);
  if (f.kind === "boolean") {
    return (
      <label className="flex items-center gap-2.5 text-[13px]">
        <input type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} className="size-4 accent-(--accent)" />
        {f.label}
      </label>
    );
  }
  const text = String(value ?? "");
  let control;
  if (f.references) {
    control = <ReferencePicker id={id} table={f.references} value={text} name={name} required={required} nullable={f.nullable} onChange={onChange} />;
  } else if (f.kind === "choice") {
    control = (
      <Select id={id} value={text} required={required} onChange={(e) => onChange(e.target.value)}>
        {(f.nullable || text === "") && <option value="">{f.nullable ? "None" : "Choose..."}</option>}
        {f.choices!.map((c) => <option key={c} value={c}>{c}</option>)}
      </Select>
    );
  } else if (f.kind === "longtext" || f.kind === "json") {
    control = (
      <textarea id={id} value={text} required={required} spellCheck={f.kind !== "json"} rows={f.kind === "json" ? 5 : 7}
        onChange={(e) => onChange(e.target.value)} className={cn(AREA, f.kind === "json" && "font-mono text-xs")} />
    );
  } else {
    const type = { integer: "number", datetime: "datetime-local", date: "date" }[f.kind as string] ?? "text";
    control = (
      <Input id={id} type={type} value={text} required={required} maxLength={type === "text" ? f.max_length ?? undefined : undefined}
        autoComplete="off" onChange={(e) => onChange(e.target.value)} className="h-9 text-[13px]" />
    );
  }
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>
        {f.label}
        {(f.nullable || (creating && !required)) && <span className="ml-1.5 font-normal text-muted">optional</span>}
      </Label>
      {control}
      {f.help && !(creating && f.required) && <p className="text-xs text-muted">{f.help}</p>}
    </div>
  );
}

/** Pick a record of another table by name. A native datalist cannot carry the
 * id behind the name, so this is a small combobox: type, arrow keys, Enter. */
function ReferencePicker({ id, table, value, name, required, nullable, onChange }: {
  id: string;
  table: string;
  value: string;
  name?: string;
  required: boolean;
  nullable: boolean;
  onChange: (v: string) => void;
}) {
  const [text, setText] = useState(name ?? value);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [q, setQ] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setQ(open ? text : ""), 180);
    return () => window.clearTimeout(timer);
  }, [text, open]);
  const chosen = useRef(name ?? value);
  const typed = open && text !== chosen.current ? q : "";
  const options = useApi<{ key: string; title: string }[]>(open ? url(`/${table}/options?q=${encodeURIComponent(typed)}`) : null);
  const list = options.data ?? [];

  function pick(o: { key: string; title: string }) {
    chosen.current = o.title;
    setText(o.title);
    setOpen(false);
    onChange(o.key);
  }
  return (
    <div className="relative">
      <Input
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-activedescendant={open && list[active] ? `${id}-${active}` : undefined}
        aria-autocomplete="list"
        autoComplete="off"
        value={text}
        required={required}
        placeholder={nullable ? "None" : "Search by name"}
        className="h-9 text-[13px]"
        onFocus={(e) => { setOpen(true); setActive(0); e.target.select(); }}
        onBlur={() => {
          setOpen(false);
          // Leaving half a name behind would look chosen when it is not.
          if (text === "" && nullable) { chosen.current = ""; onChange(""); }
          else setText(chosen.current);
        }}
        onChange={(e) => { setText(e.target.value); setOpen(true); setActive(0); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setOpen(true);
            setActive((a) => Math.max(0, Math.min(list.length - 1, a + (e.key === "ArrowDown" ? 1 : -1))));
          } else if (e.key === "Enter" && open && list[active]) {
            e.preventDefault();
            pick(list[active]);
          } else if (e.key === "Escape" && open) {
            e.preventDefault();
            e.stopPropagation();
            setOpen(false);
          }
        }}
      />
      {open && (
        <ul id={`${id}-list`} role="listbox" className="absolute inset-x-0 top-full z-10 mt-1 max-h-56 overflow-y-auto rounded-(--radius-input) border border-border-strong bg-surface-2 py-1 shadow-[0_12px_32px_-12px_rgba(0,0,0,0.8)]">
          {options.error && <li className="px-3 py-2 text-xs text-danger">{options.error.message}</li>}
          {options.data && list.length === 0 && <li className="px-3 py-2 text-xs text-muted">Nothing matches</li>}
          {list.map((o, i) => (
            <li key={o.key} id={`${id}-${i}`} role="option" aria-selected={o.key === value}
              onMouseDown={(e) => { e.preventDefault(); pick(o); }} onMouseEnter={() => setActive(i)}
              className={cn("cursor-pointer truncate px-3 py-1.5 text-[13px]", i === active && "bg-surface-3", o.key === value && "text-accent")}>
              {o.title}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// -- deleting ------------------------------------------------------------------

function DeleteDialog({ table, rowKey, onClose, onDeleted }: {
  table: string;
  rowKey: string;
  onClose: () => void;
  onDeleted: (title: string, count: number) => Promise<void>;
}) {
  const path = `/${table}/${encodeURIComponent(rowKey)}`;
  const impact = useApi<DataImpact>(url(`${path}/impact`));
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const el = ref.current;
    if (el && !el.open) el.showModal();
  }, []);
  const d = impact.data;
  const blocked = (d?.blocked.length ?? 0) > 0;
  const more = d?.also_deletes ?? [];

  async function remove() {
    setBusy(true);
    setFailure(null);
    try {
      const done = await api.del<{ deleted: number; title: string }>(url(`${path}?cascade=true`));
      await onDeleted(done.title, done.deleted);
    } catch (err) {
      setFailure(say(err));
      setBusy(false);
    }
  }

  return (
    <dialog ref={ref} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); if (!busy) onClose(); }}
      className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-(--radius-card) border border-border-strong bg-surface p-0 text-foreground backdrop:bg-background/70">
      <div className="p-5">
        <h2 id={id} className="text-[15px] font-semibold">{blocked ? "This cannot be deleted yet" : `Delete ${d?.title ?? "this record"}?`}</h2>
        <div className="mt-2 text-[13px] leading-relaxed text-muted">
          {impact.loading && !d && <p>Checking what depends on it...</p>}
          {impact.error && <p className="text-danger">{impact.error.message}</p>}
          {blocked && d!.blocked.map((b) => <p key={b}>{b}</p>)}
          {d && !blocked && more.length === 0 && <p>Nothing else depends on it. This cannot be undone.</p>}
          {d && !blocked && more.length > 0 && (
            <>
              <p>These records cannot exist without it and will be deleted too. This cannot be undone.</p>
              <ul className="mt-3 divide-y divide-border border-y border-border text-foreground">
                {more.map((m) => (
                  <li key={m.label} className="flex justify-between py-1.5">
                    <span>{m.label}</span>
                    <span className="font-mono tabular-nums">{m.count}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {failure && <p role="alert" className="mt-3 text-danger">{failure}</p>}
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={onClose} disabled={busy} autoFocus>{blocked ? "Close" : "Keep it"}</Button>
          {!blocked && (
            <Button variant="destructive" size="sm" onClick={remove} loading={busy} loadingLabel="Deleting" disabled={!d}>
              {more.length ? `Delete all ${1 + more.reduce((n, m) => n + m.count, 0)}` : "Delete"}
            </Button>
          )}
        </div>
      </div>
    </dialog>
  );
}
