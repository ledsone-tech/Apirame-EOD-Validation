"""Read a Google Apps Script project, its files and its EXECUTION HISTORY.

Read-only. This tool cannot change a project, install a trigger or create
a deployment: the credential it builds carries three read scopes plus the
spreadsheet scope, and no `script.projects` write scope exists in it.

    python automation/inspect_apps_script.py --authorize       # once, browser
    python automation/inspect_apps_script.py --check           # token state
    python automation/inspect_apps_script.py --processes        # WHAT HAS RUN
    python automation/inspect_apps_script.py --script-id <ID>   # files + source
    python automation/inspect_apps_script.py --script-id <ID> --save-dir <d>

Why this exists
---------------
`09_Documentation/APPS_SCRIPT_AUDIT_2026-11-30.md` records every statement
about the live Team 18 project as NOT VERIFIED, because the stored token
carried `auth/spreadsheets` only. The account owner turned the Google Apps
Script API on, so the blocker can be lifted - for READING. Nothing here
deploys.

Two questions it answers that nothing else could
------------------------------------------------
1. **What is in `team18_manual_publish.gs`?** A file exists in the live
   bound project with no counterpart in this repository, no generator and
   no test. `--script-id <ID>` prints its source. Finding A of the audit.

2. **Has anything ever actually run?** `--processes` lists the user's
   script executions: the function, how it was started (`TRIGGER`, `MENU`,
   `EDITOR`, `WEBAPP`, ...), the status and the duration. "A file exists"
   is not evidence that it works, and this is the evidence.

Finding the script id of a BOUND project
----------------------------------------
There is no API that maps a spreadsheet to the script bound to it, so the
id has to come from somewhere. Two ways:

* Open the workbook -> **Extensions -> Apps Script**. The editor URL is
  `https://script.google.com/.../projects/<SCRIPT_ID>/edit`, or the older
  `https://script.google.com/d/<SCRIPT_ID>/edit`. Copy that id.
* Run `--processes` first. Every execution carries its project's name and
  id, so any project that has EVER run is discoverable without the URL -
  and a project that appears nowhere in that list has never run, which is
  itself a finding.

Nothing is written into the repository
--------------------------------------
`--save-dir` is optional and defaults to nothing: without it, only names,
sizes and function lists are printed. Live source may contain a url, a
token or a staff name, and CLAUDE.md forbids committing any of them, so
the recommended destination is outside the repo, next to the other
secrets:

    --save-dir ~/.eod_secrets/apps_script_live
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc  # noqa: E402

API = "https://script.googleapis.com/v1"

#: How a process was started. Printed verbatim; this list is for the
#: reader, not a filter, so an unfamiliar value is never hidden.
_PROCESS_TYPE_MEANING = {
    "TRIGGER": "an INSTALLED TRIGGER fired it",
    "TIME_DRIVEN": "a time-driven trigger fired it",
    "EVENT_DRIVEN": "a sheet/form event fired it",
    "MENU": "somebody clicked a custom menu item",
    "EDITOR": "somebody pressed Run in the Apps Script editor",
    "WEBAPP": "an HTTP request to a deployed web app",
    "EXECUTION_API": "a call to the Apps Script Execution API",
    "SIMPLE_TRIGGER": "a simple trigger (onOpen/onEdit) ran it",
    "ADDON": "an add-on invoked it",
}


def _session(allow_browser: bool = False):
    """An authorised HTTP session over the read-only audit credential."""
    from google.auth.transport.requests import AuthorizedSession
    creds = gc.apps_script_credentials(allow_browser=allow_browser)
    return AuthorizedSession(creds)


def _get(session, url: str, params: dict | None = None):
    """One GET, with the API's own error text surfaced rather than a stack.

    A 403 here is almost always one of two things and the message says
    which: the Apps Script API switched off for this user, or a scope the
    token does not carry. Neither means the project is absent, and that
    distinction is the whole point of this tool.
    """
    r = session.get(url, params=params or {})
    if r.status_code == 200:
        return r.json()

    detail = ""
    try:
        detail = r.json().get("error", {}).get("message", "")
    except Exception:
        detail = (r.text or "")[:400]

    if r.status_code == 403:
        hint = ("403. Either the Google Apps Script API is off for this "
                "user (script.google.com/home/usersettings) or the token "
                "lacks a scope - re-run --authorize.")
    elif r.status_code == 404:
        hint = ("404. No project with that id is visible TO THIS ACCOUNT. "
                "That is not proof it does not exist: a bound project "
                "belongs to the spreadsheet's owner, so check you are "
                "signed in as the owner.")
    elif r.status_code == 401:
        hint = "401. The token is not valid. Re-run --authorize."
    else:
        hint = f"HTTP {r.status_code}."

    raise SystemExit(f"{hint}\n  url   : {url}\n  detail: {detail}")


def _functions(source: str) -> list[str]:
    return re.findall(r"^function\s+([A-Za-z0-9_]+)", source, re.M)


# ---------------------------------------------------------------------------
# Project content
# ---------------------------------------------------------------------------

def show_project(session, script_id: str, save_dir: Path | None,
                 show_source: bool) -> int:
    meta = _get(session, f"{API}/projects/{script_id}")
    print(f"project      : {meta.get('title')!r}")
    print(f"script id    : {meta.get('scriptId')}")
    print(f"created      : {meta.get('createTime')}")
    print(f"updated      : {meta.get('updateTime')}")
    parent = meta.get("parentId")
    # A parentId is what makes it CONTAINER-BOUND. Its absence means
    # standalone - the distinction the earlier audit turned on.
    print(f"parent id    : {parent or '(none - STANDALONE project)'}")
    print(f"bound?       : {'CONTAINER-BOUND' if parent else 'STANDALONE'}")

    content = _get(session, f"{API}/projects/{script_id}/content")
    files = content.get("files", [])
    print(f"\nfiles        : {len(files)}")
    print(f"{'name':<34} {'type':<10} {'bytes':>8}  functions")
    print("-" * 78)

    in_repo = {p.name for p in (ROOT / "09_Documentation").glob("*.gs")}
    unmanaged = []
    for f in sorted(files, key=lambda x: x.get("name", "")):
        name, ftype = f.get("name", ""), f.get("type", "")
        src = f.get("source", "") or ""
        fns = _functions(src)
        print(f"{name:<34} {ftype:<10} {len(src):>8}  {len(fns)}")
        if ftype == "SERVER_JS" and f"{name}.gs" not in in_repo:
            unmanaged.append(name)

    if unmanaged:
        print("\nNOT IN THIS REPOSITORY (no generator, no test, no docs):")
        for name in unmanaged:
            print(f"  {name}.gs")
        print("  ^ the repository is not the source of truth for this "
              "project. Read these before trusting any statement about "
              "what it does.")

    if save_dir:
        save_dir = save_dir.expanduser()
        try:
            save_dir.relative_to(ROOT)
        except ValueError:
            pass
        else:
            raise SystemExit(
                f"refusing to save live source inside the repository "
                f"({save_dir}). It may hold a url, a token or a staff "
                f"name, and CLAUDE.md forbids committing any of them. "
                f"Use a path outside the repo, e.g. "
                f"~/.eod_secrets/apps_script_live")
        save_dir.mkdir(parents=True, exist_ok=True)
        for f in files:
            ext = {"SERVER_JS": ".gs", "HTML": ".html",
                   "JSON": ".json"}.get(f.get("type", ""), ".txt")
            dest = save_dir / f"{f.get('name')}{ext}"
            dest.write_text(f.get("source", "") or "", encoding="utf-8")
        print(f"\nsaved {len(files)} file(s) to {save_dir}")

    if show_source:
        for f in sorted(files, key=lambda x: x.get("name", "")):
            print("\n" + "=" * 78)
            print(f"  {f.get('name')}  ({f.get('type')})")
            print("=" * 78)
            print(f.get("source", "") or "(empty)")

    return 0


# ---------------------------------------------------------------------------
# Execution history - the evidence
# ---------------------------------------------------------------------------

def show_processes(session, script_id: str | None, limit: int) -> int:
    if script_id:
        url = f"{API}/processes:listScriptProcesses"
        params = {"scriptId": script_id, "pageSize": min(limit, 50)}
        key = "processes"
    else:
        url = f"{API}/processes"
        params = {"pageSize": min(limit, 50)}
        key = "processes"

    rows, token, pages = [], None, 0
    while len(rows) < limit and pages < 20:
        if token:
            params["pageToken"] = token
        data = _get(session, url, params)
        rows.extend(data.get(key, []))
        token = data.get("nextPageToken")
        pages += 1
        if not token:
            break

    rows = rows[:limit]
    if not rows:
        print("NO EXECUTIONS RECORDED.")
        print("  Apps Script keeps roughly the last 30 days, so this means "
              "nothing has run recently - not necessarily never.")
        print("  It is still the only direct evidence available, and it is "
              "NEGATIVE: do not report a function as working.")
        return 0

    print(f"{len(rows)} execution(s), newest first\n")
    print(f"{'started':<22} {'project':<26} {'function':<24} "
          f"{'how':<14} {'status':<12} dur")
    print("-" * 110)
    projects: dict[str, str] = {}
    for p in rows:
        proj = p.get("projectName") or "(unnamed)"
        projects[proj] = p.get("scriptId") or ""
        print(f"{str(p.get('startTime'))[:19]:<22} {proj[:25]:<26} "
              f"{str(p.get('functionName'))[:23]:<24} "
              f"{str(p.get('processType'))[:13]:<14} "
              f"{str(p.get('processStatus'))[:11]:<12} "
              f"{p.get('duration', '')}")

    kinds = sorted({str(p.get("processType")) for p in rows})
    print("\nhow these were started:")
    for k in kinds:
        meaning = _PROCESS_TYPE_MEANING.get(k, "(unrecognised process type)")
        print(f"  {k:<16} {meaning}")
    trigger_kinds = {"TRIGGER", "TIME_DRIVEN", "EVENT_DRIVEN"}
    if trigger_kinds & set(kinds):
        print("  ^ a trigger-started execution is PROOF an installed "
              "trigger exists. The API cannot list triggers directly.")
    else:
        print("  ^ no trigger-started execution here, which is consistent "
              "with no installed trigger - but is not proof of one's "
              "absence.")

    if not script_id:
        print("\nscript projects discovered (usable as --script-id):")
        for name, sid in sorted(projects.items()):
            print(f"  {sid or '(no id)'}  {name}")
    return 0


# ---------------------------------------------------------------------------
# Deployments
# ---------------------------------------------------------------------------

def show_deployments(session, script_id: str) -> int:
    data = _get(session, f"{API}/projects/{script_id}/deployments",
                {"pageSize": 50})
    deps = data.get("deployments", [])
    if not deps:
        print("no deployments. Nothing is published as a web app or API "
              "executable, so nothing is reachable over HTTP.")
        return 0
    # A deployment is NOT automatically reachable. Every bound project has
    # an implicit HEAD deployment with no entry points, and the list
    # endpoint omits entryPoints - so the count alone says nothing. What
    # makes a project reachable over HTTP is an entry point, which is why
    # each deployment is fetched individually here.
    print(f"{len(deps)} deployment(s). A deployment is only reachable if "
          f"it has an ENTRY POINT; the count alone means nothing.")
    reachable = 0
    for d in deps:
        cfg = d.get("deploymentConfig", {})
        dep_id = d.get("deploymentId")
        version = cfg.get("versionNumber")
        detail = _get(session,
                      f"{API}/projects/{script_id}/deployments/{dep_id}")
        entries = detail.get("entryPoints", []) or []
        label = f"v{version}" if version else "HEAD (no version)"
        print(f"\n  {dep_id}  {label}  {cfg.get('description') or ''}")
        if not entries:
            print("      no entry points - NOT reachable over HTTP. This is "
                  "the implicit HEAD deployment every project has.")
            continue
        for e in entries:
            reachable += 1
            kind = e.get("entryPointType")
            body = e.get("webApp") or e.get("executionApi") or {}
            print(f"      {kind}  {json.dumps(body)}")
            if kind == "WEB_APP":
                access = (body.get("entryPointConfig") or {}).get("access")
                print(f"      ^ WEB APP, access={access}. If this is "
                      f"ANYONE or ANYONE_ANONYMOUS it is open to the "
                      f"internet - check what doGet/doPost do.")
    print(f"\n{reachable} HTTP-reachable entry point(s) in total.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--authorize", action="store_true",
                    help="one-time browser consent for the read-only "
                         "Apps Script scopes (separate token file)")
    ap.add_argument("--check", action="store_true",
                    help="what is configured, without printing a secret")
    ap.add_argument("--script-id", default=None,
                    help="the project to read; see the module docstring")
    ap.add_argument("--processes", action="store_true",
                    help="execution history. With no --script-id, every "
                         "project this account has run")
    ap.add_argument("--deployments", action="store_true",
                    help="web app / API executable deployments")
    ap.add_argument("--source", action="store_true",
                    help="print every file's full source to stdout")
    ap.add_argument("--save-dir", default=None,
                    help="write each file here; must be OUTSIDE the repo")
    ap.add_argument("--limit", type=int, default=50,
                    help="max executions to list (default 50)")
    args = ap.parse_args(argv)

    if args.check:
        tok = gc.audit_token_path()
        print(f"audit token  : {tok}  (exists: {tok.exists()})")
        print(f"production   : {gc.token_path()}  "
              f"(exists: {gc.token_path().exists()})  - NOT touched by this tool")
        print("scopes requested:")
        for s in gc.AUDIT_SCOPES:
            print(f"  {s}")
        print("\nno write scope is requested: this tool cannot change a "
              "project, install a trigger or deploy.")
        return 0

    if args.authorize:
        gc.apps_script_credentials(allow_browser=True)
        print(f"authorised. Token stored at {gc.audit_token_path()}")
        print("The production token was not touched; the 09:00 and 15:00 "
              "jobs keep using it unchanged.")
        return 0

    if not (args.processes or args.script_id):
        ap.error("nothing to do: pass --processes, --script-id, --check "
                 "or --authorize")

    session = _session()

    if args.processes:
        rc = show_processes(session, args.script_id, args.limit)
        if args.script_id:
            print("")
    if args.script_id and not args.deployments:
        rc = show_project(session, args.script_id,
                          Path(args.save_dir) if args.save_dir else None,
                          args.source)
    if args.script_id and args.deployments:
        rc = show_deployments(session, args.script_id)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
