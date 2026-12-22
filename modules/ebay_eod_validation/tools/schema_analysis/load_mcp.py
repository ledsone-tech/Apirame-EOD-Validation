"""Extract the json_agg payload out of an auto-saved MCP execute_sql result file.

The MCP saves the whole tool result as JSON when it is too large to return inline:

    {"success":true,"data":{"statements":[{"rows":[{"data":"<json string>"}],...}],...}}

This reads 100% of that file and writes the decoded array as plain JSON.

Usage: python -I load_mcp.py <saved_result.txt> <out.json>
"""

from __future__ import annotations

import json
import pathlib
import sys


def extract(path: pathlib.Path):
    raw = path.read_text(encoding="utf-8", errors="replace")
    obj = json.loads(raw)
    payload = None

    def walk(node):
        nonlocal payload
        if isinstance(node, dict):
            for k, v in node.items():
                if k == "sql":
                    continue
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
        elif isinstance(node, str):
            s = node.lstrip()
            if s.startswith("[{") and len(s) > 200:
                payload = node

    walk(obj)
    if payload is None:
        raise SystemExit("no json_agg payload found in " + str(path))
    return json.loads(payload)


def main() -> int:
    src = pathlib.Path(sys.argv[1])
    out = pathlib.Path(sys.argv[2])
    rows = extract(src)
    out.write_text(json.dumps(rows), encoding="utf-8")
    print(f"rows={len(rows)} -> {out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
