"""Which colour pairs actually fail, and by how much.

axe reports 302 failing nodes; fixing that by guessing at a token is how
a palette gets worse. This asks axe for the numbers it already has -
foreground, background and measured ratio - and groups them, so the fix
can be aimed at the handful of pairs that produce all of them.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from shoot_ph_tabs import (USER, PASSWORD, env_for_host,       # noqa: E402
                           free_port, wait_until_up, HOST)

ROOT = pathlib.Path(__file__).resolve().parents[1]
AXE = ROOT / "node_modules" / "axe-core" / "axe.min.js"

SCRIPT = """
async () => {
  const r = await axe.run(document, {
      runOnly: { type: 'rule', values: ['color-contrast',
                                        'link-in-text-block'] } });
  const out = [];
  for (const v of r.violations) {
    for (const n of v.nodes) {
      const check = (n.any && n.any[0]) || {};
      const d = check.data || {};
      out.push({
        rule: v.id,
        target: n.target.join(' '),
        fg: d.fgColor || '', bg: d.bgColor || '',
        ratio: d.contrastRatio || null,
        expected: d.expectedContrastRatio || '',
        size: d.fontSize || '', weight: d.fontWeight || '',
      });
    }
  }
  return out;
}
"""


def main() -> int:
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
         "--noreload"], cwd=HOST, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    rows = []
    try:
        if not wait_until_up(port, proc):
            print("REFUSED: host did not start")
            return 3
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1100})
            page.goto(f"{base}/login/", wait_until="networkidle")
            if "login" in page.url:
                page.fill("input[name=username]", USER)
                page.fill("input[name=password]", PASSWORD)
                page.click("button[type=submit], input[type=submit]")
                page.wait_for_load_state("networkidle")
            for tab in ("validation", "summary"):
                page.goto(f"{base}/department-eod/ph/?team=utharsika&tab={tab}",
                          wait_until="networkidle")
                page.add_script_tag(path=str(AXE))
                rows.extend(page.evaluate(SCRIPT))
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()

    groups = {}
    for row in rows:
        key = (row["rule"], row["fg"], row["bg"], row["ratio"],
               row["expected"], row["size"], row["weight"])
        g = groups.setdefault(key, {"n": 0, "targets": set()})
        g["n"] += 1
        g["targets"].add(row["target"].split(" ")[0])

    print(f"{len(rows)} failing node(s), {len(groups)} distinct pair(s)\n")
    for key, g in sorted(groups.items(), key=lambda kv: -kv[1]["n"]):
        rule, fg, bg, ratio, expected, size, weight = key
        print(f"  {g['n']:>4}x  {rule}")
        print(f"        fg {fg}  on  bg {bg}")
        print(f"        measured {ratio}  needs {expected}  "
              f"({size}pt, weight {weight})")
        print(f"        {', '.join(sorted(g['targets'])[:4])}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
