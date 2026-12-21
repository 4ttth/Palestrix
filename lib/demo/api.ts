/*
 * Demo mode (NEXT_PUBLIC_DEMO=1): the API client answers from lib/demo/fixtures.ts instead of fetch().
 * State lives in memory for the tab (and the chosen role in localStorage), so launching a lab, voting or
 * posting a comment visibly works until the page is reloaded. Nothing here calls a server.
 */

import type {
  ChallengeOut, CommentOut, FlagResultOut, InstanceOut, InstanceState, Role, SandboxReportOut, UserOut, WriteupOut,
} from "@/lib/api/types";
import * as F from "./fixtures";

export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";
export const DEMO_FLAG = "CLCTF{demo}";

const ROLE_KEY = "palestrix.demo.role";
export type DemoRole = "student" | "teacher" | "superadmin";
export const DEMO_ROLES: { role: DemoRole; label: string }[] = [
  { role: "student", label: "Student" },
  { role: "teacher", label: "Teacher" },
  { role: "superadmin", label: "Admin" },
];
export function demoRole(): DemoRole {
  if (typeof window === "undefined") return "student";
  const r = window.localStorage.getItem(ROLE_KEY);
  return r === "teacher" || r === "superadmin" ? r : "student";
}
export function setDemoRole(role: DemoRole) {
  window.localStorage.setItem(ROLE_KEY, role);
}

const me = (): UserOut => F.PEOPLE[demoRole()];

// -- in-memory state for the tab --------------------------------------------------------
function seed() {
  return {
  instances: F.seedInstances(),
  reports: F.seedReports(),
  writeups: [...F.WRITEUPS],
  comments: Object.fromEntries(Object.entries(F.COMMENTS).map(([k, v]) => [k, [...v]])) as Record<string, CommentOut[]>,
  challenges: [...F.CHALLENGES],
  voted: new Set<string>(),
  /** instance id -> ms timestamp when its replayed provisioning finishes */
  readyAt: { "demo-lab-ella": Date.now() + 9000 } as Record<string, number>,
  };
}
let seeded: ReturnType<typeof seed> | null = null;
/** Created on first use, so a normal (non-demo) build never runs it. */
const S = () => (seeded ??= seed());

function settle(i: InstanceOut): InstanceOut {
  const at = S().readyAt[i.id];
  if (i.state === "provisioning" && at && Date.now() >= at) {
    i.state = "running";
    i.host = i.host || "10.24.7.58";
    i.port = i.port || 2231;
    i.node = "pve-node-02";
  }
  return i;
}

class DemoError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : "demo");
    this.status = status;
    this.detail = detail;
  }
}
export const isDemoError = (e: unknown): e is DemoError => e instanceof DemoError;

type Handler = (m: RegExpMatchArray, body: unknown, q: URLSearchParams) => unknown;
const routes: [method: string, re: RegExp, h: Handler][] = [];
const on = (method: string, re: RegExp, h: Handler) => routes.push([method, re, h]);

// auth and profile
on("GET", /^\/auth\/me$/, () => me());
on("PATCH", /^\/auth\/me$/, (_m, b) => ({ ...me(), ...(b as object) }));
on("POST", /^\/auth\/(login|register)$/, () => ({ access_token: "demo-session", token_type: "bearer" }));
on("POST", /^\/auth\/password$/, () => undefined);
on("GET", /^\/auth\/api-keys$/, () => F.API_KEYS);
on("POST", /^\/auth\/api-keys$/, (_m, b) => ({ ...F.API_KEYS[0], id: "k-new", name: (b as { name?: string })?.name ?? "New key", prefix: "px_demo_0000", created_at: new Date().toISOString(), key: "px_demo_0000_this-is-a-sample-key-not-a-real-one" }));
on("DELETE", /^\/auth\/api-keys\/[^/]+$/, () => undefined);
on("GET", /^\/auth\/webauthn\/credentials$/, () => F.PASSKEYS);
on("DELETE", /^\/auth\/webauthn\/credentials\/[^/]+$/, () => undefined);
on("POST", /^\/auth\/webauthn\//, () => { throw new DemoError(400, "Passkeys are not available in this demo. Use the sign-in form."); });

// gamification
on("GET", /^\/gamification\/summary$/, () => {
  if (me().role !== "student") throw new DemoError(404, "Staff accounts have no Palestras."); // the topbar then hides the balance
  return F.SUMMARY;
});
on("GET", /^\/gamification\/ledger$/, () => F.LEDGER);
on("GET", /^\/gamification\/leaderboard$/, (_m, _b, q) => (q.get("board") === "community" ? F.COMMUNITY_BOARD : F.PALESTRAS_BOARD).slice(0, Number(q.get("limit") ?? 10)));

// academy
on("GET", /^\/academy\/paths$/, () => F.PATHS);
on("GET", /^\/academy\/paths\/([^/]+)\/modules$/, (m) => F.MODULES[m[1]!] ?? []);
on("GET", /^\/academy\/modules\/([^/]+)$/, (m) => F.moduleDetail(m[1]!) ?? (() => { throw new DemoError(404, "Not found"); })());
on("POST", /^\/academy\/modules\/([^/]+)\/complete$/, (m) => {
  for (const list of Object.values(F.MODULES)) for (const mod of list) if (mod.id === m[1]) mod.completed = true;
  return F.moduleDetail(m[1]!);
});

// labs and instances
on("GET", /^\/labs\/templates$/, () => F.TEMPLATES);
on("POST", /^\/labs\/templates$/, () => F.TEMPLATES[0]);
on("GET", /^\/labs\/vm-templates$/, () => F.VM_TEMPLATES);
on("GET", /^\/instances$/, (_m, _b, q) => {
  const all = S().instances.map(settle);
  return q.get("all_tenants") === "true" ? all : all.filter((i) => i.owner_id === me().id);
});
on("GET", /^\/instances\/access$/, () => F.ACCESS);
on("POST", /^\/instances$/, (_m, b) => {
  const t = F.TEMPLATES.find((x) => x.id === (b as { template_id?: string })?.template_id) ?? F.TEMPLATES[0]!;
  S().instances = S().instances.filter((i) => i.id !== "demo-launch");
  const now = new Date().toISOString();
  const i: InstanceOut = {
    id: "demo-launch", template_id: t.id, owner_id: me().id, tenant_id: me().tenant_id ?? F.TENANT, state: "provisioning", node: "pve-node-02", host: "", port: 0,
    proto: t.access_mode === "gui" ? "https" : "ssh", expires_at: new Date(Date.now() + t.ttl_minutes_default * 60_000).toISOString(), created_at: now,
    kind: t.kind, access_mode: t.access_mode, template_slug: t.slug, template_title: t.title, owner_handle: me().handle,
  };
  S().instances.unshift(i);
  S().readyAt[i.id] = Date.now() + 9000;
  return i;
});
on("GET", /^\/instances\/([^/]+)$/, (m) => {
  const i = S().instances.find((x) => x.id === m[1]);
  if (!i) throw new DemoError(404, "Not found");
  return settle(i);
});
on("POST", /^\/instances\/([^/]+)\/extend$/, (m) => {
  const i = S().instances.find((x) => x.id === m[1])!;
  i.expires_at = new Date(new Date(i.expires_at ?? Date.now()).getTime() + 30 * 60_000).toISOString();
  return i;
});
on("POST", /^\/instances\/([^/]+)\/stop$/, (m) => {
  const i = S().instances.find((x) => x.id === m[1])!;
  i.state = "stopped" as InstanceState;
  return i;
});
on("DELETE", /^\/instances\/([^/]+)$/, (m) => {
  const i = S().instances.find((x) => x.id === m[1]);
  if (i) { i.state = "expired"; i.expires_at = null; }
  return undefined;
});
on("GET", /^\/instances\/([^/]+)\/grading$/, (m) => ({ ...F.GRADING, result: F.GRADING.result && { ...F.GRADING.result, instance_id: m[1]! } }));
on("POST", /^\/instances\/([^/]+)\/grade$/, (m) => ({ ...F.GRADING.result!, id: "gc-new", instance_id: m[1]!, created_at: new Date().toISOString() }));

// courses
on("GET", /^\/courses$/, () => F.COURSES);
on("POST", /^\/courses$/, (_m, b) => ({ ...F.COURSES[0], id: "c-new", ...(b as object), students: 0, assignments: 0 }));
on("GET", /^\/courses\/([^/]+)\/assignments$/, (m) => F.ASSIGNMENTS[m[1]!] ?? []);
on("POST", /^\/courses\/([^/]+)\/assignments$/, (m, b) => ({ ...F.ASSIGNMENTS["c-ethhack"]![1], id: "a-new", course_id: m[1]!, ...(b as object), submissions: 0, graded: 0 }));
on("PATCH", /^\/courses\/([^/]+)\/assignments\/([^/]+)$/, (m, b) => ({ ...(F.ASSIGNMENTS[m[1]!] ?? []).find((a) => a.id === m[2]), ...(b as object) }));
on("GET", /^\/courses\/([^/]+)\/assignments\/([^/]+)\/submissions$/, (m) => F.gradebook(m[2]!));
on("GET", /^\/courses\/([^/]+)\/roster$/, () => F.ROSTER);

// community
on("GET", /^\/community\/writeups$/, () => S().writeups);
on("POST", /^\/community\/writeups$/, (_m, b) => {
  const w: WriteupOut = { id: "demo-new", author_id: me().id, title: "Untitled", body_md: "", tags: [], published: true, created_at: new Date().toISOString(), votes: 0, author_handle: me().handle, comments: 0, ...(b as object) };
  S().writeups = [w, ...S().writeups.filter((x) => x.id !== "demo-new")];
  S().comments["demo-new"] = [];
  return w;
});
on("GET", /^\/community\/writeups\/([^/]+)$/, (m) => {
  const w = S().writeups.find((x) => x.id === m[1]);
  if (!w) throw new DemoError(404, "Not found");
  return w;
});
on("POST", /^\/community\/writeups\/([^/]+)\/vote$/, (m) => {
  const w = S().writeups.find((x) => x.id === m[1])!;
  if (!S().voted.has(w.id)) { S().voted.add(w.id); w.votes += 1; }
  return w;
});
on("GET", /^\/community\/writeups\/([^/]+)\/comments$/, (m) => S().comments[m[1]!] ?? []);
on("POST", /^\/community\/writeups\/([^/]+)\/comments$/, (m, b) => {
  const c: CommentOut = { id: `cm-${Date.now()}`, body: String((b as { body?: string })?.body ?? ""), created_at: new Date().toISOString(), author_handle: me().handle };
  (S().comments[m[1]!] ??= []).push(c);
  const w = S().writeups.find((x) => x.id === m[1]);
  if (w) w.comments += 1;
  return c;
});
on("DELETE", /^\/community\/writeups\/([^/]+)$/, (m) => { S().writeups = S().writeups.filter((x) => x.id !== m[1]); return undefined; });

// compete
on("GET", /^\/compete\/events$/, () => F.EVENTS);
on("POST", /^\/compete\/events$/, (_m, b) => ({ ...F.EVENTS[0], id: "e-new", ...(b as object) }));
on("GET", /^\/compete\/events\/([^/]+)\/challenges$/, (m) => (m[1] === "e-practice" ? S().challenges : []));
on("POST", /^\/compete\/events\/([^/]+)\/challenges$/, (m, b) => ({ ...S().challenges[0], id: "ch-new", event_id: m[1]!, solves: 0, solved: false, first_blood: null, first_blood_at: null, ...(b as object) }));
on("GET", /^\/compete\/events\/([^/]+)\/leaderboard$/, (m) => (m[1] === "e-practice" ? F.EVENT_BOARD : []));
on("POST", /^\/compete\/challenges\/([^/]+)\/submit$/, (m, b): FlagResultOut => {
  const ch = S().challenges.find((c) => c.id === m[1]) as ChallengeOut;
  const flag = String((b as { flag?: string })?.flag ?? "").trim();
  if (flag !== DEMO_FLAG) return { correct: false, first_blood: false, points: 0, palestras: 0 };
  const first = ch.solves === 0;
  Object.assign(ch, { solved: true, solves: ch.solves + 1, ...(first ? { first_blood: me().handle, first_blood_at: new Date().toISOString() } : {}) });
  return { correct: true, first_blood: first, points: ch.points, palestras: Math.round(ch.points / 4) };
});

// sandbox
on("GET", /^\/sandbox\/status$/, () => F.SANDBOX_STATUS);
on("GET", /^\/sandbox\/reports$/, () => S().reports);
on("POST", /^\/sandbox\/(samples|commands)$/, (m, b) => {
  const base = S().reports[0]!;
  const isCmd = m[1] === "commands";
  const r: SandboxReportOut = {
    ...base, id: `sr-${Date.now()}`, filename: isCmd ? "command.ps1" : b instanceof FormData ? ((b.get("file") as File | null)?.name ?? "sample.bin") : "sample.bin",
    state: "completed", created_at: new Date().toISOString(), completed_at: new Date().toISOString(), shared: false, resubmission: false,
    summary: `Demo verdict: this preview replays a stored trace. Nothing you submit is executed or uploaded. ${base.summary}`,
  };
  S().reports = [r, ...S().reports];
  return r;
});
on("POST", /^\/sandbox\/reports\/([^/]+)\/share$/, (m) => { const r = S().reports.find((x) => x.id === m[1])!; r.shared = !r.shared; return r; });
on("GET", /^\/sandbox\/reports\/([^/]+)\/artifacts$/, () => F.ARTIFACTS);
on("GET", /^\/sandbox\/reports\/([^/]+)\/events$/, (m) => demoSandboxEvents(m[1]!));

// admin
on("GET", /^\/admin\/tenants$/, () => F.TENANTS);
on("POST", /^\/admin\/tenants$/, (_m, b) => ({ ...F.TENANTS[2], id: "tenant-new", ...(b as object), instances_active: 0, cpu_active: 0, ram_active_gb: 0 }));
on("PATCH", /^\/admin\/tenants\/([^/]+)$/, (m, b) => ({ ...F.TENANTS.find((t) => t.id === m[1]), ...(b as object) }));
on("DELETE", /^\/admin\/tenants\/([^/]+)$/, (m) => ({ ...F.TENANTS.find((t) => t.id === m[1]), archived: true }));
on("GET", /^\/admin\/cloud$/, () => F.CLOUD);
on("GET", /^\/admin\/isos$/, () => F.ISOS);
on("GET", /^\/admin\/providers$/, () => F.PROVIDERS);
on("POST", /^\/admin\/providers\/([^/]+)\/check$/, (m) => ({ name: m[1]!, ok: true, detail: "Demo: no connection was made. In a real deployment this pings the provider." }));
on("POST", /^\/admin\/reaper\/run$/, () => ({ reaped: [], count: 0 }));
on("GET", /^\/admin\/netbird$/, () => F.NETBIRD);
on("POST", /^\/admin\/netbird\/reap$/, () => ({ reaped: ["old-lab-pc"], kept: 5, errors: [] }));
on("DELETE", /^\/admin\/netbird\/peers\/[^/]+$/, () => undefined);
on("GET", /^\/users$/, () => F.USERS);
on("POST", /^\/users$/, (_m, b) => ({ ...F.USERS[3], id: "u-new", ...(b as object) }));
on("PATCH", /^\/users\/([^/]+)\/(role|tenant)$/, (m, b) => ({ ...F.USERS.find((u) => u.id === m[1]), ...(b as object) }));
on("GET", /^\/plugins$/, () => F.PLUGINS);
on("POST", /^\/plugins\/([^/]+)\/(enable|disable)$/, (m) => ({ ...F.PLUGINS.find((p) => p.id === m[1]), state: m[2] === "enable" ? "enabled" : "disabled" }));

// integrations and grading
on("GET", /^\/integrations\/platforms$/, () => F.PLATFORMS);
on("GET", /^\/integrations\/links$/, (_m, _b, q) => F.LINKS.filter((l) => !q.get("course_id") || l.course_id === q.get("course_id")));
on("POST", /^\/integrations\/links$/, (_m, b) => ({ ...F.LINKS[0], id: "l-new", ...(b as object) }));
on("POST", /^\/integrations\/links\/([^/]+)\/sync$/, () => ({ roster: 32, added: 0, provisioned: 0, removed: 0, skipped: 32 }));
on("GET", /^\/integrations\/links\/([^/]+)\/grades$/, () => F.PASSBACKS);
on("POST", /^\/integrations\/grades\/([^/]+)\/retry$/, (m) => ({ ...F.PASSBACKS.find((p) => p.id === m[1]), status: "pending", attempts: 4 }));
on("GET", /^\/grading\/schemes$/, (_m, _b, q) => F.SCHEMES.filter((s) => !q.get("lab_template_id") || s.lab_template_id === q.get("lab_template_id")));

function demoSandboxEvents(_id: string) {
  const t0 = Date.now() - 3 * 3600_000;
  return F.SANDBOX_EVENTS.map((e, i) => ({ ...e, seq: i + 1, t: new Date(t0 + i * 4000).toISOString() }));
}

/** Answers one API call from the fixtures, after a short pause so loading states read naturally. */
export async function demoRequest<T>(method: string, path: string, body: unknown): Promise<T> {
  const url = new URL(path, "http://demo.invalid");
  const sub = url.pathname.replace(/^\/api\/v1/, "");
  let parsed: unknown = body;
  if (typeof body === "string") { try { parsed = JSON.parse(body); } catch { /* raw */ } }
  await new Promise((r) => setTimeout(r, 120 + Math.random() * 180));
  for (const [m, re, h] of routes) {
    if (m !== method.toUpperCase()) continue;
    const match = sub.match(re);
    if (match) return h(match, parsed, url.searchParams) as T;
  }
  if (method.toUpperCase() === "GET") return [] as T;
  throw new DemoError(400, "Not available in this demo.");
}

/** Replays a provisioning log or a sandbox trace line by line, then reports the settled state. */
export function demoStream<T>(path: string, onData: (row: T) => void, onState?: (s: string) => void): () => void {
  const timers: ReturnType<typeof setTimeout>[] = [];
  const reduce = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const lab = path.match(/^\/api\/v1\/instances\/([^/]+)\/logs\/stream$/);
  if (lab) {
    const id = lab[1]!;
    const i = S().instances.find((x) => x.id === id);
    const pending = S().readyAt[id] && Date.now() < S().readyAt[id]!;
    const step = pending ? Math.max(400, (S().readyAt[id]! - Date.now()) / F.PROVISION_LOG.length) : 0;
    const start = i ? new Date(i.created_at).getTime() : Date.now();
    F.PROVISION_LOG.forEach((row, k) => {
      const t = new Date(start + k * 2600).toISOString();
      timers.push(setTimeout(() => onData({ ...row, t } as T), reduce || !pending ? k * 30 : (k + 1) * step));
    });
    const done = reduce || !pending ? F.PROVISION_LOG.length * 30 + 50 : (F.PROVISION_LOG.length + 1) * step;
    timers.push(setTimeout(() => onState?.(i ? settle(i).state : "unknown"), done));
  } else {
    const rows = demoSandboxEvents("");
    rows.forEach((row, k) => timers.push(setTimeout(() => onData(row as T), reduce ? 0 : k * 350)));
    timers.push(setTimeout(() => onState?.("completed"), reduce ? 10 : rows.length * 350 + 100));
  }
  return () => timers.forEach(clearTimeout);
}

/** Local copies of the marketing images (code-drawn placeholders) so the demo makes no third-party requests. */
export function demoImage(src: string): string {
  if (!DEMO) return src;
  const base = process.env.NEXT_PUBLIC_BASE_PATH ?? "";
  const pic = src.match(/picsum\.photos\/seed\/([^/]+)\//);
  if (pic) return `${base}/demo/${pic[1]}.svg`;
  const icon = src.match(/cdn\.simpleicons\.org\/([^/]+)\//);
  if (icon) return `${base}/demo/${icon[1]}.svg`;
  return src;
}

export type { Role };
