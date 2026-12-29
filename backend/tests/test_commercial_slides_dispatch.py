"""Source-preserving diagram selection, geometry and model boundaries."""

from copy import deepcopy
from io import BytesIO
from itertools import combinations

import pytest
from pptx import Presentation

from app.services import commercial_slides_craft as craft
from app.services import commercial_slides_dispatch as dispatch
from app.services import commercial_slides_planner as planner
from app.services import commercial_slides_pptx as office
from app.services import commercial_slides_remote as remote
from app.services import commercial_slides_scene as scene

INPUT = ["输入：交易日", "推理：筛选有效版本", "输出：附上条款位置"]
STATS = ["覆盖：48 家", "待核对：12 条", "已处理：8 条", "响应：120 ms"]
CHECK = ["现象｜说法不同", "原因｜版本差异", "处置｜按日期核对"]
PAIR = ["Before: Re-key entries", "After: Review changes"]


def request(rows, **changes):
    return {
        "mode": "create",
        "prompt": "门店对照材料",
        "composition": "auto",
        "material": "\n".join(rows),
        "count": 1,
        "lang": "zh",
        "use_ai": False,
        **changes,
    }


@pytest.mark.parametrize(
    ("kind", "rows"),
    [
        (
            "planes",
            [
                "接入层｜门店端",
                "编排层｜租户策略",
                "模型层｜本地推理",
                "数据层｜已生效文件",
            ],
        ),
        (
            "returnBranch",
            [
                "登记｜记录问题",
                "核对｜复查原文",
                "复验｜重放问题",
                "退回｜若缺材料，送回登记。",
            ],
        ),
        (
            "exceptionRow",
            [
                "登记｜记录问题",
                "核对｜复查原文",
                "复验｜重放问题",
                "退回｜若缺材料，退回其他岗位。",
            ],
        ),
        ("indicators", ["已登记｜40 件。", "已核查｜36 件。", "待核查｜4 件。"]),
        ("inference", INPUT),
        ("diagnosis", CHECK),
        ("change", PAIR),
        ("indicators", STATS),
        (
            "indicators",
            ["门店｜30 家", "耗时｜123456.1234万元", "周期｜7 天", "总计｜4 天"],
        ),
        ("indicators", ["门店｜30 家", "平均等待｜12 分钟"]),
    ],
)
@pytest.mark.parametrize("full", [True, False])
def test_authoring_and_readback(kind, rows, full):
    data = ["本轮演练", *rows, "店长复查。"] if full else rows
    deck = planner.plan(request(data))["deck"]
    page = deck["slides"][0]
    assert page["body"] == data
    values, key = scene.fields(page, 1, 1)
    assert key == (kind, len(rows), full)
    ops = scene.recipe(*key)
    assert ops == scene.snapshot()[f"{kind}-{len(rows)}-{int(full)}"]
    boxes = [o for o in ops if o[0] == "text" and values.get(o[6])]
    for a, b in combinations(boxes, 2):
        x, y, w, h = a[2:6]
        u, v, q, r = b[2:6]
        assert x + w <= u or y + h <= v or u + q <= x or v + r <= y
    data = office.export_pptx(deck)
    assert office.import_pptx(data)["slides"] == [page]
    prs = Presentation(BytesIO(data))
    shapes = prs.slides[0].shapes
    for s in shapes:
        assert s.left >= 0 and s.top >= 0
        assert (
            s.left + s.width <= prs.slide_width + 3
            and s.top + s.height <= prs.slide_height + 3
        )
    if kind in {"diagnosis", "inference"}:
        assert sum(s.name.startswith("af:symbol-") for s in shapes) == 3
    if kind == "indicators":
        for s in shapes:
            if s.name == "af:item-copy":
                pt = s.text_frame.paragraphs[0].runs[0].font.size.pt
                assert (
                    pt >= 10
                    and sum(map(office._unit_width, s.text)) * pt <= s.width.pt * 0.93
                )
    labels = [s for s in shapes if s.name.startswith(("af:label", "af:item-label"))]
    labels[0].text = "改名"
    result = BytesIO()
    prs.save(result)
    assert (
        office.import_pptx(result.getvalue())["slides"][0]["body"][int(full)]
        == "改名" + rows[0][len(values["head0"]) :]
    )


@pytest.mark.parametrize(
    "rows",
    [
        ["输入：提问", "跳过推理：不处理", "输出：未知"],
        ["售前：2天", "售前：3天"],
        ["覆盖：12 家", "试点：待定"],
        ["优化后：乙", "优化前：甲"],
        ["Before : one", "After: two"],
        ["Output: X", "Processing: Y", "Input: Z"],
    ],
)
def test_rejects_fabricated_roles(rows):
    assert dispatch.detect(rows) is None


@pytest.mark.parametrize("rows", [[*STATS[:3], STATS[0]], [*STATS, "第五指标：2 件"]])
def test_unframed_run_of_metrics_does_not_turn_into_conclusion(rows):
    assert dispatch.structure(rows) is None
    page = planner._slide("指标", "evidence", rows)
    assert scene.fields(page, 1, 1) == ({}, None)


def test_outline_with_mixed_pages_and_local_or_remote_speech():
    data = ["# 进展", *STATS[:2], "", "# 后续", "责任人：店长", "截止：周五"]
    req = request(data, count=2, composition=None)
    deck = planner.plan(req)["deck"]
    first, second = deck["slides"]
    assert first["source"] == "所附材料 · 第 1, 2, 3 行"
    assert second["source"] == "所附材料 · 第 5, 6, 7 行"
    assert first["body"] == data[1:3] and second["body"] == data[-2:]
    assert (first["layout"], second["layout"]) == ("evidence", "brief")
    saved = deepcopy(first)
    proposal = {
        "title": "不要覆盖原有标题",
        "body": "不要覆盖最后一条",
        "speech": "先请负责人核实。",
    }
    assert planner._apply(deck, req, {"1": proposal}, False) == ["1"]
    assert first == {
        **saved,
        "notes": saved["notes"] + "\n建议讲稿 · " + proposal["speech"],
    }
    refs = dict(enumerate(data, 1))
    changed = remote._page(
        saved, {**proposal, "i": 1, "refs": [1, 2]}, req, refs, False
    )
    assert changed == first
    with pytest.raises(ValueError, match="unrelated"):
        remote._page(saved, {**proposal, "i": 1, "refs": [6]}, req, refs, False)


def test_visual_changes_only_and_manual_selection(monkeypatch):
    def reject(_):
        raise AssertionError("explicit routes must not run an encoder")

    monkeypatch.setattr("app.services.commercial_slides_intent.suggest", reject)
    assert craft.select(request(INPUT, composition="journey")) == "journey"
    assert craft.select(request(INPUT, prompt="请不要流程图，改成证据页")) == "evidence"
    assert craft.select(request(INPUT, prompt="用流程图，不要架构图")) == "journey"
    assert craft.select(request(INPUT)) == "layers"
    page = planner._slide("演练", "brief", INPUT)
    second = {**page, "locked": True}
    deck = {"theme": "azure", "title": "演练", "slides": [page, second], "warnings": []}
    out = planner.plan({"prompt": "只调整排版", "mode": "beautify", "deck": deck})[
        "deck"
    ]
    assert out["slides"] == [{**page, "layout": "layers"}, second]
    assert page["layout"] == "brief"


def test_duplicate_title_whitespace_and_ordinary_copy_roundtrip():
    for rows in [["原文｜ 10天", "其他｜8天"], ["Before : Re-key", "After: Check"]]:
        deck = planner.plan(request(rows))["deck"]
        assert office.import_pptx(office.export_pptx(deck))["slides"] == deck["slides"]


@pytest.mark.parametrize("divider", ["：", ": ", "｜"])
def test_proof_counts_all_headings_in_typography(divider):
    from zipfile import ZipFile

    from app.services.commercial_slides_proof import _sizes

    page = [
        "来源",
        *[
            f"{label}{divider}{value}"
            for label, value in (
                ("门店", "36 家"),
                ("已处理", "20 条"),
                ("待查", "8 条"),
            )
        ],
        "复核",
    ]
    deck = planner.plan(request(page))["deck"]
    with ZipFile(BytesIO(office.export_pptx(deck))) as source:
        title, sizes = _sizes(source, 1)
    assert title == 30 and sorted(sizes) == [16, 18, 18, 18, 18, 50, 50, 50]
