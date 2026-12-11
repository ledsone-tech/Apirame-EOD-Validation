"""Verify what the production deployment actually serves.

Checks the live site rather than the build log, because a successful
upload is not evidence that a page renders. Reads the credential from
~/.eod_secrets/vercel_production_env.json and prints no password.

    python 06_QA/verify_uiux_deploy.py --expect 3501089
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

#: Which deployment to verify. Overridable, so this script cannot
#: report PASS against one site while someone believes it checked
#: another - and so a second environment needs no edit here.
SITE = os.environ.get(
    "EOD_VERIFY_SITE",
    "https://yarl-eod-validation-preview.vercel.app").rstrip("/")
SECRET = pathlib.Path.home() / ".eod_secrets" / "vercel_production_env.json"


def credential(role="manager"):
    """Return (username, password) for one role.

    PH_USERS is itself a JSON string - an object keyed by username,
    each with its own password and permission - so it is parsed, not
    split on commas. Nothing here is printed.
    """
    raw = json.loads(SECRET.read_text(encoding="utf-8"))
    users = raw["PH_USERS"]
    if isinstance(users, str):
        users = json.loads(users)
    if role in users:
        entry = users[role]
    else:
        role, entry = next(iter(users.items()))
    if isinstance(entry, dict):
        return role, entry.get("password", "")
    return role, str(entry)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--expect", default="", help="expected build stamp short sha")
    args = ap.parse_args(argv)

    from playwright.sync_api import sync_playwright

    user, password = credential()
    results = []

    def record(name, ok, detail=""):
        results.append((name, ok, detail))
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f" - {detail}" if detail else ""))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1100})

        page.goto(f"{SITE}/login/", wait_until="networkidle")
        page.fill("input[name=username]", user)
        page.fill("input[name=password]", password)
        page.click("button[type=submit], input[type=submit]")
        page.wait_for_load_state("networkidle")
        record("sign in", "login" not in page.url, page.url.split("/")[-2:][0])

        # Build stamp: which commit is actually serving.
        page.goto(f"{SITE}/department-eod/schedules/", wait_until="networkidle")
        body = page.content()
        stamp = ""
        for token in (args.expect,):
            if token and token in body:
                stamp = token
        record("build stamp", bool(stamp) if args.expect else True,
               f"expected {args.expect}, "
               f"{'found' if stamp else 'NOT found'}")

        # The redesigned workspace.
        page.goto(f"{SITE}/department-eod/ph/?tab=validation",
                  wait_until="networkidle")
        html = page.content()
        record("PH workspace renders", page.url.endswith("tab=validation")
               or "ph/" in page.url)
        record("KPI cards present", "kpi-value" in html and
               "EMPLOYEES" in html.upper())
        record("no fabricated verdicts",
               "PASS/FAIL" not in html and "REVIEW</" not in html)
        record("sidebar lists teams", "YOUR TEAM" in html.upper())
        record("Export CSV offered", "Export CSV" in html)
        record("column picker offered", "Choose columns" in html)

        # The export is the one that must not widen a role's view.
        rows = page.evaluate("""async () => {
            const r = await fetch('/department-eod/ph/export.csv'
                                  + '?team=team18&tab=validation');
            return { status: r.status,
                     count: r.headers.get('X-Row-Count'),
                     type: r.headers.get('content-type') };
        }""")
        record("CSV export", rows["status"] == 200,
               f"status {rows['status']}, rows {rows['count']}")

        # Add Task proves the task_issuer import still resolves, since
        # views.py imports it at module level.
        page.goto(f"{SITE}/department-eod/ph/add-task/",
                  wait_until="networkidle")
        record("Add Task page", "add-task" in page.url
               and "Server Error" not in page.content())

        browser.close()

    ok = sum(1 for _, good, _ in results if good)
    print(f"\n  {ok}/{len(results)} checks passed")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
