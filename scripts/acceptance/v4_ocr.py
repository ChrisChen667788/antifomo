"""macOS Vision Chinese OCR acceptance on synthetic, image-only PDF fixtures."""

from __future__ import annotations

import json
import sys
import unicodedata
from io import BytesIO
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

CASES = [
    ("验收通过后支付尾款", "合同金额为 120000 元", "故障响应时间为两小时"),
    (
        "招标文件补充说明",
        "投标截止日期为 2027 年 3 月 15 日",
        "未经书面确认不得变更项目范围",
    ),
    ("服务期间发生故障须及时响应", "复验不合格不得支付尾款", "质保期为 36 个月"),
]


def fixture(lines):
    from PIL import Image, ImageDraw, ImageFont

    raster = Image.new("RGB", (1200, 500), "white")
    draw = ImageDraw.Draw(raster)
    font = ImageFont.truetype("/System/Library/Fonts/STHeiti Medium.ttc", 55)
    for i, text in enumerate(lines):
        draw.text((55, 40 + i * 140), text, font=font, fill="black")
    buf = BytesIO()
    raster.save(buf, format="PDF", quality=95)
    return buf.getvalue()


def normalize(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


def distance(a, b):
    row = list(range(len(b) + 1))
    for i, char in enumerate(a, 1):
        old, row = row, [i]
        for j, other in enumerate(b, 1):
            row.append(min(row[-1] + 1, old[j] + 1, old[j - 1] + int(char != other)))
    return row[-1]


def main():
    from app.services import commercial_v4_documents_extraction as extractor

    output = ROOT / "output/acceptance/v4-ocr.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    pages = []
    for lines in CASES:
        raw = fixture(lines)
        start = monotonic()
        view = extractor.page(raw, 1, 0, ocr=True)
        actual = [row["text"] for row in view["lines"]]
        reference = normalize("".join(lines))
        pages.append(
            {
                "engine": view["version"],
                "elapsed_ms": round((monotonic() - start) * 1000),
                "reference": lines,
                "recognized": actual,
                "characters": len(reference),
                "edits": distance(reference, normalize("".join(actual))),
                "geometry": bool(actual) and all(row["bbox"] for row in view["lines"]),
            }
        )
        print(pages[-1], flush=True)
        output.write_text(
            json.dumps(
                {"synthetic": True, "pages": pages}, ensure_ascii=False, indent=2
            )
            + "\n"
        )
    if any(
        row["edits"] or not row["geometry"] or "zh-Hans" not in row["engine"]
        for row in pages
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
