import json
from pathlib import Path

import pytest
from enterprise_finder import search
from enterprise_reconciliation import compare


@pytest.mark.parametrize(
    "text,target,actual,unit",
    [
        (
            "应收35000元，客户分两次到账18000元和17000元，回款目标是否一致？",
            35000,
            35000,
            "元",
        ),
        (
            "本月应收35000元，回款目标已定，开票9000元，到账20000元，另收到10000元，还差几元？",
            35000,
            30000,
            "元",
        ),
        (
            "应收35000元，实收第一笔28000元，后来退款3000元。相差几元？",
            35000,
            25000,
            "元",
        ),
        ("巡检做了19次，约定20次，达标了吗？", 20, 19, "次"),
        ("合同要交7箱，每箱15件，已交105件，有差额吗？", 105, 105, "件"),
        ("期初库存20件，入库50件，出库8件，盘点62件，一致吗？", 62, 62, "件"),
        (
            "应交60台，第一批签收10台，累计签收55台，另补发3台，还差多少台？",
            60,
            55,  # Supplemental dispatch is not proof of receipt.
            "台",
        ),
        (
            "甲项目应收1.5万元，已收10,000元，乙项目已收5000元。甲项目差多少？",
            15000,
            10000,
            "元",
        ),
    ],
)
def test_math(text, target, actual, unit):
    x = compare(text)
    assert (x.target, x.actual, x.unit) == (target, actual, unit)
    result = search({"_generation": 20}, text, "销售")
    assert result["comparison"]["status"] == x.status
    assert "stable" not in result["routes"]
    assert not result["guidance"]["question"]
    assert text not in json.dumps(result, ensure_ascii=False)


@pytest.mark.parametrize(
    "text",
    [
        "甲项目应收5万元，乙项目到账5万元，还差多少？",
        "目标交付10箱，签收10件，是否一致？",
        "合同应交3台，客户未确认签收数量，达标了吗？",
        "库存期初32台，入库2台，出库5台，差几台？",
        "合同应收4万元，到账5000美元，差多少？",
    ],
)
def test_unconfirmed(text):
    answer = search({"_generation": 20}, text, "销售")
    assert answer["comparison"]["status"] == "ambiguous"
    assert answer["guidance"]["question"]
    assert "stable" not in answer["routes"]


def test_diagnostic_relations_without_masking_input_rejections():
    rows = json.loads(
        (
            Path(__file__).parent / "structured_sets/diagnostic/extra-contrast.json"
        ).read_text()
    )
    for row in rows:
        for gold in ("equal", "different", "ambiguous"):
            result = search({"_generation": 20}, row[gold].replace("@", ""), "服务")
            assert result["comparison"]["status"] == gold, row["family"]
            assert bool(result["guidance"]["question"]) == (gold == "ambiguous")
