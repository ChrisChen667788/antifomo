"""Alternate phrasings, values, and reversals for post-evaluation repairs."""

import json

import pytest
from enterprise_finder import search
from enterprise_reconciliation import compare


@pytest.mark.parametrize(
    "q,target,actual",
    [
        (
            "签收目标为中午12点前签收100套，上午11点签收80套，下午1点签收20套，交齐了吗？",
            100,
            80,
        ),
        (
            "应收1000元，截止17点30分，17点20分到账600元，17点40分到账400元，回款和目标是否相符？",
            1000,
            600,
        ),
        ("应收500元，到账200元，300元还在处理中，回款达标吗？", 500, 200),
        ("应收800元，到账800元，上一单退了200元，本次回款达标吗？", 800, 800),
        ("应收500元，到账500元，后来退了100元，核对回款差额。", 500, 400),
        ("应收6000元，已收3000元，另有3000元待清算，齐了吗？", 6000, 3000),
        (
            "二期应收5000元，一期到账600元，二期收到4400元，这期目标是否达标？",
            5000,
            4400,
        ),
        (
            "合同签了20000元，回款目标为合同额的四成。实际到账3000元，后来收到5100元，达标了吗？",
            8000,
            8100,
        ),
        (
            "备件库可售库存目标200台，实盘260台，已预留40台，待质检20台，符合目标吗？",
            200,
            200,
        ),
        ("库存目标50册，期初70册，出库20册，还差几册？", 50, 50),
        (
            "维保服务目标本月完成50次，预约60次，取消4次，另有8次改期，其余都完成，达标了吗？",
            50,
            48,
        ),
        (
            "培训时长目标120分钟，实际答疑1小时40分钟，中间休息10分钟不计，随后又答疑20分钟，相等吗？",
            120,
            120,
        ),
        ("目标库存32瓶，2箱，每箱12瓶，散瓶7瓶，还差几瓶？", 32, 31),
        (
            "现场库存目标设为12块，系统账上有15块，最后实盘13块，实际库存达标了吗？",
            12,
            13,
        ),
        ("合同应交60件，已经交了50件，另有10件在途，还差多少？", 60, 50),
    ],
)
def test_internal_value_and_minimal_public_proof(q, target, actual):
    x = compare(q)
    assert (x.target, x.actual) == (target, actual), x
    r = search({"_generation": 20}, q, "销售")
    assert r["comparison"] == x.summary()
    assert "stable" not in r["routes"]
    assert not r["guidance"]["question"]
    assert q not in json.dumps(r, ensure_ascii=False)


@pytest.mark.parametrize(
    "q",
    [
        "一期应收2000元，二期收到2000元，一期回款是否持平？",
        "合同约定10件，全部10件完成，质检未过，交齐了吗？",
        "库存目标30瓶，3箱，每箱装多少瓶还没确认，盘点是否相等？",
        "应收2万元，实际到账2万美元，算回款达标吗？",
        "应收1万元，退款金额还未确认，原先到账10000元，算收齐吗？",
    ],
)
def test_scope_unresolved(q):
    r = search({"_generation": 20}, q, "服务")
    assert r["comparison"]["status"] == "ambiguous"
    assert r["guidance"]["question"] and "stable" not in r["routes"]
