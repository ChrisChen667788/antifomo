"""Native type, lighting and staging for the eight-page service review."""

from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from PIL import Image
from pptx.dml.color import RGBColor
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt

from . import blueprint_art as art
from .blueprint_art import WHITE, box, bundle

FONT = "Microsoft YaHei"
INK, MUTED, BLUE, TEAL, ALERT = "112844", "516984", "1954D1", "00847C", "B45821"
LINE, NAVY = "CBD8E6", "0B2249"
LIGHT, AQUA = "C9DEFF", "63F0DC"
ICON_NAMES = {
    "vault": "证据档案库",
    "gate": "授权钥匙",
    "headset": "客服耳麦",
    "chip": "推理芯片",
}


def text(s, x, y, width, label, size, fill=INK, bold=False, align="left"):
    shape = art.text(s, x, y, width, label, size, fill, bold, align)
    shape.height = Pt(size * 1.45)
    run = shape.text_frame.paragraphs[0].runs[0]
    run.font.name = FONT
    run._r.xpath("./a:rPr/a:ea")[0].set("typeface", FONT)
    return shape


def gradient(s, x, y, w, h, left, right, name):
    shape = box(s, x, y, w, h, left, name)
    shape.fill.gradient()
    shape.fill.gradient_angle = 0
    first, last = shape.fill.gradient_stops
    first.color.rgb = RGBColor.from_string(left)
    last.color.rgb = RGBColor.from_string(right)
    return shape


def _element(parent, tag, **attrs):
    node = OxmlElement("a:" + tag)
    node.attrib.update(attrs)
    parent.append(node)
    return node


def glow(s, x, y, w, h, color, opacity, name):
    """Concentric native gradient with a transparent perimeter. No baked background."""
    shape = box(s, x, y, w, h, color, name, ellipse=True)
    shape.fill.gradient()
    grad = shape._element.xpath("./p:spPr/a:gradFill")[0]
    grad.clear()
    stops = _element(grad, "gsLst")
    for pos, strength in (
        (0, opacity),
        (31000, opacity * 0.48),
        (52000, opacity * 0.16),
        (69000, 0),
        (100000, 0),
    ):
        node = _element(stops, "gs", pos=str(pos))
        rgb = _element(node, "srgbClr", val=color)
        _element(rgb, "alpha", val=str(round(strength * 100000)))
    path = _element(grad, "path", path="circle")
    _element(path, "fillToRect", l="50000", t="50000", r="50000", b="50000")
    return shape


def shadow(s, x, y, w, h, color, opacity, name):
    """Use a native soft edge. Radial gradients clip on very shallow ellipses."""
    shape = box(s, x, y, w, h, color, name, ellipse=True)
    fill = shape._element.xpath("./p:spPr/a:solidFill/a:srgbClr")[0]
    _element(fill, "alpha", val=str(round(opacity * 100000)))
    effects = _element(shape._element.xpath("./p:spPr")[0], "effectLst")
    _element(effects, "softEdge", rad=str(Pt(h / 4)))
    return shape


def icon(s, directory, key, x, y, size):
    """Use only square, transparent, local PNGs. Strip names and ancillary metadata."""
    if key not in ICON_NAMES:
        raise ValueError("图标用途须为 " + "、".join(ICON_NAMES))
    directory = Path(directory)
    path = directory / (key + ".png")
    if directory.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError(f"缺少本地 PNG 图标或使用了符号链接，检查 {key}.png")
    with path.open("rb") as stream:
        data = stream.read(8_000_001)
    if len(data) > 8_000_000:
        raise ValueError("单个图标不能超过 8 MB")
    buf = BytesIO()
    with Image.open(BytesIO(data), formats=["PNG"]) as im:
        if im.width != im.height or not 96 <= im.width <= 2048 or im.is_animated:
            raise ValueError("图标须为 96 至 2048 像素的正方形静态 PNG")
        rgba = im.convert("RGBA")
        if rgba.getextrema()[3] != (0, 255):
            raise ValueError("图标须有透明背景和不透明的主体")
        rgba.info.clear()
        rgba.save(buf, format="PNG")
    pic = s.add_picture(buf, Pt(x), Pt(y), width=Pt(size), height=Pt(size))
    pic.name = "图标 · " + ICON_NAMES[key]
    pic._element.xpath("./p:nvPicPr/p:cNvPr")[0].set("descr", ICON_NAMES[key])
    return pic


def rule(s, x, y, w, color=LINE):
    return box(s, x, y, w, 0.75, color, "分隔线")


def page(deck, section, title, note):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    s = slide.shapes
    text(s, 44, 22, 600, section, 12, BLUE, True)
    text(s, 44, 44, 872, title, 28, INK, True)
    text(s, 44, 86, 872, note, 14, MUTED)
    bundle(s, 0, "页眉 · " + section)
    footer(s, len(deck.slides))
    return s


def footer(s, n, *, dark=False):
    start = len(s)
    color = LIGHT if dark else MUTED
    rule(s, 44, 498, 872, "416494" if dark else LINE)
    text(s, 44, 507, 350, "企业知识问答  /  上线评审", 11, color)
    text(s, 682, 507, 234, f"模拟案例     {n:02d} / 08", 11, color, False, "right")
    bundle(s, start, "页脚 · 模拟案例")


def cover(deck, brief, icons):
    s = deck.slides.add_slide(deck.slide_layouts[6]).shapes
    gradient(s, 0, 0, 960, 540, "071A37", "113D8D", "封面底色")
    glow(s, 453, 6, 500, 502, "236EFD", 0.85, "证据库背光")
    for w, h, color in [(418, 121, "316BDD"), (365, 94, "5799F5"), (305, 67, "6ECBE7")]:
        ring = box(s, 704 - w / 2, 385 - h / 2, w, h, WHITE, "投影轮廓", ellipse=True)
        ring.fill.background()
        ring.line.color.rgb = RGBColor.from_string(color)
        ring.line.width = Pt(0.7)
    shadow(s, 536, 335, 335, 110, "021543", 0.72, "接触阴影")
    bundle(s, 0, "布光 · 证据库")
    text(s, 44, 47, 454, "企业知识问答    /    上线评审", 16, LIGHT, True)
    text(s, 44, 157, 465, "客服能把这条回答", 48, WHITE, True)
    text(s, 44, 223, 465, "直接发给顾客吗？", 48, WHITE, True)
    box(s, 45, 336, 38, 3, AQUA, "结论标识")
    text(s, 44, 358, 475, "建议只做内部演练，保留客服复核。", 18, WHITE)
    icon(s, icons, "vault", 483, 29, 442)
    text(s, 44, 488, 450, "模拟案例    /    退货咨询", 12, LIGHT)
    return s


def question(deck, brief, icons):
    s = page(
        deck,
        "客服场景",
        "先问清商品类别，再核对退货条件",
        "同一句提问，适用条款可能随商品类别而变。以下对话与规则均为模拟材料。",
    )
    start = len(s)
    gradient(s, 44, 132, 362, 337, "EFF5FE", "E1F0FF", "咨询底色")
    glow(s, 98, 139, 240, 216, WHITE, 0.95, "耳麦背光")
    shadow(s, 121, 306, 200, 49, "5189D9", 0.16, "耳麦投影")
    icon(s, icons, "headset", 120, 143, 210)
    text(s, 65, 354, 320, "顾客提问", 14, MUTED, False, "center")
    text(s, 55, 390, 340, brief.question, 25, INK, True, "center")
    bundle(s, start, "顾客 · 咨询原文")
    for y, status, line, detail, color in (
        (
            143,
            "信息不足，先追问",
            brief.clarification,
            "若仍找不到有效依据，转交人工专员。",
            BLUE,
        ),
        (
            319,
            brief.condition,
            brief.draft,
            "引用依据    " + brief.source,
            TEAL,
        ),
    ):
        start = len(s)
        text(s, 456, y, 460, status, 15, color, True)
        text(s, 455, y + 35, 461, "“" + line + "”", 21, INK, True)
        text(s, 456, y + 85, 460, detail, 14, MUTED)
        bundle(s, start, "客服 · " + status)
    rule(s, 456, 285, 460)
    return s


def options(deck, brief, icons):
    s = page(
        deck,
        "方案取舍",
        "首轮让模型起草，客服保留发送权",
        "让两组客服处理同一批模拟问题，记录查证耗时、改写原因及误引情况。",
    )
    start = len(s)
    glow(s, 644, 121, 263, 254, "C6E3FF", 0.84, "推理芯片背光")
    shadow(s, 684, 307, 201, 61, "3175CD", 0.15, "芯片投影")
    icon(s, icons, "chip", 656, 113, 246)
    text(s, 644, 368, 270, "模型起草也计时", 22, BLUE, True, "center")
    text(s, 644, 408, 270, "比较两组从查证到定稿的总耗时", 14, MUTED, False, "center")
    bundle(s, start, "角色 · 模型与客服")
    for y, mode, name, action, tradeoff, color in (
        (
            135,
            "对照",
            "只查条款",
            "系统列出可引用的原文，客服自行组织答复。",
            "逐条查证，记录人工查找与撰写时间。",
            MUTED,
        ),
        (
            247,
            "推荐",
            "生成带引用的草稿",
            "模型代拟初稿，客服对照原文复核后模拟发送。",
            "客服省去从头撰写的步骤，总耗时仍需实测。",
            BLUE,
        ),
        (
            359,
            "暂缓",
            "自动发送",
            "系统直接回复顾客，省去客服复核步骤。",
            "误引可能直接影响顾客，本轮不开放。",
            ALERT,
        ),
    ):
        start = len(s)
        if color == BLUE:
            gradient(s, 44, y - 8, 570, 103, "E6F0FF", "F3F8FF", "建议方案")
            box(s, 44, y - 8, 4, 103, BLUE, "建议标识")
        text(s, 65, y + 4, 74, mode, 14, color, True)
        text(s, 146, y, 458, name, 19, color if color == BLUE else INK, True)
        text(s, 146, y + 34, 458, action, 15)
        text(s, 146, y + 61, 458, tradeoff, 14, MUTED)
        bundle(s, start, "取舍 · " + name)
    return s


def incident(deck, brief, icons):
    s = page(
        deck,
        "越权反例",
        "发现越权引用，先拦截答复再查原因",
        "在隔离环境里，让一线客服的草稿误引主管专用资料，检查系统会如何处置。",
    )
    start = len(s)
    gradient(s, 44, 127, 415, 345, NAVY, "143D81", "故障记录底色")
    glow(s, 228, 132, 220, 220, "397AFE", 0.77, "钥匙背光")
    text(s, 68, 153, 171, "模拟请求", 13, LIGHT)
    text(s, 68, 177, 184, brief.request, 29, WHITE, True)
    text(s, 68, 234, 163, "身份    一线客服", 14, WHITE)
    icon(s, icons, "gate", 252, 134, 164)
    rule(s, 68, 299, 365, "5278AB")
    text(s, 68, 319, 360, "错误引用", 14, "FFD2AB", True)
    text(s, 68, 349, 365, brief.restricted, 21, WHITE, True)
    text(s, 68, 402, 364, "仅主管可见，一线客服无权引用。", 15, LIGHT)
    bundle(s, start, "负例 · 越权引用")
    for y, role, action, check, color in (
        (
            142,
            "客服",
            "停发并转人工",
            "不展示受限原文，保留请求编号和转交记录。",
            ALERT,
        ),
        (
            254,
            "服务",
            "定位越权发生的环节",
            "比对检索结果、模型输入和最终引用。",
            INK,
        ),
        (
            366,
            "测试",
            "换两种身份复测同一问题",
            "客服看不到受限内容，主管按授权范围查阅。",
            TEAL,
        ),
    ):
        start = len(s)
        text(s, 499, y + 4, 55, role, 14, MUTED, True)
        text(s, 560, y, 356, action, 19, color, True)
        text(s, 560, y + 40, 356, check, 14, MUTED)
        if role != "测试":
            rule(s, 499, y + 85, 417)
        bundle(s, start, "处置 · " + role)
    return s


def verification(deck, brief, icons):
    s = page(
        deck,
        "验收用例",
        "放行前，逐条核对引用、权限和人工接单记录",
        "下表列出预期行为。测试人员须为每次演练保留脱敏记录，交由对应岗位复核。",
    )
    cols = [(58, 159), (228, 225), (467, 232), (714, 183)]
    start = len(s)
    box(s, 44, 132, 872, 42, NAVY, "表头底色")
    for (x, w), label in zip(
        cols, ("场景", "模拟输入", "预期行为", "复核凭据"), strict=True
    ):
        text(s, x, 143, w, label, 14, WHITE, True)
    bundle(s, start, "表头 · 合成演练")
    rows = (
        (
            "正常引用",
            "客服按品类查现行条款",
            "能从草稿打开对应原文",
            "知识管理员核对版本",
        ),
        ("依据不足", "只提供已失效的条款", "停止起草，转人工核实", "客服核对转交记录"),
        (
            "越权 " + brief.request,
            "客服检索主管专用资料",
            "检索和草稿均无受限内容",
            "权限管理员核对日志",
        ),
        (
            "转交失败",
            "模拟人工队列无法接单",
            "保留待办，不得标记办结",
            "服务台核对补单凭据",
        ),
    )
    for i, row in enumerate(rows):
        y = 174 + i * 61
        start = len(s)
        color = ALERT if i == 2 else INK
        if i == 2:
            box(s, 44, y, 872, 61, "FFF4EA", "负例复测底色")
        for j, ((x, w), label) in enumerate(zip(cols, row, strict=True)):
            text(s, x, y + 20, w, label, 14, color if j == 0 else INK, j == 0)
        rule(s, 44, y + 61, 872)
        bundle(s, start, "用例 · " + row[0])
    text(s, 45, 445, 90, "暂停条件", 15, ALERT, True)
    text(
        s,
        144,
        445,
        762,
        "发现越权、失效引用或转交丢单，暂停相关场景。修复后按原用例复测。",
        15,
        INK,
    )
    return s


def decision(deck, brief, icons):
    s = deck.slides.add_slide(deck.slide_layouts[6]).shapes
    gradient(s, 0, 0, 960, 540, "071A37", "11376C", "决策页底色")
    glow(s, 0, 90, 444, 414, "145AE6", 0.35, "决策区背光")
    bundle(s, 0, "布光 · 评审决策")
    text(s, 44, 44, 360, "请评审组确认", 16, LIGHT, True)
    text(s, 44, 171, 409, "何时允许外发？", 42, WHITE, True)
    text(s, 44, 237, 409, "复验通过再评审。", 42, AQUA, True)
    text(s, 44, 333, 390, "本轮只申请内部演练，外发权限保持关闭。", 16, LIGHT)
    for i, (when, owner, action) in enumerate(
        (
            ("开测前", "业务负责人", "确认适用条款、可见角色和转人工条件。"),
            ("演练中", "技术与服务负责人", "回放越权和丢单用例，逐项记录修复与复测。"),
            ("复议前", "项目负责人", "汇总耗时、误引和未决问题，提交上线评审。"),
        )
    ):
        y = 85 + i * 123
        start = len(s)
        rule(s, 460, y, 456, "486999")
        text(s, 460, y + 25, 90, when, 14, AQUA, True)
        text(s, 556, y + 19, 360, owner, 20, WHITE, True)
        text(s, 556, y + 62, 360, action, 15, LIGHT)
        bundle(s, start, "责任 · " + owner)
    footer(s, 8, dark=True)
    return s


def document_properties(deck, comment="模拟服务场景，仅供设计与上线评审演练。"):
    # The stock python-pptx template carries a sample author, thumbnail, 4:3
    # aspect and zero-slide count. None of these describe the new review.
    props = deck.core_properties
    props.last_modified_by = props.author
    props.created = props.modified = datetime.now(timezone.utc)
    props.comments = comment
    package = deck.part.package
    cover = package.part_related_by(RT.THUMBNAIL)
    package.drop_rel(next(r.rId for r in package.iter_rels() if r.target_part is cover))
    package.part_related_by(RT.EXTENDED_PROPERTIES).blob = (
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Application>Anti-FOMO</Application>"
        "<PresentationFormat>On-screen Show (16:9)</PresentationFormat>"
        f"<Slides>{len(deck.slides)}</Slides><Notes>{sum(s.has_notes_slide for s in deck.slides)}</Notes>"
        "</Properties>"
    ).encode()
