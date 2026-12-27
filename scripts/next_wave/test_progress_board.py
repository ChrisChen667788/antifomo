import re
from collections import Counter

import pytest
from progress_board import DOC, STATES, parse, render

RAW = (DOC / "README.md").read_text()


def test_status_counts_match_and_evidence_is_portable():
    rows = parse(RAW)
    counts = Counter(row[6] for row in rows)
    assert set(counts) == set(STATES)
    assert len({x[2] for x in rows}) == 200
    for stage, n in counts.items():
        assert re.search(rf"^\| {stage} \| {n} \|", RAW, re.MULTILINE)
    assert {x[1] for x in rows} == set("3456")
    rows[0] = (*rows[0][:8], "</pre><script>doBad()</script>")
    output = render(rows)
    assert output.count("<article ") == 200
    assert output.count("<script>") == 1
    assert "&lt;script&gt;doBad()" in output


@pytest.mark.parametrize(
    "change", ["3.0.0-rc.01", "3.0.0-rc.2", "3.0.0", "3.00.0", "0"]
)
def test_wrong_sequence(change):
    with pytest.raises(ValueError):
        parse(RAW.replace("| 2 | 3.0.0-rc.3 |", f"| 2 | {change} |"))


def test_missing_evidence(tmp_path):
    with pytest.raises(FileNotFoundError):
        parse(RAW, tmp_path)
    with pytest.raises(ValueError):
        parse(
            re.sub(r"\[待验收 [a-f0-9]{7}\]\([a-z-]+\.md\)", "本地候选", RAW, count=1)
        )
    with pytest.raises(ValueError):
        parse(re.sub(r"\[待验收 [a-f0-9]{7}\]\([a-z-]+\.md\)", "待验收", RAW, count=1))
    with pytest.raises(ValueError):
        parse(RAW.replace("| 200 |", "| 199 |"))
