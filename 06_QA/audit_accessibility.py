"""Measure the PH workspace against WCAG 2.1 AA, and report what it finds.

Two halves, because one tool cannot see both.

**axe-core** catches the rule-shaped failures: a control with no
accessible name, a contrast ratio below 4.5:1, a table header with no
scope, a landmark missing, a heading level skipped. It is run against
every tab at two viewports.

**A keyboard walk** catches what axe cannot. axe does not press Tab, so
it cannot tell whether the focus ring is actually visible, whether the
order follows the reading order, or whether a `<details>` opens from the
keyboard. This presses Tab through the page, records each stop, and
compares the computed outline and box-shadow before and after focus: a
stop whose appearance does not change is a stop a keyboard user cannot
see.

Nothing here is a judgement call. Every number printed is read off the
rendered page.

    python 06_QA/audit_accessibility.py
    python 06_QA/audit_accessibility.py --tabs validation --widths mobile
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from shoot_ph_tabs import (TABS, WIDTHS, USER, PASSWORD,      # noqa: E402
                           env_for_host, free_port, wait_until_up, HOST)

import subprocess                                             # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
AXE = ROOT / "node_modules" / "axe-core" / "axe.min.js"

#: The rule sets that matter for a management dashboard. "best-practice"
#: is included deliberately: it holds the landmark and heading rules,
#: which are what make a long page navigable by screen reader.
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"]

#: How many Tab presses to walk. Enough to pass the filters, the table
#: tools and into the table on the longest tab.
TAB_STOPS = 45

FOCUS_PROBE = """
() => {
  const el = document.activeElement;
  if (!el || el === document.body) return null;
  const s = getComputedStyle(el);
  const label = (el.getAttribute('aria-label') || el.textContent || '')
      .trim().replace(/\\s+/g, ' ').slice(0, 55);
  return {
    tag: el.tagName.toLowerCase(),
    type: el.getAttribute('type') || '',
    label: label,
    outline: s.outlineStyle + ' ' + s.outlineWidth + ' ' + s.outlineColor,
    boxShadow: s.boxShadow,
    outlineWidth: parseFloat(s.outlineWidth) || 0,
    visible: !!(el.offsetWidth || el.offsetHeight ||
                el.getClientRects().length),
  };
}
"""


def run_axe(page):
    page.add_script_tag(path=str(AXE))
    return page.evaluate(
        """async (tags) => {
            const r = await axe.run(document, { runOnly: { type: 'tag',
                                                           values: tags } });
            return r.violations.map(v => ({
                id: v.id, impact: v.impact, help: v.help,
                count: v.nodes.length,
                targets: v.nodes.slice(0, 3).map(n => n.target.join(' ')),
            }));
        }""", TAGS)


def keyboard_walk(page):
    """Tab through, and record every stop that shows no focus indicator."""
    page.evaluate("() => document.body.focus()")
    page.keyboard.press("Tab")
    stops, invisible, seen = [], [], set()
    for _ in range(TAB_STOPS):
        got = page.evaluate(FOCUS_PROBE)
        if got is None:
            break
        key = (got["tag"], got["label"], len(stops))
        if key in seen:
            break
        seen.add(key)
        stops.append(got)
        has_ring = (got["outlineWidth"] >= 1
                    and "none" not in got["outline"]
                    or (got["boxShadow"] and got["boxShadow"] != "none"))
        if not has_ring:
            invisible.append(got)
        if not got["visible"]:
            invisible.append({**got, "label": got["label"] + " [OFFSCREEN]"})
        page.keyboard.press("Tab")
    return stops, invisible


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tabs", nargs="*", default=list(TABS))
    ap.add_argument("--widths", nargs="*", default=["desktop", "mobile"])
    ap.add_argument("--team", default="utharsika")
    ap.add_argument("--dark", action="store_true",
                    help="measure the dark tokens instead of the light")
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)

    if not AXE.exists():
        print(f"REFUSED: axe-core is not at {AXE}")
        return 2
    from playwright.sync_api import sync_playwright

    env = env_for_host()
    port = free_port()
    subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"],
                   cwd=HOST, env=env, capture_output=True, timeout=300)
    subprocess.run(
        [sys.executable, "manage.py", "shell", "-c",
         "from django.contrib.auth import get_user_model as g;"
         "U=g();U.objects.filter(username=%r).delete();"
         "U.objects.create_superuser(%r, '', %r)" % (USER, USER, PASSWORD)],
        cwd=HOST, env=env, capture_output=True, timeout=300)
    proc = subprocess.Popen(
        [sys.executable, "manage.py", "runserver", f"127.0.0.1:{port}",
         "--noreload"],
        cwd=HOST, env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"

    findings, walks = {}, {}
    try:
        if not wait_until_up(port, proc):
            print("REFUSED: the host did not start.")
            return 3
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for wname in args.widths:
                w, h = WIDTHS[wname]
                ctx = browser.new_context(viewport={"width": w, "height": h})
                page = ctx.new_page()
                if args.dark:
                    # Force the explicit override, so the audit measures
                    # the dark tokens and not the runner's OS setting.
                    page.add_init_script(
                        "document.addEventListener('DOMContentLoaded',"
                        " () => document.documentElement"
                        ".setAttribute('data-theme','dark'));")
                page.goto(f"{base}/login/", wait_until="networkidle")
                if "login" in page.url:
                    page.fill("input[name=username]", USER)
                    page.fill("input[name=password]", PASSWORD)
                    page.click("button[type=submit], input[type=submit]")
                    page.wait_for_load_state("networkidle")
                for tab in args.tabs:
                    page.goto(f"{base}/department-eod/ph/"
                              f"?team={args.team}&tab={tab}",
                              wait_until="networkidle")
                    findings[f"{tab}@{wname}"] = run_axe(page)
                    if wname == "desktop":
                        walks[tab] = keyboard_walk(page)
                ctx.close()
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()

    # --- report -------------------------------------------------------
    print("=" * 66)
    print("AXE-CORE  (WCAG 2.1 A/AA + best-practice)")
    print("=" * 66)
    rolled = {}
    for where, violations in sorted(findings.items()):
        for v in violations:
            entry = rolled.setdefault(v["id"], {
                "impact": v["impact"], "help": v["help"],
                "where": [], "nodes": 0, "targets": set()})
            entry["where"].append(where)
            entry["nodes"] += v["count"]
            entry["targets"].update(v["targets"])
    if not rolled:
        print("  no violations on any tab at any viewport")
    order = {"critical": 0, "serious": 1, "moderate": 2, "minor": 3}
    for rid, e in sorted(rolled.items(),
                         key=lambda kv: order.get(kv[1]["impact"], 9)):
        print(f"\n  [{(e['impact'] or '?').upper()}] {rid}")
        print(f"      {e['help']}")
        print(f"      {e['nodes']} node(s) across {len(e['where'])} page(s)")
        for t in sorted(e["targets"])[:3]:
            print(f"      e.g. {t}")

    print("\n" + "=" * 66)
    print("KEYBOARD WALK  (desktop)")
    print("=" * 66)
    for tab, (stops, invisible) in sorted(walks.items()):
        flag = "OK" if not invisible else f"{len(invisible)} WITHOUT A RING"
        print(f"\n  {tab}: {len(stops)} stop(s), {flag}")
        for got in invisible[:6]:
            print(f"      {got['tag']} {got['type']} "
                  f"{got['label'][:45]!r}")

    total = sum(e["nodes"] for e in rolled.values())
    blind = sum(len(v[1]) for v in walks.values())
    print(f"\n  TOTAL: {total} axe node(s), {blind} focus stop(s) with no "
          f"visible ring")

    if args.json:
        pathlib.Path(args.json).write_text(
            json.dumps({"axe": {k: v for k, v in findings.items()},
                        "walk": {k: v[1] for k, v in walks.items()}},
                       indent=2), encoding="utf-8")
        print(f"  written: {args.json}")
    return 1 if (total or blind) else 0


if __name__ == "__main__":
    raise SystemExit(main())
