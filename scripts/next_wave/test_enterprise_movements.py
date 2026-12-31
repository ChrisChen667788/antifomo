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


@pytest.mark.parametrize(
    "question,expected",
    [
        (
            "合同要求验收合格40台，供应商送达40台，现场开始检测，验收合格数达标了吗？",
            "ambiguous",
        ),
        ("要求验收合格12台，送达12台，全部通过验收。合格数相同吗？", "equal"),
        (
            "合同应收300元，先到账300元，随后有20元原路退回，净回款和应收一样吗？",
            "different",
        ),
        ("应收300元，首笔收了300元，另笔到账金额模糊。实际收齐了吗？", "ambiguous"),
        ("库存台账50件，清点50件，另有退货尚未清点。实存和账面相等吗？", "ambiguous"),
        (
            "合同约定签收100件，第一批签收90件，其中5件随后退回。又签收15件，净签收量相符吗？",
            "equal",
        ),
        (
            "本周计划完成80次回访，实际拨出90次，其中10次无人接听，其余都完成。和计划相等吗？",
            "equal",
        ),
        ("本周应收10000元，核准折让300元。收到9700元，净回款相符吗？", "equal"),
        (
            "约定连续两周每周培训10次，前一周合计完成12次，后一周合计完成8次，培训总次数相等吗？",
            "equal",
        ),
        ("合同承诺当天送达50单，当日出库50单，是否送达数量符合承诺？", "ambiguous"),
    ],
)
def test_completions_require_the_requested_stage(question, expected):
    decision = compare(question)
    assert decision and decision.status == expected


def test_difference_has_physical_and_book_side():
    q = "库存期初账上200件，今日出库5件。日终清点包装完好180件，另有零散货物13件，账面和实物总数相同吗？"
    answer = compare(q)
    assert (answer.target, answer.actual) == (193, 195)
    assert "账面" in answer.summary()["basis"]


def test_tax_bases_need_normalization():
    from enterprise_structured import route

    q = "批准含税预算8000元，实际未税结算8000元，未列税率。最终含税金额与预算一致吗？"
    r = route(q)
    assert r["comparison"]["status"] == "ambiguous"
    assert "stable" not in r["routes"]


@pytest.mark.parametrize(
    "sentence,expected",
    [
        (
            "含税预算10600元，不含税款10000元，另付税款600元，实际总支出与预算相等吗？",
            "equal",
        ),
        ("含税预算21000元，实际付清不含税2万元再加6%的税。跟预算持平吗？", "different"),
        (
            "含税预算21000元，实际不含税款21000元。没有税额，最终含税实际与预算相等吗？",
            "ambiguous",
        ),
    ],
)
def test_separate_tax_line_and_explicit_rate(sentence, expected):
    from enterprise_structured import route

    assert route(sentence)["comparison"]["status"] == expected
