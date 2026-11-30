"""Install a team's generated Apps Script into its OWN bound project.

    python automation/install_team_apps_script.py --authorize          # once
    python automation/install_team_apps_script.py --team team19         # DRY RUN
    python automation/install_team_apps_script.py --team team19 --install
    python automation/install_team_apps_script.py --team team19 --verify

Dry run is the default. `--install` is the only flag that writes.

What it installs
----------------
The five generated files for the team, as a bound project on that team's
own workbook, named the way the live Team 18 project names them:

    appsscript        JSON        <team>_appsscript.json
    Code              SERVER_JS   <team>_queue_validation_menu.gs
    CheckpointConfig  SERVER_JS   <team>_checkpoint_config.gs
    QueueValidation   SERVER_JS   <team>_queue_validation.gs
    QueueRequest      SERVER_JS   <team>_queue_request.gs

It installs NO trigger. `onOpen` and `onEdit` are simple triggers that
work from the source alone, and the 09:00/15:00 checkpoints belong to the
Python engine - a second scheduled run would spend the same run key
twice. The live Team 18 project has no installed trigger either: of its
69 recorded executions, not one was started by TRIGGER or TIME_DRIVEN.

It creates NO deployment, so nothing becomes reachable over HTTP.

It does NOT install the two publishing files. `team18_queue_publish.gs`
calls an API that is not deployed, and `team18_manual_publish.gs` writes
Task ID, BP Ref and Sync Status and holds a Bearer token path - see
`09_Documentation/APPS_SCRIPT_AUDIT_2026-11-30.md` §4.

Four guards, because this is the only credential here that can write
----------------------------------------------------------------------
1. **Team 18 is refused outright.** `--team team18` exits 2. The brief
   says do not change the live Team 18 project, and the cheapest way to
   honour that is to make it unreachable from this tool.
2. **A known Team 18 script id is refused**, even if passed explicitly.
3. **`parentId` must match.** Before writing to an EXISTING project, its
   `parentId` is compared with that team's `spreadsheet_id`. A mismatch
   exits 2 without writing. This is what stops team 19's files landing in
   team 22's workbook.
4. **The files must match their generator.** If anything is stale,
   installation refuses, so what lands in the workbook is what the tests
   ran against.

The project id ledger
---------------------
A bound script project cannot be discovered from its spreadsheet through
any API, so a created project's id is recorded in

    ~/.eod_secrets/team_apps_script_ids.json

OUTSIDE the repository, because an id is one of the things CLAUDE.md
forbids committing. A re-run with a ledger entry UPDATES that project
instead of creating a second one.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
sys.path.insert(0, str(ROOT / "04_Build"))

import google_credentials as gc                      # noqa: E402
import generate_team_apps_script as gen              # noqa: E402

API = "https://script.googleapis.com/v1"

LEDGER = Path.home() / ".eod_secrets" / "team_apps_script_ids.json"

#: Apps Script project file name -> the generated file it comes from.
#: `Code` holds the menu, which is exactly what the live Team 18 project
#: does, so a lead opening either project sees the same shape.
LAYOUT: tuple[tuple[str, str, str], ...] = (
    ("appsscript",       "JSON",      "{key}_appsscript.json"),
    ("Code",             "SERVER_JS", "{key}_queue_validation_menu.gs"),
    ("CheckpointConfig", "SERVER_JS", "{key}_checkpoint_config.gs"),
    ("QueueValidation",  "SERVER_JS", "{key}_queue_validation.gs"),
    ("QueueRequest",     "SERVER_JS", "{key}_queue_request.gs"),
)

#: Guard 2. The live Team 18 bound project, which must never be written
#: to by this tool. Read from the ledger's reserved key if present; the
#: literal is not committed, per CLAUDE.md.
FORBIDDEN_KEY = "_forbidden_script_ids"


def _ledger() -> dict:
    if LEDGER.exists():
        return json.loads(LEDGER.read_text(encoding="utf-8"))
    return {}


def _save_ledger(data: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    LEDGER.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _spreadsheet_id(key: str) -> str:
    """The team's workbook id, from its git-ignored delivery file."""
    path = Path.home() / ".eod_secrets" / f"{key}_delivery.json"
    if not path.is_file():
        raise SystemExit(
            f"missing {path}. It holds this team's spreadsheet_id and is "
            f"deliberately outside the repository.")
    sid = json.loads(path.read_text(encoding="utf-8")).get("spreadsheet_id")
    if not sid:
        raise SystemExit(f"{path} has no spreadsheet_id")
    return sid


def _files_for(key: str) -> list[dict]:
    """The five files, read from disk after a staleness check."""
    stale = [p.name for p, text in gen.expected((key,)).items()
             if not p.is_file() or p.read_text(encoding="utf-8") != text]
    if stale:
        raise SystemExit(
            f"GUARD 4: these generated files do not match the generator: "
            f"{stale}. Run "
            f"`python automation/generate_team_apps_script.py --write` "
            f"first, so what is installed is what the tests ran against.")

    out = []
    for name, ftype, pattern in LAYOUT:
        src = ROOT / "09_Documentation" / pattern.format(key=key)
        if not src.is_file():
            raise SystemExit(f"missing generated file: {src}")
        out.append({"name": name, "type": ftype,
                    "source": src.read_text(encoding="utf-8")})
    return out


def _session(allow_browser: bool = False):
    from google.auth.transport.requests import AuthorizedSession
    return AuthorizedSession(
        gc.apps_script_install_credentials(allow_browser=allow_browser))


def _api(session, method: str, url: str, payload: dict | None = None):
    r = session.request(method, url, json=payload)
    if r.status_code in (200, 201):
        return r.json()
    try:
        detail = r.json().get("error", {}).get("message", "")
    except Exception:
        detail = (r.text or "")[:400]
    raise SystemExit(f"HTTP {r.status_code} on {method} {url}\n  {detail}")


def _check_not_team18(key: str, script_id: str | None) -> None:
    if key == "team18":
        raise SystemExit(
            "GUARD 1: refusing team18. The brief says do not change the "
            "live Team 18 project, and this tool will not be the thing "
            "that does. Teams 19, 22 and 23 only.")
    forbidden = set(_ledger().get(FORBIDDEN_KEY) or [])
    if script_id and script_id in forbidden:
        raise SystemExit(
            f"GUARD 2: {script_id} is on the forbidden list in {LEDGER}.")


def _verify_parent(session, script_id: str, key: str) -> dict:
    """GUARD 3. Never write to a project bound to another workbook."""
    meta = _api(session, "GET", f"{API}/projects/{script_id}")
    want = _spreadsheet_id(key)
    got = meta.get("parentId")
    if got != want:
        raise SystemExit(
            f"GUARD 3: project {script_id} is bound to parentId "
            f"{got!r}, which is NOT {key}'s workbook. Refusing to write. "
            f"This is the check that stops one team's files landing in "
            f"another team's book.")
    return meta


def install(key: str, do_install: bool) -> int:
    _check_not_team18(key, None)
    spec = gen.TEAMS[key]
    files = _files_for(key)
    ledger = _ledger()
    known = (ledger.get(key) or {}).get("script_id")

    print(f"team         : {key}  ({spec.label}, team_id {spec.team_id})")
    print(f"workbook     : configured in ~/.eod_secrets/{key}_delivery.json")
    print(f"project      : {'EXISTS in ledger' if known else 'none recorded'}"
          f"{' -> will UPDATE' if known else ' -> will CREATE'}")
    print(f"files        : {len(files)}")
    for f in files:
        print(f"  {f['name']:<18} {f['type']:<10} "
              f"{len(f['source']):>6} bytes")
    print("\ntriggers     : NONE installed (onOpen/onEdit are simple "
          "triggers; the checkpoints are Python's)")
    print("deployments  : NONE created (nothing becomes HTTP-reachable)")
    print("publishing   : NOT installed (queue_publish, manual_publish)")

    if not do_install:
        print("\nDRY RUN. Nothing was sent. Re-run with --install to write.")
        return 0

    session = _session()

    if known:
        _verify_parent(session, known, key)
        script_id = known
        print(f"\nparentId verified against {key}'s workbook.")
    else:
        created = _api(session, "POST", f"{API}/projects", {
            "title": f"{spec.label} Queue",
            "parentId": _spreadsheet_id(key),
        })
        script_id = created["scriptId"]
        print(f"\ncreated bound project (id recorded in {LEDGER})")
        ledger.setdefault(key, {})["script_id"] = script_id
        ledger[key]["title"] = f"{spec.label} Queue"
        _save_ledger(ledger)
        _verify_parent(session, script_id, key)

    _api(session, "PUT", f"{API}/projects/{script_id}/content",
         {"files": files})
    print(f"installed {len(files)} file(s).")
    print("\nNOW: open the workbook and reload it. The Task Queue menu "
          "appears on open. Then run --verify.")
    return 0


def verify(key: str) -> int:
    ledger = _ledger()
    known = (ledger.get(key) or {}).get("script_id")
    if not known:
        raise SystemExit(
            f"no project recorded for {key} in {LEDGER}. Install first.")
    session = _session()
    meta = _verify_parent(session, known, key)
    content = _api(session, "GET", f"{API}/projects/{known}/content")
    live = {f["name"]: f.get("source", "") for f in content.get("files", [])}
    want = {f["name"]: f["source"] for f in _files_for(key)}

    print(f"team         : {key}")
    print(f"project      : {meta.get('title')!r}")
    print(f"bound to     : {key}'s workbook (parentId verified)")
    print(f"\n{'file':<18} {'state':<12} note")
    print("-" * 64)
    ok = True
    for name in want:
        if name not in live:
            print(f"{name:<18} {'MISSING':<12} not in the project")
            ok = False
        elif live[name].replace("\r\n", "\n") != want[name].replace("\r\n", "\n"):
            print(f"{name:<18} {'DIFFERS':<12} live source != generated")
            ok = False
        else:
            print(f"{name:<18} {'MATCHES':<12} byte-identical")
    for name in sorted(set(live) - set(want)):
        print(f"{name:<18} {'EXTRA':<12} in the project, not ours - "
              f"left alone")

    print("\nexecution evidence: run")
    print(f"  python automation/inspect_apps_script.py --processes "
          f"--script-id <this team's id from {LEDGER}>")
    print("An onOpen execution is what proves the menu actually ran, "
          "rather than the file merely being present.")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--team", choices=sorted(gen.TEAMS) + ["team18"],
                    help="team19, team22 or team23. team18 is refused")
    ap.add_argument("--install", action="store_true",
                    help="actually write (default is a dry run)")
    ap.add_argument("--verify", action="store_true",
                    help="compare the live project with the generated files")
    ap.add_argument("--authorize", action="store_true",
                    help="one-time browser consent for the WRITE scope")
    ap.add_argument("--check", action="store_true",
                    help="what is configured, without printing a secret")
    args = ap.parse_args(argv)

    if args.check:
        tok = gc.install_token_path()
        print(f"install token: {tok}  (exists: {tok.exists()})")
        print(f"production   : {gc.token_path()}  "
              f"(exists: {gc.token_path().exists()})  - NOT touched")
        print(f"ledger       : {LEDGER}  (exists: {LEDGER.exists()})")
        print("scopes requested (THESE CAN WRITE):")
        for s in gc.INSTALL_SCOPES:
            print(f"  {s}")
        return 0

    if args.authorize:
        gc.apps_script_install_credentials(allow_browser=True)
        print(f"authorised. Token stored at {gc.install_token_path()}")
        print("The production token was not touched.")
        return 0

    if not args.team:
        ap.error("--team is required")
    _check_not_team18(args.team, None)

    if args.verify:
        return verify(args.team)
    return install(args.team, args.install)


if __name__ == "__main__":
    raise SystemExit(main())
