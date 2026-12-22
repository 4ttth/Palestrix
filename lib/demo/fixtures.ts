/*
 * SAMPLE DATA for the works.ssecka.tech demo build (NEXT_PUBLIC_DEMO=1).
 * Every person, handle, course and number here is made up. Shapes follow lib/api/types.ts exactly, so the
 * product surfaces render them as if they came from /api/v1. Nothing in this file is used by a normal build.
 */

import type {
  ApiKeyOut, AssignmentOut, ChallengeOut, CloudOut, CommentOut, CourseOut, CtfEventOut, ExternalLinkOut,
  GamificationSummaryOut, GradebookRowOut, GradePassbackOut, GradingSchemeOut, InstanceGradingOut, InstanceLogOut,
  InstanceOut, IntegrationPlatformOut, LabTemplateOut, LeaderboardEntryOut, LeaderboardRowOut, LedgerEntryOut,
  ModuleDetailOut, ModuleOut, NetBirdStatusOut, PasskeyOut, PathOut, PluginOut, ProviderOut, RemoteAccessOut,
  Role, RosterRowOut, SandboxArtifactOut, SandboxEventOut, SandboxReportOut, SandboxStatusOut, StoredObjectOut,
  TenantOut, UserOut, VmTemplateOut, WriteupOut,
} from "@/lib/api/types";

const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;
export const ago = (ms: number) => new Date(Date.now() - ms).toISOString();
export const ahead = (ms: number) => new Date(Date.now() + ms).toISOString();

export const TENANT = "hau-bscs-3a";

// -- people ---------------------------------------------------------------------

export const PEOPLE: Record<"student" | "teacher" | "superadmin", UserOut> = {
  student: { id: "u-aster", handle: "aster_vyn", name: "Aster Villanueva", email: "aster.vyn@demo.palestrix.test", role: "student", tenant_id: TENANT, created_at: ago(120 * DAY) },
  teacher: { id: "u-dr-lim", handle: "prof_lim", name: "Prof. Dana Lim", email: "dana.lim@demo.palestrix.test", role: "teacher", tenant_id: TENANT, created_at: ago(400 * DAY) },
  superadmin: { id: "u-range", handle: "range_admin", name: "Range Admin", email: "range.admin@demo.palestrix.test", role: "superadmin", tenant_id: null, created_at: ago(500 * DAY) },
};

const ROSTER_NAMES: [string, string][] = [
  ["aster_vyn", "Aster Villanueva"], ["kiko_sec", "Kiko Ramos"], ["mara.dev", "Mara Dizon"], ["jun_r00t", "Jun Ocampo"], ["lia_pkt", "Lia Mendoza"],
  ["bea_hex", "Bea Navarro"], ["tonio_xss", "Tonio Garcia"], ["ella_dfir", "Ella Torres"], ["rafa_nmap", "Rafa Cruz"], ["nina_sigma", "Nina Bautista"],
  ["ced_blue", "Ced Aquino"], ["pia_yara", "Pia Santos"],
];
export const USERS: UserOut[] = [
  PEOPLE.superadmin, PEOPLE.teacher,
  ...ROSTER_NAMES.map(([handle, name], i) => ({
    id: i === 0 ? "u-aster" : `u-${handle.replace(/[^a-z0-9]/g, "")}`, handle, name,
    email: `${handle.replace(/[^a-z0-9]/g, ".")}@demo.palestrix.test`, role: "student" as Role,
    tenant_id: i < 9 ? TENANT : "hau-bsit-4b", created_at: ago((150 - i * 7) * DAY),
  })),
  { id: "u-ta-joy", handle: "ta_joy", name: "Joy Reyes", email: "joy.reyes@demo.palestrix.test", role: "teacher", tenant_id: "hau-bsit-4b", created_at: ago(300 * DAY) },
];

// -- gamification -----------------------------------------------------------------

export const SUMMARY: GamificationSummaryOut = {
  user_id: "u-aster", handle: "aster_vyn", palestras: 1240, lifetime_earned: 1890, spent: 650, streak_days: 6,
  longest_streak: 14, community_score: 38, first_bloods: 2, rank: 4,
};

export const LEDGER: LedgerEntryOut[] = [
  { delta: 120, reason: "module.completed", ref: "soc-analyst/log-triage", created_at: ago(3 * HOUR) },
  { delta: 75, reason: "flag.captured", ref: "clctf-practice/robots-cache", created_at: ago(9 * HOUR) },
  { delta: 50, reason: "first_blood.bonus", ref: "clctf-practice/robots-cache", created_at: ago(9 * HOUR) },
  { delta: -40, reason: "instance.extended", ref: "log-triage", created_at: ago(26 * HOUR) },
  { delta: 30, reason: "writeup.published", ref: "Reading auth.log without crying", created_at: ago(2 * DAY) },
  { delta: 25, reason: "streak.weekly", ref: null, created_at: ago(4 * DAY) },
];

export const PALESTRAS_BOARD: LeaderboardEntryOut[] = [
  { rank: 1, handle: "ella_dfir", score: 2210, delta: 140, first_bloods: 5, streak_days: 21 },
  { rank: 2, handle: "kiko_sec", score: 1985, delta: 90, first_bloods: 3, streak_days: 9 },
  { rank: 3, handle: "jun_r00t", score: 1460, delta: 60, first_bloods: 4, streak_days: 3 },
  { rank: 4, handle: "aster_vyn", score: 1240, delta: 195, first_bloods: 2, streak_days: 6 },
  { rank: 5, handle: "mara.dev", score: 1105, delta: 30, first_bloods: 1, streak_days: 12 },
];
export const COMMUNITY_BOARD: LeaderboardEntryOut[] = [
  { rank: 1, handle: "ella_dfir", score: 64, delta: 6, first_bloods: 0, streak_days: 21 },
  { rank: 2, handle: "aster_vyn", score: 38, delta: 4, first_bloods: 0, streak_days: 6 },
  { rank: 3, handle: "bea_hex", score: 31, delta: 2, first_bloods: 0, streak_days: 4 },
  { rank: 4, handle: "prof_lim", score: 27, delta: 1, first_bloods: 0, streak_days: 0 },
];

// -- academy ---------------------------------------------------------------------

export const PATHS: PathOut[] = [
  { id: "p-soc", slug: "soc-analyst", title: "SOC Analyst", hours: 38 },
  { id: "p-web", slug: "web-exploitation", title: "Web Exploitation", hours: 30 },
  { id: "p-net", slug: "network-defense", title: "Network Defense", hours: 26 },
  { id: "p-dfir", slug: "digital-forensics", title: "Digital Forensics", hours: 32 },
];

type ModSeed = [title: string, summary: string, award: number, done: boolean, lab: string | null];
const MODS: Record<string, ModSeed[]> = {
  "soc-analyst": [
    ["What a SOC actually does", "Tiers, shifts, and the life of an alert from SIEM to ticket.", 40, true, null],
    ["Log triage on a Linux host", "Read auth.log, find the brute force, prove it with counts.", 120, true, "log-triage"],
    ["Windows event logs", "4624, 4625, 4688: the three IDs that tell most stories.", 120, false, "win-events"],
    ["Writing your first detection", "Turn what you found into a Sigma rule a colleague can run.", 150, false, null],
    ["Incident report", "Write it so a manager understands it and a responder can act on it.", 90, false, null],
  ],
  "web-exploitation": [
    ["HTTP, really", "Requests, cookies and what the server believes about you.", 40, true, null],
    ["SQL injection by hand", "From a single quote to dumping a table, then fixing the query.", 150, false, "web-sqli"],
    ["Cross-site scripting", "Reflected, stored, and why output encoding matters.", 120, false, "web-xss"],
    ["Access control", "IDOR and the endpoints nobody linked to.", 120, false, null],
  ],
  "network-defense": [
    ["Reading a packet capture", "Wireshark filters that find the story in a busy capture.", 90, true, "pcap-hunt"],
    ["Firewall rules that hold", "Default deny, then open only what the service needs.", 120, false, "fw-lab"],
    ["Segmentation", "VLANs, tenants and why the lab network is isolated.", 90, false, null],
  ],
  "digital-forensics": [
    ["Evidence handling", "Hashes, chain of custody, and working on a copy.", 60, false, null],
    ["Disk images", "Mount read-only, carve deleted files, build a timeline.", 150, false, "disk-carve"],
    ["Memory forensics", "Processes, network sockets and injected code in a RAM dump.", 150, false, null],
  ],
};
export const MODULES: Record<string, ModuleOut[]> = Object.fromEntries(
  PATHS.map((p) => [
    p.slug,
    MODS[p.slug]!.map(([title, summary, award, done, lab], i) => ({
      id: `m-${p.slug}-${i + 1}`, path_id: p.id, title, position: i + 1, palestras_award: award, completed: done, summary,
      has_body: true, lab_slug: lab, pass_percent: lab ? 70 : 0, gated: !!lab,
    })),
  ])
);

export function moduleDetail(id: string): ModuleDetailOut | null {
  for (const p of PATHS) {
    const list = MODULES[p.slug]!;
    const i = list.findIndex((m) => m.id === id);
    if (i < 0) continue;
    const m = list[i]!;
    const prevOpen = i === 0 || list[i - 1]!.completed;
    return {
      ...m,
      body: `## ${m.title}\n\n${m.summary}\n\n### What you will do\n\n1. Read the short brief below.\n2. ${m.lab_slug ? "Launch the lab from this page. It runs on an isolated network for your tenant." : "Work through the examples and answer the check questions."}\n3. ${m.gated ? `Pass the automated check with at least ${m.pass_percent}% to complete the module.` : "Mark the module complete when you are done."}\n\n### Brief\n\nThis is sample lesson text for the demo build. In the real academy each module is written by the course team and can include code blocks, screenshots and short quizzes.\n\n\`\`\`bash\ngrep -c "Failed password" /var/log/auth.log\n\`\`\`\n`,
      lab: m.lab_slug
        ? { slug: m.lab_slug, title: TEMPLATES.find((t) => t.slug === m.lab_slug)?.title ?? m.lab_slug, available: true, scheme_published: true, pass_percent: m.pass_percent, best_percent: m.completed ? 100 : i === 2 ? 40 : null, passed: m.completed }
        : null,
      locked_reason: prevOpen ? "" : "Finish the previous module first.",
    };
  }
  return null;
}

// -- labs and instances --------------------------------------------------------------

export const TEMPLATES: LabTemplateOut[] = [
  { id: "t-log-triage", slug: "log-triage", title: "Log triage: Linux auth logs", kind: "docker", access_mode: "no-gui", ttl_minutes_default: 90, ttl_minutes_max: 180, cpu: 1, ram_gb: 1, owner_id: "u-dr-lim" },
  { id: "t-web-sqli", slug: "web-sqli", title: "Web: SQL injection playground", kind: "docker", access_mode: "no-gui", ttl_minutes_default: 60, ttl_minutes_max: 120, cpu: 1, ram_gb: 2, owner_id: "u-dr-lim" },
  { id: "t-kali", slug: "kali-desktop", title: "Kali desktop", kind: "proxmox", access_mode: "gui", ttl_minutes_default: 120, ttl_minutes_max: 240, cpu: 2, ram_gb: 4, owner_id: "u-range" },
  { id: "t-pcap", slug: "pcap-hunt", title: "PCAP hunt: dorm Wi-Fi", kind: "docker", access_mode: "no-gui", ttl_minutes_default: 60, ttl_minutes_max: 120, cpu: 1, ram_gb: 1, owner_id: "u-dr-lim" },
  { id: "t-win", slug: "win-events", title: "Windows event log workstation", kind: "proxmox", access_mode: "gui", ttl_minutes_default: 90, ttl_minutes_max: 180, cpu: 2, ram_gb: 4, owner_id: "u-range" },
];

export const PROVISION_LOG: Omit<InstanceLogOut, "t">[] = [
  { level: "info", msg: "queue: job accepted (tenant hau-bscs-3a, quota 2/3 instances)" },
  { level: "info", msg: "docker: pulling registry.palestrix.local/labs/log-triage:1.4" },
  { level: "info", msg: "docker: layer 7f3a2c11 extracted (34.2 MB)" },
  { level: "info", msg: "network: attached to isolated bridge net-hau-bscs-3a" },
  { level: "info", msg: "firewall: tenant egress policy applied (deny-all, allow 10.24.7.0/24)" },
  { level: "info", msg: "container: started, healthcheck 1/3" },
  { level: "ok", msg: "healthcheck passed, ssh exposed on 10.24.7.31:2211" },
  { level: "ok", msg: "instance running, TTL reaper armed for 90 min" },
  { level: "warn", msg: "demo: this is a replay. No machine was started for this preview." },
];

function inst(id: string, t: LabTemplateOut, owner: UserOut, state: InstanceOut["state"], startedMsAgo: number, host = "10.24.7.31", port = 2211): InstanceOut {
  return {
    id, template_id: t.id, owner_id: owner.id, tenant_id: owner.tenant_id ?? TENANT, state, node: state === "requested" ? "" : "pve-node-02",
    host: state === "running" ? host : "", port: state === "running" ? port : 0, proto: t.access_mode === "gui" ? "https" : "ssh",
    expires_at: state === "running" || state === "provisioning" ? ahead(t.ttl_minutes_default * MIN - startedMsAgo) : null,
    created_at: ago(startedMsAgo), kind: t.kind, access_mode: t.access_mode, template_slug: t.slug, template_title: t.title, owner_handle: owner.handle,
  };
}
const T = (slug: string) => TEMPLATES.find((t) => t.slug === slug)!;
const U = (handle: string) => USERS.find((u) => u.handle === handle)!;

/** The instance ids the static export pre-renders /labs/<id> for. "demo-launch" is reused for every new launch. */
export const LAB_IDS = ["demo-lab-1", "demo-launch", "demo-lab-kiko", "demo-lab-ella"];

export function seedInstances(): InstanceOut[] {
  return [
    inst("demo-lab-1", T("log-triage"), PEOPLE.student, "running", 28 * MIN),
    inst("demo-lab-kiko", T("web-sqli"), U("kiko_sec"), "running", 12 * MIN, "10.24.7.44", 2219),
    inst("demo-lab-ella", T("kali-desktop"), U("ella_dfir"), "provisioning", 1 * MIN),
  ];
}

export const ACCESS: RemoteAccessOut = {
  kind: "netbird", configured: true, management_url: "https://netbird.demo.palestrix.test", network_name: "palestrix-labs",
  setup_key_url: "https://netbird.demo.palestrix.test/setup-keys", docs_url: "https://docs.netbird.io/how-to/getting-started",
  setup_key: "DEMO-SETUP-KEY-NOT-REAL", join_command: "netbird up --setup-key DEMO-SETUP-KEY-NOT-REAL --management-url https://netbird.demo.palestrix.test",
  lab_username: "student", lab_password: "demo-only",
};

export const GRADING: InstanceGradingOut = {
  scheme_kind: "diff", scheme_status: "published",
  rubric: [
    { key: "src", title: "Brute-force source identified", weight_percent: 40 },
    { key: "fw", title: "Firewall rule blocks the source", weight_percent: 30 },
    { key: "report", title: "Findings saved to ~/report.md", weight_percent: 30 },
  ],
  result: {
    id: "gc-1", instance_id: "demo-lab-1", total_percent: 40, trigger: "student", created_at: ago(6 * MIN),
    items: [
      { key: "src", title: "Brute-force source identified", weight_percent: 40, passed: true },
      { key: "fw", title: "Firewall rule blocks the source", weight_percent: 30, passed: false },
      { key: "report", title: "Findings saved to ~/report.md", weight_percent: 30, passed: false },
    ],
  },
};

// -- courses ------------------------------------------------------------------------

export const COURSES: CourseOut[] = [
  { id: "c-ethhack", code: "IT 343", title: "Ethical Hacking", section: "BSCS 3A", tenant_id: TENANT, teacher_id: "u-dr-lim", students: 32, assignments: 4 },
  { id: "c-netsec", code: "CS 312", title: "Network Security", section: "BSCS 3A", tenant_id: TENANT, teacher_id: "u-dr-lim", students: 30, assignments: 3 },
];
export const ASSIGNMENTS: Record<string, AssignmentOut[]> = {
  "c-ethhack": [
    { id: "a-1", course_id: "c-ethhack", title: "Lab 1: Log triage", kind: "lab", due_at: ahead(3 * DAY), lab_template_id: "t-log-triage", storage_key: null, status: "open", submissions: 21, graded: 14 },
    { id: "a-2", course_id: "c-ethhack", title: "Recon worksheet", kind: "file", due_at: ahead(6 * DAY), lab_template_id: null, storage_key: "assignments/recon-worksheet.pdf", status: "open", submissions: 9, graded: 0 },
    { id: "a-3", course_id: "c-ethhack", title: "Quiz: OWASP Top 10", kind: "quiz", due_at: ago(2 * DAY), lab_template_id: null, storage_key: null, status: "closed", submissions: 31, graded: 31 },
    { id: "a-4", course_id: "c-ethhack", title: "Writeup: one CTF challenge", kind: "writeup", due_at: ahead(10 * DAY), lab_template_id: null, storage_key: null, status: "open", submissions: 4, graded: 1 },
  ],
  "c-netsec": [
    { id: "a-5", course_id: "c-netsec", title: "PCAP hunt", kind: "lab", due_at: ahead(2 * DAY), lab_template_id: "t-pcap", storage_key: null, status: "open", submissions: 17, graded: 10 },
    { id: "a-6", course_id: "c-netsec", title: "Firewall policy design", kind: "file", due_at: ahead(8 * DAY), lab_template_id: null, storage_key: null, status: "open", submissions: 3, graded: 0 },
    { id: "a-7", course_id: "c-netsec", title: "Quiz: TCP/IP", kind: "quiz", due_at: ago(9 * DAY), lab_template_id: null, storage_key: null, status: "archived", submissions: 30, graded: 30 },
  ],
};
export const ROSTER: RosterRowOut[] = USERS.filter((u) => u.role === "student" && u.tenant_id === TENANT).map((u, i) => ({
  user_id: u.id, handle: u.handle, name: u.name, email: u.email, enrolled_at: ago((60 - i) * DAY),
}));
export function gradebook(assignmentId: string): GradebookRowOut[] {
  return ROSTER.slice(0, 7).map((r, i) => ({
    submission_id: `s-${assignmentId}-${i}`, user_id: r.user_id, handle: r.handle, name: r.name, grade: i < 4 ? [92, 85, 100, 70][i]! : null,
    submitted_at: ago((i + 1) * 5 * HOUR),
    auto: i < 5 ? { id: `gc-${assignmentId}-${i}`, instance_id: `i-${i}`, total_percent: [100, 70, 100, 70, 40][i]!, trigger: "stop", created_at: ago((i + 1) * 5 * HOUR), items: GRADING.rubric.map((it, k) => ({ ...it, passed: k <= (i % 3) })) } : null,
  }));
}
export const PLATFORMS: IntegrationPlatformOut[] = [
  { id: "canvas", name: "Canvas LMS", issuer: "https://canvas.demo.palestrix.test", features: ["roster", "grades"], ephemeral_key: true },
];
export const LINKS: ExternalLinkOut[] = [
  { id: "l-1", course_id: "c-ethhack", platform: "canvas", external_course_id: "48213", context_id: "ctx-48213", context_title: "IT 343 Ethical Hacking (BSCS 3A)", last_synced_at: ago(5 * HOUR), created_at: ago(40 * DAY), grades_pending: 2, grades_delivered: 46, grades_failed: 1 },
];
export const PASSBACKS: GradePassbackOut[] = [
  { id: "gp-1", assignment_id: "a-1", user_id: "u-kikosec", score_given: 70, score_maximum: 100, status: "failed", attempts: 3, next_attempt_at: ahead(2 * HOUR), receipt: "", error: "Canvas answered 409: assignment is locked", created_at: ago(5 * HOUR), delivered_at: null, student_handle: "kiko_sec", assignment_title: "Lab 1: Log triage" },
  { id: "gp-2", assignment_id: "a-1", user_id: "u-aster", score_given: 92, score_maximum: 100, status: "delivered", attempts: 1, next_attempt_at: ago(4 * HOUR), receipt: "canvas:sub/88213", error: null, created_at: ago(4 * HOUR), delivered_at: ago(4 * HOUR), student_handle: "aster_vyn", assignment_title: "Lab 1: Log triage" },
  { id: "gp-3", assignment_id: "a-1", user_id: "u-marade", score_given: 100, score_maximum: 100, status: "pending", attempts: 0, next_attempt_at: ahead(10 * MIN), receipt: "", error: null, created_at: ago(20 * MIN), delivered_at: null, student_handle: "mara.dev", assignment_title: "Lab 1: Log triage" },
];
export const SCHEMES: GradingSchemeOut[] = [
  {
    id: "gs-1", lab_template_id: "t-log-triage", kind: "diff", status: "published", created_at: ago(20 * DAY), published_at: ago(19 * DAY),
    analysis: { differences: 3, changes: [{ path: "/etc/iptables/rules.v4", change: "modified" }, { path: "/home/student/report.md", change: "added" }, { path: "/var/log/auth.log", change: "modified" }] },
    items: GRADING.rubric.map((r, i) => ({ id: `ri-${i}`, key: r.key, title: r.title, detail: "", weight_percent: r.weight_percent, position: i + 1, paths: ["/home/student/report.md"], win_filename: null })),
  },
];
export const VM_TEMPLATES: VmTemplateOut[] = [
  { name: "kali-2026.3", vmid: 9001, cpu: 2, ram_mb: 4096 },
  { name: "win10-forensics", vmid: 9002, cpu: 2, ram_mb: 6144 },
  { name: "ubuntu-24.04-base", vmid: 9003, cpu: 1, ram_mb: 2048 },
];

// -- community -------------------------------------------------------------------------

export const WRITEUPS: WriteupOut[] = [
  { id: "w-1", author_id: "u-aster", title: "Reading auth.log without crying", body_md: "## The problem\n\nThe log-triage lab hands you a 40,000-line `auth.log`. Scrolling is not a strategy.\n\n## What worked\n\n```bash\ngrep \"Failed password\" auth.log | awk '{print $11}' | sort | uniq -c | sort -rn | head\n```\n\nOne address had 388 failures in nine minutes. That is your brute force.\n\n## What I would do next time\n\nCheck for a *successful* login from the same address before writing the report.", tags: ["soc", "linux", "logs"], published: true, created_at: ago(2 * DAY), votes: 24, author_handle: "aster_vyn", comments: 3 },
  { id: "w-2", author_id: "u-elladfir", title: "Carving a deleted PNG from a disk image", body_md: "Use `fls -rd` to list deleted entries, then `icat` the inode. The magic bytes `89 50 4E 47` confirm it before you open it.", tags: ["dfir", "disk"], published: true, created_at: ago(4 * DAY), votes: 41, author_handle: "ella_dfir", comments: 5 },
  { id: "w-3", author_id: "u-junr00t", title: "SQLi playground: why ORDER BY tells you the column count", body_md: "Increase `ORDER BY n` until the page errors. The last number that worked is the column count you need for `UNION SELECT`.", tags: ["web", "sqli"], published: true, created_at: ago(6 * DAY), votes: 17, author_handle: "jun_r00t", comments: 1 },
  { id: "w-4", author_id: "u-dr-lim", title: "How the automated checks grade your lab", body_md: "When you press Check, Palestrix compares your VM against the reference: files added, changed or removed. Each rubric line has a weight. Partial credit is normal.", tags: ["guide"], published: true, created_at: ago(9 * DAY), votes: 33, author_handle: "prof_lim", comments: 2 },
];
export const WRITEUP_IDS = [...WRITEUPS.map((w) => w.id), "demo-new"];
export const COMMENTS: Record<string, CommentOut[]> = {
  "w-1": [
    { id: "cm-1", body: "The uniq -c trick saved me twenty minutes. Thanks.", created_at: ago(30 * HOUR), author_handle: "lia_pkt" },
    { id: "cm-2", body: "Add `zgrep` for the rotated logs too.", created_at: ago(26 * HOUR), author_handle: "ella_dfir" },
    { id: "cm-3", body: "Good writeup. For the report, include the time window of the attack.", created_at: ago(20 * HOUR), author_handle: "prof_lim" },
  ],
  "w-2": [{ id: "cm-4", body: "icat was the missing piece for me.", created_at: ago(3 * DAY), author_handle: "bea_hex" }],
  "w-3": [{ id: "cm-5", body: "Also works with GROUP BY on some databases.", created_at: ago(5 * DAY), author_handle: "tonio_xss" }],
  "w-4": [{ id: "cm-6", body: "Can we re-run the check after fixing something?", created_at: ago(8 * DAY), author_handle: "rafa_nmap" }],
};

// -- compete --------------------------------------------------------------------------

export const EVENTS: CtfEventOut[] = [
  { id: "e-practice", title: "CLCTF Practice Round", starts_at: ago(2 * DAY), ends_at: ahead(5 * DAY), tenant_id: null },
  { id: "e-weekly", title: "Friday Night Flags", starts_at: ago(14 * DAY), ends_at: ago(13 * DAY), tenant_id: TENANT },
];
type ChSeed = [title: string, cat: string, pts: number, solves: number, fb: string | null, solved: boolean];
const CH: ChSeed[] = [
  ["robots.txt remembers", "web", 100, 41, "aster_vyn", true], ["Cookie monster", "web", 200, 19, "kiko_sec", false], ["Login without knocking", "web", 300, 7, "jun_r00t", false],
  ["Caesar at the canteen", "crypto", 100, 52, "mara.dev", true], ["Small e, big problem", "crypto", 400, 3, "ella_dfir", false],
  ["Lost in the logs", "forensics", 200, 23, "ella_dfir", true], ["Carve it out", "forensics", 300, 9, "bea_hex", false],
  ["Dorm Wi-Fi", "network", 200, 15, "lia_pkt", false], ["Stack smash 101", "pwn", 500, 1, "jun_r00t", false],
];
export const CHALLENGES: ChallengeOut[] = CH.map(([title, category, points, solves, fb, solved], i) => ({
  id: `ch-${i + 1}`, event_id: "e-practice", title, category, points, description: "", nice: "", solves, first_blood: fb, first_blood_at: fb ? ago((40 - i * 3) * HOUR) : null, solved,
}));
export const EVENT_BOARD: LeaderboardRowOut[] = [
  ["ella_dfir", 1500, 3], ["jun_r00t", 1300, 2], ["kiko_sec", 1100, 1], ["aster_vyn", 400, 1], ["bea_hex", 700, 1], ["mara.dev", 600, 1], ["lia_pkt", 500, 1], ["tonio_xss", 300, 0],
].sort((a, b) => (b[1] as number) - (a[1] as number)).map(([handle, score, fb], i) => ({ rank: i + 1, handle: handle as string, score: score as number, first_bloods: fb as number }));

// -- sandbox ----------------------------------------------------------------------------

export const SANDBOX_STATUS: SandboxStatusOut = { enabled: true, detonator: "cape-lite", live: false, max_sample_mb: 32, wall_clock_seconds: 120, max_command_chars: 2000, shells: ["powershell", "bash"] };
export const SANDBOX_EVENTS: Omit<SandboxEventOut, "seq" | "t">[] = [
  { category: "static", level: "info", msg: "file type: PE32 executable (GUI) Intel 80386", data: {} },
  { category: "static", level: "warn", msg: "entropy 7.91: section .text looks packed", data: { entropy: 7.91 } },
  { category: "process", level: "info", msg: "spawned invoice_q3.exe (pid 4412)", data: { pid: 4412 } },
  { category: "process", level: "warn", msg: "powershell.exe -enc JABzAD0A... launched by pid 4412", data: { pid: 4520 } },
  { category: "file", level: "warn", msg: "wrote C:\\Users\\Public\\upd.ps1", data: {} },
  { category: "network", level: "alert", msg: "DNS query cdn-upd.example.invalid, then TCP 203.0.113.9:443", data: {} },
  { category: "system", level: "alert", msg: "persistence: HKCU Run key 'updater' set", data: {} },
  { category: "memory", level: "alert", msg: "RWX region in rundll32.exe (likely injection)", data: {} },
  { category: "system", level: "ok", msg: "demo: replayed trace, nothing was executed for this preview", data: {} },
];
export function seedReports(): SandboxReportOut[] {
  return [
    {
      id: "sr-1", sample_sha256: "9f2c4e7a1b0d3c58e6f7a9b2c1d0e3f4a5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d0", filename: "invoice_q3.exe", size: 418_304, media_type: "application/x-dosexec",
      magic: "PE32 executable (GUI) Intel 80386", detonator: "cape-lite", state: "completed", verdict: "malicious", score: 9.1, family: "Generic downloader",
      summary: "Downloads a second stage over HTTPS, sets a Run key for persistence and injects into rundll32.", mitre: ["T1059.001", "T1547.001", "T1055", "T1071.001"],
      iocs: { domains: ["cdn-upd.example.invalid"], ips: ["203.0.113.9"], urls: ["https://cdn-upd.example.invalid/s2.bin"] },
      static: { file_type: "PE32", media_type: "application/x-dosexec", size: 418304, entropy: 7.91, packed: true, is_eicar: false, strings_sample: ["upd.ps1", "Software\\Microsoft\\Windows\\CurrentVersion\\Run", "rundll32.exe"], notes: ["UPX-like section names"] },
      shared: true, error: null, created_at: ago(3 * HOUR), completed_at: ago(3 * HOUR - 2 * MIN), submitter_handle: "aster_vyn", events: SANDBOX_EVENTS.length, resubmission: false,
    },
    {
      id: "sr-2", sample_sha256: "1c0d2e3f4a5b6c7d8e9f00112233445566778899aabbccddeeff001122334455", filename: "lab-notes.pdf", size: 88_211, media_type: "application/pdf",
      magic: "PDF document, version 1.7", detonator: "cape-lite", state: "completed", verdict: "clean", score: 0.4, family: null, summary: "Opened in a reader, no scripts, no network activity.",
      mitre: [], iocs: {}, static: { file_type: "PDF", size: 88211, entropy: 5.2, packed: false, is_eicar: false, strings_sample: [], notes: [] },
      shared: false, error: null, created_at: ago(26 * HOUR), completed_at: ago(26 * HOUR - MIN), submitter_handle: "aster_vyn", events: 3, resubmission: false,
    },
  ];
}
export const ARTIFACTS: SandboxArtifactOut[] = [
  { key: "sr-1/pcap/capture.pcapng", size: 182_330, last_modified: ago(3 * HOUR) },
  { key: "sr-1/dropped/upd.ps1", size: 2_114, last_modified: ago(3 * HOUR) },
  { key: "sr-1/screens/0003.png", size: 61_402, last_modified: ago(3 * HOUR) },
];

// -- settings ---------------------------------------------------------------------------

export const API_KEYS: ApiKeyOut[] = [
  { id: "k-1", name: "VS Code lab helper", prefix: "px_demo_7f3a", scopes: ["labs:read", "instances:write"], revoked: false, created_at: ago(20 * DAY) },
];
export const PASSKEYS: PasskeyOut[] = [{ id: "pk-1", created_at: ago(45 * DAY), transports: ["internal", "hybrid"] }];

// -- admin ----------------------------------------------------------------------------------

export const TENANTS: TenantOut[] = [
  { id: TENANT, name: "BSCS 3A", instance_quota: 3, cpu_cap: 48, ram_cap_gb: 96, network_cidr: "10.24.7.0/24", vlan_id: 207, cloud_ref: "pve-pool-bscs3a", archived: false, instances_active: 22, cpu_active: 26, ram_active_gb: 41 },
  { id: "hau-bsit-4b", name: "BSIT 4B", instance_quota: 3, cpu_cap: 40, ram_cap_gb: 80, network_cidr: "10.24.8.0/24", vlan_id: 208, cloud_ref: "pve-pool-bsit4b", archived: false, instances_active: 9, cpu_active: 12, ram_active_gb: 18 },
  { id: "hau-csia", name: "CSIA club", instance_quota: 2, cpu_cap: 16, ram_cap_gb: 32, network_cidr: "10.24.9.0/24", vlan_id: 209, cloud_ref: "pve-pool-csia", archived: false, instances_active: 3, cpu_active: 4, ram_active_gb: 6 },
  { id: "hau-summer-25", name: "Summer bootcamp 2025", instance_quota: 2, cpu_cap: 16, ram_cap_gb: 32, network_cidr: "10.24.10.0/24", vlan_id: 210, cloud_ref: "pve-pool-sb25", archived: true, instances_active: 0, cpu_active: 0, ram_active_gb: 0 },
];
export const CLOUD: CloudOut = { name: "proxmox", tenants: 3, tenants_archived: 1 };
export const ISOS: StoredObjectOut[] = [
  { key: "isos/kali-linux-2026.3-installer-amd64.iso", size: 4_212_000_000, last_modified: ago(30 * DAY), source: "both" },
  { key: "isos/ubuntu-24.04.2-live-server-amd64.iso", size: 2_890_000_000, last_modified: ago(60 * DAY), source: "cluster" },
  { key: "isos/win10-eval-22h2.iso", size: 5_700_000_000, last_modified: ago(90 * DAY), source: "storage" },
];
export const PROVIDERS: ProviderOut[] = [
  { name: "docker", kinds: ["docker"], instances_active: 27 },
  { name: "proxmox", kinds: ["proxmox", "vm"], instances_active: 7 },
];
export const NETBIRD: NetBirdStatusOut = {
  configured: true, management_url: "https://netbird.demo.palestrix.test", network_name: "palestrix-labs", peer_limit: 100, total: 6, connected: 4, students: 5, reapable: 1, error: null,
  peers: [
    { id: "pr-1", name: "range-gw-01", ip: "100.92.0.1", connected: true, last_seen: ago(MIN), os: "linux", groups: ["infra"], is_student: false, is_protected: true },
    { id: "pr-2", name: "aster-laptop", ip: "100.92.4.17", connected: true, last_seen: ago(2 * MIN), os: "windows", groups: ["students"], is_student: true, is_protected: false },
    { id: "pr-3", name: "kiko-thinkpad", ip: "100.92.4.22", connected: true, last_seen: ago(4 * MIN), os: "linux", groups: ["students"], is_student: true, is_protected: false },
    { id: "pr-4", name: "ella-macbook", ip: "100.92.4.31", connected: true, last_seen: ago(9 * MIN), os: "macos", groups: ["students"], is_student: true, is_protected: false },
    { id: "pr-5", name: "mara-pc", ip: "100.92.4.40", connected: false, last_seen: ago(3 * DAY), os: "windows", groups: ["students"], is_student: true, is_protected: false },
    { id: "pr-6", name: "old-lab-pc", ip: "100.92.4.52", connected: false, last_seen: ago(40 * DAY), os: "windows", groups: ["students"], is_student: true, is_protected: false },
  ],
};
export const PLUGINS: PluginOut[] = [
  { id: "palestrix-widget-firstblood", name: "First blood feed", version: "0.3.1", api: "1", source: "plugins/palestrix-widget-firstblood", state: "enabled", error: null, scopes: ["compete:read"], granted_scopes: ["compete:read"], config_required: [], config_optional: ["limit"], config_secret: [] },
  { id: "palestrix-provider-demo", name: "Demo provider", version: "0.1.0", api: "1", source: "plugins/palestrix-provider-demo", state: "disabled", error: null, scopes: ["instances:write"], granted_scopes: [], config_required: ["endpoint"], config_optional: [], config_secret: ["token"] },
];
