"""Native PowerPoint symbols with aggregate optical sizing. Never load a corpus file here."""

from __future__ import annotations

from statistics import median

from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Pt


def measure_assets(assets):
    rows = [r["data"] for r in assets]
    coverage = [
        r.get("coverage", 0)
        for r in rows
        if r["family"] == "icon"
        and r["detail"] == "pixels"
        and 0.02 < r.get("coverage", 0) < 0.95
    ]
    ratios = [
        r["aspect"]
        for r in rows
        if r["family"] == "3d"
        and r["detail"] == "geometry"
        and 0.1 < r.get("aspect", 0) < 10
    ]
    if len(coverage) < 10:
        return {}
    # A narrow visible footprint gets a little more breathing room. 3D
    # local bounds only influence the horizontal offset, not perspective.
    weight = median(coverage)
    ratio = median(ratios) if len(ratios) >= 10 else 1
    return {
        "icons": len(coverage),
        "coverage": round(weight, 5),
        "meshes": len(ratios),
        "aspect": round(ratio, 4),
        "size": round(min(66, max(54, 54 + 20 * (0.60 - weight))), 2),
        "offset": round(min(4, max(2, 3 * ratio)), 2),
    }


def blend(c1, c2, amount):
    return RGBColor(
        *(
            round(a * (1 - amount) + b * amount)
            for a, b in zip(bytes.fromhex(c1), bytes.fromhex(c2), strict=True)
        )
    )


def symbol(slide, cx, cy, role, accent, profile):
    size = float(profile["size"])
    dx = float(profile["offset"])
    if not 54 <= size <= 66 or not 2 <= dx <= 4:
        raise ValueError("invalid optical bounds")
    k = size / 64
    white = RGBColor.from_string("FFFFFF")
    from .material import tones

    highlight, shadow = tones(profile.get("material"))
    low = blend(accent, "061F49", shadow)
    mid = RGBColor.from_string(accent)
    light = blend(accent, "FFFFFF", highlight)
    pale = blend(accent, "FFFFFF", 0.84)
    ease = blend(accent, "FFFFFF", 0.73)
    layers = []

    def shape(t, x, y, w, h, fill, top=None, angle=0):
        obj = slide.shapes.add_shape(
            t, Pt(cx + (x - 32) * k), Pt(cy + (y - 32) * k), Pt(w * k), Pt(h * k)
        )
        obj.name = "af:decoration"
        obj.line.fill.background()
        obj.shadow.inherit = False
        for effect in obj._element.xpath("./p:style/a:effectRef"):
            effect.set("idx", "0")
        if top is None:
            obj.fill.solid()
            obj.fill.fore_color.rgb = fill
        else:
            obj.fill.gradient()
            obj.fill.gradient_angle = 90
            stops = obj.fill.gradient_stops
            stops[0].color.rgb = fill
            stops[1].color.rgb = top
        if angle:
            obj.rotation = angle
        layers.append(obj)

    rect = MSO_SHAPE.ROUNDED_RECTANGLE
    circle = MSO_SHAPE.OVAL
    if role == "brief":
        # Editable presentation board with a stand for the presales brief.
        shape(rect, 28 + dx, 31, 6, 24, low)
        shape(rect, 18 + dx, 52, 27, 5, low)
        shape(rect, 5 + dx, 9, 52, 36, low)
        shape(rect, 5, 6, 52, 36, mid, light)
        shape(rect, 10, 11, 42, 26, white, pale)
        for i, height in enumerate((8, 13, 18)):
            shape(rect, 17 + 10 * i, 33 - height, 7, height, mid if i == 2 else light)
    elif role == "owner":
        shape(rect, 10 + dx, 35, 43, 24, low)
        shape(rect, 10, 32, 43, 24, mid, light)
        shape(circle, 20 + dx, 6, 23, 23, low)
        shape(circle, 20, 4, 23, 23, mid, light)
        # An ID badge, not an ambiguous "add user" action.
        shape(rect, 27, 38, 22, 13, white)
        shape(rect, 31, 41, 14, 2, low)
        shape(rect, 31, 46, 8, 2, mid)
    elif role == "return":
        shape(rect, 19 + dx, 7, 34, 48, low)
        shape(rect, 19, 5, 34, 48, white, ease)
        for i in range(2):
            shape(rect, 26, 13 + i * 7, 20 - i * 5, 3, light)
        shape(MSO_SHAPE.LEFT_ARROW, 5 + dx, 26, 41, 30, low)
        shape(MSO_SHAPE.LEFT_ARROW, 5, 23, 41, 30, mid, light)
    elif role == "inspect":
        shape(rect, 37 + dx, 43, 24, 10, low, angle=45)
        shape(rect, 37, 40, 24, 10, mid, light, 45)
        shape(circle, 6 + dx, 7, 43, 43, low)
        shape(circle, 6, 4, 43, 43, mid, light)
        shape(circle, 12, 10, 31, 31, ease, white)
        shape(rect, 19, 19, 16, 3, light)
        shape(rect, 19, 26, 10, 3, light)
    elif role == "store":
        shape(rect, 10 + dx, 19, 44, 37, low)
        shape(rect, 10, 16, 44, 37, ease, white)
        shape(rect, 17, 30, 12, 15, mid, light)
        shape(rect, 34, 30, 12, 23, mid)
        for i in range(5):
            shape(
                rect,
                5 + 11 * i,
                10,
                11,
                16,
                mid if i % 2 == 0 else light,
                light if i % 2 == 0 else pale,
            )
    else:
        shape(rect, 11 + dx, 8, 40, 49, low)
        shape(rect, 11, 5, 40, 49, mid, light)
        shape(rect, 16, 11, 30, 37, white, pale)
        shape(rect, 23, 2, 16, 9, low, mid)
        for i in range(3):
            shape(rect, 21, 20 + 7 * i, 19 - i * 3, 3, mid if not i else light)
        if role == "accept":
            # A document represents requirements. Never use a check mark for a pending decision.
            shape(rect, 35, 39, 24, 16, low, mid)
            shape(rect, 40, 45, 14, 3, white)
    group = slide.shapes.add_group_shape(layers)
    group.name = "af:role-" + role


_LABELS = {
    "brief": ("售前", "售前顾问", "presales", "pre-sales"),
    "accept": (
        "接收条件",
        "验收条件",
        "受理条件",
        "接收要求",
        "验收标准",
        "准入条件",
        "acceptance criteria",
        "requirements",
        "intake",
    ),
    "return": (
        "退回条件",
        "退回",
        "补正",
        "退回补证",
        "补件",
        "退回原因",
        "return criteria",
        "return",
        "send back",
    ),
    "owner": (
        "办理责任",
        "责任人",
        "负责人",
        "执行人",
        "对接人",
        "分工",
        "负责人及分工",
        "owner",
        "responsibility",
        "assignee",
    ),
    "policy": (
        "运营",
        "制度",
        "规则",
        "核对依据",
        "适用条款",
        "业务规则",
        "依据",
        "原文",
        "policy",
        "operations",
        "source",
    ),
    "inspect": (
        "交付",
        "核验",
        "复核",
        "复验",
        "验证方法",
        "评审",
        "检查",
        "delivery",
        "review",
        "verification",
    ),
    "store": ("门店", "店长", "门店端", "一线门店", "store", "retail", "branch"),
}


def roles_for(lines):
    roles = []
    for line in lines:
        label, _, copy = line.partition("｜")
        matched = [
            role
            for role, values in _LABELS.items()
            if label.strip().casefold() in values
        ]
        if len(matched) != 1 or not copy.strip():
            return ()
        roles.append(matched[0])
    return tuple(roles) if len(roles) == 3 and len(set(roles)) == 3 else ()


def illustrate(slide, page, profile, accent):
    if not profile or page["layout"] != "evidence" or len(page["body"]) != 5:
        return
    from app.services.commercial_slides_scene import fields

    if fields(page, 1, 1)[1] != ("evidence", 3, True):
        return
    roles = roles_for(page["body"][1:4])
    if not roles:
        return
    # Only the known evidence panel is eligible. No title, text, or user picture is removed.
    decorations = [
        s
        for s in slide.shapes
        if s.name == "af:decoration"
        and s.left >= Pt(35.95)
        and s.top >= Pt(120.95)
        and s.left + s.width <= Pt(236.05)
        and s.top + s.height <= Pt(399.05)
    ]
    if not any(
        abs(s.width.pt - 200) < 0.05 and abs(s.height.pt - 278) < 0.05
        for s in decorations
    ):
        return
    for shape in decorations:
        if shape.width.pt < 199:
            shape._element.getparent().remove(shape._element)
    # Numbering conveys order, not which condition is more important.
    for item in slide.shapes:
        if (
            item.name == "af:decoration"
            and abs(item.left.pt - 263) < 0.1
            and abs(item.width.pt - 32) < 0.1
            and abs(item.height.pt - 32) < 0.1
        ):
            item.fill.solid()
            item.fill.fore_color.rgb = RGBColor.from_string(accent)
        if item.name == "af:index" and abs(item.left.pt - 262) < 0.1:
            for paragraph in item.text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.color.rgb = RGBColor.from_string("FFFFFF")
    for i, role in enumerate(roles):
        symbol(slide, 136, 121 + (i + 0.5) * 278 / 3, role, accent, profile)
