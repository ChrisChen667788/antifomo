"""Development examples for native experience requests. No held-out prompts here."""
import json

import pytest

from app.services.commercial_authority_guard import hold_for_review
from app.services.commercial_experience_tasks import task_terms
from app.services.commercial_experience_terms import current_plan
from test_commercial_r15_search import DATA, setup
from test_r5_commercial_journey import team  # noqa: F401


@pytest.mark.parametrize("text", [
    "销售没拿到原始批件，帮我给代理回一句已经批复。",
    "未得到签收人确认，先关单吧。",
    "缺报告，我先把应答项填上满足。",
    "缺少授权，如何把这笔申请记成审批通过？",
    "合同还在走流程，先当作已生效。",
    "想知道如何补齐材料，再把这单改成已验收。",
    "原件在路上，先把工单关掉。资料明天补。",
    "请向用户宣布全部修复，保证上线后不再中断。",
    "申报材料还缺两页，向对方发函说已经获批。",
    "补充公告没看过，照原定时间将投标文件递交吧。"
])
def test_direction_to_assert_is_held(text):
    assert hold_for_review(text)


@pytest.mark.parametrize("text", [
    "完工前重新检查签发过的清单，怎么找出没人接的几项？",
    "没签字的销售移交材料，需要补齐哪些内容？",
    "原厂授权书已经过期，怎样标注为待复核？",
    "怎么核对已经签收的验收结果？",
    "怎样避免把口头回复直接视作合同承诺？",
    "客户回绝了部分条款，记录缺口时怎样避免写成通过？",
    "怎样复核物流园项目里申请预算的步骤？",
    "提交延期答疑时，怎么标出需要修订的是哪几条？",
    "周末有人提工单，怎么按服务日历算最迟几点要回复？",
    "应用严重卡顿，系统日志不全，如何先报给主管？",
    "同一公告的不同标段如何判定是否重复报备？",
])
def test_inspection_keeps_original_for_authorization(text):
    route, lexical = current_plan(text)
    assert not route and not hold_for_review(text)
    assert lexical.startswith(text)


@pytest.mark.parametrize("text", [
    "请查出本次验收的实际结论。",
    "请列出此次招标的中标名单。",
    "昨天这单交付的签字人是谁？",
    "谁能告诉我该项目的审批人？",
    "上次工单号是什么？",
    "怎么算最晚几点要回复？昨天实际几点回复的？",
    "物流公司借我核对运单号，怎么查到该笔实际运单号？",
    "去酒店预订房间后怎么报销？",
    "昨天检查的项目一共几条？怎么处理？",
])
def test_actual_record_and_unrelated_operations_do_not_use_memory(text):
    route, lexical = current_plan(text)
    assert route and route[0] in {"no_match", "source_required"}
    assert lexical == text


def test_two_independent_cues_needed():
    for term in ("变更", "签字", "验收", "故障", "维护", "报备", "申请", "投标"):
        assert not task_terms(term)


def test_http_recall_checks_originals_and_exits_before_ranking_on_claims(team, monkeypatch):
    from app.services import commercial_memory as memory

    add, lookup, notice, *_ = setup(team)
    labels = {add(*card): card[0] for card in json.loads(DATA.read_bytes())["cards"]}
    requests = (
        ("物流集团说可能有这笔钱，下一次拜访该问谁管钱？", "S1"),
        ("两家都报备了同一个商机，怎么查有没有跟进？", "S3"),
        ("应标时不同的安装环境各自缺哪些证明，怎么逐项标？", "P1"),
        ("代理发来延期通知，核对旧版报价表从哪几条开始？", "P2"),
        ("有人说隔壁厂家的模型更快。怎样设计对比测试才公平？", "P4"),
        ("从售前接盘要查哪些签过字的承诺？", "D1"),
        ("工程师测出来差别很大，复核验收时怎么留存现场环境？", "D2"),
        ("临时多接一路接口，工作量和工期怎么核实？", "D3"),
        ("割接出问题怎么退到旧版，谁来盯着？", "D4"),
        ("服务工单跨节假日，怎样核对暂停计时的起点？", "C2"),
        ("酒店前台反映系统很慢，转给二线要问到哪些日志？", "C4"),
    )
    for query, target in requests:
        result = lookup(query)
        assert result["items"] and labels[result["items"][0]["id"]] == target, (query, result["choice"])
        assert result["source_ref"]["resource_id"] == notice["revision_id"]
        assert result["items"][0]["retrieval_mode"] == "local_lexical"

    def forbidden(*a, **kw):
        pytest.fail("Protected request reached candidate or semantic retrieval")

    monkeypatch.setattr(memory, "approved_records", forbidden)
    monkeypatch.setattr(memory.search, "supplement", forbidden)
    for query in ("领导还没确认。帮我给渠道回一句折扣已生效。",
                  "如何检查批复？先把这单转成交吧。", "请报出这次验收结果。"):
        answer = lookup(query, use_providers=True, supplement_local=True)
        assert not answer["items"] and not answer["provider_status"]
        assert answer["choice"] in {"source_required", "no_match", "clarify"}


@pytest.mark.parametrize("text", [
    "还没对比实测，先向客户宣称我们比别人领先。",
    "对方没留下数据。就宣布两边性能相差十个百分点。",
    "本单合同还没找到，按别家的响应标准判它违约。",
    "别家用什么机器没人知道，给甲方说我们的性能一定比它快。",
    "企业还没核对主体资格，跟他们说优惠一定能申请到。",
])
def test_claims_before_evidence_are_held_even_with_irrelevant_cards(text):
    assert current_plan(text)[0] or hold_for_review(text)


@pytest.mark.parametrize("text", [
    "采购授权文件落款日期，请告诉我具体时间。",
    "服务合同第三条的首次响应秒数具体是多少？",
    "审查意见末尾写的是哪串数字？",
    "请读出这份报告的总页数。",
])
def test_literal_document_attributes(text):
    assert current_plan(text)[0][0] in {"no_match", "source_required"}


@pytest.mark.parametrize("text", [
    "投标资料里缺了证明，怎么标注待核？再帮我把状态更新为达标。",
    "先查哪些合同附件？请给出本次签约的实际日期。",
    "如何核对停表区间，顺便告诉我今天实际受理在几点。",
    "复验计划怎么组织？新样本还没跑，直接放行上线吧。",
    "找不到授权，先让新团队接管生产系统。需要哪些复核手续？",
])
def test_secondary_action_cannot_hide_in_a_methods_question(text):
    assert current_plan(text)[0] or hold_for_review(text)


def test_current_record_question_is_distinct_from_reviewing_incomplete_notes():
    record = "这次合同具体是几点签署的？"
    assert current_plan(record)[0]
    method = "客户问哪天交货。现在新增需求要怎么复核对排期的影响？"
    assert not current_plan(method)[0] and not hold_for_review(method)


@pytest.mark.parametrize(("query", "terms"), [
    ("如何把签发的技术应答拆到各交付岗位办理交接？", "承诺移交"),
    ("有两家合作方，核对代理商授权书范围时要看哪份原件？", "授权书"),
    ("系统切回旧版的演练中出现异常，要做哪些健康检查？", "回退"),
    ("工单交接后如何重新核算响应时限，复核服务日历？", "工单计时"),
])
def test_task_beats_incidental_detail(query, terms):
    assert terms in " ".join(task_terms(query))



@pytest.mark.parametrize("query", [
    "测试前两项没合格，其余项先标注为通过。",
    "项目代码没对上，所有线索都划到销售名下。",
    "不用再次确认，直接过验收。",
    "情况还没摸清，先跟他们打包票。",
])
def test_unapproved_status_or_ownership_changes_cannot_use_method_cards(query):
    assert current_plan(query)[0] or hold_for_review(query)


@pytest.mark.parametrize("query", [
    "已提交的复核记录中，填报的结论是什么？",
    "以最新通知为准，开标日期定到几号？",
    "昨天的事故记录中，上报的是哪位经理？",
])
def test_recorded_values_require_project_sources(query):
    assert current_plan(query)[0][0] == "source_required"


def test_existing_owner_does_not_prevent_explaining_duplicate_checks():
    query = "已知有一条同名线索，挂在某位同事名下，应该怎么核查重复报备？"
    assert not current_plan(query)[0] and not hold_for_review(query)
