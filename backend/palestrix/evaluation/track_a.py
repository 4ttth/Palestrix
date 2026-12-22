"""Track A performance harness: the study's Appendix F protocol, end to end.

    python -m palestrix.evaluation.track_a check --config track-a.toml
    python -m palestrix.evaluation.track_a run   --config track-a.toml
    python -m palestrix.evaluation.track_a run   --config track-a.toml --resume <folder>

Launches go through the public HTTP API like a student's would. Every latency
is a difference between two timestamps the platform itself stored:

- provisioning: the instance row's ``created_at`` (the API accepted the
  request) to the log line that reports the instance running.
- reclamation: ``expires_at`` to ``destroyed_at`` (the reaper finished the
  destroy and released quota). It includes the wait for the next reaper pass.

The multitenant scenario also confirms isolation: a lab of one tenant tries to
connect to a lab of another, and must not get through.

Run it where the API runs, with the same environment, because it reads those
rows from the platform's database. See docs/track-a-harness.md.
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import signal
import statistics
import sys
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx
from sqlalchemy import func, select

from ..config import get_settings
from ..db import SessionLocal
from ..hardening import production_readiness
from ..models import ACTIVE_STATES, Instance, InstanceLog, InstanceState, LabTemplate, Role, Tenant, User, as_utc
from ..providers import provider_for_kind
from ..security import create_session_token
from ..tenancy import active_cloud
from .report import SCENARIOS, protocol_problems, write_results
from .sampling import Recorder, SamplingError, Shell, host_spec, sample_host, shell

logger = logging.getLogger("palestrix.track_a")

SETTLED = (InstanceState.running, InstanceState.failed, InstanceState.expired, InstanceState.denied)


class HarnessError(RuntimeError):
    """The run cannot start or continue; the message says what to fix."""


@dataclass
class Config:
    adapter: str
    template: str  # lab template slug or id
    base_url: str = "http://127.0.0.1:8000"
    output: str = "track-a-results"
    # Workload. The defaults are placeholders sized for one workstation; the
    # authors set the real ones in the TOML file, and the manifest records them.
    replicates: int = 5
    scenarios: list[str] = field(default_factory=lambda: list(SCENARIOS))
    tenants: int = 3  # multitenant-concurrent
    instances_per_tenant: int = 4  # all but quota-ceiling
    quota: int = 4  # instance quota given to each evaluation tenant
    over_quota: int = 2  # extra launches in quota-ceiling
    ttl_minutes: int = 15  # the shortest the API accepts
    seed: int | None = None  # run order; drawn and recorded when unset
    # Idle baseline and the between-replicate check against it.
    baseline_minutes: float = 30
    idle_window_minutes: float = 2
    idle_timeout_minutes: float = 30
    idle_cpu_margin: float = 2.0  # percentage points
    idle_mem_margin_gb: float = 0.5
    # Sampling. host_shell runs on the machine being measured.
    sample_interval_seconds: int = 5
    host_shell: list[str] = field(default_factory=lambda: ["sh", "-c"])
    docker_shell: list[str] = field(default_factory=lambda: ["sh", "-c"])  # [] turns docker stats off
    settle_timeout_minutes: float = 20
    reclaim_timeout_minutes: float = 15  # past the last expiry

    @classmethod
    def load(cls, path: Path) -> "Config":
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        unknown = set(raw) - {f.name for f in fields(cls)}
        if unknown:
            raise HarnessError(f"{path}: unknown settings {', '.join(sorted(unknown))}")
        try:
            cfg = cls(**raw)
        except TypeError as exc:
            raise HarnessError(f"{path}: {exc}") from None
        cfg.validate()
        return cfg

    def validate(self) -> None:
        bad = set(self.scenarios) - set(SCENARIOS)
        if bad or not self.scenarios:
            raise HarnessError(f"scenarios must be from {', '.join(SCENARIOS)}")
        if self.instances_per_tenant > self.quota:
            raise HarnessError("instances_per_tenant is over quota: only quota-ceiling is meant to be refused")
        if min(self.replicates, self.tenants, self.instances_per_tenant, self.over_quota, self.sample_interval_seconds) < 1:
            raise HarnessError("counts must be at least 1")


def plan(cfg: Config, seed: int) -> list[tuple[str, int]]:
    """Every (scenario, replicate) pair in one shuffled order, so a warmed
    image cache or connection does not always favour the same scenario."""
    pairs = [(s, r) for s in cfg.scenarios for r in range(1, cfg.replicates + 1)]
    random.Random(seed).shuffle(pairs)
    return pairs


def workload(cfg: Config, scenario: str) -> list[tuple[int, int]]:
    """(tenant number, student number) for each launch."""
    if scenario == "multitenant-concurrent":
        return [(t, n) for t in range(cfg.tenants) for n in range(cfg.instances_per_tenant)]
    if scenario == "quota-ceiling":
        return [(0, n) for n in range(cfg.quota + cfg.over_quota)]
    return [(0, n) for n in range(cfg.instances_per_tenant)]


def estimated_hours(cfg: Config) -> float:
    each = cfg.ttl_minutes + cfg.idle_window_minutes + 3
    return (cfg.baseline_minutes + len(cfg.scenarios) * cfg.replicates * each) / 60


def _iso(value: datetime | None) -> str | None:
    return as_utc(value).isoformat() if value else None


def _seconds(start: datetime | None, end: datetime | None) -> float | None:
    return round((as_utc(end) - as_utc(start)).total_seconds(), 3) if start and end else None


def worker_count() -> int | None:
    """Queue workers online. Each provisions one instance at a time, so this
    caps how concurrent the concurrent scenarios really are."""
    settings = get_settings()
    if settings.queue_backend != "redis":
        return None
    import redis
    from rq import Queue, Worker

    connection = redis.from_url(settings.redis_url)
    return Worker.count(queue=Queue("palestrix", connection=connection))


class Harness:
    def __init__(
        self,
        cfg: Config,
        *,
        client: httpx.Client | None = None,
        host: Shell | None = None,
        docker: Shell | None = None,
        sleep: Callable[[float], None] = time.sleep,
        say: Callable[[str], None] = print,
    ) -> None:
        cfg.validate()
        self.cfg = cfg
        self.client = client or httpx.Client(base_url=cfg.base_url, timeout=300)
        self.host = host or shell(cfg.host_shell)
        self.docker = docker or (shell(cfg.docker_shell) if cfg.docker_shell else None)
        self.sleep, self.say = sleep, say

    # -- setup -----------------------------------------------------------------

    def template(self, db) -> LabTemplate:
        ref = self.cfg.template
        row = db.get(LabTemplate, ref) or db.scalar(select(LabTemplate).where(LabTemplate.slug == ref))
        if row is None:
            raise HarnessError(f"no lab template '{ref}'")
        if row.ttl_minutes_max < self.cfg.ttl_minutes:
            raise HarnessError(f"template '{ref}' allows at most {row.ttl_minutes_max} minutes; ttl_minutes is {self.cfg.ttl_minutes}")
        return row

    def problems(self) -> list[str]:
        """What would keep this setup's results out of the study."""
        with SessionLocal() as db:
            provider = provider_for_kind(self.template(db).kind)
        name = provider.name if provider else "none"
        return protocol_problems(self.cfg, name, production_readiness(get_settings()))

    def ensure_accounts(self) -> None:
        """Evaluation tenants and one student per concurrent launch. Only the
        instance quota may bind, so quota-ceiling is refused for the reason it
        is meant to test. The accounts have no usable password."""
        cfg = self.cfg
        seats = cfg.quota + cfg.over_quota
        with SessionLocal() as db:
            template = self.template(db)
            for t in range(cfg.tenants):
                tid = f"track-a-{t + 1}"
                tenant = db.get(Tenant, tid)
                if tenant is None:
                    tenant = Tenant(id=tid, name=f"Track A evaluation {t + 1}")
                    db.add(tenant)
                    db.flush()
                    active_cloud().ensure_tenant(db, tenant)
                tenant.archived = False
                tenant.instance_quota = cfg.quota
                tenant.cpu_cap = max(1, (template.cpu or 1) * (seats + 1))
                tenant.ram_cap_gb = max(1, (template.ram_gb or 1) * (seats + 1))
                active_cloud().sync_quota(db, tenant)
                for n in range(seats):
                    handle = f"{tid}-s{n + 1}"
                    if db.scalar(select(User.id).where(User.handle == handle)) is None:
                        db.add(User(name=f"Track A {t + 1}.{n + 1}", handle=handle, role=Role.student,
                                    email=f"{handle}@track-a.invalid", tenant_id=tid, password_hash="!"))
            db.commit()

    def active_instances(self) -> int:
        with SessionLocal() as db:
            return db.scalar(select(func.count(Instance.id)).where(Instance.state.in_(ACTIVE_STATES)))

    # -- idle baseline ---------------------------------------------------------

    def _window(self, minutes: float) -> dict:
        interval = self.cfg.sample_interval_seconds
        remaining = max(2, round(minutes * 60 / interval))
        samples = []
        while remaining > 0:  # chunks, so a 30 minute window is not one long command
            count = min(remaining, 60)
            samples += sample_host(self.host, interval, count)
            remaining -= count
        return self._summary([(s.t, s.cpu_percent, s.mem_used_gb) for s in samples])

    @staticmethod
    def _summary(samples: list[tuple[float, float, float]]) -> dict:
        cpu = [c for _, c, _ in samples]
        mem = [m for _, _, m in samples]
        sd = lambda v: statistics.stdev(v) if len(v) > 1 else 0.0  # noqa: E731
        return {"samples": len(samples), "from": samples[0][0], "to": samples[-1][0],
                "cpu_mean": statistics.fmean(cpu), "cpu_sd": sd(cpu),
                "mem_mean_gb": statistics.fmean(mem), "mem_sd_gb": sd(mem)}

    def baseline(self) -> dict:
        busy = self.active_instances()
        if busy:
            raise HarnessError(f"{busy} instance(s) are active; the idle baseline needs none")
        self.say(f"idle baseline: {self.cfg.baseline_minutes:g} minutes")
        # Containers are sampled over the same window as the host, by the same
        # recorder a replicate uses, so both sides carry the same probe cost.
        recorder = Recorder(self.host, self.docker, self.cfg.sample_interval_seconds)
        recorder.start()
        stop_at = time.monotonic() + self.cfg.baseline_minutes * 60
        while time.monotonic() < stop_at and recorder.is_alive():
            time.sleep(min(1.0, max(0.0, stop_at - time.monotonic())))
        host_samples, container_samples = recorder.finish()
        out = self._summary([(s["t"], s["cpu_percent"], s["mem_used_gb"]) for s in host_samples])
        moments: dict[float, list[dict]] = {}
        for s in container_samples:
            moments.setdefault(s["t"], []).append(s)
        out["containers"] = {
            "running": max((len({s["name"] for s in m}) for m in moments.values()), default=0),
            "cpu_mean": statistics.fmean(sum(s["cpu_percent"] for s in m) for m in moments.values()) if moments else 0.0,
            "mem_mean_gb": statistics.fmean(sum(s["mem_used_gb"] for s in m) for m in moments.values()) if moments else 0.0,
        } if self.docker is not None else {}
        if self.active_instances():
            raise HarnessError("someone launched an instance during the idle baseline; start again")
        return out

    def is_idle(self, window: dict, baseline: dict) -> bool:
        cpu_limit = baseline["cpu_mean"] + max(self.cfg.idle_cpu_margin, 2 * baseline["cpu_sd"])
        mem_limit = baseline["mem_mean_gb"] + max(self.cfg.idle_mem_margin_gb, 2 * baseline["mem_sd_gb"])
        return window["cpu_mean"] <= cpu_limit and window["mem_mean_gb"] <= mem_limit

    def wait_idle(self, baseline: dict) -> dict:
        """Hold until no instance is active and the host is back at baseline.
        On timeout the last window is returned with ``verified`` false."""
        deadline = time.monotonic() + self.cfg.idle_timeout_minutes * 60
        while True:
            busy = self.active_instances()
            window = self._window(self.cfg.idle_window_minutes)
            window["active_instances"] = busy + self.active_instances()
            window["verified"] = window["active_instances"] == 0 and self.is_idle(window, baseline)
            if window["verified"] or time.monotonic() >= deadline:
                return window
            self.sleep(self.cfg.sample_interval_seconds)

    # -- one replicate ---------------------------------------------------------

    def _launch(self, tenant: int, student: int, gate: threading.Barrier | None) -> dict:
        handle = f"track-a-{tenant + 1}-s{student + 1}"
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.handle == handle))
            token = create_session_token(user.id, user.role.value, user.tenant_id)
        row = {"tenant": f"track-a-{tenant + 1}", "student": handle, "instance_id": None, "outcome": "error",
               "denied_quota": None, "error": None, "queued": None}
        if gate is not None:
            gate.wait()
        try:
            resp = self.client.post("/api/v1/instances", headers={"Authorization": f"Bearer {token}"},
                                    json={"template_id": self.cfg.template, "ttl_minutes": self.cfg.ttl_minutes})
        except httpx.HTTPError as exc:
            return {**row, "error": f"{type(exc).__name__}: {exc}"}
        if resp.status_code == 201:
            body = resp.json()
            return {**row, "outcome": "accepted", "instance_id": body["id"], "queued": body["state"] == "requested"}
        try:
            detail = resp.json().get("detail")
        except ValueError:
            detail = resp.text[:200]
        if resp.status_code == 409 and isinstance(detail, dict) and detail.get("error") == "quota_exceeded":
            return {**row, "outcome": "denied", "denied_quota": detail["quota"]}
        return {**row, "error": f"{resp.status_code} {detail}"}

    def _wait_states(self, ids: list[str], states: tuple, minutes: float) -> bool:
        deadline = time.monotonic() + minutes * 60
        while ids:
            with SessionLocal() as db:
                pending = db.scalar(select(func.count(Instance.id)).where(Instance.id.in_(ids), Instance.state.not_in(states)))
            if not pending:
                break
            if time.monotonic() >= deadline:
                return False
            self.sleep(2)
        return True

    def isolation(self, rows: list[dict]) -> list[dict]:
        """One running lab per tenant, each tried against every other tenant's.
        ``control`` is the same probe against the lab itself: unless that gets
        through, a blocked result would prove nothing."""
        first: dict[str, str] = {}
        with SessionLocal() as db:
            for row in rows:
                inst = db.get(Instance, row["instance_id"]) if row["instance_id"] else None
                if inst is not None and inst.state is InstanceState.running:
                    first.setdefault(row["tenant"], inst.id)
            provider = provider_for_kind(self.template(db).kind)
            if not hasattr(provider, "can_connect") or len(first) < 2:
                return []
            labs = {tenant: db.get(Instance, iid) for tenant, iid in first.items()}
            inside = {tenant: provider.lab_address(db, inst) for tenant, inst in labs.items()}
            out = []
            for source, inst in labs.items():
                control = provider.can_connect(db, inst, *inside[source])
                for target in labs.keys() - {source}:
                    for host, port in {inside[target], (labs[target].host, labs[target].port)}:
                        out.append({"from_tenant": source, "to_tenant": target, "address": f"{host}:{port}",
                                    "control": control, "connected": provider.can_connect(db, inst, host, port)})
        return out

    def _timings(self, row: dict) -> dict:
        """Fill in what the platform recorded about a launch."""
        blank = {"accepted_at": None, "ready_at": None, "expires_at": None, "reclaimed_at": None,
                 "provisioning_s": None, "reclamation_s": None, "retries": None, "node": None}
        if row["instance_id"] is None:
            return {**row, **blank}
        with SessionLocal() as db:
            inst = db.get(Instance, row["instance_id"])
            logs = db.scalars(select(InstanceLog).where(InstanceLog.instance_id == inst.id).order_by(InstanceLog.t)).all()
        ready = next((line.t for line in logs if line.level == "ok" and line.msg.startswith("instance running")), None)
        return {
            **row,
            "outcome": "ran" if ready else "failed",
            "accepted_at": _iso(inst.created_at),
            "ready_at": _iso(ready),
            "expires_at": _iso(inst.expires_at),
            "reclaimed_at": _iso(inst.destroyed_at),
            "provisioning_s": _seconds(inst.created_at, ready),
            "reclamation_s": _seconds(inst.expires_at, inst.destroyed_at),
            "retries": sum(line.msg.startswith("queue: retry") for line in logs),
            "node": inst.node,
        }

    def replicate(self, scenario: str, number: int, order: int, baseline: dict) -> dict:
        cfg, problems = self.cfg, []
        idle = self.wait_idle(baseline)
        if not idle["verified"]:
            problems.append("host was not back at the idle baseline")
        launches = workload(cfg, scenario)
        recorder = Recorder(self.host, self.docker, cfg.sample_interval_seconds)
        recorder.start()
        started = datetime.now(timezone.utc)
        host_samples: list[dict] = []
        container_samples: list[dict] = []
        isolation: list[dict] = []
        try:
            if scenario == "single-sequential":
                rows = []
                for tenant, student in launches:
                    rows.append(self._launch(tenant, student, None))
                    if rows[-1]["instance_id"] and not self._wait_states([rows[-1]["instance_id"]], SETTLED, cfg.settle_timeout_minutes):
                        problems.append(f"{rows[-1]['instance_id']} did not settle in time")
            else:
                gate = threading.Barrier(len(launches))
                with ThreadPoolExecutor(len(launches)) as pool:
                    rows = list(pool.map(lambda job: self._launch(*job, gate), launches))
                if not self._wait_states([r["instance_id"] for r in rows if r["instance_id"]], SETTLED, cfg.settle_timeout_minutes):
                    problems.append("some instances did not settle in time")
            if scenario == "multitenant-concurrent":
                try:
                    isolation = self.isolation(rows)
                except Exception as exc:  # noqa: BLE001 -- recorded; the labs must still be waited out
                    problems.append(f"isolation check failed: {exc}")
                if not isolation or not all(i["control"] for i in isolation):
                    problems.append("isolation between tenants could not be confirmed")
                for i in isolation:
                    if i["connected"]:
                        problems.append(f"not isolated: {i['from_tenant']} reached {i['to_tenant']} at {i['address']}")
            ids = [r["instance_id"] for r in rows if r["instance_id"]]
            if not self._wait_states(ids, (InstanceState.expired, InstanceState.failed), cfg.ttl_minutes + cfg.reclaim_timeout_minutes):
                problems.append("some instances were not reclaimed in time")
        finally:
            try:
                host_samples, container_samples = recorder.finish()
            except SamplingError as exc:
                problems.append(str(exc))
        rows = [self._timings(row) for row in rows]

        failed = sum(r["outcome"] in ("failed", "error") for r in rows)
        if failed:
            problems.append(f"{failed} launch(es) failed")
        # A lab that did not live out its time carried less load than the scenario
        # says, and has no reclamation time of its own.
        short = [r["instance_id"] for r in rows if r["outcome"] == "ran" and (r["reclamation_s"] is None or r["reclamation_s"] < 0)]
        if short:
            problems.append(f"{len(short)} lab(s) ended before their time limit: {', '.join(short)}")
        denied = [r["denied_quota"] for r in rows if r["outcome"] == "denied"]
        expected = cfg.over_quota if scenario == "quota-ceiling" else 0
        if len(denied) != expected or set(denied) - {"instances"}:
            problems.append(f"{len(denied)} launch(es) refused ({', '.join(sorted(set(denied))) or 'none'}); expected {expected} by the instance quota")
        if any(r["queued"] is False for r in rows):
            problems.append("the API provisioned inside the request instead of queueing it")
        if not host_samples:
            problems.append("no host samples")
        return {"scenario": scenario, "replicate": number, "order": order, "started_at": started.isoformat(),
                "finished_at": datetime.now(timezone.utc).isoformat(), "idle_check": idle, "problems": problems,
                "isolation": isolation, "instances": rows, "host_samples": host_samples, "container_samples": container_samples}

    # -- the whole run ---------------------------------------------------------

    def run(self, resume: Path | None = None) -> Path:
        """Returns the results folder: ``reference/`` only when the setup
        followed the protocol and every replicate is valid, else
        ``quarantine/``. Finished replicates are saved as they land, so an
        interrupted run can resume."""
        cfg = self.cfg
        if resume is not None:
            folder = resume
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            if manifest["config"] != asdict(cfg):
                raise HarnessError("the config changed since this run started; start a new run")
            # A run is one configuration: what was wrong at the start stays wrong.
            manifest["protocol_problems"] = list(dict.fromkeys(manifest["protocol_problems"] + self.problems()))
        else:
            seed = cfg.seed if cfg.seed is not None else random.SystemRandom().randrange(2**31)
            run_id = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{cfg.adapter}"
            folder = Path(cfg.output) / "in-progress" / run_id
            manifest = {"run_id": run_id, "adapter": cfg.adapter, "seed": seed, "config": asdict(cfg),
                        "protocol_problems": self.problems(), "host": host_spec(self.host),
                        "harness_clock": time.time(), "reaper_interval_seconds": get_settings().reaper_interval_seconds,
                        "queue_workers": worker_count()}
            for problem in manifest["protocol_problems"]:
                self.say(f"not reference-grade: {problem}")
        self.ensure_accounts()
        try:
            if "baseline" not in manifest:
                manifest["baseline"] = self.baseline()
                folder.mkdir(parents=True)
            self._save(folder / "manifest.json", manifest)
            return self._replicates(folder, manifest)
        finally:
            self.retire_tenants()

    def retire_tenants(self) -> None:
        """Archive the evaluation tenants. New accounts join the only active
        tenant by themselves, which stops working while these are active."""
        with SessionLocal() as db:
            for t in range(self.cfg.tenants):
                tenant = db.get(Tenant, f"track-a-{t + 1}")
                if tenant is not None and not tenant.archived:
                    tenant.archived = True
                    active_cloud().retire_tenant(db, tenant)
            db.commit()

    def _replicates(self, folder: Path, manifest: dict) -> Path:
        cfg = self.cfg
        order = plan(cfg, manifest["seed"])
        reps = []
        for position, (scenario, number) in enumerate(order, start=1):
            path = folder / "replicates" / f"{position:02d}-{scenario}-r{number}.json"
            if path.exists():
                reps.append(json.loads(path.read_text(encoding="utf-8")))
                continue
            self.say(f"[{position}/{len(order)}] {scenario}, replicate {number}")
            rep = self.replicate(scenario, number, position, manifest["baseline"])
            for problem in rep["problems"]:
                self.say(f"  problem: {problem}")
            self._save(path, rep)
            reps.append(rep)

        invalid = [f"{r['scenario']} r{r['replicate']}: {p}" for r in reps for p in r["problems"]]
        manifest["replicate_problems"] = invalid
        manifest["grade"] = "quarantine" if manifest["protocol_problems"] or invalid else "reference"
        self._save(folder / "manifest.json", manifest)
        host = manifest["host"]
        write_results(folder, reps, {
            "run_id": manifest["run_id"], "grade": manifest["grade"], "adapter": manifest["adapter"],
            "host": f"{host.get('hostname', '?')}: {host.get('cpu_model', '?')}, {host.get('cpu_threads', '?')} threads, "
                    f"{int(host.get('mem_total_kb') or 0) / 1048576:.0f} GiB",
        }, manifest["baseline"])
        final = folder.parent.parent / manifest["grade"] / folder.name
        final.parent.mkdir(parents=True, exist_ok=True)
        folder.rename(final)
        self.say(f"{manifest['grade']}: {final}")
        return final

    @staticmethod
    def _save(path: Path, data: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps(data, indent=2), encoding="utf-8")
        partial.replace(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m palestrix.evaluation.track_a", description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("check", "run"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--resume", type=Path, help="an in-progress run folder to continue")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)

    from ..orchestration import activate_configured_adapters
    from ..tenancy import activate_configured_cloud

    try:
        cfg = Config.load(args.config)
        activate_configured_adapters()
        activate_configured_cloud()
        harness = Harness(cfg)
        if args.command == "run":
            # A stopped service unwinds like Ctrl+C: finished replicates are
            # kept and the evaluation tenants are retired.
            signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped; continue with --resume"))
            harness.run(args.resume)
            return 0
        print("measured host:", json.dumps(host_spec(harness.host), indent=2))
        window = harness._window(cfg.sample_interval_seconds * 2 / 60)
        print(f"sampling works: cpu {window['cpu_mean']:.1f}%, memory {window['mem_mean_gb']:.1f} GiB")
        print(f"active instances now: {harness.active_instances()} (the baseline needs 0)")
        print(f"queue workers online: {worker_count()} (each provisions one instance at a time)")
        print(f"estimated duration: at least {estimated_hours(cfg):.1f} hours")
        problems = harness.problems()
        print("\n".join(["results would go to quarantine:", *(f"- {p}" for p in problems)]) if problems
              else "this setup can produce reference-grade results")
        return 1 if problems else 0
    except (HarnessError, SamplingError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
