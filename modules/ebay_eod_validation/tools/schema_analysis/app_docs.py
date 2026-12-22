"""First docstring line per Django app, for the schema analysis's app-purpose column.

Usage: python -I app_docs.py <backend_dir> <out_json>
"""

from __future__ import annotations

import ast
import json
import pathlib
import sys


def first_line(path: pathlib.Path) -> str:
    try:
        doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8", errors="replace")))
    except Exception:
        return ""
    if not doc:
        return ""
    return " ".join(doc.strip().splitlines()[:1]).strip()


def main() -> int:
    backend = pathlib.Path(sys.argv[1])
    out = pathlib.Path(sys.argv[2])
    rows: dict[str, dict] = {}
    for app_dir in sorted((backend / "apps").iterdir()):
        if not app_dir.is_dir():
            continue
        app = app_dir.name
        doc = ""
        for cand in ("models.py", "apps.py", "__init__.py"):
            doc = first_line(app_dir / cand) if (app_dir / cand).exists() else ""
            if doc:
                break
        mig_dir = app_dir / "migrations"
        migs = (
            sorted(p.name for p in mig_dir.glob("0*.py")) if mig_dir.exists() else []
        )
        rows[app] = {
            "doc": doc,
            "migrations": len(migs),
            "latest_migration": migs[-1] if migs else None,
            "has_api": (app_dir / "api").exists() or (app_dir / "api.py").exists(),
        }
    out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    for k, v in rows.items():
        print(f"{k:20} migs={v['migrations']:<3} api={v['has_api']!s:5} {v['doc'][:90]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
