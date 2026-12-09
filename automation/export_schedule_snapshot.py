"""Publish Windows Scheduled Task state for the Schedule Monitor page.

Run this ON the operator workstation that owns the scheduled jobs. The web
application cannot query that machine's scheduler, so this writes what the
scheduler reports and the page reads the file.

    python automation/export_schedule_snapshot.py            # write snapshot
    python automation/export_schedule_snapshot.py --print     # show, write nothing

Read-only with respect to the scheduler: it queries and never registers,
enables, disables or starts anything.

What it deliberately does NOT do
--------------------------------
It does not decide whether a job is healthy. It records `state`, `last_run`,
`next_run` and `last_result` as reported, and `department_eod.schedules`
classifies them. Keeping the judgement in one place means the page and this
exporter cannot disagree about what "running" means - and the judgement is
the part that matters, because a registered task is not a running task.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

#: Jobs belonging to this platform. Everything else on the machine (Windows
#: housekeeping, browser updaters) is not ours to report on.
PATTERN = re.compile(
    r"team\s*1[89]|team\s*2[0-3]|utharsika|thuwaraga|renuha|jubista|jasmini"
    r"|eod|queue|publish|escalat|^dm[_ ]|digital.?marketing|ebay|amazon",
    re.I)

PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
Get-ScheduledTask | ForEach-Object {
  $i = $_ | Get-ScheduledTaskInfo
  [pscustomobject]@{
    name        = $_.TaskName
    path        = $_.TaskPath
    state       = [string]$_.State
    last_run    = if ($i.LastRunTime) { $i.LastRunTime.ToString('o') } else { '' }
    next_run    = if ($i.NextRunTime) { $i.NextRunTime.ToString('o') } else { '' }
    last_result = $i.LastTaskResult
  }
} | ConvertTo-Json -Depth 3 -Compress
"""


def group_of(name: str) -> str:
    """Which team or department a job belongs to, by its own name."""
    lowered = name.lower()
    for needle, key in (
        ("team18", "team18"), ("team19", "team19"), ("team20", "team20"),
        ("team22", "team22"), ("team23", "team23"),
        ("utharsika", "team18"), ("thuwaraga", "team19"),
        ("renuha", "team20"), ("jubista", "team22"), ("jasmini", "team23"),
        ("dm_", "dm"), ("digital", "dm"), ("_dm", "dm"),
        ("ebay", "ebay"), ("amazon", "ah"),
    ):
        if needle in lowered:
            return key
    return ""


def query() -> list:
    """Ask the scheduler. Returns [] rather than raising."""
    for shell in ("powershell", "pwsh"):
        try:
            done = subprocess.run(
                [shell, "-NoProfile", "-NonInteractive", "-Command", PS],
                capture_output=True, text=True, timeout=180)
        except Exception:                              # noqa: BLE001
            continue
        out = (done.stdout or "").strip()
        if not out:
            continue
        try:
            data = json.loads(out)
        except Exception:                              # noqa: BLE001
            continue
        return data if isinstance(data, list) else [data]
    return []


def collect() -> dict:
    rows = []
    for row in query():
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "")
        if not PATTERN.search(name):
            continue
        rows.append({
            "name": name,
            "group": group_of(name),
            "state": str(row.get("state") or ""),
            "last_run": str(row.get("last_run") or ""),
            "next_run": str(row.get("next_run") or ""),
            "last_result": row.get("last_result"),
        })
    rows.sort(key=lambda r: r["name"].lower())
    return {
        "taken_at": datetime.now(timezone.utc).isoformat(),
        # The machine name matters: it is the single point of failure for
        # every one of these jobs, and the page says so.
        "host": socket.gethostname(),
        "jobs": rows,
    }


def target() -> Path:
    override = os.environ.get("DEPARTMENT_EOD_SCHEDULE_SNAPSHOT")
    if override:
        return Path(override)
    return Path.home() / ".eod_cache" / "department_eod" / "schedules.json"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--print", action="store_true", dest="show",
                    help="print the snapshot and write nothing")
    ap.add_argument("--out", help="write somewhere other than the default")
    args = ap.parse_args(argv)

    snapshot = collect()
    if not snapshot["jobs"]:
        print("No matching scheduled tasks were found. Nothing written: an "
              "empty snapshot would read as 'no jobs exist', which is not "
              "the same as 'the query returned nothing'.", file=sys.stderr)
        return 3

    if args.show:
        print(json.dumps(snapshot, indent=2))
        return 0

    path = Path(args.out) if args.out else target()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    tmp.replace(path)
    print(f"{len(snapshot['jobs'])} jobs written to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
