"""CLI compatibility exports for the team's shared radar policies."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.services.commercial_wave_radar_regions_report import (
    MAX_REQUESTS,
    Code,
    Country,
    Plan,
    accepted_codes,
    classify,
    day_summary,
    report,
)

__all__ = [
    "MAX_REQUESTS",
    "Code",
    "Country",
    "Plan",
    "accepted_codes",
    "classify",
    "day_summary",
    "report",
]
