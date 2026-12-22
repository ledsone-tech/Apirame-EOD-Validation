"""Read ONE task's View payload and print its SHAPE only - keys, types, sizes.

Used to map fields against reality instead of guessing. Prints no listing content,
no free text and no credentials.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .api_client import DashboardClient, load_credentials

ROOT = Path(__file__).resolve().parent.parent


def shape(value, depth=0, max_depth=3):
    pad = "  " * depth
    if isinstance(value, dict):
        if depth >= max_depth:
            return "{...%d keys}" % len(value)
        out = []
        for k, v in value.items():
            out.append("%s  %s: %s" % (pad, k, shape(v, depth + 1, max_depth)))
        return "{\n" + "\n".join(out) + "\n" + pad + "}"
    if isinstance(value, list):
        if not value:
            return "[] (empty)"
        return "[%d items] first=%s" % (len(value), shape(value[0], depth + 1, max_depth))
    if isinstance(value, str):
        return "str(len=%d)" % len(value)
    if value is None:
        return "null"
    return "%s(%r)" % (type(value).__name__, value)


def main() -> int:
    task_id = int(sys.argv[1])
    client = DashboardClient()
    me = client.login(load_credentials())
    print("role:", me.get("role"))
    payload = client.task_detail(task_id)
    client.logout()

    print("\nTOP-LEVEL KEYS:", list(payload))
    for key in payload:
        print("\n=== %s ===" % key)
        print(shape(payload[key], max_depth=2 if key == "task" else 3))

    out = ROOT / "snapshots" / ("_probe_task_%d.json" % task_id)
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print("\nfull payload saved to", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
