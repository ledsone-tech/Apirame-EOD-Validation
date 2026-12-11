"""Screenshot the PH workspace tabs locally, for before/after review.

Runs the standalone host with `DEPARTMENT_EOD_SOURCE=synthetic`, so it
renders real layouts over invented rows: no Google read, no quota spent,
no real staff name or spreadsheet id in the image.

    python 06_QA/shoot_ph_tabs.py --label before
    python 06_QA/shoot_ph_tabs.py --label after --tabs validation

Each shot is written to
`07_Evidence/ui_screenshots/<date>_uiux/<label>_<tab>_<width>.png`.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import socket
import subprocess
import sys
import time
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOST = ROOT / "10_Deployment" / "render_standalone"
OUT = (ROOT / "07_Evidence" / "ui_screenshots"
       / f"{date.today().isoformat()}_uiux")

#: tab key -> a readable file name. The keys are the ?tab= values.
TABS = {
    "validation": "1500_eod_validation",
    "assignments": "todays_assignments",
    "tasks": "todays_tasks",
    "qa0900": "0900_assignment_qa",
    "escalations": "escalation_history",
    "summary": "eod_summary",
}

#: Desktop, tablet, phone. The phone width is deliberately 390: below the
#: old 500px clamp, which Chrome 158 no longer applies.
WIDTHS = {"desktop": (1440, 1100), "tablet": (834, 1050),
          "mobile": (390, 900)}

USER, PASSWORD = "shotuser", "shot-only-local-pw"


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def env_for_host() -> dict:
    env = dict(os.environ)
    env["DEPARTMENT_EOD_SOURCE"] = "synthetic"
    env["DJANGO_DEBUG"] = "1"
    env["DJANGO_SECRET_KEY"] = "local-screenshots-only-not-a-real-key"
    env["DJANGO_ALLOWED_HOSTS"] = "127.0.0.1,localhost"
    env["PYTHONPATH"] = str(ROOT / "04_Build")
    env.pop("DATABASE_URL", None)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def wait_until_up(port: int, proc, timeout=70) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with socket.create_connection(("127.0.0.1", port), 1):
                return True
        except OSError:
            time.sleep(0.4)
    return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--label", required=True, help="before | after | ...")
    ap.add_argument("--tabs", nargs="*", default=list(TABS),
                    help=f"any of: {' '.join(TABS)}")
    ap.add_argument("--widths", nargs="*", default=list(WIDTHS))
    ap.add_argument("--team", default="utharsika")
    args = ap.parse_args(argv)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("REFUSED: playwright is not installed.")
        return 2

    OUT.mkdir(parents=True, exist_ok=True)
    env = env_for_host()
    port = free_port()

    subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"],
                   cwd=HOST, env=env, capture_output=True, timeout=300)
    subprocess.run(
        [sys.executable, "manage.py", "shell", "-c",
         "from django.contrib.auth import get_user_model as g;"
         "U=g();U.objects.filter(username=%r).delete();"
         "U.objects.create_superuser(%r, '', %r)"
         % (USER, USER, PASSWORD)],
        cwd=HOST, env=env, capture_output=True, timeout=300)

    proc = subprocess.Popen(
        [sys.executable, "manage.py", "runserver", f"127.0.0.1:{port}",
         "--noreload"],
        cwd=HOST, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = f"http://127.0.0.1:{port}"
    written, failed = [], []
    try:
        if not wait_until_up(port, proc):
            out = (proc.stdout.read() or "")[-2500:] if proc.stdout else ""
            print(f"REFUSED: the host did not start.\n{out}")
            return 3

        with sync_playwright() as p:
            browser = p.chromium.launch()
            for wname in args.widths:
                w, h = WIDTHS[wname]
                ctx = browser.new_context(viewport={"width": w,
                                                    "height": h})
                page = ctx.new_page()
                page.goto(f"{base}/login/", wait_until="networkidle")
                if "login" in page.url:
                    page.fill("input[name=username]", USER)
                    page.fill("input[name=password]", PASSWORD)
                    page.click("button[type=submit], input[type=submit]")
                    page.wait_for_load_state("networkidle")
                for tab in args.tabs:
                    url = (f"{base}/department-eod/ph/"
                           f"?team={args.team}&tab={tab}")
                    r = page.goto(url, wait_until="networkidle")
                    status = r.status if r else 0
                    name = f"{args.label}_{TABS[tab]}_{wname}.png"
                    path = OUT / name
                    page.screenshot(path=str(path), full_page=True)
                    if status == 200:
                        written.append((name, status))
                    else:
                        failed.append((name, status))
                ctx.close()
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()

    for name, status in written:
        print(f"  [{status}] {name}")
    for name, status in failed:
        print(f"  [{status}] {name}   <-- NOT 200, image kept for diagnosis")
    print(f"\n  {len(written)} ok, {len(failed)} not-200")
    print(f"  {OUT}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
