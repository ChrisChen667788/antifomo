"""Semantic diagrams depend on authored roles. Keep office text editable."""

from io import BytesIO
from itertools import combinations, pairwise

import pytest
from app.services import commercial_slides_pptx as office
from app.services import commercial_slides_scene as scene
from pptx import Presentation

RETRIEVAL = [
    "服务台｜展示匹配条款。",
    "检索服务｜先按门店权限和日期筛选。",
    "制度库｜保留制度原文和版本。",
]
REVIEW = [
    "还原订单｜遮盖姓名与电话。",
    "查找制度｜比对订单日期。",
    "复核例外｜版本冲突时转交店长。",
    "留存结果｜记录复核意见。",
]
LOOP = [
    "收集原题｜保留交易日。",
    "定位偏差｜核对答复与当期条款。",
    "修改规则｜核准后发布新版本。",
    "重放验证｜回到第一步，用同一订单复查。",
]


def slide(layout, items, full=True):
    return {
        "title": "试点验证",
        "body": ["演练样本", *items, "待负责人核实。"] if full else items,
        "layout": layout,
        "source": "测试样本",
        "image": "",
        "notes": "核对输出顺序。",
        "locked": True,
    }


@pytest.mark.parametrize(
    ("kind", "layout", "items", "full"),
    [
        ("retrieval", "layers", RETRIEVAL, True),
        ("retrieval", "layers", ["客服端｜适用范围", *RETRIEVAL[1:]], True),
        ("alternatives", "compare", ["继续试点｜范围不变", "扩围｜先核权限"], True),
        ("peers", "journey", ["售前｜问题", "交付｜复核", "运营｜适用性"], True),
        (
            "peers",
            "compare",
            ["接收条件｜有效", "退回条件｜缺原文", "办理责任｜服务"],
            True,
        ),
        (
            "returnBranch",
            "journey",
            ["登记｜题目", "核查｜依据", "复验｜原题", "退回｜没有依据退回登记"],
            True,
        ),
        ("retrievalUp", "layers", RETRIEVAL[::-1], False),
        ("retrieval", "layers", ["UI｜A", "Search｜B", "Knowledge base｜C"], False),
        ("gate", "journey", REVIEW, True),
        ("gate", "journey", ["Request｜A", "Review｜B", "Issue｜C"], False),
        ("cycle", "journey", LOOP, True),
        ("cycle", "journey", [*LOOP[:3], "Repeat｜Return to step 1."], True),
    ],
)
def test_semantic_editable_diagram(kind, layout, items, full):
    page = slide(layout, items, full)
    _, profile = scene.fields(page, 1, 1)
    assert profile == (kind, len(items), full)
    ops = scene.recipe(*profile)
    assert scene.snapshot()[f"{kind}-{len(items)}-{int(full)}"] == ops
    assert ops != scene.recipe(layout, len(items), full)
    deck = {"title": "演练", "theme": "midnight", "slides": [page], "warnings": []}
    data = office.export_pptx(deck)
    assert office.import_pptx(data)["slides"] == [page]
    presentation = Presentation(BytesIO(data))
    shapes = presentation.slides[0].shapes
    captions = [s for s in shapes if s.name == "af:item-label"]
    assert [s.text for s in captions] == [x.split("｜")[0] for x in items]
    for shape in shapes:
        assert shape.left >= 0 and shape.top >= 0
        assert shape.left + shape.width <= presentation.slide_width + 2
        assert shape.top + shape.height <= presentation.slide_height + 2
        assert shape.name.startswith("af:")
    captions[1].text = "更改"
    out = BytesIO()
    presentation.save(out)
    expected = page["body"].copy()
    expected[int(full) + 1] = "更改｜" + items[1].split("｜")[1]
    assert office.import_pptx(out.getvalue())["slides"][0]["body"] == expected


@pytest.mark.parametrize(
    ("layout", "items"),
    [
        ("layers", [RETRIEVAL[0], "检索服务", RETRIEVAL[2]]),
        ("layers", [RETRIEVAL[1], RETRIEVAL[0], RETRIEVAL[2]]),
        ("layers", ["前端｜问答", "检索｜原文", "交付｜说明"]),
        ("journey", [*REVIEW[:2], "核验｜此项无需复核。", REVIEW[-1]]),
        ("journey", [*REVIEW[:2], "跳过复核｜直接按旧稿。", REVIEW[-1]]),
        ("journey", [*REVIEW[:3], "禁止签发｜转人工处理。"]),
        ("journey", [*LOOP[:3], "结束｜不回到第一步。"]),
        ("journey", [*LOOP[:3], "Verify｜Do not return to step 1."]),
        ("journey", [*LOOP[:3], "Verify｜Don't return to step 1."]),
        ("layers", [RETRIEVAL[0], "跳过检索｜仅演示。", RETRIEVAL[2]]),
        ("journey", [*LOOP[:3], "重放验证｜记录结果。"]),
    ],
)
def test_ambiguous_or_exempt_does_not_invent_a_diagram(layout, items):
    page = slide(layout, items)
    page["notes"] = "服务台 检索服务 制度库 复核 留存 回到第一步"
    assert scene.fields(page, 1, 1)[1] == (layout, len(items), True)


def test_independent_text_regions_in_every_semantic_scene():
    for key, ops in scene.snapshot().items():
        if key.split("-")[0] not in ("retrieval", "retrievalUp", "cycle", "gate"):
            continue
        labels = [op for op in ops if op[0] == "text"]
        for a, b in combinations(labels, 2):
            x, y, w, h = a[2:6]
            xx, yy, ww, hh = b[2:6]
            assert x + w <= xx or xx + ww <= x or y + h <= yy or yy + hh <= y, (
                key,
                a[6],
                b[6],
            )


def test_event_alignment_with_independent_owners():
    events = [
        "原截止｜6 月 28 日。",
        "原授权｜6月30日。",
        "变更｜7 月 5 日，同年。",
        "分工｜商务核对，渠道补件。",
    ]
    page = slide("evidence", events)
    _, key = scene.fields(page, 1, 1)
    assert key == ("timeline", 4, True)
    ops = scene.recipe(*key)
    centers = {o[6]: o[3] + o[5] / 2 for o in ops if o[0] == "text"}
    for i in range(3):
        assert centers[f"head{i}"] == pytest.approx(centers[f"date{i}"], abs=0.02)
    assert centers["head3"] > centers["date2"] + 45
    for altered in (
        events[::-1],
        events[:2] + ["变更｜同年7月5日或6月30日。", events[-1]],
    ):
        assert scene.fields(slide("evidence", altered), 1, 1)[1][0] == "dates"
    deck = {"theme": "azure", "title": "Review", "slides": [page], "warnings": []}
    assert office.import_pptx(office.export_pptx(deck))["slides"] == [page]


def test_literal_event_prefix_is_moved_once_and_roundtrips():
    events = [
        "原截止｜6 月 28 日，同年原截止日。",
        "原授权｜06月30日，未覆盖新截止日。",
        "更正｜延期至7月5日，须补件。",
    ]
    page = slide("evidence", events)
    values, key = scene.fields(page, 1, 1)
    assert key == ("timeline", 3, True)
    assert values["date1"] == "06月30日" and values["text1"] == "未覆盖新截止日。"
    assert values["text2"] == "延期至7月5日，须补件。"
    deck = {"theme": "azure", "title": "Review", "slides": [page], "warnings": []}
    raw = office.export_pptx(deck)
    assert office.import_pptx(raw)["slides"] == [page]


@pytest.mark.parametrize(
    "last",
    [
        "退回｜若缺附件禁止退回登记",
        "退回｜如果找不到原文，不要直接退回登记。",
        "退回｜若有缺失，请记录原文。后续退回登记。",
        "Return｜If missing, don't return to 登记.",
        "退回｜没有依据时退回第二岗",
        "退回｜没有依据时不得退回登记",
    ],
)
def test_exception_arrow_requires_unambiguous_destination(last):
    _, profile = scene.fields(
        slide("journey", ["登记｜题目", "核对｜原文", "回放｜结果", last]), 1, 1
    )
    assert profile[0] != "returnBranch"


def test_ordinary_comparison_has_no_synthetic_shared_decision():
    assert not scene.fields(slide("compare", ["甲｜一", "乙｜二"], full=False), 1, 1)[1]
    assert not scene.fields(
        slide("compare", ["甲｜一", "乙｜二", "丙｜三", "丁｜四"], full=False), 1, 1
    )[1]


def test_no_unconfirmed_return_target_or_forward_arrow():
    page = slide("journey", [*LOOP[:3], "退回｜如有问题，返回起点。"])
    _, key = scene.fields(page, 1, 1)
    assert key == ("exceptionRow", 4, True)
    # The three conditional path shapes are absent, but the labels are preserved.
    paths = lambda name: [op for op in scene.recipe(name, 4, True) if op[0] == "path"]
    assert len(paths("returnBranch")) == len(paths("exceptionRow")) + 3
    assert all(op in paths("returnBranch") for op in paths("exceptionRow"))


@pytest.mark.parametrize("locked", [True, False])
def test_explicit_focus_treatment_survives_reopen(locked):
    page = {
        **slide("evidence", ["现状：审核", "目标：复核"]),
        "locked": locked,
        "treatment": "focus",
    }
    assert scene.fields(page, 1, 1)[1] == ("focus", 2, True)
    deck = {"theme": "azure", "title": "Review", "slides": [page], "warnings": []}
    assert office.import_pptx(office.export_pptx(deck))["slides"] == [page]


def test_same_year_scrambled_dates_keep_roles():
    from app.services.commercial_slides_dispatch import structure

    rows = [
        "以下为同年",
        "原截止｜3 月 12 日",
        "公告｜3 月 6 日",
        "新截止｜3 月 26 日",
        "先核准",
    ]
    assert structure(rows) == "evidence"
    values, key = scene.fields(
        {"title": "公告", "layout": "evidence", "source": "", "body": rows}, 1, 1
    )
    assert key == ("datePairs", 3, True)
    assert values["head0"] == "原截止" and values["text0"] == "3 月 12 日"


def test_english_return_and_distinct_valid_treatment():
    rows = [
        "Intake｜Keep a copy",
        "Review｜Read the policy",
        "Check｜Verify",
        "Return｜If missing, don't return to Intake.",
    ]
    page = slide("journey", rows)
    assert scene.fields(page, 1, 1)[1][0] == "exceptionRow"
    page["body"][-2] = "Return｜If missing, return to Intake."
    assert scene.fields(page, 1, 1)[1][0] == "returnBranch"
    page["treatment"] = "focus"
    assert scene.fields(page, 1, 1)[1][0] == "conditionList"
    doc = {"theme": "azure", "title": "Review", "slides": [page], "warnings": []}
    assert office.import_pptx(office.export_pptx(doc))["slides"] == [page]


def test_branch_captions_allow_for_native_powerpoint_font_substitution():
    # On macOS PowerPoint rendered each string at 270 pt and left its final
    # punctuation on a separate line in the old 264 pt frames.
    captions = [
        "保留原问题和原答复，隐去顾客个人信息。",
        "对照修订后的制度，标记没有原文的答复。",
        "用原问题重试，记录引用条款和实际结果。",
    ]
    page = slide(
        "journey",
        [
            *(
                key + "｜" + detail
                for key, detail in zip(("登记", "核查", "复验"), captions, strict=True)
            ),
            "退回｜没有原文时退回登记，重新指定核查责任人。",
        ],
    )
    deck = {"theme": "azure", "title": "Review", "slides": [page], "warnings": []}
    raw = office.export_pptx(deck)
    shapes = Presentation(BytesIO(raw)).slides[0].shapes
    frames = [
        shape for shape in shapes if shape.has_text_frame and shape.text in captions
    ]
    assert len(frames) == 3
    for frame in frames:
        assert frame.width.pt >= 278
    assert all(
        right.left.pt - left.left.pt - left.width.pt >= 27.9
        for left, right in pairwise(frames)
    )
    assert office.import_pptx(raw)["slides"] == [page]


@pytest.mark.parametrize(
    ("title", "items", "metaphor"),
    [
        (
            "先试一个展厅，还是一次覆盖全馆？",
            ["单厅｜一组", "全馆｜两组"],
            "focusChoice",
        ),
        ("Three roles", ["场馆｜检查", "主办｜确认", "服务｜留存"], "focusPeople"),
        ("三方职责", ["场馆｜检查", "主办｜确认"], "focus"),
        ("二选一", ["没有标题", "全馆｜两组"], "focus"),
    ],
)
def test_focus_respects_role_and_choice_headings(title, items, metaphor):
    page = {**slide("evidence", items), "title": title, "treatment": "focus"}
    assert scene.fields(page, 1, 1)[1] == (metaphor, len(items), True)
    deck = {"theme": "azure", "title": "Review", "slides": [page], "warnings": []}
    raw = office.export_pptx(deck)
    assert office.import_pptx(raw)["slides"] == [page]
