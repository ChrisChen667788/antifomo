"""Native slide primitives and small object illustrations. Coordinates are in points."""

from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

INK = "112C52"
BODY = "385371"
BLUE = "175CDA"
MID = "3687F6"
ICE = "EAF3FF"
BORDER = "CCDDF4"
WHITE = "FFFFFF"
ALERT = "A44A15"
PALE = "FFF4E8"
FONT = "PingFang SC"
ICONS = ("store", "key", "library", "pen", "search", "seal", "paper")


def _flat(shape):
    # LibreOffice applies the theme shadow even when there is an empty effectLst.
    for ref in shape._element.xpath("./p:style/a:effectRef"):
        ref.set("idx", "0")


def _paint(shape, fill, name):
    shape.name = name
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(fill)
    shape.line.fill.background()
    _flat(shape)
    return shape


def box(s, x, y, w, h, fill, name="底板", *, ellipse=False):
    kind = MSO_SHAPE.OVAL if ellipse else MSO_SHAPE.RECTANGLE
    return _paint(s.add_shape(kind, Pt(x), Pt(y), Pt(w), Pt(h)), fill, name)


def text(s, x, y, width, label, size, fill=INK, bold=False, align="left"):
    """Single-line text; do not use hidden auto-shrink or clip trailing qualifiers."""
    units = sum(1 if ord(ch) > 127 or ch in "MW@%#" else 0.65 for ch in label)
    if units * size > width:
        raise ValueError(
            f"文字超出版心，请缩短内容或换版式（上限约 {int(width / size)} 个汉字）"
        )
    shape = s.add_textbox(Pt(x), Pt(y), Pt(width), Pt(size * 1.55))
    shape.name = label
    frame = shape.text_frame
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.word_wrap = False
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    p = frame.paragraphs[0]
    p.space_before = p.space_after = Pt(0)
    p.alignment = {
        "left": PP_ALIGN.LEFT,
        "right": PP_ALIGN.RIGHT,
        "center": PP_ALIGN.CENTER,
    }[align]
    r = p.add_run()
    r.text = label
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = RGBColor.from_string(fill)
    props = r._r.get_or_add_rPr()
    props.set("lang", "zh-CN")
    east = OxmlElement("a:ea")
    east.set("typeface", FONT)
    props.append(east)
    return shape


def bundle(s, start, name):
    group = s.add_group_shape(list(s)[start:])
    group.name = name
    return group


def arrow(s, x, y, ex, ey, payload, *, exception=False, label_width=120):
    """An actual connector with a single tail arrow and a visible payload."""
    color = ALERT if exception else BLUE
    link = s.add_connector(MSO_CONNECTOR.STRAIGHT, Pt(x), Pt(y), Pt(ex), Pt(ey))
    _flat(link)
    link.name = ("异常分支 · " if exception else "正常传递 · ") + payload
    link.line.width = Pt(1.8)
    link.line.color.rgb = RGBColor.from_string(color)
    if exception:
        link.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    tail = OxmlElement("a:tailEnd")
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")
    link.line._get_or_add_ln().append(tail)
    if ex == x:
        text(s, x + 9, (y + ey) / 2 - 9, label_width, payload, 12, color, True)
    elif y == ey:
        text(s, x - 3, y - 23, ex - x + 6, payload, 12, color, True, "center")
    else:
        raise ValueError("连线须水平或垂直")
    return link


def icon(s, x, y, width, kind, *, on_light=True):
    """Group component shapes for PowerPoint. One optical square per metaphor."""
    start = len(s)
    q = width / 100
    reverse = (
        {}
        if on_light or kind == "paper"
        else {
            INK: "ACCFFF",
            BLUE: "317DF4",
            MID: "64AEFF",
        }
    )

    def r(a, b, w, h, c, name):
        return box(s, x + q * a, y + q * b, w * q, h * q, reverse.get(c, c), name)

    def dot(a, b, d, c, name):
        return box(
            s, x + a * q, y + b * q, d * q, d * q, reverse.get(c, c), name, ellipse=True
        )

    def poly(coords, c, name):
        path = s.build_freeform(*coords[0], scale=q * 12700)
        path.add_line_segments(coords[1:], close=True)
        return _paint(path.convert_to_shape(Pt(x), Pt(y)), reverse.get(c, c), name)

    def sheet(a, b, w, h, fill):
        poly(
            [(a, b), (a + w - 15, b), (a + w, b + 15), (a + w, b + h), (a, b + h)],
            fill,
            "纸面",
        )
        poly([(a + w - 15, b), (a + w, b + 15), (a + w - 15, b + 15)], MID, "折角")

    if kind == "store":
        r(13, 34, 74, 55, BLUE, "外墙")
        r(22, 51, 26, 22, ICE, "橱窗")
        r(57, 51, 19, 38, INK, "店门")
        r(12, 12, 76, 12, INK, "门楣")
        for n, (a, b) in enumerate(zip((12, 31, 50, 69), (4, 27, 50, 73))):
            color = MID if n % 2 else "B1D4FF"
            poly([(a, 24), (a + 19, 24), (b + 23, 37), (b, 37)], color, "遮阳篷")
            box(s, x + b * q, y + 31 * q, q * 23, q * 14, color, "篷边", ellipse=True)
    elif kind == "key":
        poly(
            [
                (33, 47),
                (48, 33),
                (94, 79),
                (94, 89),
                (75, 89),
                (75, 78),
                (63, 78),
                (63, 68),
                (54, 68),
            ],
            INK,
            "钥匙齿侧面",
        )
        poly(
            [
                (33, 42),
                (49, 31),
                (94, 76),
                (94, 84),
                (79, 84),
                (79, 73),
                (68, 73),
                (68, 63),
                (54, 63),
            ],
            BLUE,
            "两级钥匙齿",
        )
        dot(6, 13, 59, INK, "匙柄暗面")
        dot(6, 7, 59, MID, "匙柄")
        dot(13, 14, 45, BLUE, "匙柄内缘")
        dot(22, 23, 21, WHITE, "匙孔")
    elif kind == "library":
        for a, b, w, c in [(8, 17, 23, BLUE), (34, 8, 23, INK)]:
            r(a, b, w, 80 - b, c, "书脊")
            r(a + 4, b + 9, w - 8, 5, WHITE, "索引")
            r(a + 4, 66, w - 8, 4, ICE, "册号")
        poly([(57, 24), (76, 19), (93, 75), (74, 80)], MID, "在用版本")
        poly([(63, 33), (75, 30), (76, 35), (64, 38)], WHITE, "版本号")
        r(4, 84, 92, 6, INK, "书架")
    elif kind == "pen":
        poly([(13, 86), (21, 58), (70, 9), (89, 28), (40, 77)], BLUE, "笔杆")
        poly([(13, 86), (21, 58), (40, 77)], "B2D3FF", "笔尖木面")
        poly([(13, 86), (16, 74), (25, 83)], INK, "笔芯")
        poly([(31, 68), (78, 20), (89, 28), (40, 77)], MID, "笔杆高光")
        poly([(66, 13), (75, 4), (94, 23), (85, 32)], INK, "笔帽")
        r(44, 82, 47, 5, INK, "笔迹")
    elif kind == "search":
        poly([(56, 63), (63, 55), (96, 86), (89, 95)], INK, "镜柄")
        dot(2, 6, 69, INK, "镜圈阴面")
        dot(2, 2, 69, MID, "镜圈上沿")
        dot(5, 6, 63, BLUE, "镜圈")
        dot(12, 12, 49, "B6D8FF", "镜面")
        dot(15, 16, 44, "EDF8FF", "透镜")
        poly([(64, 72), (72, 64), (97, 87), (89, 97)], BLUE, "握柄")
        poly([(68, 68), (72, 64), (97, 87), (93, 91)], MID, "握柄高光")
        for a, b, w, c in [(23, 28, 25, INK), (23, 36, 19, BLUE), (23, 44, 22, MID)]:
            r(a, b, w, 3, c, "条款")
    elif kind == "paper":
        r(11, 13, 69, 84, BLUE if on_light else "99C5FF", "底稿")
        sheet(20, 3, 68, 86, "C8DFFF" if on_light else ICE)
        r(31, 18, 24, 6, BLUE, "标题")
        for b, w in [(38, 45), (50, 40), (62, 45), (74, 28)]:
            r(
                31,
                b,
                w,
                4,
                INK if b == 38 else ("4273BC" if on_light else "82ACE7"),
                "正文",
            )
    elif kind == "seal":
        poly(
            [
                (9, 12),
                (50, 2),
                (91, 12),
                (89, 53),
                (78, 74),
                (50, 97),
                (22, 74),
                (11, 53),
            ],
            INK,
            "盾面阴影",
        )
        poly(
            [
                (9, 12),
                (50, 2),
                (91, 12),
                (86, 48),
                (75, 68),
                (50, 88),
                (25, 68),
                (14, 48),
            ],
            BLUE,
            "盾面",
        )
        poly([(9, 12), (50, 2), (50, 88), (25, 68), (14, 48)], MID, "盾面高光")
        poly(
            [(24, 44), (30, 37), (44, 50), (70, 24), (77, 31), (44, 65)],
            WHITE,
            "复核通过",
        )
    else:
        raise ValueError("无此图标")
    return bundle(s, start, "图标 · " + kind)
