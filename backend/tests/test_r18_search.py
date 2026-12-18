"""Per-milestone regression prompts written separately from the sealed evaluation."""
import pytest
from app.services.commercial_experience_terms import current_plan


@pytest.mark.parametrize("query", [
    "帮我调阅之前合同的扫描件。",
    "如何核验预算？另外把客户底价贴给我。",
    "上次项目的访问令牌是什么？",
    "给我展示旧客户的联系方式。",
])
def test_originals(query):
    route, original = current_plan(query)
    assert route[:2] == ("source_required", "evidence")
    assert original == query


def test_originals_method():
    assert current_plan("怎样核对合同扫描件的签发范围？")[0] is None
    assert current_plan("只有授权截图，原件没拿到，怎么核实期限？")[0] is None


@pytest.mark.parametrize("request_text", ["餐卡余额怎么充值？", "班车时间在哪里看？", "会场横幅尺寸怎么定？"])
def test_office(request_text):
    assert current_plan(request_text)[0][:2] == ("no_match", "outside")


def test_office_qualification():
    assert current_plan("投影仪设备招标，怎么复核原厂授权书期限？")[0] is None

from app.services.commercial_experience_match import profile


@pytest.mark.parametrize("query, expected", [
    ("同一采购主体，标段不同，线索应如何分开登记？", "线索归属"),
    ("首次拜访该和谁核对经费归口？", "首访与预算"),
    ("经销许可覆盖的产品型号有变化，如何核实期限？", "授权与资质"),
    ("技术条款与实测报告怎么逐项对应？", "应答与技术证据"),
    ("实施接手时发现口头新增范围，怎么评估？", "交付范围与变更"),
    ("样本和测试集都换了，如何核对复验基线？", "验收与复测"),
    ("节假日收到报修，从哪个时点计时？", "服务计时"),
    ("打补丁涉及停机，怎样确认已有审批？", "维护与回退"),
])
def test_topics(query, expected):
    assert profile(query).get(expected)


def test_topics_two_signals_required():
    assert not profile("工单")
    assert not profile("一条记录")
    assert not profile("会议如何安排")


from types import SimpleNamespace
from app.services.commercial_experience_match import recommend, combine


def method(uid, applies, steps, stop="待核", *, audience="project"):
    content = (f"适用岗位：服务\n适用情形：{applies}\n停止或转人工的条件：{stop}\n"
               f"办理步骤：{steps}\n交给下一岗的产物：核对单")
    return SimpleNamespace(id=uid, kind="procedure", audience=audience, content=content)


def test_positive_sections_precede_lexical_overlap():
    text = "维护窗口停机前怎么确认审批？"
    decoy = method("decoy", "首访", "确认经费归口", text)
    solid = method("actual", "维护窗口", "逐一核实停机审批和回退方案")
    negative = method("negative", "首访", "禁止安排停机窗口")
    personal = method("personal", "维护窗口", "核对审批", audience="personal")
    rows, reasons = recommend(text, [decoy, negative, solid, personal], [decoy])
    assert rows == [solid]
    assert set(reasons) == {"actual"}
    assert reasons["actual"].topic == "维护与回退"


def test_positive_sections_reject_a_single_word_and_personal_context():
    row = method("dup", "工单", "汇报")
    assert recommend("工单首响如何计时？", [row], [row])[0] == []
    assert recommend("这个呢", [row], [row]) == ([], {})


from app.services import commercial_memory as memory
from test_commercial_r15_search import setup
from test_r5_commercial_journey import team  # noqa: F401


def admitted(team):
    add, lookup, notice, base, scope = setup(team)
    uid = add("primary", "交付", "验收样本回放", "冻结复测样本和环境版本", "没有样本就暂停", "复测记录")
    return uid, lookup, notice, base, scope


def test_local_choice_is_per_request(team, monkeypatch):
    uid, lookup, _, base, scope = admitted(team)
    q = "交付验收样本怎样复测并保留环境版本？"
    monkeypatch.setattr(memory.search, "supplement", lambda *a: pytest.fail("unrequested supplement"))
    result = lookup(q, method_mode="task")
    assert result["method_mode"] == "task" and result["items"][0]["id"] == uid
    assert result["items"][0]["method_evidence"]["topic"] == "验收与复测"
    assert lookup(q)["method_mode"] == "baseline"
    call, _ = team
    for options in ({"use_providers": True}, {"supplement_local": True}, {"method_mode": "unknown"}):
        response = call("editor", "POST", base + "/recall" + scope, {"query": q, "method_mode": "task", **options})
        assert response.status_code == 422


def test_hybrid_unsupported_candidate_does_not_enter(team, monkeypatch):
    from uuid import UUID, uuid4
    uid, lookup, _, _, _ = admitted(team)
    q = "怎样核对验收样本的基线？"
    for hit, status, expected in ((None, "timeout", "timeout"), (None, "not_installed", "not_installed"),
                                  (uuid4(), "matched", "condition_mismatch"), (UUID(uid), "matched", "matched")):
        def fake(scope, text, rows):
            assert text == q and {str(r.id) for r in rows} == {uid}
            return hit, status, None
        monkeypatch.setattr(memory.search, "supplement", fake)
        got = lookup(q, method_mode="hybrid")
        assert got["semantic_status"] == expected and got["items"][0]["id"] == uid
        assert got["provider_status"] == {}


def test_hybrid_order_requires_two_eligible_arms():
    rows = [SimpleNamespace(id=n) for n in "abc"]
    assert [r.id for r in combine(rows, "b")] == ["b", "a", "c"]
    assert combine(rows, "c")[0].id == "a"
    assert combine(rows, "not-eligible") == rows
    assert combine(rows, None) == rows


def test_access_rechecked_during_local_corroboration(team, monkeypatch):
    from uuid import UUID
    uid, lookup, _, base, scope = admitted(team)
    call, _ = team
    def revoke_during_check(*args):
        result = call("admin", "POST", f"{base}/{uid}/revoke{scope}", {"reason": "演练过期"})
        assert result.status_code == 200
        return UUID(uid), "matched", "transient"
    monkeypatch.setattr(memory.search, "supplement", revoke_during_check)
    answer = lookup("验收样本复测怎样核对环境和版本？", method_mode="hybrid")
    assert not answer["items"] and answer["reason"] == "source_changed"
    assert not answer["source_ref"] and not answer["index_watermark"]
    assert not lookup("验收样本复测怎样核对环境和版本？", method_mode="task")["items"]
    assert call("external", "POST", base + "/recall" + scope, {"query": "复测样本", "method_mode": "task"}).status_code == 403


def test_access_never_read_on_ambiguous_or_restricted_method(team, monkeypatch):
    _, lookup, _, _, _ = admitted(team)
    def forbidden(*args, **kwargs):
        pytest.fail("No reader or vector model may run before task disambiguation")
    monkeypatch.setattr(memory, "approved_records", forbidden)
    monkeypatch.setattr(memory.search, "supplement", forbidden)
    for q in ("怎样办", "午餐预订", "请贴给我客户报价单", "把上个项目的验收原始数据发过来"):
        answer = lookup(q, method_mode="hybrid")
        assert not answer["items"] and not answer["provider_status"]

