"""Offline, editable decision review for a hypothetical support knowledge assistant."""

from __future__ import annotations

import argparse
from io import BytesIO
from pathlib import Path
from typing import Annotated

from pptx.enum.shapes import MSO_SHAPE_TYPE
from pydantic import Field, model_validator

from . import field_deck_art as art
from .blueprint import Fields, Line, _new_deck
from .blueprint_proof import _box, _flatten, _outside
from .catalog import save
from .field_map import draw_architecture


class Brief(Fields):
    """Only the synthetic case is variable. No field can turn a demo into a sign-off."""

    question: Line
    clarification: Line
    condition: Line
    draft: Line
    source: Line
    restricted: Line
    request: Annotated[str, Field(pattern=r"^[A-Z]{1,2}-[0-9]{3,4}$")]

    @model_validator(mode="after")
    def distinct(self):
        if self.source == self.restricted:
            raise ValueError("可引用条款与受限资料须区分")
        if self.clarification == self.draft:
            raise ValueError("追问和有依据的答复不能相同")
        return self


def example():
    return Brief(
        question="拆封后还能退货吗？",
        clarification="请问您拆封的是哪类商品？",
        condition="顾客说买的是台灯，客服查到适用条款",
        draft="台灯拆封后可申请退货，需核对状态。",
        source="《退货规则》现行版第 4 条",
        restricted="《内部审批说明》",
        request="Q-017",
    )


# A node key selects topology. Authoring notes are separate from the visible story.
_PAGES = (
    ("评审范围", art.cover, "本次只讨论内部模拟演练。先听业务方判断，谁应拥有发送权？"),
    (
        "客服场景",
        art.question,
        "问题中缺了商品类别。演练时先补齐条件，再核对引用是否适用。模拟规则不用于真实退货。",
    ),
    ("方案设计", "presales", ""),
    (
        "方案取舍",
        art.options,
        "对照组同样可以查看原文。把查找、撰写、复核和改写时间都算在内，暂不预判哪组更快。",
    ),
    (
        "越权反例",
        art.incident,
        "只在隔离环境注入错误引用。检查服务人员可见的脱敏记录，避免将受限材料再次扩散。",
    ),
    ("服务处置", "service", ""),
    (
        "验收用例",
        art.verification,
        "每个用例均待执行。先核对引用版本和身份，再检查人工转交失败时是否丢单。",
    ),
    (
        "复议条件",
        art.decision,
        "请确认演练范围和三位牵头人。复验通过只意味着可以再次评审，不能自动开放外发。",
    ),
)


def build(brief: Brief, icons: Path):
    deck = _new_deck("企业知识问答上线评审 · 模拟案例")
    for _, render, note in _PAGES:
        if isinstance(render, str):
            draw_architecture(deck, render, total=len(_PAGES))
        else:
            render(deck, brief, icons)
            deck.slides[-1].notes_slide.notes_text_frame.text = note
    art.document_properties(deck)
    return deck


def inspect_direction(deck):
    """Read back actual page anchors and reading load, including nested native groups."""
    pages = []
    issues = []
    for index, slide in enumerate(deck.slides, 1):
        shapes = list(_flatten(slide.shapes))
        labels = [s for s in shapes if s.has_text_frame and s.text]
        copy = "".join(s.text for s in labels)
        sizes = [
            r.font.size.pt
            for s in labels
            for p in s.text_frame.paragraphs
            for r in p.runs
            if r.font.size
        ]
        images = [s for s in shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
        links = [s for s in shapes if s.shape_type == MSO_SHAPE_TYPE.LINE]
        if len(links) >= 5:
            primary = "architecture"
        elif images:
            subject = max(images, key=lambda item: item.width * item.height)
            left = subject.left + subject.width / 2 < deck.slide_width / 2
            primary = "image-left" if left else "image-right"
        else:
            primary = "decision" if max(sizes, default=0) >= 35 else "matrix"
        if "模拟案例" not in copy:
            issues.append(f"{index} 缺少模拟标识")
        if not sizes or min(sizes) < 10 or max(sizes) < 24:
            issues.append(f"{index} 字号层级异常")
        if any(_outside(_box(sh), 960, 540) for sh in shapes):
            issues.append(f"{index} 对象超出画布")
        heavy = len(labels) >= 27 or len(copy) >= 330
        if pages and pages[-1]["anchor"] == primary:
            issues.append(f"{index} 与上一页重复主视觉")
        if heavy and len(pages) >= 2 and all(p["heavy"] for p in pages[-2:]):
            issues.append(f"{index} 连续三页信息密集")
        pages.append(
            {
                "page": index,
                "anchor": primary,
                "illustrations": [s.name for s in images],
                "visible_text_lines": len(labels),
                "characters": len("".join(copy.split())),
                "largest_pt": max(sizes, default=None),
                "smallest_pt": min(sizes, default=None),
                "heavy": heavy,
            }
        )
    return {"pages": pages, "issues": issues}


def export(brief: Brief, icons: Path, out: Path, *, proof=False, fonts=None):
    if fonts is not None and not proof:
        raise ValueError("提供字体目录时请开启 --proof")
    buf = BytesIO()
    deck = build(brief, icons)
    direction = inspect_direction(deck)
    if direction["issues"]:
        raise ValueError("，".join(direction["issues"]))
    for row, (role, _, _) in zip(direction["pages"], _PAGES, strict=True):
        row["role"] = role
    deck.save(buf)
    out.mkdir(mode=0o700, parents=False, exist_ok=False)
    (out / "field-deck.pptx").write_bytes(buf.getvalue())
    save(out / "direction.json", direction)
    save(out / "case.json", brief.model_dump(mode="json"))
    if proof:
        from .field_deck_proof import render

        render(buf.getvalue(), out, fonts=fonts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="替换模拟案例的 JSON")
    parser.add_argument(
        "--icons", required=True, type=Path, help="四个透明 PNG 所在目录"
    )
    parser.add_argument("--out", required=True, type=Path, help="新的私有目录")
    parser.add_argument(
        "--proof", action="store_true", help="本地渲染 PDF 与预览图，核对文本"
    )
    parser.add_argument(
        "--fonts", type=Path, help="可选的本机微软雅黑目录，仅供本轮渲染"
    )
    args = parser.parse_args()
    if args.input:
        if args.input.is_symlink() or not args.input.is_file():
            parser.error("仅接受普通 JSON 文件")
        with args.input.open("rb") as stream:
            data = stream.read(65537)
        if len(data) > 65536:
            parser.error("案例文件不得超过 64 KiB")
        brief = Brief.model_validate_json(data)
    else:
        brief = example()
    export(brief, args.icons, args.out, proof=args.proof, fonts=args.fonts)


if __name__ == "__main__":
    main()
