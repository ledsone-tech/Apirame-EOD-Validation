"""Record which commit is being deployed, because Vercel will not.

The gap this closes
-------------------
`vercel deploy` from the CLI uploads a directory, not a Git ref. The
deployment therefore records no commit, and the Phase 0 audit made that
finding number one: without it, rollback and incident review have nothing to
anchor on, and "the deployed commit" is a claim nobody can check. The brief
says plainly not to assume the reported deployed commit still matches the
deployment.

So the stamp is written into the bundle at deploy time and shown on the page.
It states what was true when the upload was made, which is the only honest
version of this fact available from a CLI deploy.

It deliberately records a dirty tree. A deployment built from uncommitted
edits cannot be reproduced from its commit, and saying so is the difference
between a provenance record and a decoration.

    python automation/stamp_build.py            # write build_stamp.json
    python automation/stamp_build.py --print     # show it, write nothing

The file is git-ignored: it describes one upload, not the source.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "build_stamp.json"


def git(*args) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                              text=True, timeout=60)
    except Exception:                                  # noqa: BLE001
        return ""
    return (done.stdout or "").strip() if done.returncode == 0 else ""


def collect() -> dict:
    dirty = git("status", "--porcelain")
    commit = git("rev-parse", "HEAD")
    return {
        "commit": commit,
        "short": commit[:7],
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "subject": git("log", "-1", "--pretty=%s"),
        "committed_at": git("log", "-1", "--pretty=%cI"),
        "stamped_at": datetime.now(timezone.utc).isoformat(),
        # Uncommitted edits mean the deployment cannot be reproduced from
        # its commit. Recording it is the whole value of the stamp.
        "clean": not bool(dirty),
        "uncommitted_files": len([l for l in dirty.splitlines() if l.strip()]),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--print", action="store_true", dest="show")
    args = ap.parse_args(argv)

    stamp = collect()
    if not stamp["commit"]:
        print("Not a git checkout, or git is unavailable: refusing to write a "
              "stamp that would claim a provenance it does not have.",
              file=sys.stderr)
        return 2

    if args.show:
        print(json.dumps(stamp, indent=2))
        return 0

    TARGET.write_text(json.dumps(stamp, indent=2) + "\n", encoding="utf-8")
    state = "clean" if stamp["clean"] else \
        f"DIRTY ({stamp['uncommitted_files']} uncommitted files)"
    print(f"{stamp['short']} on {stamp['branch']} - {state}")
    if not stamp["clean"]:
        print("This deployment will NOT be reproducible from its commit.",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
