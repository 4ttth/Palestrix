"""Track A results: grading a run, and the CSV files Jamovi opens."""

from __future__ import annotations

import csv
import statistics
from pathlib import Path

# The paper's Track A covers exactly these. Anything else (the demo provider, a
# VirtualBox demo adapter, a plugin) can be exercised but never reported.
REFERENCE_ADAPTERS = ("docker", "proxmox")
SCENARIOS = ("single-sequential", "single-concurrent", "multitenant-concurrent", "quota-ceiling")
REFERENCE_REPLICATES = 5
REFERENCE_BASELINE_MINUTES = 30


def protocol_problems(cfg, provider_name: str, findings: list[str]) -> list[str]:
    """Why a run with this setup could not count as Track A data. Empty means
    it could. ``findings`` is hardening.production_readiness(): Redis,
    PostgreSQL, MinIO, reaper and HTTPS are all in it."""
    problems = []
    if provider_name not in REFERENCE_ADAPTERS:
        problems.append(f"adapter '{provider_name}' is not a Track A adapter (only {' and '.join(REFERENCE_ADAPTERS)})")
    if provider_name != cfg.adapter:
        problems.append(f"the template is served by '{provider_name}', not the requested '{cfg.adapter}'")
    if cfg.replicates < REFERENCE_REPLICATES:
        problems.append(f"{cfg.replicates} replicates; the protocol needs {REFERENCE_REPLICATES}")
    if set(cfg.scenarios) != set(SCENARIOS):
        problems.append("not all four scenarios are selected")
    if cfg.baseline_minutes < REFERENCE_BASELINE_MINUTES:
        problems.append(f"{cfg.baseline_minutes:g} minute baseline; the protocol needs {REFERENCE_BASELINE_MINUTES}")
    return problems + [f"configuration: {f}" for f in findings]


def describe(values: list[float]) -> dict:
    values = [v for v in values if v is not None]
    if not values:
        return {"n": 0, "mean": None, "median": None, "sd": None, "min": None, "q1": None, "q3": None, "max": None}
    q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive") if len(values) > 1 else (values[0],) * 3
    out = {
        "n": len(values),
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
        "sd": statistics.stdev(values) if len(values) > 1 else None,
        "min": min(values),
        "q1": q1,
        "q3": q3,
        "max": max(values),
    }
    return {k: round(v, 4) if isinstance(v, float) else v for k, v in out.items()}


def above_idle(value: float | None, idle: float | None) -> float | None:
    """Percentage deviation from the idle baseline (the paper's page 41)."""
    return round((value - idle) / idle * 100, 2) if value is not None and idle else None


def replicate_row(rep: dict, baseline: dict) -> dict:
    ran = [i for i in rep["instances"] if i["outcome"] == "ran"]
    prov = describe([i["provisioning_s"] for i in ran])
    recl = describe([i["reclamation_s"] for i in ran])
    cpu = describe([s["cpu_percent"] for s in rep["host_samples"]])
    mem = describe([s["mem_used_gb"] for s in rep["host_samples"]])
    return {
        "scenario": rep["scenario"],
        "replicate": rep["replicate"],
        "run_order": rep["order"],
        "valid": not rep["problems"],
        "problems": " | ".join(rep["problems"]),
        "attempted": len(rep["instances"]),
        "ran": len(ran),
        "denied": sum(i["outcome"] == "denied" for i in rep["instances"]),
        "failed": sum(i["outcome"] in ("failed", "error") for i in rep["instances"]),
        "provisioning_mean_s": prov["mean"],
        "provisioning_median_s": prov["median"],
        "provisioning_max_s": prov["max"],
        "reclamation_mean_s": recl["mean"],
        "reclamation_median_s": recl["median"],
        "reclamation_max_s": recl["max"],
        "cpu_mean_percent": cpu["mean"],
        "cpu_max_percent": cpu["max"],
        "cpu_above_idle_percent": above_idle(cpu["mean"], baseline.get("cpu_mean")),
        "mem_mean_gb": mem["mean"],
        "mem_max_gb": mem["max"],
        "mem_above_idle_percent": above_idle(mem["mean"], baseline.get("mem_mean_gb")),
        "isolation_checks": len(rep.get("isolation", [])),
        "isolation_breaches": sum(bool(i["connected"]) for i in rep.get("isolation", [])),
    }


MEASURES = ("provisioning_s", "reclamation_s")
# Host load has one value per replicate, so it exists only at that level.
LOAD_MEASURES = ("cpu_mean_percent", "cpu_max_percent", "cpu_above_idle_percent",
                 "mem_mean_gb", "mem_max_gb", "mem_above_idle_percent")


def descriptives(reps: list[dict], baseline: dict) -> list[dict]:
    """Per scenario and measure. Latencies come at two levels. Instances launched together
    share a host and a moment, so they are not independent observations: the
    ``replicate`` rows (one median per replicate) are the ones whose n is the
    number of independent runs."""
    rows = []
    for scenario in SCENARIOS:
        mine = [r for r in reps if r["scenario"] == scenario and not r["problems"]]
        for measure in MEASURES:
            per_rep = [
                [i[measure] for i in r["instances"] if i["outcome"] == "ran" and i[measure] is not None] for r in mine
            ]
            rows.append({"scenario": scenario, "measure": measure, "level": "instance",
                         **describe([v for values in per_rep for v in values])})
            rows.append({"scenario": scenario, "measure": measure, "level": "replicate",
                         **describe([statistics.median(values) for values in per_rep if values])})
        loads = [replicate_row(r, baseline) for r in mine]
        for measure in LOAD_MEASURES:
            rows.append({"scenario": scenario, "measure": measure, "level": "replicate",
                         **describe([load[measure] for load in loads])})
    return rows


def _write(path: Path, rows: list[dict], stamp: dict) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=[*stamp, *rows[0]])
        writer.writeheader()
        writer.writerows({**stamp, **row} for row in rows)


def write_results(folder: Path, reps: list[dict], stamp: dict, baseline: dict) -> None:
    """``stamp`` (run id, grade, adapter, host) goes on every row of every
    file, so a figure stays traceable even when its CSV is copied elsewhere."""
    reps = sorted(reps, key=lambda r: r["order"])
    key = lambda r: {"scenario": r["scenario"], "replicate": r["replicate"]}  # noqa: E731
    _write(folder / "instances.csv", [{**key(r), **i} for r in reps for i in r["instances"]], stamp)
    _write(folder / "replicates.csv", [replicate_row(r, baseline) for r in reps], stamp)
    _write(folder / "descriptives.csv", descriptives(reps, baseline), stamp)
    _write(folder / "isolation.csv", [{**key(r), **i} for r in reps for i in r.get("isolation", [])], stamp)
    _write(folder / "baseline.csv", [{
        "minutes": round((baseline["to"] - baseline["from"]) / 60, 1), "samples": baseline["samples"],
        "cpu_mean_percent": baseline["cpu_mean"], "cpu_sd": baseline["cpu_sd"],
        "mem_mean_gb": baseline["mem_mean_gb"], "mem_sd_gb": baseline["mem_sd_gb"],
        **{f"containers_{k}": v for k, v in baseline["containers"].items()},
    }], stamp)
    _write(folder / "host_samples.csv", [{**key(r), **s} for r in reps for s in r["host_samples"]], stamp)
    _write(folder / "container_samples.csv", [{**key(r), **s} for r in reps for s in r["container_samples"]], stamp)
