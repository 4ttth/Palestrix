# Handoff: roadmap build (assignment pages and lab authoring)

Written 2026-12-22. Covers the work on branch `build-plan-courses`, which implements
milestones M1–M10 of [docs/roadmap-authoring-and-courses.md](docs/roadmap-authoring-and-courses.md).

## Where things stand

- **Branch:** `build-plan-courses`, cut from `master` at 5c66ee4. It has 12 commits (M1–M10, an
  LF-pinning commit, and a passback test). **Not pushed, and there's no PR.**
- **Backend tests:** 232 passed (`backend/.venv/Scripts/python -m pytest -q` from `backend/`).
  The baseline before this work was 174.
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

**Not verified:**
- **Anything on real Proxmox.** Snapshots, clone-from-snapshot, template conversion, guest-agent
  exec and the save pipeline have only been run against mocks.
- **The real `ausearch -i` output format.** `backend/tests/fixtures/ausearch-sample.txt` is
  synthetic: I wrote it, it wasn't captured from a real machine.
- The `debian12-author` recipe (VMID 8003 in `docs/lab-vm-templates.md`) has never been built.
  It's marked UNREVIEWED.

## Open owner actions (yours to do or decide)

1. **Build `debian12-author` on the workstation** using the recipe in `docs/lab-vm-templates.md`.
   Then give the Palestrix API token `VM.Snapshot` and `VM.GuestAgent.Unrestricted`; the install doc
   lists them, and `check()` reports them if they're missing. Authored templates use VMIDs 8100–8999.
2. **Capture real `ausearch -i` output** from that VM after running a few commands, replace the
   synthetic fixture with it, and rerun `tests/test_proxmox_authoring.py`. If the format differs,
   fix `parse_ausearch` in `backend/palestrix/orchestration/proxmox.py`.
3. **Decide sudo vs. command items (conflicts with D7).** Teachers author with sudo, but students on
   audited templates have none. So a command the teacher ran with `sudo` can't be repeated by a
   student, and the rubric item can't be earned. Options: drop sudo-prefixed candidates, strip the
   `sudo` prefix when matching, or grant a narrow sudoers rule on authored templates.
4. **Push and open a PR** for `build-plan-courses` when you're happy with it.
5. **Cloudflare upload cap:** if the API sits behind Cloudflare, set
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

## Known issues not fixed

- **Lab TTL shows 00:00:00 outside UTC on SQLite.** SQLite returns naive datetimes, so the countdown
  is wrong when the browser isn't in UTC. This predates this work; Postgres isn't affected.
- `HTTP_422_UNPROCESSABLE_ENTITY` deprecation warnings from Starlette (26 warnings in the suite). Harmless.
- The `geist` and `three` npm dependencies are unused and could be removed.
- **The repo has no CI.** The global "GitHub → CI → Cloudflare" pipeline (ci.yml / deploy.yml /
  rollback.yml) hasn't been set up here yet.

## Local-only files (not committed; don't commit)

- `.claude/launch.json`: preview configs, including `api-scratch` (uvicorn on 8010 against a
  scratch SQLite DB in the session scratchpad) and `next-live` (3011). The scratchpad path won't
  survive a reboot.
- `.impeccable/decision/`, `.impeccable/mocks/`, `.impeccable/questions/`: design-exploration
  scratch from the UI redesign.

## Where to start next

1. Read the roadmap's risk table. One small item left there: when a capture fails because a
   Proxmox privilege is missing, return 503 naming that privilege instead of a generic error.
2. Do owner actions 1–3. Real hardware will be the first real test of M5–M8.
