"""
Fetch the 'Details & data' page for each overdue My Work task and save the
rendered instructions as evidence.

The detail pages are Google Apps Script HTML-service pages that render
client-side, so a plain HTTP fetch returns only the <title>. We therefore
render them in headless Chrome and extract the text.

The task URL carries a per-sheet access key. The key is read from
07_Evidence/.task_feed_key (gitignored) or the TASK_FEED_KEY environment
variable and is NEVER written into the saved evidence.

Usage
    python 07_Evidence/fetch_task_details.py BP-59557 BP-59559 ...
"""

from __future__ import annotations

import html
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
OUT = HERE / "task_details"
SL = ZoneInfo("Asia/Colombo")

SCRIPT_ID = ("AKfycbwWgxgi9CnRpPUvv9AKwFTFQf5lMkLl8MwfzVxj6wG_"
             "mzekUD3Urt1INjGYwWSA3Xb4Tg")
BASE = f"https://script.google.com/macros/s/{SCRIPT_ID}/exec"

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]


def chrome() -> str:
    for path in CHROME_CANDIDATES:
        if Path(path).exists():
            return path
    sys.exit("Chrome not found; install it or add its path to CHROME_CANDIDATES")


def feed_key() -> str:
    key = os.environ.get("TASK_FEED_KEY")
    if key:
        return key.strip()
    f = HERE / ".task_feed_key"
    if f.exists():
        return f.read_text(encoding="utf-8").strip()
    sys.exit("No feed key. Put it in 07_Evidence/.task_feed_key or set "
             "TASK_FEED_KEY. It is never written into saved evidence.")


def to_text(raw: str) -> str:
    t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    t = re.sub(r"(?is)<br\s*/?>|</p>|</div>|</tr>|</li>|</h[1-6]>|</td>",
               "\n", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t\u00a0]+", " ", t)
    lines = [ln.strip() for ln in t.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def fetch(ref: str, key: str, profile: Path) -> str:
    url = f"{BASE}?k={key}&p={ref}"
    proc = subprocess.run(
        [chrome(), "--headless=new", "--disable-gpu", "--no-first-run",
         "--no-default-browser-check", f"--user-data-dir={profile}",
         "--virtual-time-budget=25000", "--window-size=1400,3000",
         "--dump-dom", url],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    return proc.stdout or ""


def main() -> None:
    refs = sys.argv[1:] or ["BP-59557", "BP-59559", "BP-60417", "BP-63089"]
    key = feed_key()
    profile = Path(os.environ.get("TEMP", "/tmp")) / "eod_task_fetch_profile"
    profile.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(exist_ok=True)

    stamp = datetime.now(SL)
    for ref in refs:
        raw = fetch(ref, key, profile)
        text = to_text(raw)
        # Belt and braces: never persist the key.
        text = text.replace(key, "<REDACTED_FEED_KEY>")
        dest = OUT / f"{ref}.txt"
        dest.write_text(
            f"# {ref} - Details & data page\n"
            f"# captured {stamp.isoformat()} (Asia/Colombo)\n"
            f"# source: Apps Script task feed, key redacted\n"
            f"# rendered in headless Chrome (page is client-side rendered)\n\n"
            + text, encoding="utf-8")
        status = "EMPTY/BLOCKED" if len(text) < 400 else f"{len(text)} chars"
        print(f"{ref}: {status} -> {dest}")


if __name__ == "__main__":
    main()
