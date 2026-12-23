"""The Track A harness (docs/track-a-harness.md): parsing, grading, and a whole
run against the demo provider, which must end up in quarantine."""

import csv
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from palestrix.db import SessionLocal
from palestrix.evaluation import track_a
from palestrix.evaluation.report import SCENARIOS, above_idle, describe, descriptives, protocol_problems
from palestrix.evaluation.sampling import SamplingError, parse_docker_stats, parse_sadf
from palestrix.evaluation.track_a import Config, Harness, HarnessError, plan, workload
from palestrix.models import Instance, InstanceState, Tenant
from palestrix.providers import DemoProvider
from palestrix.orchestration.reaper import reap_expired

# Real output: sysstat 12.6.1 on Debian 12, `sadf -d -U file -- -u` then `-- -r`.
SADF = """\
# hostname;interval;timestamp;CPU;%user;%nice;%system;%iowait;%steal;%idle
561d3b6d4d14;1;1797912642;-1;0.00;0.00;0.25;0.00;0.00;99.75
561d3b6d4d14;1;1797912643;-1;2.39;0.00;1.38;0.00;0.00;96.23
# hostname;interval;timestamp;kbmemfree;kbavail;kbmemused;%memused;kbbuffers;kbcached;kbcommit;%commit;kbactive;kbinact;kbdirty
561d3b6d4d14;1;1797912642;2783884;10826520;860544;7.13;648816;7075820;3479316;22.86;1945500;6347448;44840
561d3b6d4d14;1;1797912643;2786292;10828928;858140;7.11;648816;7075820;3479316;22.86;1945504;6342096;44840
"""
DOCKER = '{"CPUPerc":"0.03%","Container":"pg","ID":"3397a2d19fa1","MemPerc":"0.48%","MemUsage":"57.15MiB / 11.52GiB","Name":"pg","NetIO":"361kB / 251kB","PIDs":"6"}'


def test_parses_real_sysstat_and_docker_output():
    samples = parse_sadf(SADF)
    assert [(s.t, s.cpu_percent) for s in samples] == [(1797912642.0, 0.25), (1797912643.0, 3.77)]
    assert samples[0].mem_used_gb == pytest.approx(0.8207, abs=1e-4)
    gone = DOCKER.replace("0.03%", "--")
    (row,) = parse_docker_stats(f"{DOCKER}\n{gone}\n", 5.0)
    assert (row.name, row.cpu_percent, round(row.mem_used_gb, 4)) == ("pg", 0.03, 0.0558)


def test_plan_shuffles_all_pairs_and_repeats_for_a_seed():
    cfg = Config(adapter="docker", template="x")
    order = plan(cfg, 7)
    assert sorted(order) == sorted((s, r) for s in SCENARIOS for r in range(1, 6))
    assert order == plan(cfg, 7) != plan(cfg, 8)
    assert len(workload(cfg, "quota-ceiling")) == cfg.quota + cfg.over_quota
    assert {t for t, _ in workload(cfg, "multitenant-concurrent")} == {0, 1, 2}


def test_only_the_papers_adapters_and_protocol_are_reference_grade():
    full = Config(adapter="docker", template="x")
    assert protocol_problems(full, "docker", []) == []
    for name in ("virtualbox", "demo"):  # G-11: never Track A data
        assert any("not a Track A adapter" in p for p in protocol_problems(Config(adapter=name, template="x"), name, []))
    assert protocol_problems(full, "proxmox", [])  # not the adapter that was asked for
    assert protocol_problems(full, "docker", ["queue is inline"])
    assert protocol_problems(Config(adapter="docker", template="x", replicates=4), "docker", [])
    assert protocol_problems(Config(adapter="docker", template="x", baseline_minutes=5), "docker", [])


def test_descriptives_leave_out_invalid_replicates():
    def rep(number, seconds, problems=()):
        return {"scenario": "single-concurrent", "replicate": number, "order": number, "problems": list(problems),
                "instances": [{"outcome": "ran", "provisioning_s": s, "reclamation_s": 1.0} for s in seconds],
                "host_samples": [{"cpu_percent": 10.0 * number, "mem_used_gb": 4.0 + number}]}

    rows = descriptives([rep(1, [1.0, 2.0, 9.0]), rep(2, [3.0, 4.0, 5.0]), rep(3, [500.0], ["host was busy"])],
                        {"cpu_mean": 5.0, "mem_mean_gb": 4.0})
    by_level = {r["level"]: r for r in rows if r["scenario"] == "single-concurrent" and r["measure"] == "provisioning_s"}
    assert (by_level["instance"]["n"], by_level["instance"]["mean"], by_level["instance"]["median"]) == (6, 4.0, 3.5)
    assert (by_level["replicate"]["n"], by_level["replicate"]["median"]) == (2, 3.0)  # medians 2 and 4
    assert describe([])["mean"] is None
    # Host load: one value per replicate, and its deviation from idle.
    load = {r["measure"]: r for r in rows if r["scenario"] == "single-concurrent" and r["measure"][:3] in ("cpu", "mem")}
    assert {r["level"] for r in load.values()} == {"replicate"}
    assert (load["cpu_mean_percent"]["n"], load["cpu_mean_percent"]["mean"]) == (2, 15.0)
    assert (load["cpu_above_idle_percent"]["min"], load["cpu_above_idle_percent"]["max"]) == (100.0, 300.0)
    assert load["mem_above_idle_percent"]["mean"] == 37.5  # 25% and 50%
    assert above_idle(3.0, 0.0) is None and above_idle(None, 5.0) is None


def test_config_rejects_typos_and_impossible_workloads(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text('adapter = "docker"\ntemplate = "x"\nreplicate = 5\n')
    with pytest.raises(HarnessError, match="unknown settings replicate"):
        Config.load(path)
    path.write_text('adapter = "docker"\ntemplate = "x"\nquota = 2\ninstances_per_tenant = 3\n')
    with pytest.raises(HarnessError, match="over quota"):
        Config.load(path)


# -- a whole run ---------------------------------------------------------------


def fake_host(script: str, timeout: float) -> str:
    if "hostname=" in script:
        return "hostname=bench\ncpu_model=Test CPU\ncpu_threads=8\nmem_total_kb=16777216\n"
    time.sleep(0.01)
    now = int(time.time())
    return SADF.replace("1797912642", str(now)).replace("1797912643", str(now + 1))


def fake_docker(script: str, timeout: float) -> str:
    return f"{int(time.time())}\n{DOCKER}\n"


def expire_and_reap(_seconds: float) -> None:
    """Stands in for waiting out the TTL: expire the harness's instances, then
    let the real reaper take them."""
    with SessionLocal() as db:
        for row in db.query(Instance).filter(Instance.tenant_id.like("track-a-%"), Instance.state == InstanceState.running):
            row.expires_at = datetime.now(timezone.utc) - timedelta(milliseconds=5)
        db.commit()
        reap_expired(db)


@pytest.fixture()
def bench(client, teacher, tmp_path):
    slug = f"bench-{uuid.uuid4().hex[:6]}:1.0"
    made = client.post(
        "/api/v1/labs/templates",
        data={"slug": slug, "title": "Bench", "kind": "container", "access_mode": "no-gui",
              "ttl_minutes_default": "15", "ttl_minutes_max": "60"},
        files={"archive": ("b.tar.gz", b"x")}, headers=teacher,
    )
    assert made.status_code == 201, made.text
    with SessionLocal() as db:  # leftovers from other tests would block the idle baseline
        for row in db.query(Instance).filter(Instance.state.in_(track_a.ACTIVE_STATES)):
            row.state = InstanceState.expired
        db.commit()
    cfg = Config(adapter="docker", template=slug, output=str(tmp_path / "out"), replicates=1, tenants=2,
                 instances_per_tenant=2, quota=2, over_quota=1, seed=3, baseline_minutes=0.005, idle_window_minutes=0.1)
    return Harness(cfg, client=client, host=fake_host, docker=fake_docker, sleep=expire_and_reap, say=lambda _: None)


def _rows(folder, name):
    with (folder / name).open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_a_demo_run_measures_everything_and_is_quarantined(bench):
    folder = bench.run()
    assert folder.parent.name == "quarantine"
    manifest = json.loads((folder / "manifest.json").read_text())
    assert any("'demo' is not a Track A adapter" in p for p in manifest["protocol_problems"])
    assert any("inside the request" in p for p in manifest["replicate_problems"])  # inline queue
    assert manifest["host"]["cpu_model"] == "Test CPU"

    rows = _rows(folder, "instances.csv")
    assert {r["grade"] for r in rows} == {"quarantine"} and all("Test CPU" in r["host"] for r in rows)
    counts = {s: sum(r["scenario"] == s for r in rows) for s in SCENARIOS}
    assert counts == {"single-sequential": 2, "single-concurrent": 2, "multitenant-concurrent": 4, "quota-ceiling": 3}
    ran = [r for r in rows if r["outcome"] == "ran"]
    assert all(float(r["provisioning_s"]) >= 0 and float(r["reclamation_s"]) >= 0 for r in ran)
    assert len({r["instance_id"] for r in ran}) == len(ran)
    assert {r["tenant"] for r in rows if r["scenario"] == "multitenant-concurrent"} == {"track-a-1", "track-a-2"}
    assert len(_rows(folder, "replicates.csv")) == 4
    assert _rows(folder, "host_samples.csv") and _rows(folder, "container_samples.csv")
    (base,) = _rows(folder, "baseline.csv")
    assert float(base["cpu_mean_percent"]) > 0 and base["containers_running"] == "1"
    assert all(r["cpu_above_idle_percent"] for r in _rows(folder, "replicates.csv"))
    # The demo provider has no way to look, and silence must not pass for proof.
    assert any("could not be confirmed" in p for p in manifest["replicate_problems"])
    with SessionLocal() as db:  # retired, or sign-ups would stop joining the real tenant
        assert all(t.archived for t in db.query(Tenant).filter(Tenant.id.like("track-a-%")))


@pytest.mark.parametrize("reaches, control, problem", [
    (False, True, None), (True, True, "not isolated: track-a-"), (False, False, "could not be confirmed")])
def test_the_multitenant_scenario_confirms_isolation(bench, monkeypatch, reaches, control, problem):
    own = {}

    def lab_address(self, db, instance):
        own[instance.id] = (f"in-{instance.id}", 80)
        return own[instance.id]

    monkeypatch.setattr(DemoProvider, "lab_address", lab_address, raising=False)
    monkeypatch.setattr(DemoProvider, "can_connect", lambda self, db, inst, host, port: control if (host, port) == own[inst.id] else reaches,
                        raising=False)
    monkeypatch.setattr(bench, "wait_idle", lambda baseline: {"verified": True})
    bench.ensure_accounts()
    rep = bench.replicate("multitenant-concurrent", 1, 1, {})
    assert len(rep["isolation"]) == 4  # both ways, at the lab's own and its published address
    found = [p for p in rep["problems"] if "isolat" in p]
    assert (not found) if problem is None else any(problem in p for p in found)


def test_a_lab_that_ended_early_invalidates_its_replicate(bench, monkeypatch):
    monkeypatch.setattr(bench, "wait_idle", lambda baseline: {"verified": True})
    original = Harness._timings
    seen = []

    def one_cut_short(self, row):
        out = original(self, row)
        seen.append(out["instance_id"])
        return {**out, "reclamation_s": None} if len(seen) == 1 else out

    monkeypatch.setattr(Harness, "_timings", one_cut_short)
    bench.ensure_accounts()
    rep = bench.replicate("single-concurrent", 1, 1, {})
    assert f"1 lab(s) ended before their time limit: {seen[0]}" in rep["problems"]


def test_an_interrupted_run_resumes_without_repeating(bench, monkeypatch):
    done = []
    original = Harness.replicate

    def crash_on_third(self, scenario, number, order, baseline):
        if len(done) == 2:
            raise KeyboardInterrupt
        done.append(scenario)
        return original(self, scenario, number, order, baseline)

    monkeypatch.setattr(Harness, "replicate", crash_on_third)
    with pytest.raises(KeyboardInterrupt):
        bench.run()
    (partial,) = (bench_out := track_a.Path(bench.cfg.output) / "in-progress").iterdir()
    assert len(list((partial / "replicates").glob("*.json"))) == 2

    again = []
    monkeypatch.setattr(Harness, "replicate", lambda self, *a: again.append(a[0]) or original(self, *a))
    folder = bench.run(resume=partial)
    assert len(again) == 2 and not set(again) & set(done)
    assert not list(bench_out.iterdir()) and len(_rows(folder, "replicates.csv")) == 4


def test_baseline_refuses_a_busy_platform_and_sampling_errors_invalidate(bench, monkeypatch):
    monkeypatch.setattr(bench, "active_instances", lambda: 1)
    with pytest.raises(HarnessError, match="idle baseline needs none"):
        bench.baseline()
    monkeypatch.undo()

    bench.ensure_accounts()
    base = bench.baseline()
    assert not bench.is_idle({**base, "cpu_mean": base["cpu_mean"] + 50}, base)

    def broken(script, timeout):
        raise SamplingError("sar: command not found")

    monkeypatch.setattr(bench, "wait_idle", lambda baseline: {"verified": True})
    bench.host = broken
    rep = bench.replicate("single-sequential", 1, 1, base)
    assert any("command not found" in p for p in rep["problems"])


def test_the_committed_evaluation_profile_is_reference_ready():
    """G-05: once its placeholders are filled in, the profile has none of the
    findings that would quarantine a run."""
    from pathlib import Path

    from palestrix.config import Settings
    from palestrix.hardening import production_readiness

    backend = Path(__file__).resolve().parents[1]
    pairs = (
        line.split("=", 1)
        for line in (backend / "evaluation.env.example").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    values = {k.removeprefix("PALESTRIX_").lower(): v for k, v in pairs}
    assert set(values) <= set(Settings.model_fields)  # no misspelled setting
    assert production_readiness(Settings(_env_file=None, **values)) == []

    runs = [Config.load(backend.parent / "deploy/track-a" / f"{name}.toml") for name in ("docker", "proxmox")]
    assert all(protocol_problems(run, run.adapter, []) == [] for run in runs)
    assert len({(r.tenants, r.instances_per_tenant, r.quota, r.over_quota, r.ttl_minutes) for r in runs}) == 1

    cfg = Config.load(backend / "track-a.example.toml")
    assert protocol_problems(cfg, "docker", []) == []
