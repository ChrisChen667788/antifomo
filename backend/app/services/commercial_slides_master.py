"""Small local adapters for the PPT Master native chart and transition algorithms.

Derived from hugohe3/ppt-master at e6207f9d44726291c94f64d3a505a972386a265b,
scripts/visualization_layout/geometry.py and scripts/pptx_transitions.py.
Copyright (c) 2025-2026 Hugo He, MIT. See docs/slide-studio/licenses/PPT-Master.txt.
Only data-dependent axes and click-advanced effects are supported here.
"""

from __future__ import annotations

import math
from decimal import Decimal

from pptx.oxml.xmlchemy import OxmlElement

_PML = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_P14 = "{http://schemas.microsoft.com/office/powerpoint/2010/main}"
_EFFECTS = {"fade": {}, "push": {"dir": "r"}, "wipe": {"dir": "r"}}


def _nice(value: Decimal) -> Decimal:
    power = Decimal(1).scaleb(value.adjusted())
    steps = (Decimal(f) * power for f in (1, 2, 2.5, 3, 4, 5, 10))
    return next(step for step in steps if step >= value)


def axis(values: list[int | float], unit: str) -> tuple[float, float, float]:
    """Zero-anchored scale. Input percentages are percentage points."""
    if not values or not all(math.isfinite(v) for v in values):
        raise ValueError("invalid_axis")
    lo = min(Decimal(0), Decimal(str(min(values))))
    hi = max(Decimal(0), Decimal(str(max(values))))
    if hi == lo:
        return (0.0, 1.0, 0.2)
    pad = (hi - lo) * Decimal("0.06")
    low = lo - pad if lo else lo
    high = hi + pad if hi else hi
    if unit in ("%", "％") and lo == 0 and hi <= 100:
        high = min(high, Decimal(100))
    step = _nice((high - low) / 5)
    start = math.floor(low / step) * step
    end = math.ceil(high / step) * step
    return float(start), float(end), float(step)


def write_transition(root, effect: str | None):
    """For freshly authored slides only. No timers, audio, or external relations."""
    if effect is None:
        return
    if effect not in _EFFECTS:
        raise ValueError("invalid_transition")
    node = OxmlElement("p:transition")
    node.set("advClick", "1")
    node.set(_P14 + "dur", "400")
    child = OxmlElement("p:" + effect)
    for key, value in _EFFECTS[effect].items():
        child.set(key, value)
    node.append(child)
    for index, element in enumerate(root):
        if element.tag in {_PML + "timing", _PML + "extLst"}:
            root.insert(index, node)
            return
    root.append(node)


def read_transition(root) -> str | None:
    node = root.find(_PML + "transition")
    if node is None or len(node) != 1 or "advTm" in node.attrib:
        return None
    for effect, attrs in _EFFECTS.items():
        if node[0].tag == _PML + effect and node[0].attrib == attrs:
            return effect
    return None
