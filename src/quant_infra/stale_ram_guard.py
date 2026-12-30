"""Read-Only Stale-RAM Process & Config-TTL Operations Guard.

Detects operational drift when on-disk Python source files are newer than
long-running background daemon processes still executing stale bytecode in RAM,
and tracks fail-closed directive TTL expiration with downstream service impact.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence


@dataclass(frozen=True)
class ManagedServiceSpec:
    service_name: str
    watched_files: tuple[str, ...]


def evaluate_runtime_drift(
    specs: Sequence[ManagedServiceSpec],
    running_processes: Dict[str, float],
    file_mtimes_epoch: Dict[str, float],
    *,
    now_epoch: float,
    directive_expires_at_epoch: Optional[float] = None,
    directive_dependents: Sequence[str] = (),
    grace_seconds: float = 30.0,
    expiring_soon_seconds: float = 900.0,
) -> Dict[str, object]:
    """Evaluates process freshness vs disk mtimes and directive TTL (100% read-only)."""
    results: List[Dict[str, object]] = []
    stale_count = 0
    missing_count = 0

    for spec in specs:
        started = running_processes.get(spec.service_name)
        if started is None:
            missing_count += 1
            results.append({"service_name": spec.service_name, "status": "PROCESS_MISSING"})
            continue

        newest_file = None
        newest_mtime = 0.0
        for f in spec.watched_files:
            mt = file_mtimes_epoch.get(f, 0.0)
            if mt > newest_mtime:
                newest_mtime = mt
                newest_file = f

        if newest_mtime > started + grace_seconds:
            stale_count += 1
            results.append(
                {
                    "service_name": spec.service_name,
                    "status": "STALE_RAM_PROCESS",
                    "newest_file": newest_file,
                    "stale_age_seconds": round(newest_mtime - started, 1),
                }
            )
        else:
            results.append({"service_name": spec.service_name, "status": "FRESH_OK"})

    if directive_expires_at_epoch is None:
        directive_status = "MISSING"
        rem_sec = None
    else:
        rem_sec = round(directive_expires_at_epoch - now_epoch, 1)
        if rem_sec <= 0.0:
            directive_status = "EXPIRED"
        elif rem_sec <= expiring_soon_seconds:
            directive_status = "EXPIRING_SOON"
        else:
            directive_status = "OK"

    overall = "OK"
    if missing_count > 0 or stale_count > 0 or directive_status in ("EXPIRED", "MISSING"):
        overall = "DEGRADED"
    elif directive_status == "EXPIRING_SOON":
        overall = "WARN"

    return {
        "overall_status": overall,
        "read_only_monitoring_only": True,
        "process_kill_enabled": False,
        "stale_ram_count": stale_count,
        "process_missing_count": missing_count,
        "services": results,
        "directive_ttl": {
            "status": directive_status,
            "seconds_remaining": rem_sec,
            "affected_services": list(directive_dependents),
        },
    }
