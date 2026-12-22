# PalestrIX — Re-Plan and Progress Ledger

**This file is the working contract for anyone — human or model — picking up
this repository.** Read it before touching code. Update it when you finish
work. It is the only place where "what is true right now" is recorded.

- **Branch:** `claude/replan-archive-docs-4d6ahv`
- **Archive snapshot:** branch `archive` @ `e008971` — the complete
  pre-replan state. Never force-push it. Diff against it to recover anything.
- **Last verified:** 2026-09-14

---

## 1. Authority: what wins when sources disagree

The research paper — *GROUP_1_-_Topic_1_Midterm.docx* ("PalestrIX: A Scalable,
Multitenant, Deployment-Agnostic Platform for a Cyber Training Range for
Institutional Learning", Dizon, Flores, Garcia & Olpindo, Holy Angel
University) — **is the contract.** Where the codebase and the paper disagree,
the code changes to match the paper.

Two bounded exceptions, because blind application would damage the paper's own
claims. Both are logged in §5 and await an author decision:

1. Where the paper **contradicts itself**, code cannot satisfy both readings.
2. Where a repo feature is **unclaimed by the paper but load-bearing for a
   stated objective**, deleting it would break the objective it serves.

Everything else: the paper is right, the code is wrong, fix the code.

### Milestone target

**Final build + full evaluation.** The goal is the completed platform with
Track A telemetry and Track B acceptability data actually collected — not a
documentation-only midterm pass. Work is ordered so evaluation can begin as
early as possible, because Track B cannot start until the instrument is
validated and Track A cannot start until the harness exists.

---

## 2. Ground truth (verified 2026-09-14, re-verify before trusting)

| Fact | Value | How to re-verify |
| --- | --- | --- |
| Backend test suite | **101 passed, 0 failed** | `pytest backend/tests -q` |
| Backend size | 77 Python files, ~15,800 lines | `find backend -name '*.py' \| wc -l` |
| Frontend routes | 16 pages | `find app -name 'page.tsx'` |
| Role model | 4 roles: student, teacher, admin, **superadmin** | `backend/palestrix/models.py:45` |
| Perf/telemetry harness | **does not exist** | `grep -rl "replicate\|sysstat" .` → no hits |
| ISO 25010 instrument | **does not exist** | `grep -rl "25010\|Cronbach" .` → no hits |
| Provider kinds | Proxmox → `vm`, Docker → `container`, demo → both | `grep -n 'kinds = ' backend/palestrix/**/*.py` |
| VirtualBox adapter | **does not exist** | `ls backend/palestrix/orchestration/` |

> **Setup trap.** From a clean checkout the suite reports **4 failures** in
> `test_plugins.py`. They are not defects. `provider-demo` is found through
> *entry-point* discovery, so the reference plugin must be installed first:
>
> ```bash
> pip install -r backend/requirements-dev.txt
> pip install -e plugins/palestrix-provider-demo   # ← the undocumented step
> pytest backend/tests -q                          # → 101 passed
> ```
>
> This matters beyond convenience: the paper's Table 3 closes every increment
> on "the whole accumulated test suite passes". That criterion is currently
> not reproducible from a clean clone. See **G-06**.

---

## 3. Increment map — paper Table 3 ↔ repository

The paper defines **8 increments**. The repo was built in **9 labelled phases**
(it carries a "Phase 2b"). Paper Increment 8 merges repo Phases 7 and 8.
Because the paper is the contract, the repo renumbers to 1–8. See **G-03**.

| Paper increment | Subsystem (paper Table 3) | Repo phase | Closing tests | State |
| --- | --- | --- | --- | --- |
| 1 | Frontend surfaces, locked design system, deployment docs | Phase 1 | Production build of every route | Built |
| 2 | Core service: passkey auth, RBAC, versioned API, M2M auth, webhook/event bus, object storage | Phase 2 | `test_auth.py`, `test_rbac.py` | Built |
| 3 | Plugin framework: manifest discovery, capability scoping, encrypted config, crash isolation, UI slots | Phase 2b | `test_plugins.py` + 2 reference plugins | Built |
| 4 | Gamification: append-only ledger, daily caps, solve-scaled awards, first blood, writeups, streaks, decayed community score, leaderboards | Phase 3 | `test_gamification.py`, `test_compete.py` | Built |
| 5 | Orchestration: provider abstraction, Docker + Proxmox VE adapters, log stream, TTL reaper | Phase 4 | `test_orchestration.py`, `test_provider_check.py` | Built |
| 6 | Feature surfaces wired to the versioned API, real ceremonies, session-guarded routing, server-authoritative countdowns | Phase 5 | `test_surfaces.py`, `test_management.py` | Built |
| 7 | Malware sandbox: static pre-analysis, ATT&CK verdict, behavior timeline, sealed storage, gated export | Phase 6 | `test_sandbox.py` | Built |
| 8 | Multitenancy + hardening + Canvas LTI 1.3 | Phases 7 **and** 8 | `test_tenancy.py`, `test_integrations.py` | Built |

**All eight increments are functionally built.** The re-plan is therefore not a
rebuild. The remaining work is (a) the evaluation apparatus the paper promises
but the repo never had, and (b) conformance of code and paper to each other.

---

## 4. Objective coverage — paper §Objectives vs. reality

| # | Objective (abridged) | Implementation | Evaluable? |
| --- | --- | --- | --- |
| 1 | Ephemeral VMs/containers with automatic TTL reclamation | `orchestration/reaper.py`, `providers.py` | Needs **W1.1** |
| 2 | Gamification: Palestras, streaks, community score, leaderboards | `gamification.py` | Yes |
| 3 | RBAC for students, teachers, administrators | `rbac.py` | Yes — but see **G-07** |
| 4 | CTF arena: flags, first blood, writeups | `api/`, `/compete`, `/community` | Yes |
| 5 | Malware sandbox: static pre-analysis + detonation, ATT&CK verdict | `sandbox/` | Yes — but see **G-08** |
| 6 | Multitenancy: isolated network, quotas, naming | `tenancy/` | Needs **W1.1** |
| 7 | Canvas LTI 1.3: roster sync + grade passback | `integrations/` | Yes — but see **G-04** |
| 8 | ISO/IEC 25010:2023 evaluation across 9 characteristics | — | Needs **W1.1 + W1.3** |

Objective 8 is the one with no implementation at all. It is the reason the
evaluation workstream is ordered first.

---

## 5. Reconciliation ledger

Status: `OPEN` = not started · `WIP` = in progress · `DONE` = closed ·
`DECIDE` = blocked on an author decision, do not act unilaterally.

### G-01 · Track A performance harness · **BUILT**, not yet run on the reference host · owner: repo

The paper's Appendix F specifies a protocol the repo has no code for.
Required by Objective 8 and the entire Performance Efficiency characteristic.

The protocol demands, verbatim from the paper:

- An **idle baseline**: no student instance running, 30-minute continuous
  window, processor utilisation (%) and memory (GB) via `sysstat` +
  `docker stats`.
- Four workload scenarios: single-tenant sequential, single-tenant concurrent,
  multitenant concurrent, and quota ceiling.
- **Five independent replicates** per scenario, **order randomised** to control
  for a warmed image cache or warmed provider connection.
- Host **returned to idle and re-verified against the baseline** between
  replicates.
- Docker and Proxmox VE adapters exercised in **separate runs** so container
  and VM costs stay distinguishable.
- **Provisioning latency** = API accepts the request → log stream reports ready.
- **Reclamation latency** = recorded expiry timestamp → reaper emits expired
  and releases quota.
- Every record keyed by **scenario, replicate, tenant, provider adapter,
  instance id**, plus server-side timestamps, "so that any figure reported in
  the study can be traced back to the run that produced it."

Both latencies must derive from **server-side** timestamps only — the paper
explicitly rules out client network conditions contaminating the measurement.

### G-02 · ISO/IEC 25010 questionnaire missing · **OPEN** · owner: repo

Part 1 demographics; Part 2 on a five-point Likert scale across **eight**
sub-scales — functional suitability, compatibility, interaction capability,
reliability, security, maintainability, flexibility, safety. Performance
efficiency is deliberately **excluded** from Part 2 because Track A measures it
by telemetry; together the two instruments cover all nine characteristics
"so that no characteristic is evaluated twice and none is left unevaluated."

Adapted from Dela Rosa & Abad (2025), preserving their structure while
retargeting items to PalestrIX features: TTL reaper, malware sandbox,
multitenant isolation, ephemeral provisioning, Canvas integration.

Needs I-CVI and S-CVI by the averaging method (Yusoff, 2019), then Cronbach's
alpha per sub-scale with 0.70 as the floor (Taber, 2018). Interpretation
bands are fixed by the paper: 4.51–5.00 Highly Acceptable · 3.51–4.50
Acceptable · 2.51–3.50 Moderately Acceptable · 1.51–2.50 Low Acceptability ·
1.00–1.50 Not Acceptable.

### G-03 · Phase numbering diverges from the paper · **OPEN** · owner: repo

Repo says Phases 1, 2, **2b**, 3, 4, 5, 6, 7, 8. Paper says Increments 1–8.
Paper wins: renumber every reference in README, `docs/`, and code comments to
the Increment column in §3. Highest-traffic offenders: `README.md`,
`docs/architecture.md`, and the "mirrors the Phase 4/6/7 registry" comments in
`tenancy/` and `sandbox/`.

### G-04 · Autograding exists in code, absent from the paper · **DECIDE**

The repo has a rubric autograding subsystem — `backend/palestrix/grading/`
(443 lines), `api/grading.py` (8 endpoints), `test_grading.py` (464 lines),
`docs/automated-checking.md` (215 lines) — plus hooks reaching into `main.py`,
`schemas.py`, `providers.py`, `api/instances.py`, all three orchestration
modules, and `integrations/{canvas,passback}.py`. The paper never mentions it.

**Do not simply delete it.** Tracing the dependency shows why:
`queue_grade_passbacks` runs *inside the grading request, right after the
`grade.posted` event* (`integrations/passback.py:1-8`). Autograding is what
*produces* the grades that **Objective 7** carries into Canvas. The paper also
puts "view the gradebook" in the faculty hands-on sequence (Track B). Removing
the subsystem to satisfy "the paper does not claim it" would break an
objective the paper does claim.

**Recommendation:** amend the paper, not the code — one sentence in Scope and a
clause in Objective 7 naming how grades are produced. This is the cheapest
change that makes paper and code consistent without losing a working,
tested, 900-line subsystem.

**Alternative if the authors insist on removal:** it is a multi-day,
high-risk excision that lands squarely on the Canvas passback path, and
Objective 7 would need a replacement grade source. Do not start it without an
explicit instruction.

### G-05 · Runtime defaults contradict the Track A configuration · **CLOSED** (`backend/evaluation.env.example`) · owner: repo

The paper commits to a specific evaluation configuration: "The queue will be
set to its Redis backend so that provisioning is carried out by a separate
worker process rather than inside the request that asked for it, which is the
configuration an institution would actually run in a classroom."

Shipped defaults disagree on five counts — `hardening.py` correctly warns
about each, so this is a packaging gap, not a defect:

| Setting | Default | Track A requires |
| --- | --- | --- |
| `PALESTRIX_QUEUE_BACKEND` | `inline` | Redis + worker |
| `PALESTRIX_STORAGE_BACKEND` | local folder | MinIO |
| `PALESTRIX_REAPER_ENABLED` | off | on |
| `PALESTRIX_DATABASE_URL` | SQLite | PostgreSQL |
| `PALESTRIX_ORIGIN` | http | https |

A measurement taken under the defaults measures something the paper does not
describe. Ship a single committed **evaluation profile** so every run is
reproducible and provably the configuration the paper claims.

### G-06 · Test-suite closure criterion not reproducible · **CLOSED** (CI installs the plugin; tests name the missing step) · owner: repo

Per §2. The paper's Table 3 note — "An increment is closed only when the whole
accumulated test suite passes" — cannot currently be demonstrated from a clean
clone without an undocumented `pip install -e`. Fix by making the reference
plugin install automatic (dev requirements or a `conftest.py` guard that fails
with an actionable message) and documenting it in `backend/README.md`.

### G-07 · Paper contradicts itself on role count · **DECIDE**

- Introduction: "...enable administrators to manage resources, and **super
  administrators** to manage the platform at a system-wide level" — 4 roles.
- Objective 3 and Scope: "students, teachers, and administrators" — 3 roles.
- Code: 4 roles (`models.py:45`), superadmin carries distinct capabilities
  including `courses:write`, `compete:adjust`, `instances:read-all`.

The contract is ambiguous, so code cannot resolve it. **Recommendation:** amend
Objective 3 and Scope to name the super administrator, matching the
Introduction and the implementation.

### G-08 · Objective 5 overpromises against the delimitation · **DECIDE**

Objective 5 promises "a monitored detonation". The delimitation says the
built-in detonator "produces a clearly labeled simulated dynamic trace unless a
separate live detonation host is attached". The Ethics section then binds the
study to the default detonator and EICAR-only samples.

The code is honest — `sandbox/` labels the synthetic trace and swaps in a real
coordinator via `PALESTRIX_SANDBOX_COORDINATOR_URL`. It is Objective 5's
*wording* that overreaches. **Recommendation:** reword Objective 5 to match the
delimitation the study actually operates under. A reader comparing Objective 5
to the Ethics section will otherwise find the study promising what it forbids
itself from doing.

### G-09 · Appendix B computation is blank · **OPEN** · owner: authors

`n = ______ / (1 + ______ × (0.05)²) = ______`. Blocks Track B: the student
sample size cannot be fixed without the enrolment figure from the Office of the
University Registrar. Faculty (10) and professionals (5) are set by criteria
and need no computation.

### G-10 · Reference list defects · **OPEN** · owner: authors

Verified against the body text (§Introduction through §Research Procedure):

- **Zhong et al. (2022) is cited twice in the body but is absent from the
  reference list.** It carries the Kolb/experiential argument and the warning
  that gamified rewards must attach to real achievement — load-bearing, not
  decorative. Most serious defect here.
- **Six entries appear in the reference list but are never cited:** Fortinet
  (2025), Fortinet (n.d.), Department of Information and Communications
  Technology (2023), Rappler (2024), Strom et al. (2020), and International
  Information System Security Certification Consortium (2025).
- **Duplicate ISC2 entry:** the body cites "ISC2, 2024"; a second entry for the
  same organisation sits under its expanded name with a 2025 date.
- **Citations missing years:** "(Ramezanian & Niemi; National Institute of
  Standards and Technology)"; "(Bertone et. al.; Lazarov; Deng et. al.)"; and
  the narrative "In Nakata and Otsuka... and in Mills et al." in §Research
  Design.
- **Style:** "et. al." appears throughout; APA is "et al."
- MITRE ATT&CK is discussed in three places with no author-date citation,
  though Strom et al. (2020) sits unused in the list — pairing these fixes both.

### G-11 · VirtualBox demo path is a sanctioned scope addition · **OPEN** · owner: authors + repo

The authors have directed a **VirtualBox demo path for low-specification
machines**, with Proxmox VE remaining the final and reference deployment.

VirtualBox appears **nowhere** in the paper. This is not a gap being closed —
it is a deliberate extension of scope, and under §1 it propagates *into* the
document. Four sections need amending:

| Paper section | Current text | Needs |
| --- | --- | --- |
| Table 1, Software Requirements | "Virtualization \| Proxmox VE (KVM and LXC), Docker" | Add VirtualBox, marked demo-only |
| Scope and Delimitations | "documented for two ways of deployment: on a single Proxmox VE workstation... and on cloud services" | A third, non-reference demo path |
| Delimitations | names OpenNebula/CloudStack as optional non-focus adapters | Same treatment for VirtualBox |
| Table 2, Hardware Requirements | assumes a ZFS pool and a VLAN-aware bridge | Neither exists on a laptop; see W5.2 |

**Measurement integrity — the hard rule.** The paper fixes the reference
deployment as "a single Proxmox VE workstation owned by the institution" and
states that "no figure will be presented as a property of the platform
independent of the machine it ran on." Therefore:

> **No VirtualBox telemetry may ever be reported as Track A data.** Appendix F
> scenarios remain Docker and Proxmox VE only. The harness must refuse to emit
> a reference-grade results file when running under the VirtualBox adapter.

The demo path exists to *show the platform working* on modest hardware. It is
not a measurement surface, and conflating the two would invalidate the
performance chapter.

**Assumption recorded** (correct it if wrong): the VirtualBox path serves
development and demonstration — including defense presentation — while **both
Track A and Track B run on the Proxmox reference deployment**. If respondent
sessions were instead run on VirtualBox, that is a methodology deviation
requiring disclosure, because the paper places those sessions on the reference
deployment.

---

## 6. Workstreams

Ordered by dependency. W1 gates the milestone: no evaluation data can be
collected until it lands.

### W1 — Evaluation apparatus *(blocks the milestone)*

- [x] **W1.1** Track A harness implementing Appendix F in full (**G-01**)
  - [x] Scenario runner: 4 scenarios × 5 replicates, randomised order
  - [x] Idle baseline capture + between-replicate re-verification
  - [x] Host/container sampling via `sysstat` and `docker stats`
  - [x] Provisioning latency from API-accept → SSE ready, server-side only
  - [x] Reclamation latency from expiry → reaper expired event
  - [x] Results log keyed by scenario/replicate/tenant/adapter/instance
  - [x] Separate Docker and Proxmox VE runs
  - [x] Export shaped for Jamovi (descriptives, and median alongside mean for
        both latencies, as the paper's Data Analysis section requires)
  - [x] Stamp every record with the provider adapter **and** the host
        specification, and **refuse reference-grade output under the
        VirtualBox adapter** — demo runs are quarantined, never reported as
        Track A (**G-11**)
- [x] **W1.2** Committed evaluation deployment profile (**G-05**)
- [ ] **W1.3** ISO/IEC 25010 instrument, 8 sub-scales + demographics (**G-02**)
  - [ ] Item bank adapted from Dela Rosa & Abad (2025)
  - [ ] I-CVI / S-CVI scoring sheet (Yusoff, 2019)
  - [ ] Cronbach's alpha sheet per sub-scale, 0.70 floor (Taber, 2018)
  - [ ] Fixed interpretation bands

### W2 — Contract conformance

- [ ] **W2.1** Renumber phases → increments 1–8 everywhere (**G-03**)
- [x] **W2.2** Make the test suite green from a clean clone (**G-06**)
- [ ] **W2.3** Resolve the autograding conflict — *awaiting decision* (**G-04**)

### W3 — Paper remediation *(author-owned, tracked here)*

- [ ] **W3.1** Add the missing Zhong et al. (2022) reference (**G-10**)
- [ ] **W3.2** Cite or cut the six uncited entries; merge the ISC2 duplicate
- [ ] **W3.3** Repair year-less citations and "et. al." throughout
- [ ] **W3.4** Fill Appendix B from registrar enrolment (**G-09**)
- [ ] **W3.5** Apply decisions from G-04, G-07, G-08

### W4 — Execution *(gated on W1)*

- [ ] **W4.1** Content validation, then pilot, then instrument revision
- [ ] **W4.2** Track A runs on the reference Proxmox VE workstation
- [ ] **W4.3** Track B sessions — three respondent groups, fixed per-role
      hands-on sequence, seeded demonstration tenant
- [ ] **W4.4** Jamovi analysis: descriptives for Track A; weighted means, SD,
      alpha, per-group disaggregation and Kruskal–Wallis for Track B

### W5 — VirtualBox demo path *(low-spec demonstration; never a measurement surface)*

Runs in parallel with W1 — it blocks nothing, and blocks on nothing. Its
purpose is a credible end-to-end demonstration on a laptop. Read **G-11**
before starting; the measurement rule there is not negotiable.

- [x] **W5.1** VirtualBox provider adapter (`orchestration/virtualbox.py`)
  - [x] Drive the `VBoxManage` CLI with an **injectable runner**, mirroring
        `DockerProvider` exactly, so tests use a recorded runner and CI never
        needs VirtualBox installed
  - [x] Satisfy the `InstanceProvider` protocol: `provision()`, `destroy()`,
        optional `stop()` (ACPI power button, falling back to poweroff)
  - [x] **Resolve the kind collision.** VirtualBox wants `kinds = ("vm",)` —
        the same kind Proxmox claims. Both are *core-owned*, so the registry's
        guard (`existing.owner_plugin != owner_plugin` → `None != None`) **does
        not fire**: the later `register_provider` call silently overwrites the
        earlier one, and which VM adapter you get depends on registration
        order in `orchestration/__init__.py`. Make the two **mutually exclusive
        by configuration**, with an explicit startup guard that refuses to boot
        when both `PALESTRIX_PROXMOX_ENABLED` and `PALESTRIX_VIRTUALBOX_ENABLED`
        are set. A silent, order-dependent winner is the worst outcome here.
  - [x] Idempotency by instance id. VirtualBox has no Docker-style label
        mechanism, so use a deterministic VM name (`palestrix-<instance_id>`)
        plus guest properties for the mapping — a re-run provision reuses or
        replaces, never duplicates (`docs/ephemeral-lifecycle.md`)
  - [x] Fill the access fields (host/port/proto) via a per-instance NAT
        port-forward rule, since an internal network gives the host no route in
  - [x] Emit progress through `add_log` so the SSE stream behaves identically
        to Docker and Proxmox — the demo must show a *real* provisioning log
  - [x] Config in the established pattern: `virtualbox_enabled: bool = False`,
        `virtualbox_binary: str = "VBoxManage"`

#### W5.2 — Tenant isolation mapping, and its honest limits

The three adapters isolate tenants by genuinely different mechanisms:

| Adapter | Mechanism | Tenant field used |
| --- | --- | --- |
| Proxmox VE | VLAN tag on a VLAN-aware trunk bridge | `tenant.vlan_id` |
| Docker | `net-<tenant_id>` bridge with `--subnet` | `tenant.network_cidr` |
| VirtualBox | internal network, no host NIC path | *neither* |

- [x] Map each tenant to a VirtualBox **internal network**
      (`--intnet palestrix-<tenant_id>`), which carries no path to the host
      NIC at all
- [x] Treat `tenant.vlan_id` as **not applicable** under VirtualBox — leave it
      null and surface it as such. A demo must never imply that VLAN-backed
      isolation was demonstrated when it was not. An internal network is
      arguably *stricter* (traffic never reaches a physical NIC), but it does
      not trunk, does not span hosts, and is not what the paper describes.

- [ ] **W5.3** Low-spec demo profile
  - [ ] Reduced tenant quotas and smaller templates sized for a laptop
  - [ ] Must still visibly exercise: TTL reaper reclamation, quota admission
        *refusing and naming the blocking quota*, two-tenant isolation,
        gamification, the CTF arena, and the sandbox
  - [ ] Keep Redis, MinIO, and PostgreSQL real (all three run in containers on
        a laptop) so the demo does not quietly fall back to the development
        defaults flagged in **G-05**

- [x] **W5.4** `docs/demo-virtualbox.md` runbook — host prerequisites, the
      mutual-exclusion switch, seeding the demonstration tenant, and an ordered
      walkthrough. State at the top that this path produces **no reportable
      performance data**.

- [x] **W5.5** Adapter tests in `test_orchestration.py`, recorded-runner style:
      provision/stop/destroy, idempotent re-provision, internal-network
      attachment, and the both-adapters-enabled startup refusal

- [ ] **W5.6** Paper amendments for **G-11** (authors) — Table 1, Scope,
      Delimitations, Table 2

### Out of scope (decided)

**Appendix A figure capture.** The 10 interface plates are handled outside the
repository; no scripted screenshot pipeline will be built.

---

## 7. Definition of done

An increment is closed only when **the whole accumulated suite passes**, not
just its own tests — the paper's criterion, and it binds this repo.

A W-item is done when: the code is committed and pushed; the full suite is
green from a clean clone; this file's checkbox is ticked; and the progress log
below carries a dated entry.

---

## 8. Conventions for models working here

1. **Read this file first. Update it last.** An untracked change is a change
   the next model will undo.
2. **Never force-push `archive`.** It is the only copy of the pre-replan state.
3. **Do not act on a `DECIDE` item.** Surface it and stop.
4. **Verify before asserting.** Every claim in §2 carries a command. Run it —
   figures drift.
5. **The paper is the contract** (§1), within its two stated exceptions.
6. Run `pip install -e plugins/palestrix-provider-demo` before trusting any
   test result, until **G-06** closes.

---

## 9. Progress log

Newest first. One entry per session: what changed, what was verified, what is
now blocked.

### 2026-12-22 — Lab authoring on the reference host

- Built `debian12-author` (VMID 8003) and ran the whole flow on Proxmox VE
  9.1.1 with the app's own code, calls relayed through `pvesh`.
- Six defects found and fixed, listed in HANDOFF.md. The serious ones: a
  sealed lab still let students become root (breaks D7), quoted arguments were
  truncated, and commands after a resume were dropped.
- D2 as built: `ausearch --raw`, not `-i`, which does not quote.
- Also found: clones of the live `debian12-min` share a machine ID and get the
  same IP address. Fixed the same day, and the recipe now covers it.

### 2026-12-22 — VirtualBox demo adapter (W5.1, W5.2, W5.4, W5.5)

- `orchestration/virtualbox.py`, off by default, with an injectable runner.
  The app refuses to start with it and Proxmox both configured. Tenants
  created under it get no VLAN number. Runbook: docs/demo-virtualbox.md.
- Differs from the W5 text in one place: the guard keys on
  `PALESTRIX_PROXMOX_HOST`, because no `PALESTRIX_PROXMOX_ENABLED` exists.
- Verified on VirtualBox 7.2.8 with an empty VM: linked clone, replaced
  leftover, networks, forced power-off, delete. **Not verified:** a guest with
  an operating system, so neither the SSH wait nor a clean shutdown.
- W5.3 (laptop profile) is open. Note for it: the Redis worker forks, so it
  cannot run on a Windows laptop.

### 2026-12-22 — Track A harness (W1.1, W1.2) and the reproducible suite (W2.2)

- `palestrix/evaluation/`: the Appendix F protocol, with a recorded random
  order, idle checks against the baseline, `sar` and `docker stats` sampling,
  resume, and CSV output for Jamovi. Runbook: docs/track-a-harness.md.
- Results land in `reference/` only when adapter, configuration, protocol and
  every replicate qualify; otherwise `quarantine/`, with the reasons (G-11).
- Building it exposed three platform bugs, now fixed: simultaneous launches
  all passed the quota check (8 of 8 against a quota of 3 on PostgreSQL),
  instance ids could collide with old rows, and `destroyed_at` was stamped
  before the destroy ran.
- Verified: a whole run against the demo provider (quarantined, as it must
  be), and the sampling scripts on Debian 12 with sysstat 12.6.1.
- **Not verified:** a run on the reference deployment with a real adapter.
- **Authors:** decide the workload sizes in `track-a.toml` and state them in the paper; the ones in
  the example file are placeholders. The idle margins need a sentence too.

### 2026-12-22 — Roadmap M10: docs and ledger

- managing-courses-and-users.md: assignment pages, questions, attachments,
  per-answer grading, legacy behaviour, the Due soon dashboard, API examples;
  limitations list notes choice questions are all-or-nothing checkboxes.
- automated-checking.md: authored labs, `target_percent`, command checks
  (D4), the no-root rule (D7), the fail-closed provider case, and the new
  endpoints. rbac-matrix.md and public-api.md list the new routes. README's
  status table gains the block; the roadmap's status line now says Built,
  naming what is still open for the owner.
- Backend: 231 passed (README updated from the stale 101).

### 2026-12-22 — Authoring roadmap M9: the authoring frontend

- `/labs/author`: what authoring is, the six steps, "New session" (title,
  optional noVNC desktop), and the caller's sessions with their state.
- `/labs/author/[id]`: a progress stepper (Prepare -> Capture unsolved ->
  Solve -> Capture solved -> Build the rubric -> Save), the VM panel
  (connection line, `ConnectHelp`, logs link, Resume / Reopen to revise,
  Delete), capture controls (capture, retake, redo from unsolved, each with a
  confirm where it discards work), the rubric builder (nothing ticked by
  default; file rows expand to a lazy preview; command rows get an editable
  token line with quote handling and a match mode; live total with "N% left
  for quiz questions"), the Save form (title, template name, vCPU/RAM, TTLs),
  and after Save: Publish rubric, and "use in an assignment" (pick a course;
  creates a lab assignment with a lab question at the rubric's total plus a
  quiz placeholder for the rest, then opens it with `?edit=1`).
- Heartbeat every 5 minutes while the tab is visible; polls while a VM starts
  or a save runs. `GradingSchemeOut` now carries `target_percent` and
  `source`.
- Entry points: a "Lab authoring" sidebar item (teacher, superadmin) and an
  "Author a VM lab" card on the courses page.
- Demo handlers walk a sample session through every step in the works export.
- Verified: `tsc` clean; `build:works` exports `/labs/author` and the sample
  session; clicked through in demo mode as a teacher (tick + weight, file
  preview, Save, after-save panel). Backend 231 passed.
- **Not verified:** against a real Proxmox cluster (no snapshot-capable
  provider locally); the local seeded backend refuses a session with "needs a
  VM provider that can snapshot", which is the designed answer.

### 2026-12-22 — Authoring roadmap M8: Save

- `POST /authoring/sessions/{id}/save` (202): title, slug base `name`,
  selected candidates with weights (and, for commands, edited argv / match
  mode; the program itself may not change), sizes and TTLs. Selected weights
  must total 1-100; that total becomes the scheme's `target_percent`.
- The queued job `authoring.save` (orchestration/jobs.py) runs
  `authoring.run_save`: picks a free VMID in 8100-8999 (`free_vmid`), full
  clones snapshot `unsolved`, boots it, runs `palestrix-seal` over the agent
  (retrying while the agent comes up), shuts it down (`shutdown`), converts it
  to a template, then creates an `audited` LabTemplate (`name:1.0`, re-saves
  bump to `1.1`, ...) and a draft `authored` GradingScheme with one RubricItem
  per selection. The authoring VM is stopped and kept (its `solved` snapshot
  is the answer key); `resume` reopens a saved session. Failures set state
  `failed` and log to the session's instance.
- The D7 publish guard now answers 422 (the M8 spec), not 409.
- Verified: backend 228 -> 231 passed (`test_authoring_save.py`: call order
  clone -> start -> seal -> shutdown -> template, rubric rows and target,
  version bump, weight and edit validation, lab-question weight = target).

### 2026-12-22 — Authoring roadmap M7: captures, candidates, the command check

- `grading/authoring.py` (pure): `parse_manifest`, `diff_manifests`,
  `filter_noise`, `command_candidates` (dedupe, drop shells and our own guest
  tools, first-use order), `command_matches` (D4: basename + in-order subset,
  or exact), `candidate_id`/`with_ids` (stable ids), and
  `candidates_to_rubric` (file items reuse today's diff check; command items
  are `{"command": {"argv", "match"}}`; returns the `target_percent`).
- Grader: `_item_paths` skips command items; `run_checks` reads commands once
  via `provider.read_commands` when a rubric has command items; a provider
  without it fails those items closed (`passed: false, error: "unavailable"`)
  while file items still grade. A command-only rubric no longer needs
  `read_files`. The autograde log line shows the scheme's target.
- Authoring API: `capture/unsolved` (snapshot, manifest, audit mark; retaking
  clears the solved side), `capture/solved` (snapshot, manifest diff + new
  commands -> candidates), `reset-to-unsolved` (rollback + start),
  `candidates`, and `candidates/{id}/content` (text up to 64 KB, else
  binary/oversize flags). New `ProxmoxProvider.file_read`.
- `publish_scheme` refuses a rubric with command items on a non-audited
  template (D7).
- Verified: backend 213 -> 228 passed (`test_authoring_capture.py`: pure
  functions, `command_matches` table, mixed file+command partial credit, the
  fail-closed provider, a full capture through the API, the D7 publish guard).
- Still open from M6: the sudo vs. command-items decision, which changes what
  `command_candidates` should keep. Nothing here strips `sudo` today.

### 2026-12-22 — Authoring roadmap M6: authoring sessions

- `AuthoringSession` table (§3.7 plus `idle_snapshot` and `activity_serial`),
  `Instance.purpose` (`lab|authoring`, default `lab`). Settings:
  `PALESTRIX_AUTHORING_BASE_TEMPLATE` (`debian12-author`),
  `PALESTRIX_AUTHORING_CPU`/`_RAM_GB` (2/2), `PALESTRIX_AUTHORING_IDLE_HOURS` (12).
- `palestrix/authoring.py`: a hidden `authoring-base:<image>` LabTemplate per
  image (kept out of `/labs/templates`, refused by `POST /instances`), state
  refresh out of provisioning, `resume` (start, prune the idle snapshot), and
  `idle_authoring` (D6: snapshot then stop; a growing audit log counts as
  activity, the first look is only a baseline). Wired into `ReaperThread`.
- `api/authoring.py` (`/authoring`, `courses:write`): start (quota charged
  like any instance, no TTL), list, get, heartbeat, resume, delete (destroys
  the VM; refused while `saving`). Owner or superadmin only.
- Guards: `reap_expired` skips authoring VMs even with a TTL set; instance
  stop/extend/destroy on one answer 409 pointing at `/authoring`. Launch's
  quota check is now `check_tenant_quota`, shared.
- `labs/authoring/`: `palestrix-manifest`, `palestrix-seal`,
  `palestrix.rules`, and `noise-paths.txt`, which `grading/noise.py` mirrors;
  a test fails if the two drift. lab-vm-templates.md gains the
  `debian12-author` (VMID 8003) recipe and the `8100–8999` authored range.
- Verified: backend 205 → 213 passed (`test_authoring.py`, fake
  snapshot-capable VM provider).
- **Open, for the owner:**
  1. The `debian12-author` recipe has **not been run**; it was written without
     cluster access. Build it on a test VMID and follow its verify steps; that
     run also produces the real `ausearch` fixture M5 is waiting for.
  2. **Sudo vs. command items.** The teacher authors with sudo (they need root
     to set a lab up), and `sudo` commands are recorded; but D7 removes sudo
     from students on audited templates. A command item captured as
     `sudo ufw deny …` could therefore never pass for a student. Decide before
     M7: drop `sudo` from captured argv and expect the student to have a
     narrow sudoers rule, or exclude privileged commands from candidates, or
     relax D7 for specific binaries.

### 2026-12-22 — Authoring roadmap M5: Proxmox calls for authoring

- `orchestration/proxmox.py`: `start` (factored out of `provision`),
  `snapshot` (disk-only, `vmstate=0`), `rollback`, `delete_snapshot`,
  `clone_from_snapshot` (`full=1&snapname=`), `convert_to_template` (waits when
  PVE returns a task), `agent_exec` (repeated `command` params, polls
  `exec-status` until `exited`, refuses truncated output or more than 8 MB,
  times out), and `read_commands` (runs `ausearch -k palestrix -i`; "<no
  matches>" is an empty list).
- `parse_ausearch(text)` is a pure function: records split on `----`, argv
  from the EXECVE line (shell-style split, so quoted arguments keep their
  spaces), `auid` from the SYSCALL line, serial and time from `msg=audit(...)`.
- `check()` now appends the authoring privileges the token lacks
  (`VM.Snapshot`, `VM.GuestAgent.Unrestricted`/`VM.Monitor`) when
  `/access/permissions` answers; it stays quiet when the API won't say.
  install-usecase-a documents both privileges and a custom role.
- **Open:** `backend/tests/fixtures/ausearch-sample.txt` is *synthetic*,
  written to the documented `ausearch -i` format. The plan asks for a capture
  from a real Debian 12 VM with auditd 3.0.9: replace it when building
  `debian12-author` (M6), and confirm how interpreted output renders an
  argument with spaces (the parser assumes double quotes).
- Tests are in a new `tests/test_proxmox_authoring.py` (own MockTransport)
  rather than `test_orchestration.py`. Backend 196 → 205 passed.

### 2026-12-22 — Courses roadmap M4: student dashboard deadlines

- `GET /api/v1/courses/deadlines` (students only; 403 otherwise): the
  caller's non-archived assignments with course code/title, due date and a
  state (`not_started|draft|submitted|graded`, plus the grade when graded).
  Default window: overdue and not turned in, due in the next 30 days, or
  undated and not turned in; `?all=true` lists everything. Sorted by due date,
  undated last. SQLite's zone-less datetimes are read as UTC.
- `components/course/deadlines-panel.tsx` ("Due soon") replaces the lab
  launcher on the student dashboard; overdue work is in the danger colour.
  Teachers and admins keep `LaunchPanel`; the active-lab strip stays for all.
- Verified: backend 196 passed (3 new in `test_deadlines.py`); `tsc` clean;
  `build:works` green; seen on a seeded backend with an overdue and an upcoming
  assignment.

### 2026-12-22 — Courses roadmap M3: the assignment page (frontend)

- New route `app/(app)/courses/[id]/assignments/[aid]/` (pre-rendered for the
  demo fixtures in the works export). Students get the content, the files
  (fetch -> blob downloads, since the token is a header), and one card per
  question: text (saves on blur), choice (checkboxes, "select every answer
  that applies"), file (200 MB client-side check), and lab (inline launch,
  state, TTL, connect line, `GradingCard`, link to the full lab view). Turn in
  locks the answers.
- Teachers get the answer keys, a submissions panel (new
  `GET …/submissions/{sid}`) with per-question points and feedback, and an
  Edit mode: Markdown content, multi-file attachments, and a question editor
  with a live weight total that blocks saving until graded weights are 100.
- **D8 deviation:** the content editor is the plan's fallback (textarea +
  Markdown toolbar + live preview), not TipTap; it adds no dependency. The
  assignment route is 15.8 kB. Swapping in TipTap later stays scoped to
  `ContentEditor` in the view.
- Courses list and teacher assignment manager link titles to the page; the
  create form now creates a (file-optional) assignment and opens its page.
- Bug found in the walkthrough and fixed: two first saves racing (text on
  blur + a choice click) both inserted a draft and the loser 500'd on the
  unique (assignment, user) constraint. `_create_draft` now uses a savepoint
  and reuses the winner's row; regression test added.
- Verified: backend 193 passed; `tsc` clean; `npm run build:works` exports the
  page; walked through against a seeded backend (teacher: create, content, two
  attachments, text 40 / choice 20 / lab 40; student: download, answer, launch
  the lab from the page, turn in -> 20 so far; teacher: grade text 35 + lab 40
  -> 95). Demo export renders the page with the inline lab.
- Not verified: the lab question being scored by the real checker from the
  page (the seeded template has no published scheme; covered by the backend
  test instead). Pre-existing: on SQLite, instance `expires_at` comes back
  without a timezone and the browser reads it as local time, so the TTL shows
  00:00:00 in a non-UTC timezone (Postgres deployments are unaffected).

### 2026-12-22 — Courses roadmap M2: the assignment as a page (backend)

- New tables `assignment_attachments`, `assignment_questions`,
  `submission_answers`; additive columns `Assignment.body_md`,
  `Submission.status` (default `submitted`, so old rows read as turned in),
  `Submission.turned_in_at`, `GradingScheme.target_percent` (100) and
  `.source` (`upload`), `LabTemplate.audited` (False).
- `courses_grading.py` holds the legacy shims (a `storage_key`-only
  assignment shows one attachment with id `legacy`; a question-less one shows
  one `virtual` question derived from `kind`, materialised on first write),
  choice scoring, `recompute` and the shared `post_grade` tail.
- `api/assignment_pages.py` (same `/courses` prefix): page GET (answer key
  stripped for students), multi-file attachments (add, delete, streamed
  download), `PUT …/questions` (graded weights total 100; removing an answered
  question needs `force`), draft answers, `…/answers/{qid}/file` for file
  answers, turn-in (scores choice, grades lab questions from the running
  instance), per-answer teacher grading, answer-file download.
  **Deviation from §3.3:** file answers use their own `…/file` route rather
  than multipart on the same PUT path.
- `grading.write_back` grades the lab *question*: award =
  `total_percent * weight // target_percent`, upserted on the answer, then the
  total is recomputed. Legacy `kind="lab"` assignments still match through the
  virtual question. `publish_scheme` checks `== target_percent` via the shared
  `grading/weights.py::validate_weights`; the academy gate normalises by
  `target_percent`.
- Old routes kept: `POST …/attachment` appends an attachment row; `POST
  …/submissions` creates and turns in, filing the text under the first text
  question when one exists. The gradebook rows gain `status` and
  `provisional`.
- Verified: backend suite 181 → 192 passed; no pre-existing test edited
  (`test_partial_credit_end_to_end` untouched and green). The M1 upload test
  was updated for the attachment-row behaviour.

### 2026-12-21 — Courses roadmap M1: storage and course-file plumbing

- `docs/roadmap-authoring-and-courses.md` M1 landed. `Storage` gains `open()`
  (a readable stream), `stat()` and `delete()` on both backends; the MinIO
  stream returns its connection to the pool on close. A `course-files` bucket
  joins `BUCKETS`.
- `api/_files.py`: `checked_upload` counts bytes while copying (so a chunked
  upload with no size still hits the cap) and never stores an oversize file;
  `stream_download` streams from `open()` with an RFC 5987 filename.
- `PALESTRIX_COURSE_FILE_MAX_MB` (default 200). The existing teacher upload
  route now goes through the cap and stores into `course-files` instead of
  `lab-archives`; earlier uploads keep their `lab-archives/...` keys and still
  resolve, because `storage_key` carries its bucket.
- Deployment guides list the new bucket and the proxy body limits. Cloudflare
  (proxied DNS or Tunnel) caps request bodies at 100 MB on Free/Pro, so a
  deployment behind it should set `PALESTRIX_COURSE_FILE_MAX_MB=95`.
- Verified: backend suite 174 → 181 passed (7 new in `test_courses_files.py`),
  no existing test edited.

### 2026-09-18 — Academy catalog shipped in version control

- The landing page had advertised four learning paths while the academy served
  one: the old seed wrote `soc-analyst` with five modules and nothing else, so
  `/academy` and `/dashboard` were near-empty on every deployment that had run
  it. The four paths are now content in the repository —
  `backend/palestrix/academy_catalog.py` holds **SOC Analyst** (14 modules, 38
  h), **Web Exploitation** (12, 30 h), **Network Defense** (10, 26 h), and
  **Digital Forensics** (11, 32 h).
- The API applies the catalog during startup (`ensure_catalog`, gated by
  `PALESTRIX_ACADEMY_CATALOG_AUTOLOAD`, default on), so publishing catalog
  changes to a live deployment is `git pull` + restart. `palestrix.seed` calls
  the same function, which keeps the demo data and the shipped content from
  drifting apart.
- Reconciliation is insert-and-adopt: paths are keyed by slug, modules by title
  within their path, positions are renumbered to the file's order, and nothing
  is deleted. Verified against a simulated pre-existing database — the five old
  `soc-analyst` modules kept their ids, a student's `ModuleCompletion` still
  resolved, and the capstone moved from position 4 to 13 without duplication.
- A teacher-added module is never reordered away: it keeps its relative order
  after the catalog's modules.
- The landing page's preview list now carries the same counts and hours, and
  `backend/tests/test_academy_catalog.py` asserts the two sides agree, so the
  marketing copy cannot drift from what the academy actually serves.
- Verified: **101 passed** (4 new), `tsc --noEmit` clean.
- **Next:** unchanged — W1.1 harness, then W1.3 instrument.

### 2026-09-14 — VirtualBox demo path added to scope

- Authors directed a **VirtualBox demo path for low-spec machines**, with
  Proxmox VE remaining the final and reference deployment. Opened **G-11** and
  workstream **W5**.
- VirtualBox is absent from the paper, so this propagates into the document:
  Table 1, Scope, Delimitations, and Table 2 all need amending (**W5.6**).
- Established the measurement rule: **no VirtualBox telemetry is reportable as
  Track A data**. Added a matching guardrail to W1.1 — the harness stamps
  adapter and host spec, and refuses reference-grade output under VirtualBox.
- Verified a design hazard before planning around it: VirtualBox needs the
  `vm` kind that Proxmox already claims, and because both are core-owned the
  registry's conflict guard never fires — the later registration silently wins.
  W5.1 therefore requires config-level mutual exclusion and a startup refusal.
- Recorded that tenant isolation has no VLAN analogue under VirtualBox;
  `tenant.vlan_id` is not-applicable there and must not imply otherwise.
- **Assumption to confirm:** Track A *and* Track B both stay on Proxmox; the
  VirtualBox path is for development and demonstration only.
- **Next:** unchanged — W1.1 harness, then W1.3 instrument. W5 runs in parallel.

### 2026-09-14 — Re-plan established

- Cut branch `archive` @ `e008971` and pushed it; full pre-replan state
  preserved.
- Read the contract document end to end, including its two tracked comments.
- Audited repo against it: all 8 paper increments functionally built.
- Verified suite: **97 passed** after installing the reference plugin;
  4 apparent failures traced to entry-point discovery, not defects (**G-06**).
- Confirmed by search that the Track A harness and the ISO 25010 instrument do
  not exist in any form.
- Traced autograding → Canvas passback and found it load-bearing for
  Objective 7 (**G-04**).
- Verified reference-list defects against the body, incl. the missing Zhong
  et al. (2022) (**G-10**).
- Opened ten ledger items; three need an author decision.
- **Blocked on:** G-04, G-07, G-08 decisions; G-09 registrar figure.
- **Next:** W1.1 harness, then W1.3 instrument.
