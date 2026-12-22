"""Summarise a stored snapshot. Reads the snapshot file only - no network."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def main(path: str) -> int:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    tasks = data["tasks"]
    print("workday      :", data["workday"], "| checkpoint:", data["checkpoint"])
    print("captured at  :", data["captured_at_colombo"])
    print("tasks        :", len(tasks), "| update logs:", data["update_log_count"])

    def show(title, counter, total=None):
        print("\n--- %s ---" % title)
        for key, n in counter.most_common():
            print("  %-28s %3d" % (key if key not in (None, "") else "(blank)", n))

    show("task_type", Counter(t.get("task_type") for t in tasks))
    show("state", Counter(t.get("state") for t in tasks))
    show("deadline_outcome", Counter(t.get("deadline_outcome") for t in tasks))
    show("verification_outcome", Counter(t.get("verification_outcome") for t in tasks))
    show("assignment_source", Counter(t.get("assignment_source") for t in tasks))

    print("\n--- per employee ---")
    by = defaultdict(list)
    for t in tasks:
        by[(t.get("assignee_id"), t.get("assignee_name"))].append(t)
    print("  %-22s %5s %5s %5s %5s %6s %7s" % ("employee", "all", "opt", "new", "man", "done", "verif"))
    for (uid, name), owned in sorted(by.items(), key=lambda kv: -len(kv[1])):
        types = Counter(t.get("task_type") for t in owned)
        done = sum(1 for t in owned if t.get("state") in ("WORK_SUBMITTED", "COMPLETED", "LISTED"))
        ver = sum(1 for t in owned if t.get("verification_outcome") == "CHANGE_DETECTED")
        print("  %-22s %5d %5d %5d %5d %6d %7d" % (
            (name or "(unnamed)")[:22], len(owned),
            types.get("OPTIMIZATION", 0), types.get("NEW_LISTING", 0), types.get("MANUAL", 0),
            done, ver))

    carried = sum(1 for t in tasks if t.get("carry_count"))
    print("\ncarried over :", carried, "of", len(tasks))
    with_instr = sum(1 for t in tasks if (t.get("instruction") or "").strip())
    print("with instruction:", with_instr)
    print("\nEOD submissions in this snapshot:", data["eod_submissions"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
