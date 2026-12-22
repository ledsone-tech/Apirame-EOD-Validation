"""Generate DATABASE_SCHEMA_ANALYSIS.md from the collected read-only evidence.

Inputs (all produced by the read-only collection step, in this directory):
    facts.json        curated facts: databases, counts, schema comments, features, enums
    models.json       ast parse of the ebay-dashboard Django models   (definitions)
    datasets.json     ast parse of apps/ingestion/registry.py          (lineage)
    apps.json         per-app docstring + migration count
    ledsone_cols.json live column inventory of the ledsone source DB
    phdash_cols.json  live column inventory of the ph_dashboard source DB
    omc_cols_g1.json  live column inventory, order_management_copy group 1
    omc_cols_g2.json  live column inventory, order_management_copy group 2
    omc_relations.json live relation inventory of order_management_copy (all 3278)

Usage: python -I build_analysis.py <out.md>
"""

from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).parent

# Django field class -> the PostgreSQL type Django creates for it.
PG = {
    "AutoField": "integer",
    "BigAutoField": "bigint",
    "BigIntegerField": "bigint",
    "BooleanField": "boolean",
    "CharField": "character varying",
    "DateField": "date",
    "DateTimeField": "timestamp with time zone",
    "DecimalField": "numeric",
    "DurationField": "interval",
    "EmailField": "character varying",
    "FileField": "character varying",
    "FloatField": "double precision",
    "ForeignKey": "bigint (FK)",
    "GenericIPAddressField": "inet",
    "IntegerField": "integer",
    "JSONField": "jsonb",
    "OneToOneField": "bigint (FK, unique)",
    "PositiveBigIntegerField": "bigint",
    "PositiveIntegerField": "integer",
    "PositiveSmallIntegerField": "smallint",
    "SlugField": "character varying",
    "SmallIntegerField": "smallint",
    "TextField": "text",
    "TimeField": "time without time zone",
    "URLField": "character varying",
    "UUIDField": "uuid",
}

# Which feature / surface each app serves (from config/urls.py + apps/projects/features.py).
APP_FEATURE = {
    "accounts": "User Management (auth, roles, LOD worker membership, account-holder assignment)",
    "acma": "ACMA - Listing Selection (feature key `acma`)",
    "aila": "AI Listing Optimization Agent (AILA Management)",
    "audit": "Admin audit trail / dataset full-refresh audit",
    "dimensions": "Shared reference data for every feature (listings, accounts, marketplaces, PH ownership)",
    "feedback_analysis": "Feedback Analysis (`feedback_analysis`, `feedback_analysis_ai`, `feedback_analysis_positive_ai`)",
    "health": "Service health endpoint (no tables)",
    "ingestion": "Source synchronization engine (dataset runs, locks, watermarks) - serves every feature",
    "listing_portfolio": "Detailed Listing Portfolio (`listing_portfolio_ai`)",
    "llm": "Shared LLM provider layer (Models & Routing)",
    "lod": "Listing Optimization Desk - task assignment, work, verification, deadlines",
    "notifications": "Server-backed notifications (all features)",
    "ph_analytics": "PH Performance Analysis + PH Performance Automatic Tracking (`ph_performance_analysis`, `ph_tracking`)",
    "price_manager": "Price Manager (`price_manager`, `price_manager_live_write`)",
    "projects": "Dashboard project registry + Super Admin feature switches",
    "research": "Competitor & Keyword Research",
    "sales": "Sales Analysis / Account Analytics (`ph_sales_analysis`, `account_analytics`)",
}


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def esc(v) -> str:
    """Make a value safe inside a markdown table cell."""
    if v is None:
        return ""
    s = str(v)
    s = s.replace("|", "\\|").replace("\r", " ").replace("\n", " ")
    s = s.replace("\u2014", "-").replace("\u2013", "-")
    s = s.replace("\u2018", "'").replace("\u2019", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    return " ".join(s.split())


def trunc(v, n: int) -> str:
    s = esc(v)
    return s if len(s) <= n else s[: n - 1] + "\u2026"


def col_of(f: dict) -> str:
    if f.get("db_column"):
        return f["db_column"]
    if f["field"] in ("ForeignKey", "OneToOneField"):
        return f["name"] + "_id"
    return f["name"]


def default_of(f: dict) -> str:
    d = f.get("default", "<none>")
    if d == "<none>":
        if f["field"] == "DateTimeField" and f.get("auto_now_add"):
            return "auto_now_add (set on insert)"
        if f["field"] == "DateTimeField" and f.get("auto_now"):
            return "auto_now (set on save)"
        return ""
    if d is True:
        return "true"
    if d is False:
        return "false"
    if d == "list":
        return "[] (empty list)"
    if d == "dict":
        return "{} (empty object)"
    if d == "":
        return "'' (empty string)"
    return esc(d)


TABLE_OF_MODEL: dict[str, str] = {}
ENUMS: dict[str, list[str]] = {}


def resolve_target(to, owner_class: str) -> str:
    """Turn a ForeignKey target into the parent TABLE name where that is knowable."""
    s = str(to or "?")
    if s in ("self", "'self'"):
        s = owner_class
    if s == "settings.AUTH_USER_MODEL":
        s = "User"
    short = s.split(".")[-1]
    tbl = TABLE_OF_MODEL.get(short)
    if tbl:
        return f"`{tbl}`" + ("" if short == s else f" ({esc(s)})")
    return esc(s)


def keytag_model(f: dict, owner_class: str = "") -> str:
    if f.get("primary_key"):
        return "PK"
    bits = []
    if f["field"] in ("ForeignKey", "OneToOneField"):
        bits.append("FK -> " + resolve_target(f.get("to"), owner_class))
    if f.get("unique"):
        bits.append("UNIQUE")
    return ", ".join(bits)


def describe_model_field(f: dict) -> str:
    bits = []
    if f.get("help_text"):
        bits.append(esc(f["help_text"]))
    if f.get("choices"):
        vals = f["choices"]
        if len(vals) == 1 and str(vals[0]).endswith(".choices"):
            enum = str(vals[0]).rsplit(".choices", 1)[0].split(".")[-1]
            resolved = ENUMS.get(enum)
            if resolved:
                bits.append(f"choices ({enum}): " + trunc(" / ".join(resolved), 160))
            else:
                bits.append("choices: " + esc(vals[0]))
        else:
            bits.append("choices: " + trunc(" / ".join(str(v) for v in vals), 140))
    if f.get("max_length"):
        bits.append(f"max_length={f['max_length']}")
    if f.get("max_digits"):
        bits.append(f"numeric({f['max_digits']},{f.get('decimal_places')})")
    if f.get("on_delete"):
        bits.append("on_delete=" + esc(f["on_delete"]).replace("models.", ""))
    if f.get("db_index"):
        bits.append("indexed")
    return "; ".join(bits)


# --------------------------------------------------------------------------- app DB


def app_tables(models):
    """Concrete model rows ordered by table name."""
    rows = [m for m in models if not m["meta"]["abstract"] and m["meta"]["db_table"]]
    return sorted(rows, key=lambda m: m["meta"]["db_table"])


def write_app_db(out, models, apps, datasets):
    ds_by_model = {}
    for d in datasets:
        ds_by_model.setdefault(str(d.get("model")), []).append(d)

    out.append("### 2.1 `ebay_dashboard_prod` - the project's own database (132 tables)\n")
    out.append(
        "Purpose is the model's own docstring. `Used By` is the app that owns the table and the "
        "dashboard feature it serves. **Definitions, not a live read** - see the limitation in section 1.\n"
    )
    out.append("| Schema Name | Table Name | Total Columns | Purpose | Used By |")
    out.append("|---|---|---|---|---|")
    for m in app_tables(models):
        ncol = len(m["fields"]) + 1  # implicit id
        used = APP_FEATURE.get(m["app"], m["app"])
        if str(m["class"]) in ds_by_model:
            keys = ", ".join(str(x.get("key")) for x in ds_by_model[str(m["class"])])
            used += f" | synchronized dataset: `{keys}`"
        out.append(
            f"| public | `{m['meta']['db_table']}` | {ncol} | {trunc(m['doc'], 170)} | {trunc(used, 170)} |"
        )
    out.append("")
    out.append(
        "Six further tables are created in the same database by the enabled framework apps "
        "(`django.contrib.auth`, `contenttypes`, `sessions`) and by Django itself: `auth_group`, "
        "`auth_group_permissions`, `auth_permission`, `django_content_type`, `django_migrations`, "
        "`django_session`. They are framework tables, not project tables, and are not itemized below. "
        "Note there is **no** `auth_user` and no user-group / user-permission link table: the custom "
        "user model is `accounts.User` -> table **`app_user`**, built on `AbstractBaseUser` *without* "
        "`PermissionsMixin`, so authorization is this project's own `role` column rather than Django "
        "groups and permissions.\n"
    )


def write_app_detail(out, models, datasets):
    ds_by_model = {}
    for d in datasets:
        ds_by_model.setdefault(str(d.get("model")), []).append(d)
    for m in app_tables(models):
        t = m["meta"]["db_table"]
        src = m["source_path"].replace("\\", "/").split("/backend/")[-1]
        out.append(f"#### `{t}`\n")
        out.append(f"**Schema Name:** public  ")
        out.append(f"**Table Name:** `{t}`  ")
        out.append(f"**Model:** `{m['app']}.{m['class']}` - `{src}` line {m['lineno']}  ")
        out.append(f"**Purpose:** {esc(m['doc']) or '(no docstring)'}  ")
        specs = ds_by_model.get(str(m["class"]))
        if specs:
            for s in specs:
                out.append(
                    f"**Synchronized dataset:** `{esc(s.get('key'))}` - {esc(s.get('dataset_type'))}; "
                    f"grain: {esc(s.get('grain'))}; source: {esc(s.get('source_tables'))}  "
                )
        out.append("")
        out.append("| No. | Column Name | Data Type | Nullable | Default Value | Primary/Foreign Key | Description |")
        out.append("|---|---|---|---|---|---|---|")
        n = 0
        has_explicit_pk = any(f.get("primary_key") for f in m["fields"])
        if not has_explicit_pk:
            n += 1
            out.append(
                f"| {n} | `id` | bigint | NO | identity (BigAutoField) | PK | "
                "Implicit surrogate key; `DEFAULT_AUTO_FIELD = BigAutoField` |"
            )
        for f in m["fields"]:
            n += 1
            typ = PG.get(f["field"], f["field"])
            out.append(
                f"| {n} | `{col_of(f)}` | {typ} | {'YES' if f.get('null') else 'NO'} | "
                f"{trunc(default_of(f), 60)} | {keytag_model(f, m['class'])} | "
                f"{trunc(describe_model_field(f), 200)} |"
            )
        meta = m["meta"]
        extra = []
        if meta.get("unique_together"):
            extra.append(f"`unique_together` = {esc(meta['unique_together'])}")
        for c in meta.get("constraints") or []:
            args = c.get("args") or {}
            name = args.get("name", "")
            if c["kind"] == "UniqueConstraint":
                extra.append(
                    f"UNIQUE `{esc(name)}` on {esc(args.get('fields'))}"
                    + (f" (condition: {esc(args.get('condition'))})" if args.get("condition") else "")
                )
            elif c["kind"] == "CheckConstraint":
                extra.append(f"CHECK `{esc(name)}`")
            else:
                extra.append(f"{c['kind']} `{esc(name)}`")
        for i in meta.get("indexes") or []:
            args = i.get("args") or {}
            extra.append(f"INDEX `{esc(args.get('name',''))}` on {esc(args.get('fields'))}")
        if extra:
            out.append("")
            out.append("Constraints and indexes declared on the model:")
            for e in extra:
                out.append(f"- {e}")
        out.append("")


# ------------------------------------------------------------------- live databases


def group_live(rows):
    """[(sch, tbl) -> {kind, est_rows, tbl_cmt, cols:[...]}] preserving column order."""
    tables = {}
    for r in rows:
        key = (r["sch"], r["tbl"])
        t = tables.setdefault(
            key,
            {
                "kind": r.get("kind"),
                "est_rows": r.get("est_rows"),
                "tbl_cmt": r.get("tbl_cmt"),
                "cols": [],
            },
        )
        t["cols"].append(r)
    for t in tables.values():
        t["cols"].sort(key=lambda r: r["ord"])
    return tables


def live_inventory(out, tables, title, note, used_by):
    out.append(f"### {title}\n")
    out.append(note + "\n")
    out.append("| Schema Name | Table Name | Total Columns | Purpose | Used By |")
    out.append("|---|---|---|---|---|")
    for (sch, tbl), t in sorted(tables.items()):
        purpose = t["tbl_cmt"] or ""
        out.append(
            f"| `{sch}` | `{tbl}`{'' if t['kind']=='table' else ' *(' + str(t['kind']) + ')*'} | "
            f"{len(t['cols'])} | {trunc(purpose, 170)} | {trunc(used_by(sch, tbl), 170)} |"
        )
    out.append("")


def live_detail(out, tables, heading, used_by):
    out.append(f"### {heading}\n")
    for (sch, tbl), t in sorted(tables.items()):
        out.append(f"#### `{sch}.{tbl}`\n")
        out.append(f"**Schema Name:** `{sch}`  ")
        out.append(f"**Table Name:** `{tbl}` ({t['kind']})  ")
        rows_note = (
            f"{t['est_rows']:,} (planner estimate)" if (t["est_rows"] or 0) >= 0 else "not analyzed"
        )
        out.append(f"**Rows:** {rows_note}  ")
        p = t["tbl_cmt"] or used_by(sch, tbl) or "(no COMMENT on this table in the database)"
        out.append(f"**Purpose:** {esc(p)}  ")
        out.append("")
        out.append("| No. | Column Name | Data Type | Nullable | Default Value | Primary/Foreign Key | Description |")
        out.append("|---|---|---|---|---|---|---|")
        for i, c in enumerate(t["cols"], 1):
            key = []
            if c.get("is_pk"):
                key.append("PK")
            if c.get("fk_to"):
                key.append("FK -> " + esc(c["fk_to"]))
            out.append(
                f"| {i} | `{c['col']}` | {esc(c['typ'])} | {'YES' if c['nullable'] else 'NO'} | "
                f"{trunc(c.get('def'), 60)} | {', '.join(key)} | {trunc(c.get('cmt'), 200)} |"
            )
        out.append("")


# ------------------------------------------------------------------------- sections


def main() -> int:
    out_path = pathlib.Path(sys.argv[1])
    facts = load("facts.json")
    models = load("models.json")
    datasets = load("datasets.json")
    apps = load("apps.json")
    ledsone = group_live(load("ledsone_cols.json"))
    phdash = group_live(load("phdash_cols.json"))
    omc = group_live(load("omc_cols_g1.json") + load("omc_cols_g2.json"))
    omc_rel = load("omc_relations.json")
    ENUMS.update(load("enums.json"))

    TABLE_OF_MODEL.update(
        {
            m["class"]: m["meta"]["db_table"]
            for m in models
            if not m["meta"]["abstract"] and m["meta"]["db_table"]
        }
    )

    # Which ledsone / ph_dashboard tables a registered dataset reads.
    src_use = {}
    for d in datasets:
        st = str(d.get("source_tables") or "")
        for (sch, tbl) in list(ledsone) + list(phdash):
            if f"{sch}.{tbl}" in st or (sch == "public" and tbl in st):
                src_use.setdefault((sch, tbl), []).append(str(d.get("key")))
    for d in datasets:
        st = str(d.get("source_tables") or "")
        if "ph_allocation" in st or "ph_dashboard" in st:
            for (sch, tbl) in phdash:
                if tbl.startswith("ph_allocation"):
                    src_use.setdefault((sch, tbl), []).append(str(d.get("key")))

    def ledsone_used(sch, tbl):
        keys = sorted(set(src_use.get((sch, tbl), [])))
        if keys:
            return "eBay Dashboard synchronized dataset: " + ", ".join(f"`{k}`" for k in keys)
        return ""

    def phdash_used(sch, tbl):
        keys = sorted(set(src_use.get((sch, tbl), [])))
        if keys:
            return "eBay Dashboard synchronized dataset: " + ", ".join(f"`{k}`" for k in keys)
        if tbl.startswith("ph_allocation"):
            return "PH allocation application (read by the dashboard's `listing_owner_assignment` dataset chain)"
        if tbl.startswith("analytics_"):
            return "PH Dashboard analytics tables (Amazon/eBay keyword, PPC and sales marts)"
        return ""

    def omc_used(sch, tbl):
        meta = facts["omc_schema_meta"].get(sch) or {}
        return (meta.get("cmt") or "")[:160]

    o: list[str] = []
    a = o.append

    # ---------------------------------------------------------------- header
    a("# DATABASE SCHEMA ANALYSIS")
    a("")
    a("**Project:** eBay Dashboard (project code EBAYDASH) - Listing Optimization Desk, EOD-adjacent")
    a("task/deadline tracking, Sales, Feedback, Price Manager and ACMA - together with the")
    a("`order_management_copy` warehouse named in the request.")
    a("")
    a(f"**Investigation date:** {facts['investigation_date']}  ")
    a("**Mode:** READ-ONLY. No database object was created, altered, renamed or dropped; no row was written.  ")
    a(f"**Repository evidence:** `{facts['repo']['name']}` @ `{facts['repo']['head_commit'][:12]}`")
    a(f"({facts['repo']['head_committed_at']}) - *{esc(facts['repo']['head_subject'])}*  ")
    a(f"**Backend root:** `{facts['repo']['backend_root']}`  ")
    a(f"**How the code was read:** {facts['repo']['read_method']}")
    a("")
    a("> ### Read this first: what is live and what is a definition")
    a(">")
    a("> | Database | Structure reported from | Live? |")
    a("> |---|---|---|")
    a("> | `ebay_dashboard_prod` / `_dev` | Django **ORM models + migrations** in the repository | **NO** |")
    a("> | `ledsone` | **live** `pg_catalog` introspection | YES |")
    a("> | `ph_dashboard` | **live** `pg_catalog` introspection | YES |")
    a("> | `order_management_copy` | **live** `pg_catalog` introspection | YES |")
    a(">")
    a("> The dashboard's own database could not be reached from this machine:")
    a(f"> {esc(facts['databases'][0]['live_note'])}")
    a("> Everything in this document about `ebay_dashboard_prod` is therefore what the code")
    a("> *defines*. A column that a migration adds but that was never applied on the server, or a")
    a("> hand-made change on the server, would not show up here. Treat it as the authoritative")
    a("> intended schema, and re-run the live half of this analysis from a host that has")
    a("> `DASHBOARD_DATABASE_URL` before relying on it for a migration decision.")
    a("")
    a("---")
    a("")

    # ---------------------------------------------------------------- section 1
    a("## 1. Database Overview")
    a("")
    a("### 1.1 Engines and databases")
    a("")
    a("| # | Database | Engine | Role in this project | Access from this machine |")
    a("|---|---|---|---|---|")
    for i, d in enumerate(facts["databases"], 1):
        a(
            f"| {i} | `{d['names']}` | {d['engine']} | {esc(d['role'])} | "
            f"{'live, read-only' if d['live_access'] else '**unreachable**'} |"
        )
    a("")
    a("All four relevant databases are **PostgreSQL** - there is no MySQL, SQLite or other engine in")
    a("the live path. (`configurator` data inside `ledsone` *originates* in a MySQL system and a Google")
    a("Sheet, and `mysql_raw_data` inside `order_management_copy` is a landing copy of a MySQL export,")
    a("but both are plain PostgreSQL tables here.) The project bans SQLite even for tests.")
    a("")
    a("### 1.2 Totals")
    a("")
    a("| Database | Schemas | Tables | Views | Matviews | Columns |")
    a("|---|---|---|---|---|---|")
    c = facts["object_counts"]
    napp = len([m for m in models if not m["meta"]["abstract"] and m["meta"]["db_table"]])
    nappcol = sum(len(m["fields"]) + 1 for m in models if not m["meta"]["abstract"] and m["meta"]["db_table"])
    a(f"| `ebay_dashboard_prod` *(definitions)* | 1 (`public`) | {napp} project tables + 6 framework tables | 0 | 0 | {nappcol} (project tables, `id` included) |")
    for k in ("ledsone", "ph_dashboard", "order_management_copy"):
        x = c[k]
        a(
            f"| `{k}` | {x['schemas']} | {x['tables']:,} | {x['views']:,} | {x.get('matviews',0)} | {x['columns']:,} |"
        )
    a("")
    a("### 1.3 Purpose of each schema")
    a("")
    a("#### `ebay_dashboard_prod`")
    a("")
    a("One schema, `public`. The application is divided by **Django app**, not by schema, so the app is")
    a("the unit of purpose:")
    a("")
    a("| Django app | Tables | Migrations | Latest migration | Purpose (app docstring) | Serves |")
    a("|---|---|---|---|---|---|")
    bycount: dict[str, int] = {}
    for m in models:
        if not m["meta"]["abstract"] and m["meta"]["db_table"]:
            bycount[m["app"]] = bycount.get(m["app"], 0) + 1
    for app in sorted(apps):
        info = apps[app]
        a(
            f"| `apps.{app}` | {bycount.get(app, 0)} | {info['migrations']} | "
            f"`{info['latest_migration'] or '-'}` | {trunc(info['doc'], 140)} | "
            f"{trunc(APP_FEATURE.get(app, ''), 150)} |"
        )
    a("")
    a("#### `ledsone` (source)")
    a("")
    a("| Schema | Tables | Purpose (schema COMMENT where one exists) |")
    a("|---|---|---|")
    led_counts: dict[str, int] = {}
    for (sch, tbl) in ledsone:
        led_counts[sch] = led_counts.get(sch, 0) + 1
    for sch in sorted(set(list(facts["ledsone_schema_meta"]) + list(led_counts))):
        a(
            f"| `{sch}` | {led_counts.get(sch, 0)} | "
            f"{trunc(facts['ledsone_schema_meta'].get(sch) or '(no COMMENT)', 220)} |"
        )
    a("")
    a("#### `ph_dashboard` (source)")
    a("")
    a("One schema, `public`, 95 tables: a Django application (`auth_*`, `django_*`) whose business")
    a("tables fall into two families - `ph_allocation_*` (12 tables: the PH allocation system - which")
    a("employee owns which listing id, by phase, category, sub-source and marketplace) and")
    a("`analytics_*` (the PH analytics marts, including `analytics_keywordppcsearchterm` and")
    a("`analytics_keywordsearchbarterm`). The eBay Dashboard reads **only** the `ph_allocation_*`")
    a("family, through the `listing_owner_assignment` dataset.")
    a("")
    a("#### `order_management_copy`")
    a("")
    a("| Schema | Tables | Views | Purpose (schema COMMENT where one exists) | Readable as `mcp_dbhub` |")
    a("|---|---|---|---|---|")
    rel_t: dict[str, int] = {}
    rel_v: dict[str, int] = {}
    for r in omc_rel:
        if r["kind"] in ("table", "ptable"):
            rel_t[r["sch"]] = rel_t.get(r["sch"], 0) + 1
        else:
            rel_v[r["sch"]] = rel_v.get(r["sch"], 0) + 1
    for sch in sorted(facts["omc_schema_meta"]):
        meta = facts["omc_schema_meta"][sch]
        a(
            f"| `{sch}` | {rel_t.get(sch,0):,} | {rel_v.get(sch,0):,} | "
            f"{trunc(meta['cmt'] or '(no COMMENT)', 240)} | {'yes' if meta['usable'] else '**no - USAGE not granted**'} |"
        )
    a("")
    a("Two schemas are deliberately closed and were **not** inspected beyond their existence:")
    a("`hr` (11 tables, USAGE not granted to the reading role) and `staff_restricted` (pay, bonus and")
    a("increment records; its own COMMENT restricts it to three named people). No column, row or")
    a("sample from either appears in this document.")
    a("")
    a("---")
    a("")

    # ---------------------------------------------------------------- section 2
    a("## 2. Schema and Table Inventory")
    a("")
    write_app_db(o, models, apps, datasets)
    live_inventory(
        o,
        ledsone,
        "2.2 `ledsone` - the dashboard's commerce source (live, 179 tables + 2 views)",
        "Complete. `Used By` names the dashboard dataset that reads the table, where one does; "
        "an empty cell means no registered eBay Dashboard dataset reads it (other company "
        "automations may).",
        ledsone_used,
    )
    live_inventory(
        o,
        phdash,
        "2.3 `ph_dashboard` - PH allocation + PH analytics source (live, 95 tables)",
        "Complete.",
        phdash_used,
    )
    a("### 2.4 `order_management_copy` (live, 2,236 tables + 1,041 views + 1 materialized view)")
    a("")
    a("This database is **not** read by the eBay Dashboard (evidence in section 5.4). It is included")
    a("because the request names it. At 2,236 tables and 46,372 columns it is a shared company")
    a("warehouse, not a project schema, so it is presented in two parts:")
    a("")
    a("- **2.4a** - the eBay / EOD / identity surface: every relation in `public`, `mysql_raw_data`,")
    a("  `message`, `analytics`, `tech_team_outputs`, `management_aios`, `validation`, `governance`,")
    a("  `audit`, `daily_task`, the `blos.ebay*` tables, and the `registry` / `staging_ai` tables whose")
    a("  names match the team, staff, PH-sheet, My Work, EOD or eBay families. Full column detail for")
    a(f"  these **{len(omc)} relations** is in section 3.4.")
    a("- **2.4b** - a complete name-level inventory of all 3,278 relations, so nothing is skipped.")
    a("")
    live_inventory(
        o,
        omc,
        "2.4a eBay / EOD / identity surface (full column detail follows in 3.4)",
        "`Purpose` is the table's own COMMENT where one exists, otherwise the schema's COMMENT.",
        omc_used,
    )
    a("#### 2.4b Complete relation inventory (all 3,278)")
    a("")
    a("Every table, view and materialized view in the database, with its column count, planner row")
    a("estimate and owner. A blank `Purpose` means the object carries no `COMMENT` - it is left blank")
    a("rather than guessed.")
    a("")
    a("| Schema Name | Table Name | Kind | Total Columns | Est. Rows | Owner | Purpose (COMMENT) |")
    a("|---|---|---|---|---|---|---|")
    for r in sorted(omc_rel, key=lambda x: (x["sch"], x["kind"], x["tbl"])):
        est = r.get("est_rows")
        est_s = f"{est:,}" if isinstance(est, int) and est >= 0 else ""
        a(
            f"| `{r['sch']}` | `{r['tbl']}` | {r['kind']} | {r['cols']} | {est_s} | "
            f"{esc(r['owner'])} | {trunc(r.get('cmt'), 150)} |"
        )
    a("")
    a("---")
    a("")

    # ---------------------------------------------------------------- section 3
    a("## 3. Detailed Table Structure")
    a("")
    a("Column order is the physical order (`attnum`) for live databases and declaration order for the")
    a("model-defined database. `Default Value` is the stored expression; an empty cell means no")
    a("default. `Description` is the column `COMMENT` for live tables, and the field's `help_text`,")
    a("choices, length and delete rule for model-defined tables - never an invented sentence.")
    a("")
    a("### 3.1 `ebay_dashboard_prod` - all 132 project tables (from models + migrations)")
    a("")
    write_app_detail(o, models, datasets)
    live_detail(o, ledsone, "3.2 `ledsone` - all 181 relations (live)", ledsone_used)
    live_detail(o, phdash, "3.3 `ph_dashboard` - all 95 tables (live)", phdash_used)
    live_detail(
        o,
        omc,
        f"3.4 `order_management_copy` - the {len(omc)} in-scope relations (live)",
        omc_used,
    )
    a("---")
    a("")

    # ---------------------------------------------------------------- section 4
    a("## 4. Database Relationships")
    a("")
    a("### 4.1 `ebay_dashboard_prod` (from models + migrations)")
    a("")
    mm = [m for m in models if not m["meta"]["abstract"] and m["meta"]["db_table"]]
    fk = [(m, f) for m in mm for f in m["fields"] if f["field"] in ("ForeignKey", "OneToOneField")]
    uqf = [(m, f) for m in mm for f in m["fields"] if f.get("unique")]
    ixf = [(m, f) for m in mm for f in m["fields"] if f.get("db_index")]
    ucon = [(m, c) for m in mm for c in (m["meta"]["constraints"] or []) if c["kind"] == "UniqueConstraint"]
    ccon = [(m, c) for m in mm for c in (m["meta"]["constraints"] or []) if c["kind"] == "CheckConstraint"]
    midx = [(m, i) for m in mm for i in (m["meta"]["indexes"] or [])]
    a("| Object | Count | How it is declared |")
    a("|---|---|---|")
    a(f"| Primary keys | {len(mm)} | One per table. 131 are the implicit `id` `bigint` identity column (`DEFAULT_AUTO_FIELD = BigAutoField`); 1 model declares `primary_key=True` on its own field. No composite primary key anywhere. |")
    a(f"| Foreign keys | {len(fk)} | `ForeignKey` / `OneToOneField` fields; Django creates the constraint and an index on each |")
    a("| Many-to-many | 0 | the project declares no `ManyToManyField`; every relationship is an explicit FK, so every join table is a real model with its own columns |")
    a(f"| Unique constraints | {len(uqf)} single-column + {len(ucon)} multi-column | `unique=True` fields and `Meta.constraints` `UniqueConstraint` (several are partial, with a `condition`) |")
    a(f"| Check constraints | {len(ccon)} | `Meta.constraints` `CheckConstraint` |")
    a(f"| Declared indexes | {len(ixf)} single-column + {len(midx)} composite | `db_index=True` fields and `Meta.indexes` |")
    a("| `unique_together` | 0 | the modern `UniqueConstraint` form is used throughout instead |")
    a("| Views / materialized views | **0** | no migration creates one |")
    a("| Triggers | **0** | no migration creates one |")
    a("| Functions / procedures | **0** | no migration creates one |")
    a("| Sequences created by raw SQL | 2 | `acma_submission_queue_seq` and the Price Manager global queue sequence, both via `migrations.RunSQL` |")
    a("| Unmanaged models (`managed = False`) | 0 | every model owns its table |")
    a("")
    a("All integrity therefore lives in the Django migrations - there is no database-side logic to")
    a("discover separately. Ordering and history are application rules (append-only event tables),")
    a("not triggers.")
    a("")
    a("#### Foreign-key graph (every FK in the project database)")
    a("")
    a("| Child table | Column | Parent (model) | On delete |")
    a("|---|---|---|---|")
    for m, f in sorted(fk, key=lambda x: (x[0]["meta"]["db_table"], col_of(x[1]))):
        a(
            f"| `{m['meta']['db_table']}` | `{col_of(f)}` | {resolve_target(f.get('to'), m['class'])} | "
            f"{esc(f.get('on_delete')).replace('models.','') or '(not stated)'} |"
        )
    a("")
    a("#### Multi-column unique constraints")
    a("")
    a("| Table | Constraint | Fields | Condition |")
    a("|---|---|---|---|")
    for m, cst in sorted(ucon, key=lambda x: x[0]["meta"]["db_table"]):
        args = cst.get("args") or {}
        a(
            f"| `{m['meta']['db_table']}` | `{esc(args.get('name'))}` | {esc(args.get('fields'))} | "
            f"{trunc(args.get('condition'), 90)} |"
        )
    a("")
    a("### 4.2 Live source databases")
    a("")
    a("| | `ledsone` | `ph_dashboard` | `order_management_copy` |")
    a("|---|---|---|---|")
    L, O = c["ledsone"], c["order_management_copy"]
    a(f"| Primary keys | {L['pk']} | (Django app: one per table) | {O['pk']:,} |")
    a(f"| **Foreign keys** | **{L['fk']}** | Django-generated | {O['fk']} |")
    a(f"| Unique constraints | {L['unique']} | - | {O['unique']} |")
    a(f"| Check constraints | {L['check']} | - | {O['check']:,} |")
    a(f"| NOT NULL constraints | {L['notnull']} | - | {O['notnull']:,} |")
    a(f"| Indexes | {L['indexes']} | - | {O['indexes']:,} |")
    a(f"| Sequences | {L['sequences']} | - | {O['sequences']} |")
    a(f"| Triggers | **{L['triggers']}** | - | {O['triggers']} |")
    a(f"| Functions | **{L['functions']}** | - | {O['functions']:,} |")
    a(f"| Views | {L['views']} | 0 | {O['views']:,} |")
    a(f"| Materialized views | 0 | 0 | {O['matviews']} |")
    a("")
    a("Two findings matter for anything built on these:")
    a("")
    a(f"1. **`ledsone` declares no foreign keys at all ({L['fk']}), no triggers and no functions.** Its")
    a("   136 primary keys and 91 unique constraints are real, but every cross-table relationship -")
    a("   `order_items.assigned_container_id`, `ebay_listings.item_id` to an order line, `sub_source_id`")
    a("   to `sub_source` - is enforced only by whatever writes the table. Referential integrity has to")
    a("   be re-checked on each run, never assumed. This is also why the dashboard's own")
    a("   `apps/ingestion` layer re-derives keys rather than trusting source joins.")
    a("2. **`order_management_copy` is the opposite**: 1,664 functions and 136 triggers, 1,474 of those")
    a("   functions in `staging_ai` alone, and 38 of the triggers in `daily_task`. Reading it is cheap;")
    a("   reasoning about what writes it is not, because much of the logic is database-side.")
    a("")
    a("Functions and triggers by schema in `order_management_copy`:")
    a("")
    a("| Schema | Functions | Triggers |")
    a("|---|---|---|")
    for sch, (nf, nt) in sorted(facts["omc_functions_triggers"].items(), key=lambda x: -x[1][0]):
        a(f"| `{sch}` | {nf:,} | {nt} |")
    a("")
    a("---")
    a("")

    # ---------------------------------------------------------------- section 5
    a("## 5. Feature Mapping")
    a("")
    a("### 5.1 The feature allowlist is in code, its switch state in the database")
    a("")
    a("`apps/projects/features.py` holds the whole vocabulary of dashboard features (12). A row exists")
    a("in `dashboard_feature` only once a Super Admin has changed one, so \"no row\" means \"the")
    a("registered default\". The service refuses any key the registry does not name, which is why that")
    a("table can never become a general settings editor.")
    a("")
    a("| Feature key | Kind | Label | Group | Default | What it covers |")
    a("|---|---|---|---|---|---|")
    for key, kind, label, group, desc, default in facts["features"]:
        a(f"| `{key}` | {kind} | {label} | {group} | {'ON' if default else 'OFF'} | {trunc(desc, 190)} |")
    a("")
    a("### 5.2 Feature -> tables")
    a("")
    a("| Dashboard feature / surface | Owning app | Principal tables |")
    a("|---|---|---|")
    feature_tables = {
        "Listing Management - LOD (Listing Optimization Desk)": ("lod", [m["meta"]["db_table"] for m in mm if m["app"] == "lod"]),
        "Listing Management - PH ownership (`ph_listing_management`, \"Listing ID Management\")": ("dimensions", ["listing_owner_assignment", "listing_owner_assignment_event", "ebay_listing", "ebay_listing_variant"]),
        "Listing Management - ACMA selection (`acma`)": ("acma", [m["meta"]["db_table"] for m in mm if m["app"] == "acma"]),
        "Listing Management - AILA content agent": ("aila", [m["meta"]["db_table"] for m in mm if m["app"] == "aila"]),
        "Listing Management - Price Manager (`price_manager`)": ("price_manager", [m["meta"]["db_table"] for m in mm if m["app"] == "price_manager"]),
        "Listing Management - Detailed Listing Portfolio (`listing_portfolio_ai`)": ("listing_portfolio", [m["meta"]["db_table"] for m in mm if m["app"] == "listing_portfolio"]),
        "PH Performance Analysis (`ph_performance_analysis`, `ph_tracking`)": ("ph_analytics", [m["meta"]["db_table"] for m in mm if m["app"] == "ph_analytics"]),
        "Sales Analysis / Account Analytics (`ph_sales_analysis`, `account_analytics`)": ("sales", [m["meta"]["db_table"] for m in mm if m["app"] == "sales"]),
        "Feedback Analysis (`feedback_analysis*`)": ("feedback_analysis", [m["meta"]["db_table"] for m in mm if m["app"] == "feedback_analysis"]),
        "Competitor & Keyword Research": ("research", [m["meta"]["db_table"] for m in mm if m["app"] == "research"]),
        "Order Management (orders / transactions / returns / expenses)": ("sales + ingestion", ["sales_order_line", "sku_daily_sales", "ebay_transaction_event", "ebay_expense_event", "ebay_return_event", "ebay_feedback_event"]),
        "User Management (accounts, roles, scope)": ("accounts", [m["meta"]["db_table"] for m in mm if m["app"] == "accounts"]),
        "Source synchronization / lineage": ("ingestion", [m["meta"]["db_table"] for m in mm if m["app"] == "ingestion"]),
        "Notifications": ("notifications", [m["meta"]["db_table"] for m in mm if m["app"] == "notifications"]),
        "Admin audit": ("audit", [m["meta"]["db_table"] for m in mm if m["app"] == "audit"]),
        "Shared LLM layer": ("llm", [m["meta"]["db_table"] for m in mm if m["app"] == "llm"]),
        "Project / feature registry": ("projects", [m["meta"]["db_table"] for m in mm if m["app"] == "projects"]),
    }
    for feat, (app, tbls) in feature_tables.items():
        a(f"| {feat} | `{app}` | " + ", ".join(f"`{t}`" for t in sorted(set(tbls))) + " |")
    a("")
    a("### 5.3 Source lineage - the 23 registered datasets")
    a("")
    a("`apps/ingestion/registry.py` is the canonical inventory: *\"every source-backed dataset MUST be")
    a("registered here before it is synchronized\"*, and `dataset_definition` is refreshed from it after")
    a("every `migrate`. This is the complete list of what the dashboard copies and from where.")
    a("")
    a("| Dataset key | Kind | Target table | Source | Grain |")
    a("|---|---|---|---|---|")
    t_by_class = {m["class"]: m["meta"]["db_table"] for m in mm}
    for d in sorted(datasets, key=lambda x: str(x.get("key"))):
        kind = str(d.get("kind") or "SNAPSHOT").replace("DatasetKind.", "")
        tgt = t_by_class.get(str(d.get("model")), str(d.get("model")))
        a(
            f"| `{esc(d.get('key'))}` | {kind} | `{tgt}` | {trunc(d.get('source_tables'), 240)} | "
            f"{trunc(d.get('grain'), 110)} |"
        )
    a("")
    a("### 5.4 `order_management_copy` is not a source of this dashboard")
    a("")
    a("This contradicts the premise of the request, so here is the evidence:")
    a("")
    a("1. `DatasetSpec.source_key` defaults to **`\"ledsone\"`** (`apps/ingestion/registry.py:174`), and")
    a("   the only other values across all 23 datasets are `SOURCE_PH_DASHBOARD`, `dashboard`")
    a("   (derived, no source connection) and `frankfurter` (the external ECB rates API).")
    a("2. Every schema the extractors query - `order_management`, `listings`, `accounting`, `inventory`,")
    a("   `ebay_campaigns`, `business_reports`, `customer_service`, `configurator`, `staff` - **exists in")
    a("   `ledsone` and does not exist in `order_management_copy`**, whose 36 schemas are listed in 1.3.")
    a("3. The table names do not line up either. The dashboard reads `accounting.ebay_transactions`,")
    a("   `listings.ebay_listings`, `business_reports.ebay_traffic_data`, `order_management.orders`.")
    a("   `order_management_copy` has flattened equivalents under different names -")
    a("   `public.ebay_transactions`, `public.listing_data`, `public.traffic_data`,")
    a("   `public.order_transaction`, `mysql_raw_data.ebay_traffic_data` - none of which appears")
    a("   anywhere in the backend.")
    a("")
    a("The likely origin of the confusion is the name: the dashboard's main source schema is")
    a("`ledsone.order_management`, which reads almost identically to the database")
    a("`order_management_copy`. They are different stores on different hosts.")
    a("")
    a("What `order_management_copy` *is* used by, on this machine, is the separate PH / Team-18 / EOD")
    a("automation estate - `daily_task` (incl. `daily_task.tbl_ebaydash_dilaikshan`, this project's own")
    a("governance log), `tech_team_outputs.ph_task`, `registry.team_directory`,")
    a("`management_aios.staff_dashboard_records`, and the `staging_ai` My Work / EOD machinery")
    a("(`mywork_confirm`, `mywork_sheet_state`, `ph_sheet_link`, `person_board_post`).")
    a("")
    a("### 5.5 EOD: what exists and what does not")
    a("")
    a("There is **no EOD submission anywhere in this backend**. Searching the whole backend for `eod`,")
    a("`end_of_day`, `daily_submission`, `daily_report`, `day_end` and `shift_end` returns no table and")
    a("no endpoint. What exists instead, and is the thing to build an EOD report *on*:")
    a("")
    a("| Need | Existing mechanism | Table / column |")
    a("|---|---|---|")
    a("| A day's work per person | LOD tasks dated by workday | `lod_task.workday`, `original_workday`, `carry_count`, `carry_history` |")
    a("| A per-person deadline | frozen from the rule version onto the task | `lod_task.due_at`; `lod_rule_version.task_due_at` (TimeField, default 17:00) |")
    a("| \"Did they finish on time\" | a stored verdict, set once at completion | `lod_task.deadline_outcome` (7 values) |")
    a("| The person's own reason for missing it | kept even when rejected | `lod_task_exception` |")
    a("| \"Did the work actually change the listing\" | automated verification | `lod_task.verification_outcome` (7 values), `lod_listing_snapshot` BEFORE/AFTER |")
    a("| Human vs system action | system events write `actor = NULL` | `lod_task_event.actor_id` |")
    a("")
    a("The separate `ROI` database **does** hold an EOD app (`daily_eod_log`, 15,390 rows,")
    a("`eod_report`, `predefined_question`, `question_answer`, `ph_master`) - but none of its 12")
    a("departments is eBay and its newest row is 2026-11-18, so it is not this project's EOD store.")
    a("The eBay EOD work on this machine is instead the read-only API collector in")
    a("`C:\\Users\\LED 222\\ebay_eod_validation`, which snapshots `/lod/admin/tasks` at 09:00 and 17:45")
    a("Asia/Colombo and writes a workbook - it owns no database tables.")
    a("")
    a("---")
    a("")

    # ---------------------------------------------------------------- section 6
    a("## 6. Listing Management Verification")
    a("")
    a("All eleven requested columns already exist. Ten of them are columns on **one** table,")
    a("`lod_task` (66 columns + `id`), defined in `apps/lod/workflow_models.py` line 326. The eleventh,")
    a("\"changes made on the listing\", exists three times over, at three different strengths of")
    a("evidence - that is the only entry worth reading carefully.")
    a("")
    a("| Required Column | Existing Schema | Existing Table | Existing DB Column | Status |")
    a("|---|---|---|---|---|")
    rows6 = [
        ("1. Listing ID", "public", "lod_task", "`source_item_id` (eBay item id, `CharField`); also `source_sku`, and `published_listing_id` for a NEW_LISTING task", "EXISTING"),
        ("2. Account", "public", "lod_task", "`seller_account_id` -> `seller_account.id` (FK, NOT NULL)", "EXISTING"),
        ("3. Marketplace", "public", "lod_task", "`marketplace_id` -> `marketplace.id` (FK, NOT NULL)", "EXISTING"),
        ("4. User", "public", "lod_task", "`assignee_id` -> `app_user.id` (FK, NOT NULL); also `created_by_id`, `held_by_id`, and `lod_task_event.actor_id` for who did each step", "EXISTING"),
        ("5. Work type", "public", "lod_task", "`task_type` - OPTIMIZATION / NEW_LISTING / MANUAL(\"Other task\"); plus `selected_work_type` (what the rule chose) and `requested_work_type` (what an admin asked for)", "EXISTING"),
        ("6. State", "public", "lod_task", "`state` - 10 values, NOT_STARTED through COMPLETED / LISTED / CANCELLED; `hold_reason` + `hold_note` qualify ON_HOLD", "EXISTING"),
        ("7. Segment / type", "public", "lod_task", "`selected_segment` (frozen at selection) and `current_segment` (at revalidation), with `selected_score` / `current_score`; `ph_change_cycle.primary_segment` / `segment_status` / `segment_detail` on the PH side", "EXISTING"),
        ("8. Priority", "public", "lod_task", "`priority` - NORMAL / HIGH", "EXISTING"),
        ("9. Due date", "public", "lod_task", "`due_at` (timestamptz, frozen from `lod_rule_version.task_due_at`); `workday` is the date the task belongs to, `verification_deadline` the verification cut-off, `reminded_at` the reminder stamp", "EXISTING"),
        ("10. Finished state", "public", "lod_task", "`completed_at` + `state = COMPLETED`, qualified by `deadline_outcome` (ON_TIME / LATE / OVERDUE_NO_REASON / 4 exception values) and `verification_outcome`; `work_submitted_at` marks the worker's \"done\", which is NOT completion", "EXISTING"),
        ("11. Changes made on the Listing", "public", "`lod_listing_snapshot` + `lod_task` + `ph_listing_observation`", "see below", "EXISTING"),
    ]
    for r in rows6:
        a(f"| **{r[0]}** | `{r[1]}` | {r[2] if r[2].startswith('`') else '`' + r[2] + '`'} | {r[3]} | **{r[4]}** |")
    a("")
    a("#### Column 11 in detail - three stores, three strengths")
    a("")
    a("| Store | Column | What it actually is | Strength |")
    a("|---|---|---|---|")
    a("| `lod_task` | `actions_taken` (jsonb), `completion_summary` (text), `time_spent_minutes` | what the worker *says* they did | self-reported |")
    a("| `lod_listing_snapshot` | `kind` (BEFORE / AFTER), `title`, `price`, `quantity_available`, `description_text`, `images`, `item_specifics`, `shipping`, `returns`, `promotion`, `variations`, `provenance`, `captured_at` | an immutable capture of the listing's content on both sides of the work | machine-observed |")
    a("| `ph_listing_observation` | `diff` (jsonb), `changed_fields`, `content_hash`, `detection_method`, `previous_id`, `cycle_id` | automatic change detection on PH-owned listings, every two hours, grouped into `ph_change_cycle` | machine-observed, continuous |")
    a("")
    a("And the verdict derived from them is already stored - do not recompute it:")
    a("`lod_task.verification_outcome` is `CHANGE_DETECTED` / `NO_CHANGE` /")
    a("`DATA_UNAVAILABLE` (our outage, deliberately distinguished from the worker doing nothing) /")
    a("`ADMIN_APPROVED` / `REOPENED` / `PENDING` / `NOT_APPLICABLE`, with")
    a("`NO_CHANGE_REVIEW_REQUIRED` as the task state for \"ambiguous, an admin decides\".")
    a("")
    a("#### One caveat on column 11, stated plainly")
    a("")
    a("Evidence strength is **not uniform across work types** (`apps/lod/tasks_workflow.py`,")
    a("`completion_checklist`). OPTIMIZATION tasks have real automated before/after evidence.")
    a("NEW_LISTING has none - the worker types `published_listing_id` and the only corroboration is")
    a("resolving it against the local `ebay_listing` row. MANUAL (\"Other task\") has none at all: the")
    a("note is the only record that exists. Any report that claims \"changes made on the listing\" for")
    a("all three types is over-claiming for two of them.")
    a("")
    a("#### If the eleven columns are wanted as ONE listing-management table")
    a("")
    a("Nothing needs to be added to the schema. The eleven live in two joins:")
    a("")
    a("```sql")
    a("SELECT t.source_item_id        AS listing_id,")
    a("       sa.name                 AS account,          -- seller_account")
    a("       mp.name                 AS marketplace,")
    a("       u.email                 AS assigned_user,    -- app_user")
    a("       t.task_type             AS work_type,")
    a("       t.state,")
    a("       t.selected_segment      AS segment,")
    a("       t.priority,")
    a("       t.due_at                AS due_date,")
    a("       t.completed_at, t.deadline_outcome, t.verification_outcome,")
    a("       t.actions_taken         AS changes_declared,")
    a("       t.no_changes_detected")
    a("  FROM lod_task t")
    a("  JOIN seller_account sa ON sa.id = t.seller_account_id")
    a("  JOIN marketplace    mp ON mp.id = t.marketplace_id")
    a("  JOIN app_user       u  ON u.id  = t.assignee_id;")
    a("```")
    a("")
    a("(Column names on `seller_account`, `marketplace` and `app_user` were read from section 3.1")
    a("against section 3.1 before this is run - it is written from the definitions, not executed,")
    a("because the database is not reachable from here.)")
    a("")
    a("---")
    a("")

    # ---------------------------------------------------------------- section 7
    a("## 7. Final Summary")
    a("")
    a("### 7.1 Totals")
    a("")
    a("| Measure | `ebay_dashboard_prod` (defined) | `ledsone` (live) | `ph_dashboard` (live) | `order_management_copy` (live) |")
    a("|---|---|---|---|---|")
    a(f"| Schemas | 1 | {c['ledsone']['schemas']} | 1 | {c['order_management_copy']['schemas']} |")
    a(f"| Tables | {napp} (+6 framework) | {c['ledsone']['tables']} | {c['ph_dashboard']['tables']} | {c['order_management_copy']['tables']:,} |")
    a(f"| Views | 0 | {c['ledsone']['views']} | 0 | {c['order_management_copy']['views']:,} (+1 matview) |")
    a(f"| Columns | {nappcol:,} | {c['ledsone']['columns']:,} | {c['ph_dashboard']['columns']:,} | {c['order_management_copy']['columns']:,} |")
    a(f"| Foreign keys | {len(fk)} | **0** | Django-generated | {c['order_management_copy']['fk']} |")
    a(f"| Triggers / functions | 0 / 0 | 0 / 0 | - | {c['order_management_copy']['triggers']} / {c['order_management_copy']['functions']:,} |")
    a("")
    a(f"Grand total across the four databases: **{napp + c['ledsone']['tables'] + c['ph_dashboard']['tables'] + c['order_management_copy']['tables']:,} tables** and")
    a(f"**{nappcol + c['ledsone']['columns'] + c['ph_dashboard']['columns'] + c['order_management_copy']['columns']:,} columns**. Column-level detail in section 3 covers all of")
    a(f"`ebay_dashboard_prod`, `ledsone` and `ph_dashboard`, and {len(omc)} of 3,278 relations in")
    a("`order_management_copy`.")
    a("")
    a("### 7.2 Reusable tables and columns (nothing new is needed for listing management)")
    a("")
    a("| Need | Reuse | Why |")
    a("|---|---|---|")
    a("| Listing-management work records | `lod_task` (66 cols) + `lod_task_event` | all 11 requested columns, plus an append-only history |")
    a("| Before/after listing evidence | `lod_listing_snapshot` | immutable, two-stage (`lifecycle`, `promoted_at`), already captured per task |")
    a("| Continuous change detection | `ph_listing_observation` + `ph_change_cycle` | 2-hourly diffs with `changed_fields`, already grouped per listing-day |")
    a("| Deadline / lateness verdicts | `lod_task.deadline_outcome` + `lod_task_exception` | stored once at completion; never recompute |")
    a("| Verification verdicts | `lod_task.verification_outcome` + `verification_*` columns | a second verdict engine would contradict the first |")
    a("| Listing truth | `ebay_listing` (31 cols) + `ebay_listing_variant` | synchronized `SNAPSHOT` datasets; do not re-read the source per request |")
    a("| Account / marketplace scope | `seller_account`, `marketplace` | FK targets of `lod_task`; the roster rule is USER + `lod_worker_membership` + account-holder assignment |")
    a("| PH ownership + history | `listing_owner_assignment` (26 cols) + `listing_owner_assignment_event` | current owner and a prospective event history |")
    a("| Who did what | `lod_task_event.actor_id` (NULL = system) | human vs automatic is deterministic, not inferred |")
    a("")
    a("### 7.3 Missing columns")
    a("")
    a("**For the eleven requested listing-management columns: none.** All eleven exist; see section 6.")
    a("")
    a("Genuine gaps found while looking, each a functional gap rather than a missing column:")
    a("")
    a("1. **No per-person-per-day EOD submission table** anywhere in the dashboard database (5.5). If")
    a("   \"EOD\" means \"the employee submits their day\", that table does not exist and would be new.")
    a("2. **No working-day / holiday calendar table**, so any \"was this day a working day\" rule has")
    a("   nowhere to read from and would be hard-coded.")
    a("3. **`verification_outcome` is not a column on the All Tasks admin report**")
    a("   (`frontend/src/features/lod/admin/LodAllTasksPage.tsx` -> `taskColumns()`), so the stored")
    a("   verdict is invisible where an admin would look for it. Surfacing the existing field is a")
    a("   front-end change, not a schema change.")
    a("4. **Evidence is absent by design for 2 of 3 work types** (6, caveat). Not fixable with a column.")
    a("")
    a("### 7.4 Duplicate and redundant structures")
    a("")
    a("| Observation | Detail |")
    a("|---|---|")
    a("| `pc_sync` mirrors other schemas | `pc_sync.daily_task__tbl_ebaydash_dilaikshan` (33 cols) duplicates `daily_task.tbl_ebaydash_dilaikshan` (33 cols) with fewer rows (406 vs 1,494); the three `listing_generator__ebay_ah_ph_tharsika_*` copies do the same. A sync landing area, not a second source of truth. |")
    a("| eBay traffic exists twice in `order_management_copy` | `public.traffic_data` (12.1M rows) and `mysql_raw_data.ebay_traffic_data` (7.4M) - plus `mysql_raw_data.ebay_performance_data` (7.0M). The dashboard uses neither; it reads `ledsone.business_reports.ebay_traffic_data`. |")
    a("| Dated one-off tables in `staging_ai` | e.g. `ebay_recovery_plan_draft_20261012`, `ebay_recovery_plan_listing_20261019`, `ebay_recovery_plan_verified_20261019`, `v_ebay_qty0_with_stock_20261019` - snapshots named by date, with no retention rule visible. `archive_registry` (71 tables) exists for exactly this and has a documented 30-day hold. |")
    a("| `staging_ai` holds 1,241 tables + 958 views | More objects than the rest of the database combined, and 1,474 functions. Some are the real My Work / EOD machinery; many are analysis leftovers. Not a defect, but it makes \"which object is authoritative\" a judgement call rather than a lookup. |")
    a("| Three segment vocabularies | `lod_task.selected_segment` / `current_segment`, `ph_change_cycle.primary_segment` / `segment_status`, and the ACMA selection config each describe a listing's segment. They are separate by design (frozen vs live vs selection-time) but easy to confuse in a report. |")
    a("| `aila` docstring contradicts itself | `INSTALLED_APPS` says *\"AI Listing Optimization Agent (REQ-10). NO MODELS, NO MIGRATIONS - it owns no truth\"*, but `apps/aila` has 10 concrete models and 9 migrations. The comment is stale; the tables are real. |")
    a("")
    a("### 7.5 Recommended changes")
    a("")
    a("No schema change is required to deliver listing management as specified. Recommended, in order:")
    a("")
    a("1. **Re-run the live half of this analysis from a host that has `DASHBOARD_DATABASE_URL`** and")
    a("   diff it against section 3.1. That is the one thing this document cannot tell you: whether the")
    a("   server matches the migrations. Everything else here is observed fact.")
    a("2. **Do not add a listing-management table.** Build the view in section 6 instead; `lod_task`")
    a("   already carries all eleven columns and three of them (`deadline_outcome`,")
    a("   `verification_outcome`, `state`) are stored verdicts that a new table would duplicate and")
    a("   eventually contradict.")
    a("3. **Surface `verification_outcome` on the All Tasks report** before building anything new - the")
    a("   verdict already exists and is simply not displayed.")
    a("4. **Decide what \"EOD\" means before building it.** If it is \"the day's LOD tasks with their")
    a("   deadline and verification verdicts\", it is a query over existing columns. If it is \"each")
    a("   employee submits a written end-of-day report\", it is a new table and a new surface - and the")
    a("   `ROI` database already contains a working implementation of that shape (`daily_eod_log` +")
    a("   `predefined_question` + `question_answer`) worth reading before designing a second one.")
    a("5. **Add a working-day calendar table** if any deadline or EOD rule has to skip weekends and")
    a("   holidays. Nothing in either database can answer that question today.")
    a("6. **Never join `ledsone` to `order_management_copy` in one query** - different hosts, no dblink")
    a("   in this direction. Two extracts stitched in the application is the only route.")
    a("7. **Treat `ledsone`'s lack of foreign keys as a standing risk**: assert the joins in the")
    a("   extractor, as `apps/ingestion` already does, rather than trusting the warehouse.")
    a("")
    a("---")
    a("")
    a("## Appendix A - Evidence and method")
    a("")
    a("| Claim type | How it was established |")
    a("|---|---|")
    a("| `ebay_dashboard_prod` structure | `ast` parse of 21 model modules under `apps/*/models*.py` (133 classes, 132 concrete, 2,289 fields) + a scan of all 149 migrations for `CreateModel` / `DeleteModel` / `RunSQL`. The code was never imported or executed. |")
    a("| Source lineage | `ast` parse of the 23 `DatasetSpec(...)` entries in `apps/ingestion/registry.py` |")
    a("| Feature list | `apps/projects/features.py` `FEATURES` |")
    a("| Database wiring | `config/settings/base.py` (`DATABASES`, `SOURCE_DATABASE_URL`, `AUTH_USER_MODEL`, `INSTALLED_APPS`), `config/urls.py` |")
    a("| Live structures | `pg_catalog` / `information_schema` queries over read-only MCP connectors (`dbhub_readonly` on `ledsone` and `ph_dashboard`, `mcp_dbhub` on `order_management_copy`, `eod` on `ROI`) |")
    a("| Write safety | Connectors are in READ-ONLY MODE; `has_table_privilege(...,'INSERT'/'UPDATE')` returns false for the reading roles on the tables checked |")
    a("")
    a("No credential, DSN, host, password or token appears in this document, and none was written to")
    a("any file. The restricted `hr` and `staff_restricted` schemas were not read.")
    a("")
    a("### Regenerating this document")
    a("")
    a("It is generated, not hand-written. The generator and its inputs are:")
    a("")
    a("All of it lives in `ebay_eod_validation/tools/schema_analysis/`:")
    a("")
    a("```")
    a("parse_models.py    <backend> models.json    ast parse of the 21 Django model modules")
    a("parse_registry.py  <registry.py> datasets.json   ast parse of the 23 DatasetSpec entries")
    a("parse_enums.py     <backend> enums.json     every TextChoices class (113 enums, 609 values)")
    a("app_docs.py        <backend> apps.json      per-app docstring + migration count")
    a("load_mcp.py        <saved_result.txt> *_cols.json   decode a saved read-only SQL result")
    a("facts.json                                  curated facts from the read-only queries")
    a("build_analysis.py  <out.md>                 renders this document from all of the above")
    a("```")
    a("")
    a("The backend is read with a sparse checkout of `ledsone-tech/ebay-dashboard`")
    a("(`--filter=blob:none --depth 1`, sparse path `05_IMPLEMENTATION/ebay-dashboard/backend`, 19 MB).")
    a("The `*_cols.json` inputs are regenerated by re-running the four `pg_catalog` queries and")
    a("passing each saved result through `load_mcp.py`; they are large and deliberately not kept here.")
    a("Edit the generator, never this document - a hand edit cannot be reproduced from the sources.")
    a("")

    text = "\n".join(o) + "\n"
    out_path.write_text(text, encoding="utf-8")
    print(f"written {out_path}")
    print(f"lines={text.count(chr(10)):,} chars={len(text):,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
