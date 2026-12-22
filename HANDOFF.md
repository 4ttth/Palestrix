# Handoff: roadmap build (assignment pages and lab authoring)

Written 2026-12-22, updated the same day. Milestones M1–M10 of
[docs/roadmap-authoring-and-courses.md](docs/roadmap-authoring-and-courses.md) are merged to `master`
([PR 13](https://github.com/4ttth/Palestrix/pull/13)), as are the follow-ups (PR 14) and the Track A
harness with the VirtualBox demo adapter (PR 15). Branch `authoring-on-real-hardware` holds what
testing on the Proxmox host changed.

## Where things stand

- **M1–M10:** merged to `master` as 725710f.
- **Follow-ups, Track A harness, VirtualBox adapter:** merged. See
  [docs/track-a-harness.md](docs/track-a-harness.md) and [docs/demo-virtualbox.md](docs/demo-virtualbox.md).
- **Hardware fixes:** on branch `authoring-on-real-hardware`, not merged.
- **Live site:** runs `abb564e` since 2026-12-22. What the paper promises and what exists: [docs/paper-alignment.md](docs/paper-alignment.md).
- **Backend tests:** run `python -m pytest -q` from `backend/`. The plugin tests need
  `pip install -e plugins/palestrix-provider-demo` first.
- **Frontend:** `tsc --noEmit` is clean, and `npm run build:works` (static demo export) is green.
- **Ledger:** PLAN.md has a progress-log entry per milestone, and the roadmap's status line reads
  "Built", with every milestone box ticked.

| Milestone | Commit | What it delivers |
|---|---|---|
| M1 | 565936e | Course files stream through the API, uploads are capped (`PALESTRIX_COURSE_FILE_MAX_MB`, default 200), and there's a new `course-files` bucket |
| M2 | 8a2742b | Assignments become pages (backend): Markdown body, attachments, questions (text/file/lab/choice) with weights, per-question answers, turn-in, per-answer grading, `target_percent` |
| M3 | d6e9aaf | Assignment page UI: student answer cards and turn-in, teacher grading panel, editor (`?edit=1`) |
| M4 | 3ef00d2 | `GET /courses/deadlines` and the student dashboard deadlines panel |
| M5 | 315dda5 | Proxmox adapter calls for authoring: snapshot, rollback, clone-from-snapshot, template convert, guest-agent exec/file-read, auditd command read |
| M6 | 7c7f6f6, 4a42ce3 | Authoring sessions (`/authoring`), idle snapshot then stop, `debian12-author` image recipe and scripts in `labs/authoring/` |
| M7 | ca78e88 | Unsolved/solved captures, manifest diff into rubric candidates, command-match check in the grader |
| M8 | 272c70d | Save: a sealed, audited template plus a draft authored rubric (queued job `authoring.save`) |
| M9 | 27e56f2 | Lab authoring pages (`/labs/author`, `/labs/author/[id]`), sidebar item |
| M10 | 8c25162 | Docs: managing courses, automated checking, RBAC matrix, public API, README |
| — | ab07cf1 | Regression test: an answer-level grade queues the Canvas grade passback |

## What has been verified, and what hasn't

**Verified:**
- The whole backend runs against mocks: the Proxmox HTTP API through httpx MockTransport, and the queue inline.
- Browser walkthrough of M3 against a seeded local backend. The teacher builds an assignment with
  two attachments and three questions; the student downloads, answers, launches the lab and turns in;
  the teacher grades it to 95. This walkthrough found and fixed a race on the first draft save.
- M4 deadlines panel, seen in the browser.
- M9 authoring pages, seen in demo mode.

**Checked on the Proxmox host (2026-12-22, Proxmox VE 9.1.1):**
- The `debian12-author` image is built as VMID 8003.
- The app's own authoring code, start to finish: provision, capture, solve, candidates, save, two
  student labs from the saved template, and grading data read back. The Proxmox calls went through
  `pvesh` on the host, not HTTP with the API token.
- The Track A harness with PostgreSQL, Redis, two workers and real Docker labs: a two-replicate
  rehearsal on a workstation, correctly quarantined.

**Not verified:**
- Authoring through the website against real Proxmox, with the API token.
- The Track A harness on the reference deployment, and the VirtualBox adapter with a real guest.

## Open owner actions (yours to do or decide)

1. **Done 2026-12-22: the live lab template `debian12-min` (VMID 8001).** Its clones shared a machine
   ID and got the same IP address; two running at once now get different ones. The version from
   before the fix is VMID 8004, `debian12-min-backup-20261222`; delete it once labs have run well.
2. **Deploy `master`** to the live app, then try one authoring session through the website. The API
   token already has every permission it needs.
3. **Decide sudo vs. command items (conflicts with D7).** Teachers author with sudo, but students on
   audited templates have none. The log records `sudo rm x` as two commands, `sudo rm x` and
   `rm x`; both are offered as rubric items, and a student can only run the second, without effect. Options: drop sudo-prefixed candidates, strip the
   `sudo` prefix when matching, or grant a narrow sudoers rule on authored templates.
4. **After the CI workflow is on `master`:** protect the branch and require the check named
   **"CI passed"**.
5. **Track A workload sizes:** the numbers in `backend/track-a.example.toml` are placeholders. The
   paper gives none, so decide them, state them there, and decide how to describe the idle margins.
6. **Cloudflare upload cap:** if the API sits behind Cloudflare, set
   `PALESTRIX_COURSE_FILE_MAX_MB=95`, because the 100 MB proxy body limit would cut larger uploads
   off. This is noted in the install docs.

## Deviations from the roadmap spec

- File answers upload through their own route, `PUT .../answers/{qid}/file`, not the JSON answer route.
- The content editor is a Markdown textarea with a toolbar and preview, not TipTap. This is the
  fallback D8 allowed.
- M5's tests are in their own file (`tests/test_proxmox_authoring.py`) rather than added to the
  existing Proxmox tests.
- Publishing a rubric with command items on a non-audited template is refused with **422** (the
  spec didn't fix a code).

## Found and fixed on real hardware

- **Students could become root on a sealed lab,** through the `sudo` group and the shared password,
  and so could have forged the command log. `palestrix-seal` now removes the group membership too.
- **Commands with spaces were cut:** `grep "Failed password"` was read as `grep Failed`. The parser now
  reads `ausearch --raw`, and its test fixture is a real capture.
- **Commands after a pause were lost:** audit serial numbers restart at boot, so nothing typed after
  resuming a session counted. The mark now uses time as well.
- **Captures could fail at random:** Proxmox drops a guest reply that takes over 5 seconds, and a
  capture is over 2 MB. Large output is now compressed and fetched in pieces.
- **Captures took minutes;** the manifest script now needs about 25 seconds.
- **Login noise** such as `id -u` and `locale` no longer appears as rubric candidates.

## Follow-ups (PR 14)

- **Missing Proxmox privilege:** authoring calls answer 503 and name the privilege (for example
  `VM.Snapshot`) instead of a generic 502. Save also stops at once instead of retrying for minutes.
- **Failed saves clean up:** a save that failed after cloning left a half-built VM carrying the
  template's name, which a retry could then pick up instead of the real template. The clone is now
  removed, and only if both its VMID and its name match.
- **Countdowns outside UTC:** every timestamp column uses `UTCDateTime`, so the API always sends a
  zone, on SQLite too. No migration is needed. A test fails if a plain `DateTime` column is added.
- **Quota race:** simultaneous launches all counted the same usage, so a quota of 3 admitted 8 of 8
  launches on PostgreSQL. The tenant row is now locked during the check, which admits exactly 3.
- **Lab ID collisions:** IDs were four random digits and old rows are kept, so launches would have
  failed more and more often as history grew. IDs are now checked and get longer when needed.
- **Reaper timing:** `destroyed_at` is now set after the destroy, and quota is released per
  instance instead of when the whole pass ends.
- **Dependencies:** removed the unused `geist` and `three`; updated Next.js (15.5.20 to 15.5.31),
  `sharp`, `postcss` and others. `npm audit` went from 6 findings (1 critical) to 0. The `overrides`
  entry in package.json exists because Next pins an older `postcss`.
- **CI:** `.github/workflows/ci.yml` runs the type check, both builds, Python lint (`ruff.toml`:
  real mistakes only) and both Python test suites on 3.12, with "CI passed" as the one required check.

## Known gaps

- **No deploy or rollback workflow.** Production is the Proxmox host behind a tunnel, not Cloudflare
  Workers, so the usual `wrangler` pipeline doesn't fit. How this repo should deploy is undecided.
- **No JavaScript lint or format check** in CI: the repo has no ESLint or Prettier setup.

## Local-only files (not committed; don't commit)

- `.claude/launch.json`: preview configs, including `api-scratch` (uvicorn on 8010 against a
  scratch SQLite DB in the session scratchpad) and `next-live` (3011). The scratchpad path won't
  survive a reboot.
- `.impeccable/decision/`, `.impeccable/mocks/`, `.impeccable/questions/`: design-exploration
  scratch from the UI redesign.

## Where to start next

Owner action 2.
