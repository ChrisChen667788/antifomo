"""One-page structure, export fidelity and evidence checks, no provider calls."""

import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from pptx import Presentation
from pydantic import ValidationError

from app.api.commercial_slides import Plan, Planned
from app.services import commercial_slides_craft as craft
from app.services import commercial_slides_planner as planner
from app.services import commercial_slides_pptx as office
from app.services import commercial_slides_provider as api
from app.services import commercial_slides_remote as remote
from app.services import commercial_slides_scene as scene

SOURCE = "原公告｜原截止日为 6 月 28 日，授权至 6 月 30 日。\n\n更正公告｜同年更正为 7 月 5 日。\n尚未签发。"
PROVIDER = SimpleNamespace(model="test", label="demo")


def request(**opts):
    return dict(
        {
            "mode": "create",
            "theme": "azure",
            "lang": "zh",
            "count": 1,
            "prompt": "授权是否仍有效？",
            "composition": "auto",
            "material": SOURCE,
            "use_ai": False,
        },
        **opts,
    )


def writing():
    return {
        "title": "原授权未覆盖新截止日",
        "lead": "先对照两份公告。",
        "blocks": [
            {
                "label": "原件",
                "text": "原截止日为6月28日，授权至6月30日。",
                "refs": [1],
            },
            {"label": "更正", "text": "同年更正为7月5日。", "refs": [3]},
        ],
        "decision": "请补齐授权。",
        "speech": "先看原截止日，再核对更正后的截止日。",
    }


def trial(monkeypatch, obj):
    calls = []

    def chat(p, system, payload, **budget):
        calls.append(json.loads(payload))
        return json.dumps(obj, ensure_ascii=False)

    monkeypatch.setattr(api, "chat", chat)
    result = remote.plan(request(use_ai=True), PROVIDER)
    assert len(calls) == 1 and set(calls[0]) == {"language", "brief", "source_lines"}
    return Planned.model_validate(result)


@pytest.mark.parametrize(
    ("prompt", "kind"),
    [
        ("给销售准备首访", "journey"),
        ("Enterprise architecture", "layers"),
        ("compare offers", "evidence"),
        ("流程设计", "journey"),
        ("给我结构", "evidence"),
    ],
)
def test_selection_prefers_prompt(prompt, kind):
    out = planner.plan(request(prompt=prompt))
    assert out["craft"] == {
        "layout": kind,
        "covered": [1, 3, 4],
        "missing": [],
        "flags": [],
    }
    assert out["engine"] == "local"
    assert out["deck"]["slides"][0]["layout"] == kind


def test_exact_references_and_warnings(monkeypatch):
    r = trial(monkeypatch, writing())
    assert r.craft.covered == [1, 3] and r.craft.missing == [4]
    assert [(item.label, item.lines) for item in r.craft.citations] == [
        ("原件", [1]),
        ("更正", [3]),
    ]
    assert r.model_pages == [1] and r.engine == "api"
    assert "未引用" in r.craft.flags[0]
    assert "7月5日" in r.deck.slides[0].body[2]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda x: x.update(lead="虚构 90% 提升"),
        lambda x: x["blocks"][0].update(refs=[False]),
        lambda x: x["blocks"][0].update(refs=[2]),
        lambda x: x["blocks"][0].update(refs=[3]),
        lambda x: x["blocks"][0].update(text="自动签发 9 张"),
        lambda x: x["blocks"][0].update(label="更正"),
        lambda x: x.update(title="已签发"),
        lambda x: x.update(decision="password=example"),
        lambda x: x.update(blocks=[]),
    ],
)
def test_reject_unsupported_claims_or_invalid_scope(monkeypatch, mutate):
    obj = writing()
    mutate(obj)
    with pytest.raises(api.ProviderError, match="invalid"):
        trial(monkeypatch, obj)


def test_unverified_speech_cannot_overwrite_good_page(monkeypatch):
    obj = writing()
    obj["speech"] = "已经实现节省 50%。"
    r = trial(monkeypatch, obj)
    assert "50" not in r.deck.slides[0].notes and any(
        "讲稿" in s for s in r.craft.flags
    )
    assert r.deck.slides[0].title == obj["title"]


def test_never_send_keys(monkeypatch):
    monkeypatch.setattr(api, "chat", lambda *a, **kw: pytest.fail("transport"))
    with pytest.raises(api.ProviderError, match="sensitive"):
        remote.plan(request(material="api_key=synthetic", use_ai=True), PROVIDER)


def test_conditional_not_yet_an_event():
    assert craft._asserted_condition(
        "机房移交记录缺失。", "缺少机房移交记录时不能确认工期。"
    )
    assert not craft._asserted_condition(
        "若机房移交记录缺失时，暂停。", "缺少机房移交记录时不能确认工期。"
    )


def test_excess_material_disclosed():
    out = planner.plan(request(material="A\nB\nC\nD\nE\nF\nG\nH"))
    assert out["craft"]["missing"] == [6, 7]
    assert out["deck"]["slides"][0]["body"] == list("ABCDEH")
    assert planner.plan(request(material="x" * 170))["craft"]["missing"] == [1]


@pytest.mark.parametrize(
    "bad", [{"count": 2}, {"mode": "beautify"}, {"composition": "cover"}]
)
def test_no_implicit_coercion(bad):
    with pytest.raises(ValidationError):
        Plan.model_validate(dict(request(**bad), revision=1))


def test_no_date_index_for_uncertain_years():
    assert scene.dates(SOURCE.splitlines()) == ["6 月 28 日", "6 月 30 日", "7 月 5 日"]
    assert not scene.dates([SOURCE.replace("同年", "次年")])
    assert not scene.dates([SOURCE + " 9 月 7 日"])
    assert not scene.dates([SOURCE.replace("6 月 30 日", "2 月 30 日")])


@pytest.mark.parametrize("layout", scene.LAYOUTS)
@pytest.mark.parametrize("count", range(1, 7))
def test_editable_roundtrip(layout, count):
    original = planner.plan(request(composition=layout))["deck"]
    page = original["slides"][0]
    body = [
        "复验依据",
        "原件｜核对生效日期。",
        "边界｜尚未授权。",
        "条件｜核实材料。",
        "第一行\n第二行",
        "请业务复核。",
    ]
    page.update(body=body[:count], locked=True)
    data = office.export_pptx(original)
    copy = office.import_pptx(data)
    assert copy["slides"] == original["slides"]
    assert len(Presentation(BytesIO(data)).slides[0].shapes) > 12


def test_editable_date_index_and_beautify():
    deck = planner.plan(request())["deck"]
    data = office.export_pptx(deck)
    assert office.import_pptx(data)["slides"] == deck["slides"]
    assert "7 月 5 日" in [
        s.text for s in Presentation(BytesIO(data)).slides[0].shapes if s.has_text_frame
    ]
    assert (
        planner.plan({"mode": "beautify", "deck": deck, "prompt": "美化"})["deck"][
            "slides"
        ][0]["layout"]
        == "evidence"
    )


def test_browser_scene_snapshot_matches_export():
    path = (
        Path(__file__).resolve().parents[2]
        / "src/components/commercial/slides-scenes.json"
    )
    assert json.loads(path.read_text()) == scene.snapshot()


@pytest.mark.parametrize(
    ("basis", "bad"),
    [
        ("6 月 30 日，7 月 5 日。", "改至6月5日。"),
        ("不能自动批准退款，缺件不受理。", "可以自动批准退款，缺件不受理。"),
        ("禁止外发文件。", "允许外发文件。"),
        ("Agents must not approve refunds.", "Agents can approve refunds."),
    ],
)
def test_shifted_day_or_policy_direction(basis, bad):
    with pytest.raises(ValueError, match="unsupported"):
        craft._checked_text(bad, basis, 140)
    assert craft._checked_text(basis, basis, 140) == basis


def test_dense_architecture_panel_edit_roundtrip():
    deck = planner.plan(request(composition="layers"))["deck"]
    body = ["复核方法"]
    for name in ("工单", "接入", "检索", "知识库"):
        body.append(
            name
            + "｜先按工单所在组织检查访问范围，核实材料出处、适用部门和引用版本。条件缺失时交给项目经理确认并补充依据，不直接批准。"
        )
    body.append("请复核。")
    page = deck["slides"][0]
    page.update(body=body)
    assert scene.fields(page, 1, 1)[1] == ("blueprint", 4, True)
    stream = office.export_pptx(deck)
    assert office.import_pptx(stream)["slides"] == [page]
    book = Presentation(BytesIO(stream))
    right = [x for x in book.slides[0].shapes if x.name == "af:item-tail"]
    assert len(right) == 4
    right[1].text = "修改后回传。"
    output = BytesIO()
    book.save(output)
    result = office.import_pptx(output.getvalue())["slides"][0]
    assert result["body"][2].endswith("修改后回传。")
    assert result["body"][3:] == body[3:]
    body[2] = "接入｜很短。"
    assert scene.fields(page, 1, 1)[1][0] == "layers"


def test_verbatim_source_divider_is_not_a_new_field(monkeypatch):
    value = writing()
    value["blocks"][0].update(label="原公告", text=SOURCE.splitlines()[0])
    result = trial(monkeypatch, value)
    assert result.deck.slides[0].body[1] == SOURCE.splitlines()[0]
    value["blocks"][0]["text"] = "原公告｜虚构的原文"
    with pytest.raises(api.ProviderError):
        trial(monkeypatch, value)


def test_dedicated_evidence_for_decision_and_literal_matching(monkeypatch):
    row = writing()
    row.update(decision="尚未签发。", decision_refs=[4])
    result = trial(monkeypatch, row)
    assert (
        result.craft.covered == [1, 3, 4] and result.craft.citations[-1].label == "结论"
    )
    source = "无依据时转交店长处理。"
    used = set()
    assert craft.literal_citations("", source, {1: source}, used, False) == [
        {"label": "结论", "lines": [1]}
    ]
    assert used == {1}
    assert not craft.literal_citations("", source, {1: source, 2: source}, set(), False)
    assert not craft.literal_citations("", source[:-2], {1: source}, set(), False)


@pytest.mark.parametrize("bad", [[99], [True], "4", [0]])
def test_reject_out_of_scope_decision_references(monkeypatch, bad):
    with pytest.raises(api.ProviderError):
        trial(monkeypatch, {**writing(), "decision_refs": bad})


def test_timelines_need_positive_same_year_statement():
    items = ["6 月 28 日", "6 月 30 日", "7 月 5 日"]
    assert scene.dates([*items, "以上为同一年"])
    assert not scene.dates([*items, "不同年"])
    assert not scene.dates([*items, "非同一年"])


def test_same_year_note_must_be_verbatim_and_grounded():
    rows = ["原截止｜6 月 28 日。", "授权｜6月30日。", "更正｜7 月 5 日。"]
    scope = " ".join(rows) + "以上为同年日期。"
    note = craft.retain_date_context
    assert note("核查授权", rows, scope).endswith("以上为同年日期。")
    for other in (
        scope.replace("28", "29"),
        scope.replace("同年", "跨年"),
        scope.replace("以上为", "未确认"),
    ):
        assert note("核查授权", rows, other) == "核查授权"
    assert note("跨年", rows, scope) == "跨年"
