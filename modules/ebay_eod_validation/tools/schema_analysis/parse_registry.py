"""Extract DatasetSpec(...) entries from apps/ingestion/registry.py into datasets.json.

Read-only: the module is parsed with ast, never imported.

Usage: python -I parse_registry.py <registry.py> <out_json>
"""

from __future__ import annotations

import ast
import json
import pathlib
import sys

WANT = (
    "key",
    "name",
    "dataset_type",
    "source_tables",
    "grain",
    "sync_strategy",
    "refresh_mode",
    "refresh_interval",
    "retention",
    "kind",
    "source_key",
    "cadence",
    "model",
    "depends_on",
    "date_field",
)


def flat(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return f"{flat(node.value)}.{node.attr}"
        if isinstance(node, ast.Call):
            return f"{flat(node.func)}(...)"
        if isinstance(node, (ast.Tuple, ast.List)):
            return [flat(e) for e in node.elts]
        if isinstance(node, ast.JoinedStr):
            return "".join(
                v.value if isinstance(v, ast.Constant) else "{..}" for v in node.values
            )
        return "<expr>"


def main() -> int:
    src = pathlib.Path(sys.argv[1])
    out = pathlib.Path(sys.argv[2])
    tree = ast.parse(src.read_text(encoding="utf-8", errors="replace"))
    rows = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fname = flat(node.func)
        if not str(fname).endswith("DatasetSpec"):
            continue
        row = {"lineno": node.lineno}
        for kw in node.keywords:
            if kw.arg in WANT:
                row[kw.arg] = flat(kw.value)
        rows.append(row)
    out.write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    print(f"datasets={len(rows)}")
    srcs = sorted({str(r.get("source_key", "ledsone")) for r in rows})
    print("source_keys=" + ", ".join(srcs))
    kinds = {}
    for r in rows:
        kinds[str(r.get("kind"))] = kinds.get(str(r.get("kind")), 0) + 1
    print("kinds=" + json.dumps(kinds))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
