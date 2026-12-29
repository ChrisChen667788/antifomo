"""Editable diagrams for the synthetic knowledge-service review. Units are points."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

from .blueprint_art import WHITE, _flat, _paint, box, bundle
from .field_deck_art import (
    ALERT,
    BLUE,
    INK,
    LINE,
    MUTED,
    TEAL,
    document_properties,
    gradient,
    rule,
    text,
)

# background, stroke, heading, detail
_STYLES = {
    "plain": (WHITE, "B8CDE6", INK, MUTED),
    "store": (WHITE, "8EAFD9", INK, MUTED),
    "gate": (BLUE, BLUE, WHITE, WHITE),
    "input": (INK, INK, WHITE, WHITE),
    "exit": ("E1F6F3", "81CDC6", "006B66", "255F61"),
    "hold": ("FFF5ED", "E4B798", "984415", "744225"),
}
TOP, LEFT, BOTTOM, RIGHT = range(4)


@dataclass(frozen=True)
class Node:
    key: str
    title: str
    detail: str
    x: float  # center
    y: float
    style: str = "plain"
    w: float = 134
    h: float = 58

    def draw(self, shapes):
        fill, stroke, title, detail = _STYLES[self.style]
        i = len(shapes)
        x, y = self.x - self.w / 2, self.y - self.h / 2
        area = (shapes, x, y, self.w, self.h, fill)
        if self.style == "gate":
            panel = gradient(*area, "2469E4", self.title + "底色")
        elif self.style == "store":
            panel = shapes.add_shape(
                MSO_SHAPE.CAN, Pt(x), Pt(y), Pt(self.w), Pt(self.h)
            )
            _paint(panel, fill, self.title + "底色")
            panel.adjustments[0] = 0.075
        else:
            panel = box(*area, self.title + "底色")
        panel.line.color.rgb = RGBColor.from_string(stroke)
        panel.line.width = Pt(0.95)
        text(shapes, x, self.y - 21, self.w, self.title, 15, title, True, "center")
        text(shapes, x, self.y + 2, self.w, self.detail, 11.5, detail, False, "center")
        return bundle(shapes, i, "组件 · " + self.title)


def _wire(shapes, x, y, u, v, label, error=False, bend=False):
    """The native elbow turns down, left, down. One editable connector, one arrow."""
    kind = MSO_CONNECTOR.ELBOW if bend else MSO_CONNECTOR.STRAIGHT
    if bend:
        # The bentConnector3 preset starts horizontally. Rotate about the box
        # center to keep the two vertical stubs and the central run editable.
        cx, cy = (x + u) / 2, (y + v) / 2
        dx, dy = (v - y) / 2, (x - u) / 2
        x, y, u, v = cx - dx, cy - dy, cx + dx, cy + dy
    link = shapes.add_connector(kind, Pt(x), Pt(y), Pt(u), Pt(v))
    if bend:
        link.rotation = 90
    _flat(link)
    link.name = ("异常分支 · " if error else "正常传递 · ") + label
    link.line.width = Pt(1.5)
    link.line.color.rgb = RGBColor.from_string(ALERT if error else BLUE)
    if error:
        link.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    tail = OxmlElement("a:tailEnd")
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")
    link.line._get_or_add_ln().append(tail)
    return link


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    label: str
    error: bool = False

    def draw(self, shapes, nodes, groups):
        a, b = nodes[self.source], nodes[self.target]
        color = ALERT if self.error else BLUE
        bend = a.x != b.x and a.y != b.y
        if a.y == b.y:
            sign = 1 if b.x > a.x else -1
            start, end = (RIGHT, LEFT) if sign == 1 else (LEFT, RIGHT)
            x, u = a.x + sign * a.w / 2, b.x - sign * b.w / 2
            y = v = a.y
        else:
            sign = 1 if b.y > a.y else -1
            start, end = (BOTTOM, TOP) if sign == 1 else (TOP, BOTTOM)
            y, v = a.y + sign * a.h / 2, b.y - sign * b.h / 2
            x, u = a.x, b.x
            if bend and (x < u or v < y):
                raise ValueError("折线当前仅支持先向下再向左的路径")
        link = _wire(shapes, x, y, u, v, self.label, self.error, bend)
        # Bind to the whole component group, preserving the elbow's transform.
        props = link._element.nvCxnSpPr.cNvCxnSpPr
        for point, key, port in (
            (props.get_or_add_stCxn(), self.source, start),
            (props.get_or_add_endCxn(), self.target, end),
        ):
            point.id = groups[key].shape_id
            point.idx = port
        mid = (y + v) / 2
        if x == u:
            text(
                shapes,
                x + 6,
                mid - 8,
                11 * len(self.label),
                self.label,
                11,
                color,
                True,
            )
        else:
            w = min(abs(x - u) + 2, len(self.label) * 12 + 4)
            text(
                shapes,
                (x + u - w) / 2,
                mid - 19,
                w,
                self.label,
                11,
                color,
                True,
                "center",
            )


def draw_graph(shapes, components: Sequence[Node], edges: Sequence[Edge]):
    """Render the components and anchored signals, in this slide's coordinates."""
    nodes = {n.key: n for n in components}
    if len(nodes) != len(components):
        raise ValueError("组件编号重复")
    for e in edges:
        if e.source not in nodes or e.target not in nodes or e.source == e.target:
            raise ValueError("连线必须标明两个不同的组件")
        if not e.label.strip():
            raise ValueError("连线缺少传递内容")
    groups = {n.key: n.draw(shapes) for n in components}
    for e in edges:
        e.draw(shapes, nodes, groups)


def _header(s, section, title, caption, page, total):
    i = len(s)
    text(s, 44, 22, 600, section, 12, BLUE, True)
    text(s, 44, 44, 872, title, 28, INK, True)
    text(s, 44, 86, 872, caption, 14, MUTED)
    bundle(s, i, "页眉 · " + section)
    i = len(s)
    rule(s, 44, 498, 872, LINE)
    text(s, 44, 507, 350, "企业知识问答  /  上线评审", 11, MUTED)
    text(
        s,
        682,
        507,
        234,
        f"模拟案例     {page:02d} / {total:02d}",
        11,
        MUTED,
        False,
        "right",
    )
    bundle(s, i, "页脚 · 模拟案例")


def _legend(s, guide, items):
    text(s, 44, 458, 490, guide, 12, INK, True)
    start = len(s)
    for x, label, error in ((552, items[0], False), (679, items[1], True)):
        line = _wire(s, x, 467, x + 24, 467, label, error)
        line.name = "图例 · " + label
        text(s, x + 30, 459, 11 * len(label), label, 11, MUTED)
    box(s, 810, 462, 10, 10, TEAL, "图例 · 终点")
    text(s, 828, 459, 88, items[2], 11, MUTED)
    bundle(s, start, "图例")


def _presales(s):
    for no, (y, label, owner, fill) in enumerate(
        (
            (156, "数据接入", "企业侧", "F2F6FC"),
            (264, "问答处理", "服务侧", "E6F0FF"),
            (372, "答复把关", "业务侧", "F2F6FC"),
        ),
        1,
    ):
        start = len(s)
        box(s, 44, y - 39, 872, 78, fill, "责任区")
        box(s, 44, y - 39, 102, 78, BLUE if no == 2 else INK, "分层")
        text(s, 56, y - 22, 86, f"0{no}   {owner}", 11.5, WHITE)
        text(s, 56, y - 2, 86, label, 16, WHITE, True)
        bundle(s, start, "责任边界 · " + label)
    a, b, c, d = 228, 430, 632, 834
    nodes = [
        Node("ask", "问答入口", "接收客服身份与问题", a, 156, "input"),
        Node("index", "条款索引", "记录文号与可见角色", b, 156),
        Node("source", "企业知识库", "存放现行退货规则", c, 156, "store"),
        Node("publish", "制度负责人", "核准条款与授权范围", d, 156),
        Node("filter", "权限过滤", "限定可读条款范围", a, 264, "gate"),
        Node("search", "混合检索", "关键词与向量召回", b, 264),
        Node("rank", "候选重排", "按问题相关性排序", c, 264),
        Node("model", "大模型起草", "附上条款出处", d, 264),
        Node("deny", "拒绝访问", "不返回受限内容", a, 372, "hold"),
        Node("escalate", "转人工核实", "专员补查有效条款", b, 372, "hold"),
        Node("check", "客服复核", "核对结论与原文", c, 372, "gate"),
        Node("reply", "模拟发送", "保留文号与请求编号", d, 372, "exit"),
    ]
    edges = [
        Edge("publish", "source", "已审规则"),
        Edge("source", "index", "生效版本"),
        Edge("index", "ask", "访问策略"),
        Edge("ask", "filter", "鉴权请求"),
        Edge("index", "search", "索引数据"),
        Edge("filter", "search", "问题与范围"),
        Edge("search", "rank", "候选条款"),
        Edge("rank", "model", "依据原文"),
        Edge("model", "check", "答复草稿"),
        Edge("check", "reply", "复核通过"),
        Edge("filter", "deny", "无权访问", True),
        Edge("search", "escalate", "缺少依据", True),
        Edge("check", "escalate", "引文不符", True),
    ]
    draw_graph(s, nodes, edges)
    _legend(
        s,
        "客服可查现行退货规则，主管专用的审批资料不进入草稿。",
        ("数据传递", "异常处置", "模拟答复"),
    )


def _service(s):
    gradient(s, 255, 119, 450, 263, "EEF5FF", "E0EFFF", "并行核查区")
    a, b, c, d = 123, 344, 616, 837

    def n(key, title, detail, x, y, style="plain"):
        return Node(key, title, detail, x, y, style, 158, 56)

    nodes = [
        n("ticket", "客服提单", "记录退货问题与原答", a, 154, "input"),
        n("accept", "服务台受理", "关联工单与请求编号", a, 251),
        n("replay", "按请求编号回放", "还原当时身份与引文", b, 251, "gate"),
        n("version", "知识管理员", "核对引用与生效版本", b, 154),
        n("policy", "权限管理员", "核对客服可读范围", b, 348),
        n("update", "核对索引", "引用旧版则更新索引", c, 154),
        n("restrict", "核对授权", "越权则修正访问范围", c, 348),
        n("merge", "服务台汇总", "收齐两项核查记录", c, 251, "gate"),
        n("verify", "业务复验", "用客服与主管身份重测", d, 251),
        n("close", "业务签收", "附复验记录后结单", d, 154, "exit"),
        n("reject", "退回整改", "登记失败项与原始证据", d, 407, "hold"),
        n("reopen", "原工单续查", "保留请求编号与历史", a, 407, "hold"),
    ]
    edges = [
        Edge("ticket", "accept", "原始记录"),
        Edge("accept", "replay", "请求编号"),
        Edge("replay", "version", "原引用"),
        Edge("replay", "policy", "原角色"),
        Edge("version", "update", "版本比对"),
        Edge("policy", "restrict", "权限比对"),
        Edge("update", "merge", "规则记录"),
        Edge("restrict", "merge", "权限记录"),
        Edge("merge", "verify", "复验单"),
        Edge("verify", "close", "均通过"),
        Edge("verify", "reject", "未通过", True),
        Edge("reject", "reopen", "原工单与失败记录", True),
        Edge("reopen", "accept", "再次受理", True),
    ]
    text(s, 416, 232, 128, "并行核查", 15, INK, True, "center")
    text(s, 416, 255, 128, "两项均需回执", 11.5, MUTED, False, "center")
    draw_graph(s, nodes, edges)
    _legend(
        s,
        "复验须确认引用了现行规则，且客服和主管各自只能看到授权内容。",
        ("工单流转", "退回重查", "可结单"),
    )


def draw_architecture(deck, kind, *, total=8):
    """Append one 960×540 pt slide to a deck. No file, application or network access."""
    if kind not in ("presales", "service"):
        raise ValueError("架构图类型须为 presales 或 service")
    if total <= len(deck.slides):
        raise ValueError("架构页页码超出总页数")
    if deck.slide_width != Pt(960) or deck.slide_height != Pt(540):
        raise ValueError("架构页需要 960×540 磅的画布")
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor.from_string(WHITE)
    s = slide.shapes
    if kind == "presales":
        _header(
            s,
            "方案设计",
            "先筛选可读条款，再生成带引用的答复",
            "客服只能查阅授权范围内的退货规则。缺少依据或引文不符时，由专员核实。",
            len(deck.slides),
            total,
        )
        _presales(s)
        slide.notes_slide.notes_text_frame.text = (
            "先看右上方。制度负责人核准版本和可见角色，知识库把有效条款编入索引。"
            "左上方是客服的问答入口。系统先核验身份与访问策略，只在可读范围内检索。"
            "没有权限就拒绝访问，缺少依据或引用不符就转专员。客服确认引文后，仅在内测环境模拟发送。"
        )
    else:
        _header(
            s,
            "服务处置",
            "规则版本和访问权限都要复验",
            "服务台按请求编号回放工单，知识管理员与权限管理员并行核查，业务方负责签收。",
            len(deck.slides),
            total,
        )
        _service(s)
        slide.notes_slide.notes_text_frame.text = (
            "用同一请求编号回放原问题，分别核对引用版本和当时的访问授权。"
            "两份记录收齐后，请业务方用客服与主管身份重测同一问题。"
            "只要仍有误引或越权，就把失败记录附回原工单继续核查。此处演示签收条件，不表示工单已签收。"
        )
    return slide


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--fonts", type=Path)

    args = parser.parse_args()
    if args.fonts and not args.render:
        parser.error("--fonts 仅可用于 --render")
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    for kind in ("presales", "service"):
        draw_architecture(deck, kind, total=2)
    deck.core_properties.title = "企业知识问答 · 方案与工单复验"
    deck.core_properties.author = "Anti-FOMO"
    document_properties(deck)
    out = BytesIO()
    deck.save(out)
    data = out.getvalue()
    args.folder.mkdir(parents=True, exist_ok=False)
    (args.folder / "field-map.pptx").write_bytes(data)
    if args.render:
        from .field_deck_proof import render

        render(data, args.folder.resolve(), stem="field-map", fonts=args.fonts)


if __name__ == "__main__":
    main()
