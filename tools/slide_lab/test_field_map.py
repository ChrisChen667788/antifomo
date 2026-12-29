"""Read the authored OOXML back. No Office, external service or customer input."""

from io import BytesIO
from itertools import combinations, pairwise
from zipfile import ZipFile

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.util import Pt

from .blueprint_proof import _box, _flatten, _outside
from .field_map import Edge, Node, draw_architecture, draw_graph


def _deck():
    deck = Presentation()
    deck.slide_width, deck.slide_height = Pt(960), Pt(540)
    return deck


@pytest.fixture(scope="module")
def slides():
    deck = _deck()
    for kind in ("presales", "service"):
        assert draw_architecture(deck, kind, total=2) == deck.slides[-1]
    f = BytesIO()
    deck.save(f)
    with ZipFile(f) as archive:
        assert not any(name.startswith("ppt/media/") for name in archive.namelist())
        assert all(
            b'TargetMode="External"' not in archive.read(name)
            for name in archive.namelist()
            if name.endswith(".rels")
        )
    return list(Presentation(f).slides)


def test_editable_components_and_notes_survive(slides):
    assert len(slides) == 2
    for i, slide in enumerate(slides, 1):
        shapes = list(_flatten(slide.shapes))
        assert all(not _outside(_box(shape), 960, 540) for shape in shapes)
        assert len(shapes) == len({shape.shape_id for shape in shapes})
        texts = [shape for shape in shapes if shape.has_text_frame and shape.text]
        assert f"模拟案例     {i:02d} / 02" in [shape.text for shape in texts]
        for shape in texts:
            [run] = shape.text_frame.paragraphs[0].runs
            assert run.font.name == "Microsoft YaHei"
            assert run.font.size >= Pt(11)
        assert (
            "模拟" in slide.notes_slide.notes_text_frame.text
            or "演示" in slide.notes_slide.notes_text_frame.text
        )
        components = [
            shape for shape in slide.shapes if shape.name.startswith("组件 · ")
        ]
        assert len(components) == 12
        assert all(len(group.shapes) == 3 for group in components)
        if i == 1:
            [store] = [
                group for group in components if group.name == "组件 · 企业知识库"
            ]
            assert store.shapes[0].auto_shape_type == MSO_SHAPE.CAN


def _path(link):
    x, y, u, v = (n.pt for n in (link.begin_x, link.begin_y, link.end_x, link.end_y))
    if not link.rotation:
        assert x == u or y == v
        return [(x, y), (u, v)]
    assert link.rotation == 90
    assert link._element.xpath("./p:spPr/a:prstGeom/@prst") == ["bentConnector3"]
    # Rotate the preset's four points about the center of its unrotated bounds.
    cx, cy = (x + u) / 2, (y + v) / 2
    return [(cx + cy - b, cy + a - cx) for a, b in [(x, y), (cx, y), (cx, v), (u, v)]]


def _port(component, idx):
    x, y, u, v = _box(component)
    cx, cy = (x + u) / 2, (y + v) / 2
    return [(cx, y), (x, cy), (cx, v), (u, cy)][idx]


def _touch(a, b):
    return max(a[0], b[0]) <= min(a[2], b[2]) and max(a[1], b[1]) <= min(a[3], b[3])


def _signals(slide):
    """Read actual graph endpoints, not the Python inputs that produced them."""
    groups = {g.shape_id: g for g in slide.shapes if g.name.startswith("组件 · ")}
    routed = []
    graph = {}
    labels = {s.text: _box(s) for s in slide.shapes if s.has_text_frame and s.text}
    for link in slide.shapes:
        if link.shape_type != MSO_SHAPE_TYPE.LINE:
            continue
        path = _path(link)
        start, end = link._element.xpath("./p:nvCxnSpPr/p:cNvCxnSpPr/*")
        src, dst = (groups[int(port.get("id"))] for port in (start, end))
        assert path[0] == _port(src, int(start.get("idx")))
        assert path[-1] == _port(dst, int(end.get("idx")))
        assert link._element.xpath("./p:spPr/a:ln/a:tailEnd/@type") == ["triangle"]
        assert not link._element.xpath("./p:spPr/a:ln/a:headEnd")
        dashed = bool(link._element.xpath('./p:spPr/a:ln/a:prstDash[@val="dash"]'))
        prefix, label = link.name.split(" · ")
        assert prefix == ("异常分支" if dashed else "正常传递")
        assert label in labels
        for (x, y), (u, v) in pairwise(path):
            rect = min(x, u), min(y, v), max(x, u), max(y, v)
            for group in groups.values():
                if group not in (src, dst):
                    assert not _touch(rect, _box(group)), (link.name, group.name)
            assert not any(_touch(rect, box) for box in labels.values())
            routed.append((link.name, rect))
        graph[src.name[5:], dst.name[5:]] = (label, dashed)
    for (first, rect), (second, other) in combinations(routed, 2):
        if first != second:
            assert not _touch(rect, other), (first, second)
    assert len(graph) == 13
    return graph


def test_policy_and_approval_are_mandatory(slides):
    graph = _signals(slides[0])
    trail = [
        "制度负责人",
        "企业知识库",
        "条款索引",
        "问答入口",
        "权限过滤",
        "混合检索",
        "候选重排",
        "大模型起草",
        "客服复核",
        "模拟发送",
    ]
    assert {pair for pair, (_, failed) in graph.items() if not failed} == set(
        pairwise(trail)
    ) | {("条款索引", "混合检索")}
    assert {pair: label for pair, (label, failed) in graph.items() if failed} == {
        ("权限过滤", "拒绝访问"): "无权访问",
        ("混合检索", "转人工核实"): "缺少依据",
        ("客服复核", "转人工核实"): "引文不符",
    }
    assert graph["条款索引", "混合检索"][0] == "索引数据"
    assert graph["权限过滤", "混合检索"][0] == "问题与范围"


def test_both_investigations_join_before_decision_and_failure_returns(slides):
    graph = _signals(slides[1])
    start = ["客服提单", "服务台受理", "按请求编号回放"]
    end = ["服务台汇总", "业务复验", "业务签收"]
    normal = set()
    for branch in (["知识管理员", "核对索引"], ["权限管理员", "核对授权"]):
        normal.update(pairwise(start + branch + end))
    assert {pair for pair, (_, failed) in graph.items() if not failed} == normal
    assert {pair for pair, (_, failed) in graph.items() if failed} == set(
        pairwise(["业务复验", "退回整改", "原工单续查", "服务台受理"])
    )


def test_argument_errors_do_not_append_blank_slides():
    deck = _deck()
    with pytest.raises(ValueError, match="类型"):
        draw_architecture(deck, "other")
    with pytest.raises(ValueError, match="总页数"):
        draw_architecture(deck, "service", total=0)
    deck.slide_width = Pt(720)
    with pytest.raises(ValueError, match="960"):
        draw_architecture(deck, "service")
    assert not deck.slides


@pytest.mark.parametrize(
    "source,target,label",
    [("ask", "missing", "问题"), ("ask", "ask", "重复"), ("ask", "search", " ")],
)
def test_malformed_edge_is_rejected_before_drawing(source, target, label):
    deck = _deck()
    shapes = deck.slides.add_slide(deck.slide_layouts[6]).shapes
    nodes = [
        Node("ask", "入口", "身份", 100, 100),
        Node("search", "检索", "条款", 300, 100),
    ]
    with pytest.raises(ValueError, match="连线"):
        draw_graph(shapes, nodes, [Edge(source, target, label)])
    with pytest.raises(ValueError, match="编号重复"):
        draw_graph(shapes, nodes * 2, [])
    assert not shapes
