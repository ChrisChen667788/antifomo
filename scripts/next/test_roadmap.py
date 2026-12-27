"""The plan must not silently promote a candidate or lose unfinished work."""

from collections import Counter
from pathlib import Path

import pytest
import roadmap


def test_current_candidate_register():
    roadmap.validate()
    rows = list(roadmap.grid())
    assert len(rows) == len({r[0] for r in rows}) == 200
    assert Counter(s for _, s, _, _ in rows) == {"local": 20, "partial": 180}
    for version, stage, title, details in rows:
        assert title and all(details.values())
        if stage == "partial":
            assert version[0] in "345"
            assert details["本地进度"] and details["仍需验证或补齐"]
            assert (roadmap.DOC / details["记录来源"]).is_file()
    html = roadmap.render(rows)
    assert html.count("<details data-stage=") == 200
    assert "179 项待开发" not in html
    assert "<!--progress-->" not in html


@pytest.mark.parametrize("change", ["missing", "empty", "duplicate", "wrong_group"])
def test_evidence_requires_one_record_in_its_own_major(tmp_path: Path, change: str):
    for major in range(3, 6):
        rows = [f"| {major}.{i} | test | pending |" for i in range(60)]
        if major == 4:
            if change == "missing":
                rows.pop()
            if change == "empty":
                rows[4] = "|4.4.0|test| |"
            if change == "duplicate":
                rows.append("|4.0.0|test|pending|")
            if change == "wrong_group":
                rows.append("|5.0|test|pending|")
        (tmp_path / f"v{major}-sample.md").write_text("\n".join(rows))
    with pytest.raises(ValueError):
        roadmap.evidence(tmp_path)
