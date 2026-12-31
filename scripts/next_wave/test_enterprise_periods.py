"""Counterexamples found during review, not unseen evaluation."""

import pytest

from enterprise_reconciliation import compare


@pytest.mark.parametrize(
    "text,expected,observed",
    [
        ("合同应交100件，已交60件，未交40件，是否交齐？", 100, 60),
        ("应收100元，实收60元，剩余40元，收齐了吗？", 100, 60),
        ("应收100元，实收50元，回款率50%，收齐了吗？", 100, 50),
        ("应收100元，共回款60元，其中首款20元，尾款40元，收齐了吗？", 100, 60),
        ("应收100元，净收120元，已扣除退款20元，收齐了吗？", 100, 120),
        ("应收100元，已收80元，已收调整为20元，收齐了吗？", 100, 20),
        ("应收100元，已收80元，回款调整为20元，收齐了吗？", 100, 20),
        ("甲项目应收100元，已收50元。乙项目，到账50元。甲项目收齐了吗？", 100, 50),
        ("3月回款目标100元，2月回款40元，3月回款60元，是否达标？", 100, 60),
        ("实测10秒处理100笔，吞吐量要求每秒10笔，达标吗？", 10, 10),
        ("实际首响20分钟，首响目标10分钟，差多少？", 10, 20),
    ],
)
def test_counter_examples(text, expected, observed):
    r = compare(text)
    from enterprise_finder import search

    result = search({"_generation": 20}, text, "销售")
    assert result["comparison"] == r.summary()
    assert (r.target, r.actual) == (expected, observed), r
