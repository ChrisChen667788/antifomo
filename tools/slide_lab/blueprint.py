"""Editable four-page service review, from an explicit blueprint or a synthetic example."""

from __future__ import annotations

import argparse
import io
from pathlib import Path
from typing import Annotated, Literal

from pptx import Presentation
from pptx.util import Pt
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from .blueprint_art import (
    ALERT,
    BLUE,
    BODY,
    BORDER,
    ICE,
    ICONS,
    INK,
    MID,
    PALE,
    WHITE,
    arrow,
    box,
    bundle,
    icon,
    text,
)
from .catalog import save

Line = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=62, pattern=r"^[^\p{Cc}]+$"
    ),
]


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class Component(Fields):
    name: Line
    action: Line
    icon: Line

    @field_validator("icon")
    @classmethod
    def known(cls, v):
        if v not in ICONS:
            raise ValueError("图标可选 " + ", ".join(ICONS))
        return v


class Handoff(Fields):
    condition: Line
    owner: Line
    action: Line


class Scenario(Fields):
    given: Line
    check: Line
    expected: Line


class Blueprint(Fields):
    topic: Line
    cover: tuple[Line, Line]
    question: tuple[Line, Line]
    architecture: Line
    scope: Line
    cover_icon: Literal["search", "seal", "pen", "key"] = "search"
    systems: tuple[Component, ...] = Field(min_length=3, max_length=5)
    payloads: tuple[Line, ...] = Field(min_length=2, max_length=4)
    exceptions: tuple[Handoff, ...] = Field(min_length=1, max_length=3)
    reviewer: Handoff
    review_title: Line
    review_summary: Line
    evidence_title: Line
    evidence: tuple[tuple[Line, Line], tuple[Line, Line], tuple[Line, Line]]
    decision: Line
    approved: Handoff
    rejected: Handoff
    verification: Line
    verification_hint: Line
    cases: tuple[Scenario, ...] = Field(min_length=3, max_length=5)
    stop_rule: Line

    @model_validator(mode="after")
    def topology(self):
        count = len(self.systems)
        if len(self.payloads) != count - 1:
            raise ValueError("每两个相邻系统须提供一项交接内容")
        if len(self.exceptions) != count - 2:
            raise ValueError("每个中间系统须提供一个异常分支")
        if len({node.name for node in self.systems}) != count:
            raise ValueError("每个系统的名称须唯一")
        if self.approved.condition == self.rejected.condition:
            raise ValueError("批准与退回条件不能相同")
        return self


def example():
    return Blueprint(
        topic="连锁零售  /  门店服务设计",
        cover=("跨店退货", "该按哪天的规则？"),
        question=(
            "下单后，门店更新了退货政策。",
            "顾客想去另一家店退货，店员怎么答复？",
        ),
        architecture="先核对门店权限，再查下单日适用的条款",
        scope="咨询单记录门店和下单日。本例按下单日查制度，答复由店长审批。",
        systems=(
            Component(name="门店工作台", action="登记跨店咨询", icon="store"),
            Component(name="权限服务", action="核对门店授权", icon="key"),
            Component(name="制度库", action="按下单日查条款", icon="library"),
            Component(name="答复助手", action="起草答复", icon="pen"),
        ),
        payloads=("咨询单与工号", "授权与下单日", "原文与版本"),
        exceptions=(
            Handoff(condition="超出授权", owner="区域主管", action="核实跨店权限"),
            Handoff(condition="缺少原文", owner="制度专员", action="补齐适用条款"),
        ),
        reviewer=Handoff(
            condition="草稿与引用", owner="当班店长", action="核对条款与措辞"
        ),
        review_title="找到旧版条款后，答复仍须店长确认",
        review_summary="以一笔跨店咨询为例，核对交易日期、适用版本和审批结果。",
        evidence_title="跨店退货咨询单",
        evidence=(
            ("下单日期", "5 月 8 日"),
            ("新规生效", "5 月 12 日"),
            ("应查版本", "5 月 8 日有效的旧版"),
        ),
        decision="草稿与原文一致吗？",
        approved=Handoff(
            condition="确认通过", owner="门店客服", action="发送获批答复并留存审批记录"
        ),
        rejected=Handoff(
            condition="退回修改", owner="门店客服", action="更正引用后重新提交店长审批"
        ),
        verification="试点验收要覆盖正常答复和三种中断",
        verification_hint="用同一笔咨询逐项替换条件，检查系统停在哪里、下一步由谁处理。",
        cases=(
            Scenario(
                given="授权、原文和审批齐全",
                check="核对答复引用的版本",
                expected="客服按旧版条款发送获批答复",
            ),
            Scenario(
                given="门店无跨店权限",
                check="检查制度库访问记录",
                expected="停止查询，转区域主管核实",
            ),
            Scenario(
                given="制度库只有新规",
                check="检查有无自动草稿",
                expected="暂停起草，由制度专员补原文",
            ),
            Scenario(
                given="店长发现引用错误",
                check="核查发送记录和退回原因",
                expected="不发送，客服修订后重新报审",
            ),
        ),
        stop_rule="发现越权查阅、引用不适用条款或未经审批发送答复时，立即暂停试点。",
    )


def _page(deck, b, n, title=None, hint=None):
    s = deck.slides.add_slide(deck.slide_layouts[6]).shapes
    if title:
        text(s, 42, 26, 875, title, 28, INK, True)
        text(s, 43, 75, 874, hint, 15, BODY)
    box(s, 42, 486, 876, 1, BORDER, "页脚分隔")
    text(s, 42, 496, 510, b.topic, 11, BODY)
    text(s, 570, 496, 253, "模拟场景  ·  方案示例", 11, BODY, False, "right")
    text(s, 836, 495, 82, f"0{n} / 04", 12, BLUE, True, "right")
    return s


def _cover(deck, b):
    s = _page(deck, b, 1)
    box(s, 42, 62, 34, 4, BLUE, "题签")
    text(s, 42, 80, 422, b.topic, 15, BLUE, True)
    text(s, 40, 139, 458, b.cover[0], 42, INK, True)
    text(s, 40, 202, 458, b.cover[1], 42, BLUE, True)
    for i, line in enumerate(b.question):
        text(s, 43, 320 + 34 * i, 460, line, 19, BODY)
    # The foreground metaphor deliberately overlaps the document stack.
    start = len(s)
    box(s, 518, 60, 398, 378, "F4F8FF", "插图底色")
    box(s, 545, 137, 209, 252, "DCEBFF", "纸张投影")
    box(s, 566, 113, 209, 252, BLUE, "文件夹")
    box(s, 585, 92, 209, 252, WHITE, "纸面")
    box(s, 612, 126, 45, 9, BLUE, "题签")
    for i, w in enumerate([139, 126, 145, 82, 76, 34]):
        box(s, 612, 167 + i * 21, w, 6, INK if i == 0 else BORDER, "条款")
    icon(s, 663, 201, 226, b.cover_icon)
    bundle(
        s,
        start,
        "封面插图 · "
        + {
            "search": "核对适用原文",
            "key": "核对访问权限",
            "pen": "起草文件",
            "seal": "确认审批",
        }[b.cover_icon],
    )


def _architecture(deck, b):
    s = _page(deck, b, 2, b.architecture, b.scope)
    count = len(b.systems)
    gap = {3: 112, 4: 92, 5: 68}[count]
    width = (876 - gap * (count - 1)) / count
    for i, component in enumerate(b.systems):
        x = 42 + (width + gap) * i
        start = len(s)
        box(s, x, 140, width, 141, "F1F6FF", "系统边界")
        box(s, x, 140, width, 3, BLUE, "系统标志")
        icon(s, x + (width - 52) / 2, 155, 52, component.icon)
        text(s, x + 2, 213, width - 4, component.name, 17, INK, True, "center")
        text(s, x + 2, 243, width - 4, component.action, 14, BODY, False, "center")
        bundle(s, start, "系统 · " + component.name)
        if i < count - 1:
            arrow(s, x + width + 5, 215, x + width + gap - 5, 215, b.payloads[i])
        if i:
            branch = (*b.exceptions, b.reviewer)[i - 1]
            alert = i < count - 1
            arrow(
                s,
                x + 21,
                281,
                x + 21,
                339,
                branch.condition,
                exception=alert,
                label_width=width - 30,
            )
            start = len(s)
            box(s, x, 341, width, 75, PALE if alert else INK, "人工处理")
            text(
                s,
                x + 2,
                350,
                width - 4,
                branch.owner,
                16,
                ALERT if alert else WHITE,
                True,
                "center",
            )
            text(
                s,
                x + 2,
                379,
                width - 4,
                branch.action,
                14,
                BODY if alert else WHITE,
                False,
                "center",
            )
            bundle(s, start, "岗位 · " + branch.owner)
    text(s, 42, 342, width - 2, "人工接手", 16, INK, True)
    text(s, 42, 372, width - 2, "按触发条件分派", 13, BODY)
    text(
        s,
        42,
        448,
        874,
        "图例    浅蓝为业务系统，深蓝为审批人，橙色为异常接手人。实线传递数据，虚线转交异常。",
        13,
        BODY,
    )


def _review(deck, b):
    s = _page(deck, b, 3, b.review_title, b.review_summary)
    start = len(s)
    box(s, 42, 131, 332, 308, INK, "单据背景")
    box(s, 42, 131, 6, 308, MID, "单据侧边")
    icon(s, 67, 154, 41, "paper", on_light=False)
    text(s, 120, 159, 235, b.evidence_title, 19, WHITE, True)
    for i, (k, v) in enumerate(b.evidence):
        y = 213 + 67 * i
        box(s, 71, y, 274, 0.9, "416083", "分隔")
        text(s, 71, y + 19, 85, k, 14, "BBD7FF")
        text(s, 156, y + 18, 195, v, 15, WHITE, True, "right")
    bundle(s, start, "单据 · " + b.evidence_title)
    text(s, 429, 134, 487, b.decision, 24, INK, True)
    text(s, 429, 181, 487, b.reviewer.owner + "  /  " + b.reviewer.action, 14, BODY)
    for i, route in enumerate((b.approved, b.rejected)):
        x = 429
        y = 238 + i * 110
        box(s, x, y, 487, 1, BORDER, "分流")
        arrow(s, x, y + 51, x + 92, y + 51, route.condition, exception=bool(i))
        start = len(s)
        text(s, x + 112, y + 13, 375, route.owner, 17, INK, True)
        text(s, x + 112, y + 48, 375, route.action, 15, BODY)
        bundle(s, start, "处置 · " + route.condition)
    text(s, 429, 448, 487, "图例    实线为批准路径，虚线为退回路径。", 12, BODY)


def _checklist(deck, b):
    s = _page(deck, b, 4, b.verification, b.verification_hint)
    columns = ((58, 230), (306, 246), (572, 330))
    box(s, 42, 133, 876, 42, ICE, "表头")
    for (x, w), value in zip(columns, ("测试条件", "核查动作", "预期处置")):
        text(s, x, 142, w, value, 14, BLUE, True)
    height = 222 / len(b.cases)
    for i, case in enumerate(b.cases):
        y = 175 + i * height
        start = len(s)
        for j, ((x, w), val) in enumerate(
            zip(columns, (case.given, case.check, case.expected))
        ):
            text(
                s,
                x,
                y + (height - 15 * 1.55) / 2,
                w,
                val,
                15,
                INK if j != 1 else BODY,
                j == 0,
            )
        box(s, 42, y + height, 876, 1, BORDER, "表格行")
        bundle(s, start, f"用例 {i + 1}")
    box(s, 42, 420, 876, 46, INK, "检查结论")
    box(s, 42, 420, 5, 46, MID, "结论侧边")
    text(s, 62, 430, 840, b.stop_rule, 16, WHITE, True)


def _new_deck(title):
    deck = Presentation()
    deck.slide_width = Pt(960)
    deck.slide_height = Pt(540)
    deck.core_properties.title = title
    deck.core_properties.author = "Anti-FOMO"
    return deck


def build(spec: Blueprint):
    deck = _new_deck("".join(spec.cover))
    for render in (_cover, _architecture, _review, _checklist):
        render(deck, spec)
    return deck


def export(spec, out, *, proof=False):
    _write(
        build(spec),
        out,
        proof,
        "blueprint.json",
        spec.model_dump(mode="json", exclude_defaults=True),
    )


def _write(deck, out, proof, manifest, data):
    buf = io.BytesIO()
    deck.save(buf)
    out = Path(out)
    out.mkdir(mode=0o700, parents=False, exist_ok=False)
    save(out / manifest, data)
    (out / "blueprint.pptx").write_bytes(buf.getvalue())
    if proof:
        from .blueprint_proof import _render

        _render(buf.getvalue(), out)


_USES = {
    "store": ("门店受理", "遮阳篷与店门"),
    "key": ("核对权限", "匙孔与两级齿"),
    "library": ("查阅制度", "书脊与索引"),
    "pen": ("起草答复", "笔尖与笔迹"),
    "search": ("检索原文", "镜圈与放大行"),
    "seal": ("复核通过", "盾面与对勾"),
    "paper": ("核对单据", "折角与标题"),
}


def icon_sheet():
    deck = _new_deck("业务图标选用表")
    s = deck.slides.add_slide(deck.slide_layouts[6]).shapes
    text(s, 42, 30, 876, "业务图标选用表", 28, INK, True)
    text(
        s,
        42,
        79,
        876,
        "上排为浅底大图（78 磅），下排为深底投影图（40 磅）。选中图标即可整组复制。",
        15,
        BODY,
    )
    box(s, 42, 128, 876, 1, BORDER, "分隔")
    box(s, 42, 340, 876, 102, INK, "深底示例")
    for i, key in enumerate(ICONS):
        cx = 42 + (i + 0.5) * 876 / len(ICONS)
        action, detail = _USES[key]
        icon(s, cx - 39, 163, 78, key)
        text(s, cx - 60, 251, 120, action, 16, INK, True, "center")
        text(s, cx - 60, 284, 120, detail, 13, BODY, False, "center")
        icon(s, cx - 20, 371, 40, key, on_light=False)
    text(
        s,
        42,
        470,
        876,
        "钥匙表示权限，放大镜表示检索。盾牌对勾仅用于复核通过，待审或退回时应另写明状态。",
        14,
        BODY,
    )
    return deck


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--input", type=Path)
    source.add_argument(
        "--icon-sheet", action="store_true", help="单独导出浅色和深色背景的可编辑图标"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--proof",
        action="store_true",
        help="渲染并核对各页文字。需要 PYTHONPATH=backend、LibreOffice 和 Poppler。",
    )
    args = parser.parse_args()
    if args.icon_sheet:
        _write(icon_sheet(), args.out, args.proof, "icons.json", _USES)
        return
    if args.input:
        if args.input.is_symlink() or not args.input.is_file():
            parser.error("仅接受本地 JSON 常规文件")
        with args.input.open("rb") as fp:
            raw = fp.read(65537)
        if len(raw) > 65536:
            parser.error("输入不能超过 64 KiB")
        spec = Blueprint.model_validate_json(raw)
    else:
        spec = example()
    export(spec, args.out, proof=args.proof)


if __name__ == "__main__":
    main()
