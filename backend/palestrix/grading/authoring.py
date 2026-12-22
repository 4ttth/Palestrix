"""From two captures to a rubric (roadmap M7). Pure functions, no I/O.

An authoring session captures the VM "unsolved" (manifest M0, audit mark) and
"solved" (manifest M1, the commands run since the mark). Everything the solve
introduced becomes a *candidate*: a file added, changed or deleted, or a
command the teacher ran. The teacher ticks candidates and weights them; the
ticked ones become rubric items the existing grader understands (file items)
or the new command check (decision D4).
"""

from __future__ import annotations

import hashlib
import posixpath
import shlex

from .noise import is_noise

SHELLS = {"bash", "sh", "dash", "zsh", "-bash", "-sh", "su", "sudo-shell", "login"}
# Our own guest tooling never becomes a rubric item.
OWN_TOOLS = {"palestrix-manifest", "palestrix-seal", "ausearch", "auditctl"}


# What Debian runs by itself when someone logs in or out, taken from a real
# session. Every student triggers these, so as rubric items they would be free
# points. Compared as whole commands: `id -u` is noise, `id alice` is not.
LOGIN_COMMANDS = {
    ("id", "-u"),
    ("locale",),
    ("dircolors", "-b"),
    ("uname", "-snrvm"),
    ("lesspipe",),
    ("basename", "/usr/bin/lesspipe"),
    ("dirname", "/usr/bin/lesspipe"),
    ("clear_console", "-q"),
}


def _login_noise(argv: list[str]) -> bool:
    if argv[0].startswith(("/lib/systemd/", "/usr/lib/systemd/")) or "/etc/update-motd.d" in argv:
        return True
    return (_program(argv), *argv[1:]) in LOGIN_COMMANDS


# -- manifests -----------------------------------------------------------------


def parse_manifest(text: str) -> dict[str, list]:
    """``sha256  size  path`` lines (palestrix-manifest) -> {path: [sha256, size]}.
    Malformed lines are skipped; the path may itself contain spaces."""
    out: dict[str, list] = {}
    for line in text.splitlines():
        parts = line.split("  ", 2)
        if len(parts) != 3 or len(parts[0]) != 64:
            continue
        sha, size, path = parts
        try:
            out[path] = [sha, int(size)]
        except ValueError:
            continue
    return out


def diff_manifests(m0: dict[str, list], m1: dict[str, list]) -> list[dict]:
    """Rows for every path added, changed or deleted between the captures,
    sorted by path."""
    rows = []
    for path in sorted(set(m0) | set(m1)):
        before, after = m0.get(path), m1.get(path)
        if before == after:
            continue
        if before is None:
            change = "added"
        elif after is None:
            change = "deleted"
        else:
            change = "changed"
        rows.append(
            {
                "kind": "file",
                "change": change,
                "path": path,
                "sha256": after[0] if after else None,
                "size": after[1] if after else before[1],
            }
        )
    return rows


def filter_noise(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r.get("kind") != "file" or not is_noise(r["path"])]


# -- commands ------------------------------------------------------------------


def _program(argv: list[str]) -> str:
    return posixpath.basename(argv[0]) if argv else ""


def command_candidates(events: list[dict]) -> list[dict]:
    """One candidate per distinct argv, in order of first use. The shell itself,
    PalestrIX's own guest tools and what a login runs by itself are dropped."""
    seen: set[tuple] = set()
    out = []
    for e in events:
        argv = [a for a in e.get("argv") or [] if a is not None]
        prog = _program(argv)
        if not argv or prog in SHELLS or prog in OWN_TOOLS or _login_noise(argv):
            continue
        key = tuple(argv)
        if key in seen:
            continue
        seen.add(key)
        out.append({"kind": "command", "argv": argv, "first_serial": e.get("serial")})
    return out


def command_matches(expected: dict, observed_argv: list[str]) -> bool:
    """Decision D4. ``expected = {"argv": [...], "match": "subset"|"exact"}``.

    The program basename must match (``/usr/bin/ping`` == ``ping``). In subset
    mode every remaining expected token must appear in the observed argv, in
    order, other tokens allowed in between (``ping -c1 10.0.0.1`` satisfies
    ``ping 10.0.0.1``). Exact mode compares the whole argv after the basename."""
    want = list(expected.get("argv") or [])
    if not want or not observed_argv:
        return False
    if _program(want) != _program(observed_argv):
        return False
    if expected.get("match") == "exact":
        return want[1:] == list(observed_argv[1:])
    rest = iter(observed_argv[1:])
    return all(any(tok == seen for seen in rest) for tok in want[1:])


# -- candidates -> rubric ------------------------------------------------------


def candidate_id(row: dict) -> str:
    """Stable across re-fetches, so the UI's ticks survive a reload."""
    if row.get("kind") == "command":
        basis = "command\0" + "\0".join(row["argv"])
    else:
        basis = f"file\0{row['change']}\0{row['path']}"
    return hashlib.sha256(basis.encode()).hexdigest()[:16]


def with_ids(rows: list[dict]) -> list[dict]:
    return [{**r, "id": candidate_id(r)} for r in rows]


def command_title(argv: list[str]) -> str:
    return f"Ran `{shlex.join(argv)}`"


def candidates_to_rubric(candidates: list[dict], weights: dict[str, int]) -> tuple[list[dict], int]:
    """Ticked candidates (``weights`` maps candidate id -> percent, > 0) to
    RubricItem specs ``{key, title, detail, weight_percent, checks}`` and the
    target they total (decision D3). File items use today's diff check, so the
    existing grader scores them unchanged; command items use the D4 check."""
    from . import classify_path

    by_id = {c["id"]: c for c in candidates}
    specs: list[dict] = []
    used_keys: set[str] = set()
    for cid, weight in weights.items():
        row = by_id.get(cid)
        if row is None or not weight:
            continue
        if row["kind"] == "command":
            key = f"cmd-{cid[:8]}"
            title = command_title(row["argv"])
            checks = {"command": {"argv": list(row["argv"]), "match": row.get("match", "subset")}}
            detail = "Checked against the commands run in your lab."
        else:
            key, title = classify_path(row["path"])
            if row["change"] == "deleted":
                title = f"Removed {row['path']}"
            checks = {
                "files": [
                    {"path": row["path"], "sha256": row["sha256"], "present": row["change"] != "deleted"}
                ]
            }
            detail = ""
        base, n = key[:60], 2
        while key in used_keys:
            key = f"{base}-{n}"
            n += 1
        used_keys.add(key)
        specs.append({"key": key, "title": title, "detail": detail, "weight_percent": int(weight), "checks": checks})
    return specs, sum(s["weight_percent"] for s in specs)
