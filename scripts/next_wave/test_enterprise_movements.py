"""Metamorphic examples for measured, posted and contracted quantities."""

import pytest
from enterprise_reconciliation import compare


@pytest.mark.parametrize(
    "question,target,actual,unit",
    [
        (
            "装了18个，次日又完成9个，另有4个备件。合同要装28个，已安装数量是否一致？",
            28,
            27,
            "个",
        ),
        (
            "应收900元，客户付了两笔，分别是300元和620元。退回20元，实收和应收一样吗？",
            900,
            900,
            "元",
        ),
        ("先收了200元，另有100元押金单算。合同应收300元，收齐了吗？", 300, 200, "元"),
        ("每次800元，完成5次，实收4100元。跟应收相差多少？", 4000, 4100, "元"),
        (
            "合同原定布置9台，补充协议增加3台，现场装完11台，跟合同相差多少？",
            12,
            11,
            "台",
        ),
        ("实际交付1100米，合同约定1.1公里。验收长度一样吗？", 1100, 1100, "米"),
        ("合同要求4栋楼各交10把，签收39把。交齐了吗？", 40, 39, "把"),
        ("现场实盘980公斤。库存期初1.2吨，领走220公斤。账实一致吗？", 980, 980, "公斤"),
        (
            "期初仓库有6箱，每箱15根，发了6根，盘点83根，按库存算相差多少？",
            83,
            84,
            "根",
        ),
        ("实盘7台，开场时有9台，借出去6台，收回4台。盘点数相等吗？", 7, 7, "台"),
        (
            "本月要给20家门店做巡检。两队分别跑了10家和13家，其中3家重复，实际覆盖的不同门店达标了吗？",
            20,
            20,
            "家",
        ),
        (
            "周报上门服务8次，上午跑了5次，下午2次，另有6次电话回访。只看上门次数对得上吗？",
            8,
            7,
            "次",
        ),
        (
            "演示承诺10轮，排了13轮，取消4轮，另加做1轮，其余照常完成。实际达标了吗？",
            10,
            10,
            "轮",
        ),
    ],
)
def test_observed_against_derived(question, target, actual, unit):
    value = compare(question)
    assert value is not None
    assert (value.target, value.actual, value.unit) == (target, actual, unit)


@pytest.mark.parametrize(
    "question",
    [
        "合同约定100米，现场签收100套，交齐了吗？",
        "应收400元，首笔到账400元，第二笔金额没告诉我，收齐了吗？",
        "销售报了20家客户，巡检分别跑了9家和12家，有10家重复，去重后实际覆盖达标了吗？",
        "每次800元，完成5次，退款后实收4000元。跟应收相差多少？",
        "期初库存12箱，每箱6根，领走18根，实盘54根，另有待确认的损耗，能对上吗？",
    ],
)
def test_conflicts_cannot_assert_parity(question):
    assert compare(question).status == "ambiguous"


def test_financial_scope_and_editor_control_are_separate():
    from enterprise_structured import route

    for text in (
        "展会的菜单预算3500，印刷付了3000，排版另付了500。两个组对排版费归属还没定，实际支出持平吗？",
        "财务核对货物，预算5000，采购单合计5000，运输费600不清楚是否已包含，实际总支出持平吗？",
    ):
        answer = route(text)
        assert "stable" not in answer["routes"]
        assert answer["comparison"]["status"] == "ambiguous"
        assert answer["guidance"]["question"]
    assert (
        route("给菜单按钮改名，提示语示例写‘预算500，实际付了500’可以吗？")[
            "comparison"
        ]["status"]
        == "absent"
    )
