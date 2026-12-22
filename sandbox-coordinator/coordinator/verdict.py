"""Scoring.

Deliberately conservative: an air-gapped detonation cannot prove a sample is
harmless, only that it did nothing observable in the time allowed. So the
absence of behaviour never yields "clean" on its own -- it yields "unknown".
"""

from __future__ import annotations

from .pcapparse import NetFacts

WELL_KNOWN = {80, 443, 53, 8080, 8443}


def assess(
    static: dict,
    net: NetFacts,
    ran: bool,
    extra_score: int = 0,
    extra_mitre: tuple[str, ...] = (),
    extra_reasons: tuple[str, ...] = (),
) -> dict:
    """Score one detonation.

    ``extra_*`` carry findings from an analyser that is not the binary static
    check -- today the PowerShell peeler, whose techniques are established
    before the VM ever boots. They fold in here rather than being scored
    separately so one command produces one verdict, not two.
    """
    score = extra_score
    mitre: list[str] = list(extra_mitre)
    reasons: list[str] = list(extra_reasons)

    if static.get("eicar"):
        return {
            "verdict": "malicious",
            "score": 100,
            "family": "EICAR-Test-File",
            "mitre": [],
            "summary": "EICAR anti-malware test file. Not real malware: "
            "scanners agree to flag it so that detection can be tested.",
        }

    if static.get("packed"):
        score += 15
        mitre.append("T1027")
        reasons.append("high-entropy sections suggest packing or encryption")

    if net.dns_queries:
        score += 20
        mitre.append("T1071.004")
        reasons.append(f"resolved {net.dns_queries} domain(s)")

    if net.http_requests:
        score += 25
        mitre.append("T1071.001")
        reasons.append(f"issued {net.http_requests} HTTP request(s)")

    if net.sni:
        score += 20
        mitre.append("T1573")
        reasons.append(f"opened TLS to {len(net.sni)} host(s)")

    odd_ports = sorted({p for p in net.ports if p not in WELL_KNOWN})
    if odd_ports:
        score += 20
        mitre.append("T1571")
        reasons.append(
            "contacted non-standard port(s): "
            + ", ".join(str(p) for p in odd_ports[:6])
        )

    distinct_ips = len(set(net.ips))
    if distinct_ips >= 10:
        score += 15
        mitre.append("T1046")
        reasons.append(f"touched {distinct_ips} distinct hosts (scan-like)")
    elif net.syn_attempts:
        score += 10
        reasons.append(f"{net.syn_attempts} outbound connection attempt(s)")

    score = max(0, min(100, score))

    if score >= 60:
        verdict = "malicious"
    elif score >= 25:
        verdict = "suspicious"
    elif not ran:
        verdict = "unknown"
    elif net.packets == 0:
        # Ran, but silent. Could be benign, could be sandbox-aware.
        verdict = "unknown"
        reasons.append(
            "no observable behaviour in the detonation window -- may be benign, "
            "may be sandbox-aware or waiting on a live network"
        )
    else:
        verdict = "unknown"

    if not ran:
        # What the file itself shows still stands, but silence means nothing.
        reasons.insert(0, "the sample did not run in the VM, so only the file itself was examined")
    summary = "; ".join(reasons) if reasons else "The sample ran and did nothing the sandbox flags."
    return {
        "verdict": verdict,
        "score": score,
        "family": None,
        "mitre": sorted(set(mitre)),
        "summary": summary,
    }
