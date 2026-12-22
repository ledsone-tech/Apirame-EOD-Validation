"""AST-parse the ebay-dashboard Django models into models.json.

Read-only. Never imports the target code: it is parsed with ast only.

Usage:  python -I parse_models.py <backend_dir> <out_json>
"""

from __future__ import annotations

import ast
import json
import pathlib
import sys

FIELD_PREFIX = "models."


def lit(node):
    """Best-effort literal for a keyword value; otherwise the source-ish text."""
    try:
        return ast.literal_eval(node)
    except Exception:
        if isinstance(node, ast.Attribute):
            parts = []
            cur = node
            while isinstance(cur, ast.Attribute):
                parts.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name):
                parts.append(cur.id)
            return ".".join(reversed(parts))
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Call):
            f = node.func
            name = getattr(f, "attr", getattr(f, "id", "call"))
            return f"{name}(...)"
        return "<expr>"


def field_info(name: str, call: ast.Call) -> dict | None:
    f = call.func
    if isinstance(f, ast.Attribute):
        ftype = f.attr
        owner = getattr(f.value, "id", getattr(f.value, "attr", ""))
    elif isinstance(f, ast.Name):
        ftype = f.id
        owner = ""
    else:
        return None
    if ftype.endswith("Field") or ftype in {
        "ForeignKey",
        "OneToOneField",
        "ManyToManyField",
    }:
        pass
    else:
        return None

    info = {
        "name": name,
        "field": ftype,
        "owner": owner,
        "to": None,
        "on_delete": None,
        "related_name": None,
        "null": False,
        "blank": False,
        "default": "<none>",
        "unique": False,
        "db_index": False,
        "primary_key": False,
        "max_length": None,
        "max_digits": None,
        "decimal_places": None,
        "auto_now": False,
        "auto_now_add": False,
        "db_column": None,
        "choices": None,
        "help_text": None,
    }

    if ftype in {"ForeignKey", "OneToOneField", "ManyToManyField"} and call.args:
        info["to"] = lit(call.args[0])
    if ftype in {"ForeignKey", "OneToOneField"} and len(call.args) > 1:
        info["on_delete"] = lit(call.args[1])

    for kw in call.keywords:
        if kw.arg is None:
            continue
        v = lit(kw.value)
        if kw.arg in info:
            info[kw.arg] = v
        elif kw.arg == "to":
            info["to"] = v
        elif kw.arg == "choices":
            info["choices"] = v
    if isinstance(info.get("choices"), (list, tuple)):
        vals = []
        for c in info["choices"]:
            if isinstance(c, (list, tuple)) and c:
                vals.append(str(c[0]))
        info["choices"] = vals or None
    elif info.get("choices") is not None:
        info["choices"] = [str(info["choices"])]
    if isinstance(info.get("help_text"), str):
        info["help_text"] = " ".join(info["help_text"].split())[:300]
    return info


def meta_info(cls: ast.ClassDef) -> dict:
    out = {
        "db_table": None,
        "abstract": False,
        "managed": True,
        "unique_together": None,
        "ordering": None,
        "constraints": [],
        "indexes": [],
        "verbose_name": None,
    }
    for node in cls.body:
        if isinstance(node, ast.ClassDef) and node.name == "Meta":
            for st in node.body:
                if not isinstance(st, ast.Assign) or not st.targets:
                    continue
                tgt = st.targets[0]
                key = getattr(tgt, "id", None)
                if key is None:
                    continue
                if key in {"db_table", "verbose_name"}:
                    out[key] = lit(st.value)
                elif key in {"abstract", "managed"}:
                    out[key] = bool(lit(st.value))
                elif key in {"unique_together", "ordering"}:
                    out[key] = lit(st.value)
                elif key in {"constraints", "indexes"}:
                    items = []
                    if isinstance(st.value, (ast.List, ast.Tuple)):
                        for el in st.value.elts:
                            if isinstance(el, ast.Call):
                                kind = getattr(
                                    el.func, "attr", getattr(el.func, "id", "?")
                                )
                                kws = {
                                    k.arg: lit(k.value)
                                    for k in el.keywords
                                    if k.arg
                                }
                                items.append({"kind": kind, "args": kws})
                    out[key] = items
    return out


def parse_file(path: pathlib.Path, app: str) -> list[dict]:
    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    models = []
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        bases = [lit(b) for b in node.bases]
        base_names = [str(b) for b in bases]
        looks_model = any(
            "Model" in b or "AbstractUser" in b or "AbstractBaseUser" in b
            for b in base_names
        )
        if not looks_model:
            continue
        doc = ast.get_docstring(node) or ""
        meta = meta_info(node)
        fields = []
        for st in node.body:
            if isinstance(st, ast.Assign) and isinstance(st.value, ast.Call):
                for tgt in st.targets:
                    nm = getattr(tgt, "id", None)
                    if nm:
                        fi = field_info(nm, st.value)
                        if fi:
                            fields.append(fi)
        models.append(
            {
                "app": app,
                "module": str(path.name),
                "source_path": str(path),
                "class": node.name,
                "bases": base_names,
                "doc": " ".join(doc.strip().splitlines()[0:1]).strip(),
                "doc_full": doc.strip(),
                "lineno": node.lineno,
                "meta": meta,
                "fields": fields,
            }
        )
    return models


def main() -> int:
    backend = pathlib.Path(sys.argv[1])
    out = pathlib.Path(sys.argv[2])
    rows = []
    for p in sorted((backend / "apps").rglob("*models*.py")):
        if "/tests/" in p.as_posix() or p.name.startswith("test_"):
            continue
        if "migrations" in p.parts:
            continue
        app = p.parent.name if p.parent.name != "apps" else "root"
        rows.extend(parse_file(p, app))
    out.write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    concrete = [r for r in rows if not r["meta"]["abstract"]]
    print(f"models={len(rows)} concrete={len(concrete)}")
    print(f"with_db_table={sum(1 for r in concrete if r['meta']['db_table'])}")
    print(f"fields={sum(len(r['fields']) for r in concrete)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
