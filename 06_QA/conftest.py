"""Make the collector package importable from the Mini-AIOS 04_Build folder."""

import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1] / "04_Build"
if str(BUILD) not in sys.path:
    sys.path.insert(0, str(BUILD))
