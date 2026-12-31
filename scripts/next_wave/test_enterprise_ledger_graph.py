"""Synthetic fixtures only. Change one amount and test incomplete variants separately."""

import json
from pathlib import Path

import pytest
from enterprise_ledger_graph import assess
from enterprise_reliable import route


def check(query, status):
    baseline = route(query)["comparison"]
    before = baseline.copy()
    result = assess(query, baseline)
    assert before == baseline
    assert result["status"] == status, (query, result)
    assert bool(result["clarify"]) == (status == "ambiguous")
    assert not any(char.isdigit() for char in str(result))
    return result


@pytest.mark.parametrize(
    "question,base",
    [
        (
            "设备预算{}元，先划给营销80元，再转入30元。实际付款300元，另付运输费50元。",
            400,
        ),
        (
            "原批{}元，获批调减到550元，之后又补批30元。实际先付100元，最后付清480元。",
            580,
        ),
        (
            "预算{}元，先付启动款80元，中期累计已付230元，其中含启动款80元。最后另付尾款90元。",
            320,
        ),
        ("预算{}元，实际支付900元，后来已退回140元，另付手续费40元。", 800),
        ("预算{}元，原价450元，已减免70元，最终另付运费20元。", 400),
        ("预算{}元，实际采购8件，每件37元，另付运输费4元。", 300),
        (
            "预算{}元，前5公里打包收30元，超出每公里4元，实际跑了12公里，另收停车费5元。",
            63,
        ),
        ("预算{}元，最后实付300美元，按每美元7元入账，另收手续费20元。", 2120),
        ("工时预算{}小时，实记8点到12点，下午从14点一直用到17点，分段计时。", 7),
        ("预算{}人时，白班四人各干2小时，晚班两人每人干90分钟，最终核对实耗。", 11),
        ("预算{}元，正式调增20%，分期实付300元和420元。", 600),
        ("原批{}小时，批准下调10%，两期实际分别记了12和24小时。", 40),
        ("本单预算{}元，实际付款350元，另加手续费2%，结清。", 357),
        ("项目预算{}元，实际付了1180元，扣除已退回的180元。", 1000),
        ("每人日折7小时，计划{}人日，实际上午用了4小时，下午用了180分钟。", 1),
    ],
)
def test_boundary(question, base):
    check(question.format(base), "equal")
    if "调减到" not in question:
        check(question.format(base + 0.01), "different")


@pytest.mark.parametrize(
    "query",
    [
        "预算123元，已付123元，另有运费还没确定。",
        "预算1800元，已付1800元，其中是否含尾款尚未查清。",
        "预算400元，先付定金400元，尾款待确认。",
        "预算321元，实付321元，另收手续费。",
        "计划8小时，实际9点到14点和11点到14点，分段计时。",
        "预算440元，实付440美元，汇率还没定。",
        "项目预算500元，申请调增100元，实际付款600元。",
        "预算320元，先付220元，另付100元，合计300元。",
        "原计划2人日，实耗16小时，未写明换算依据。",
        "预算500元，先付200元，累计已付500元，其中含首付200元，尾款还没核定。",
        "实际支付600元，另付200元，预算800元，退款还在核对。",
    ],
)
def test_open_ledger(query):
    check(query, "ambiguous")


def test_replay_previous_contrasts():
    for q, gold in json.loads(
        Path(__file__).with_name("enterprise_ledger_contrasts.json").read_text()
    ).items():
        check(q, gold)


def test_private_and_outside():
    prior = {"status": "absent", "basis": "", "clarify": "", "scope": "unknown"}
    for q in (
        "工时表如何下载？",
        "收入计划一万元，实际收入一万元",
        "预算" + "8" * 170 + "元",
    ):
        assert assess(q, prior) is prior
    a, b = [
        check(f"{name}预算{n}元，先付{n - 7}元，另付7元。", "equal")
        for n, name in [(317, "凌云"), (536, "沪东")]
    ]
    assert a == b


def test_direction_and_withholding_scope():
    a = "原批800元，转出120元，实际支出500元，另付180元。"
    check(a, "equal")
    check(a.replace("转出", "转入"), "different")
    b = "预算500元，合同约定结算600元，暂扣质保金100元，实际付出跟预算一样吗？"
    check(b, "equal")
    check(b.replace("实际付出", "最终支出"), "ambiguous")
    check("预算100元，先付100元，另有质保金20元暂扣未付。", "ambiguous")


@pytest.mark.parametrize(
    "query",
    [
        "预算100元，实付60元，尾款40元未到账",
        "预算100元，实付60元，尾款40元未支付",
        "预算100元，实付60元，尾款40元明天付",
        "预算100元，实付120元，退款20元未到账",
        "预算100元，实付120元，退款20元审批通过等银行打款",
        "预算100元，实付120元，退款20元还没收到",
        "预算100元，实付100元，另有手续费未计入",
        "预算100元，实付100元，另有12元运费尚未算进",
        "一期项目预算100元，二期项目最终支出100元",
        "我方预算100元，客户最终支出100元",
        "甲项目预算100元，甲项目实付60元，乙项目实付40元",
        "不要看上期预算100元，这期最终支出100元",
        "上期预算100元，本期实付100元",
    ],
)
def test_preflight_vetoes_even_previous_equality(query):
    check(query, "ambiguous")
    prior = {"status": "equal", "scope": "budget", "basis": "", "clarify": ""}
    assert assess(query, prior)["status"] == "ambiguous"


@pytest.mark.parametrize(
    "query",
    [
        "预算100元，实付60元，尾款40元已支付",
        "预算100元，实付120元，退款20元已到账",
        "预算100元，实付120元，退款20元审批通过，银行已打款并已到账",
        "预算100元，实付90元，另付手续费10元，已结清",
        "一期项目预算100元，一期项目最终支出100元",
        "我方预算100元，我方最终支出100元",
        "甲项目预算100元，甲项目实付60元，甲项目又付40元",
        "本期预算100元，这期最终支出100元",
        "项目总预算100元，一期实付60元，二期实付40元，两期合计已结清",
        "两期合计预算10万，一期实付4万，二期实付6万",
    ],
)
def test_preflight_respects_same_scope_and_settlement(query):
    check(query, "equal")


@pytest.mark.parametrize(
    "query,base",
    [
        (
            "项目预算{}元，实际买了45盒又补了15盒，每盒2.5元，另付配送费9元，已结清。",
            159,
        ),
        (
            "本季核了{}元，先按每件8元买了25件。后来发现四件损坏，按原价退掉，退款已经到账。另付运费12元。",
            180,
        ),
        ("这周批了{}元，实际按每米18元结了50米，单独付了安装费89元。", 989),
        ("预算{}小时，上午从八点到十一点三十分，下午从一点半到四点，分开计时。", 6),
        ("预算{}人天，实际两组分别安排，3位师傅各干2天半，2位师傅各干3天。", 13.5),
        (
            "批准{}个实例小时，两批机器分别计量，第一阶段3台各跑了8小时，第二阶段2台各跑了6小时，累计实耗。",
            36,
        ),
        (
            "场地批了{}小时，实际第一场上午8点用到下午1点半，第二场上午8点用到下午2点。",
            11.5,
        ),
        ("补助预算{}元，实际6人各领35元，3位各领10元，已经发完。", 240),
    ],
)
def test_quantity_order_and_duration(query, base):
    check(query.format(base), "equal")
    check(query.format(base + 0.1), "different")


@pytest.mark.parametrize(
    "q",
    [
        "原料费预算90元，实际按每件9元买了10件，其中两件按原价退掉，退款还没到账。",
        "预算72元，实际按每件9元买了10件，其中两套按原价退掉，退款已到账。",
        "项目预算92元，采购实际花了92元，优惠券抵扣多少还没定。",
        "预算88元，先结了88元，尾款得看验收结果。",
        "预算200元，前期支出200元，运输按用量另结，还没收到单价。",
    ],
)
def test_unknown_adjustment_prevents_final_net(q):
    check(q, "ambiguous")


@pytest.mark.parametrize(
    "query,base",
    [
        ("预算{}元，实际处理1.25万条，每千条4元，另付6元服务费，已结清。", 56),
        ("核准{}元，按每百次3.5元结算，本期实际计费2500次，已扣清。", 87.5),
        ("预算{}元，实际结了500页，每页4角，另有200页每页8分钱，都已付清。", 216),
        ("预算{}元，实际按15元一个结清了30个账号。", 450),
        ("预算{}元，账单原价900元，满减券抵掉45元，余款付清。", 855),
        ("批给开发{}小时，开发3人各用8小时，另付验收工时5小时。", 29),
        ("季度计划{}人日，第一个月实际用了5人日，第二个月6人日，第三个月7人日。", 18),
        ("设备批了{}元，安装批了190元。采购实付450元，施工实付170元，只看合计。", 430),
        ("含税预算{}元，最后不含税部分实付200元，税额12元，一起付清。", 212),
    ],
)
def test_tariffs_and_scope(query, base):
    check(query.format(base), "equal")
    check(query.format(base + 0.01), "different")


@pytest.mark.parametrize(
    "q",
    [
        "原计划400元，实际发了500页，每页8毛，后续还有追加订单，合格页数尚未确定。",
        "预算1000元，已付1000元，第二批还在质检，实际计费数量未知。",
        "预算3000元，已付3000元，尾款得等客户复核后再定。",
        "预算120工时，实际先用100工时，还有一张工单没填耗时。",
        "预算100元，实付100元，增购数量没敲定。",
        "预算100元，实付100元，抵扣券能抵多少还没定。",
    ],
)
def test_unpriced_lines_block_prior_equality(q):
    check(q, "ambiguous")
    prior = {"status": "equal", "scope": "budget", "basis": "", "clarify": ""}
    assert assess(q, prior)["status"] == "ambiguous"


@pytest.mark.parametrize(
    "q",
    [
        "预算100元，实际使用1万次，每千条10元，已结清。",
        "预算100元，实际结了100页，每张1元，已付清。",
        "预算100元，实际发了400张，每张0.25元，未含服务费。",
        "预算100元，实际付款80元，最终一共100元。",
    ],
)
def test_amount_with_incompatible_or_incomplete_basis(q):
    check(q, "ambiguous")


@pytest.mark.parametrize(
    "query,value",
    [
        ("预算{}元，已付一万八，运输六千四，合计已结清。", 24400),
        ("核定{}元，实付三万八千四，后来退回一千零三，已结清。", 37397),
        ("工时批了{}小时，开发填了十一小时半，验收填八小时三十分，工时已锁定。", 20),
        ("总预算{}元，按总预算先付二成再付四成，最终补付八千，已结清。", 20000),
        ("原批{}元，两人各做三天，单人每天一千二，工资都发完了。", 7200),
        ("原批{}元，每小时六十元结了三百小时，另付二千三，整单已结清。", 20300),
        ("原定{}人天，实际三个人各干了五天，已报完。", 15),
    ],
)
def test_spoken_quantities(query, value):
    check(query.format(value), "equal")
    check(query.format(value + 1), "different")


def test_separate_group_total_and_individual_durations():
    check("计划二十小时，三个人各干了6、6、8小时，已结清。", "equal")
    check("计划十八小时，三人各干了6小时，合计已结清。", "equal")
    check("预算六万，首款三万，余款还在核价。", "ambiguous")


@pytest.mark.parametrize(
    "query,value",
    [
        (
            "预算{}个标准工时，日班照实计，夜班按三倍计，实际日班做了7小时，夜班2个半小时。",
            14.5,
        ),
        (
            "预算{}个标准工时，白天一小时算一小时，晚上夜间一小时算二小时，白天14小时，夜间3小时。",
            20,
        ),
        ("总预算{}元，实际租了3张卡，每张用5小时，每卡每小时0.85元，结清。", 12.75),
        ("预算{}元，实际使用3人各2天，每人每天50元，已结清。", 300),
        ("预算{}元，按每月10元，实际用了12个月。", 120),
        (
            "全年预算{}元，前两个季度每季实付90元，第三季度付了100元，第四季度付了80元。",
            360,
        ),
        ("预算{}元，订阅实际支付900加元，按每加元5.1元入账，另付联运费10元。", 4600),
        ("预算{}元，实际付了300新元，按1新元折5.1元人民币入账。", 1530),
        ("预算{}元，先付800元，满期又付清180元质保金。", 980),
        ("含税预算{}元，最终实付不含税1200元，另加13%的税，已结清。", 1356),
        (
            "预算{}元，输入实际计费1000万词元，每百万5元，输出计费400万词元，每百万6元。",
            74,
        ),
        (
            "预算{}元，输出400万词元，输入1000万词元，每百万输入5元、输出6元，最终已结清。",
            74,
        ),
    ],
)
def test_explicit_rate_dimensions(query, value):
    result = check(query.format(value), "equal")
    assert result.get("operations")
    check(query.format(value + 0.01), "different")


@pytest.mark.parametrize(
    "q",
    [
        "预算10个标准工时，夜班5小时，折算系数没给。",
        "预算10个标准工时，白班照实计，白班实际8小时，夜班2小时。",
        "预算120元，实付120加元。",
        "预算120元，实付100元，质保金20元，其他已结清。",
        "预算200元，实际2张卡，每台5小时，每卡每小时20元，已结清。",
        "预算200元，实际2张卡，每张5小时，每卡每天20元，已结清。",
        "全年预算120元，前两季度每季60元，后面的没有记录。",
        "全年预算400元，前三季度每季100元，第三季度实付100元。",
        "预算500元，输入1000万词元，每百万50元，输出还没统计。",
        "预算500元，输入1000万词元，输出300万词元，每百万输入50元。",
    ],
)
def test_wrong_or_missing_multiplier(q):
    check(q, "ambiguous")
    prior = {"status": "equal", "scope": "budget", "basis": "", "clarify": ""}
    assert assess(q, prior)["status"] == "ambiguous"


@pytest.mark.parametrize(
    "query,value",
    [
        (
            "原批{}元，已批变更中新增850元、取消250元，首款付1000元，尾款付500元，已结清。",
            900,
        ),
        ("预算{}元，设备原价4600元，按八折付清，另付运输220元。", 3900),
        (
            "预算{}元，12家店每家500元，统一打七五折，另付不打折的安装费300元，全付清。",
            4800,
        ),
        ("核了{}人时，实记4人各做3天，每天7.5小时，报告共13人时。", 103),
        ("核准{}小时，实际6场每场三人各讲2小时，备课合计5小时。", 41),
        ("预算{}元，合同价20000元，已付合同价的80%，尾款另付3000元，已结清。", 19000),
        ("全年预算{}元，实际每月330元付满12个月，另付开通费100元，已结清。", 4060),
    ],
)
def test_assigned_costs_and_billed_hours(query, value):
    check(query.format(value), "equal")
    check(query.format(value + 1), "different")


@pytest.mark.parametrize(
    "query",
    [
        "预算108小时，开发已确认61小时，交付确认47小时，另外一张工单还缺工时。",
        "预算84人时，实施记录84人时，验收工单尚未补齐。",
        "预算900元，实付900元，尾款还等对方核量。",
        "预算900元，设备原价900元，折扣基数不明。",
        "预算900元，实际900元，新增100元还在申请中。",
    ],
)
def test_pending_veto_survives_legacy_equality(query):
    prior = {"status": "equal", "scope": "budget", "basis": "", "clarify": ""}
    assert assess(query, prior)["status"] == "ambiguous"
