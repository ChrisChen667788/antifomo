"""Compatibility entry for shared, offline scan_rows functions."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.services.commercial_wave_scan_rows import (  # noqa: F401
    DIGITS,
    HEAD,
    MONEY,
    fen,
    inspect,
    merge,
    normal_form,
    parse_day,
    uppercase,
)
