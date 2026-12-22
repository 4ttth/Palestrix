"""Host and container utilisation, from ``sysstat`` and ``docker stats``.

Commands run through a configurable shell prefix (``sh -c`` or
``ssh root@pve-01``), because the machine worth measuring is the hypervisor,
which is usually not the one the API runs on. Sampling happens in short,
self-contained chunks: each cleans up after itself, and an interrupted run
loses at most one chunk.
"""

from __future__ import annotations

import json
import re
import subprocess
import threading
from dataclasses import asdict, dataclass
from typing import Callable

Shell = Callable[[str, float], str]


class SamplingError(RuntimeError):
    pass


@dataclass(frozen=True)
class HostSample:
    t: float  # epoch seconds, by the sampled host's clock
    cpu_percent: float  # 100 - %idle, all processors
    mem_used_gb: float  # GiB


@dataclass(frozen=True)
class ContainerSample:
    t: float
    name: str
    cpu_percent: float  # of one core, as docker reports it
    mem_used_gb: float


def shell(prefix: list[str]) -> Shell:
    def run(script: str, timeout: float) -> str:
        try:
            done = subprocess.run([*prefix, script], capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SamplingError(f"{prefix[0]}: {exc}") from exc
        if done.returncode != 0:
            raise SamplingError(f"{' '.join(prefix)} exited {done.returncode}: {done.stderr.strip()[:300]}")
        return done.stdout

    return run


# LC_ALL=C keeps decimal points; -d -U gives ';' columns and epoch timestamps.
_SAR = (
    'export LC_ALL=C; d=$(mktemp -d) && trap \'rm -rf "$d"\' EXIT && '
    'sar -o "$d/sa" {interval} {count} >/dev/null && '
    'sadf -d -U "$d/sa" -- -u && sadf -d -U "$d/sa" -- -r'
)


def _rows(text: str):
    """Rows of ``sadf -d`` output as dicts. Reads the header line instead of
    trusting positions: sysstat adds columns between versions."""
    header: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#"):
            header = [h.strip() for h in line.lstrip("# ").split(";")]
        elif line and header and "LINUX-RESTART" not in line:
            yield dict(zip(header, line.split(";")))


def parse_sadf(text: str) -> list[HostSample]:
    cpu: dict[float, float] = {}
    mem: dict[float, float] = {}
    for row in _rows(text):
        t = float(row["timestamp"])
        if "%idle" in row and row.get("CPU", "-1") in ("-1", "all"):
            cpu[t] = round(100.0 - float(row["%idle"]), 2)
        elif "kbmemused" in row:
            mem[t] = float(row["kbmemused"]) / (1024 * 1024)
    return [HostSample(t, cpu[t], mem[t]) for t in sorted(cpu.keys() & mem.keys())]


_UNITS = {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "kib": 2**10, "mib": 2**20, "gib": 2**30, "tib": 2**40}


def _gib(text: str) -> float:
    match = re.fullmatch(r"\s*([\d.]+)\s*([A-Za-z]+)\s*", text)
    if not match or match[2].lower() not in _UNITS:
        raise SamplingError(f"unreadable size from docker stats: {text!r}")
    return float(match[1]) * _UNITS[match[2].lower()] / 2**30


def parse_docker_stats(text: str, t: float) -> list[ContainerSample]:
    out = []
    for line in filter(None, map(str.strip, text.splitlines())):
        row = json.loads(line)
        if row["CPUPerc"].startswith("--"):
            continue  # the container went away while docker was measuring it
        out.append(
            ContainerSample(t, row["Name"], float(row["CPUPerc"].rstrip("%")), _gib(row["MemUsage"].split("/")[0]))
        )
    return out


def sample_host(run: Shell, interval: int, count: int) -> list[HostSample]:
    samples = parse_sadf(run(_SAR.format(interval=int(interval), count=int(count)), interval * count + 60))
    if not samples:
        raise SamplingError("sar returned no samples (is sysstat installed on the measured host?)")
    return samples


def sample_containers(run: Shell) -> list[ContainerSample]:
    out = run("date +%s; docker stats --no-stream --format '{{json .}}'", 60)
    stamp, _, rest = out.partition("\n")
    return parse_docker_stats(rest, float(stamp))


_SPEC = r"""export LC_ALL=C
echo "hostname=$(hostname)"
echo "os=$(. /etc/os-release; echo "$PRETTY_NAME")"
echo "kernel=$(uname -r)"
echo "cpu_model=$(lscpu | sed -n 's/^Model name: *//p' | head -1)"
echo "cpu_threads=$(nproc)"
echo "mem_total_kb=$(sed -n 's/^MemTotal: *\([0-9]*\).*/\1/p' /proc/meminfo)"
echo "root_fs=$(df -PT / | awk 'NR==2 {print $2, $3 " KiB"}')"
echo "virtual=$(systemd-detect-virt || true)"
echo "proxmox=$(command -v pveversion >/dev/null && pveversion || true)"
echo "docker=$(command -v docker >/dev/null && docker --version || true)"
echo "sysstat=$(sar -V 2>&1 | head -1)"
echo "clock=$(date +%s)"
"""


def host_spec(run: Shell) -> dict[str, str]:
    lines = (line.partition("=") for line in run(_SPEC, 60).splitlines() if "=" in line)
    return {key: value.strip() for key, _, value in lines}


class Recorder(threading.Thread):
    """Samples in the background until stopped. The first error ends it and is
    re-raised by ``finish``, so a replicate cannot quietly lose its telemetry."""

    def __init__(self, host: Shell, docker: Shell | None, interval: int, chunk: int = 6) -> None:
        super().__init__(name="track-a-sampler", daemon=True)
        self._host, self._docker, self._interval, self._chunk = host, docker, interval, chunk
        self._halt = threading.Event()
        self._error: Exception | None = None
        self.host_samples: list[HostSample] = []
        self.container_samples: list[ContainerSample] = []

    def run(self) -> None:
        try:
            while not self._halt.is_set():
                if self._docker is not None:
                    self.container_samples += sample_containers(self._docker)
                self.host_samples += sample_host(self._host, self._interval, self._chunk)
        except Exception as exc:  # noqa: BLE001 -- surfaced by finish()
            self._error = exc

    def finish(self) -> tuple[list[dict], list[dict]]:
        self._halt.set()
        self.join()
        if self._error is not None:
            raise SamplingError(f"utilisation sampling failed: {self._error}")
        return [asdict(s) for s in self.host_samples], [asdict(s) for s in self.container_samples]
