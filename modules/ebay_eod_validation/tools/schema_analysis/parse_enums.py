"""Collect every Django TextChoices / IntegerChoices class in the backend into enums.json.

Lets the schema analysis print the real stored values of a `choices` column instead of the
unresolved `SomeEnum.choices` token.

Usage: python -I parse_enums.py <backend_dir> <out_json>
"""

from __future__ import annotations

import ast
import json
import pathlib
import sys


def main() -> int:
    backend = pathlib.Path(sys.argv[1])
    out = pathlib.Path(sys.argv[2])
    enums: dict[str, list[str]] = {}
    for path in sorted((backend / "apps").rglob("*.py")):
        if "migrations" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            bases = []
            for b in node.bases:
                if isinstance(b, ast.Attribute):
                    bases.append(b.attr)
                elif isinstance(b, ast.Name):
                    bases.append(b.id)
            if not any(b in ("TextChoices", "IntegerChoices", "Choices") for b in bases):
                continue
            vals = []
            for st in node.body:
                if not isinstance(st, ast.Assign) or not st.targets:
                    continue
                name = getattr(st.targets[0], "id", None)
                if not name or not name.isupper():
                    continue
                try:
                    v = ast.literal_eval(st.value)
                except Exception:
                    continue
                if isinstance(v, (list, tuple)) and v:
                    vals.append(str(v[0]))
                elif isinstance(v, (str, int)):
                    vals.append(str(v))
            if vals and node.name not in enums:
                enums[node.name] = vals
    out.write_text(json.dumps(enums, indent=1), encoding="utf-8")
    print(f"enums={len(enums)} values={sum(len(v) for v in enums.values())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
