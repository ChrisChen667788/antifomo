"""Offline seal placement and partner response comparison. No authority to sign."""

import argparse
import base64
import json
import os
import re
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pypdf import PdfReader
from pypdf.errors import PdfReadError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
if __name__ == "__main__":
    os.environ.update(
        DATABASE_URL="sqlite:///:memory:",
        LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
    )
from app.services import commercial_response_sheet as partner


def bounded(path, size):
    with path.open("rb") as stream:
        data = stream.read(size + 1)
    if not 0 < len(data) <= size:
        raise ValueError("file_size")
    return data


def compare(view, before, after):
    if not all(0 < len(b) <= partner.LIMIT for b in (before, after)):
        raise ValueError("invalid workbook size")
    sheet = view["sheet"]
    allowed = [r["id"] for r in sheet["rows"]]
    if len(set(allowed)) != len(allowed) or not 0 < len(allowed) <= 500:
        raise ValueError("ambiguous questions")
    prompts = [r for r in view["matrix"] if r["id"] in allowed]
    if len(prompts) != len(allowed) or {r["id"] for r in prompts} != set(allowed):
        raise ValueError("ambiguous permissions")
    if not re.fullmatch("[0-9a-f]{64}", sheet["sheet"]):
        raise ValueError("invalid template")

    def decode(data):
        return partner.decode(
            sheet["sheet"],
            {r["id"]: r["check"] for r in prompts},
            base64.b64encode(data).decode(),
        )["rows"]

    rows = []
    for index, (old, new) in enumerate(
        zip(decode(before), decode(after), strict=True), 1
    ):
        left, right = old["answer"], new["answer"]
        state = (
            ("unchanged" if right else "blank")
            if left == right
            else ("cleared" if not right else "added" if not left else "changed")
        )
        rows.append(
            {
                "question_index": index,
                "state": state,
                "before_characters": len(left),
                "after_characters": len(right),
                "review": state != "unchanged",
            }
        )
    return {
        "before": sha256(before).hexdigest(),
        "after": sha256(after).hexdigest(),
        "items": rows,
        "review_required": sum(r["review"] for r in rows),
        "write_allowed": False,
    }


class Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


Fraction = Annotated[float, Field(ge=0, le=1)]


class Area(Record):
    left: Fraction
    top: Fraction
    right: Fraction
    bottom: Fraction

    @model_validator(mode="after")
    def positive(self):
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("invalid area")
        return self

    def overlaps(self, box):
        return (
            self.left < box.right
            and box.left < self.right
            and self.top < box.bottom
            and box.top < self.bottom
        )


class Placement(Record):
    page: int = Field(ge=1, le=3000)
    allowed: Area
    proposed: Area
    protected: list[Area] = Field(max_length=500)


class Layout(Record):
    document: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_pages: int = Field(ge=1, le=3000)
    seals: list[Placement] = Field(min_length=1, max_length=500)


def check_pdf(data, layout):
    if sha256(data).hexdigest() != layout.document:
        raise ValueError("document changed")
    reader = PdfReader(BytesIO(data), strict=True)
    if reader.is_encrypted:
        raise ValueError("locked")
    count = len(reader.pages)
    results = []
    for i, p in enumerate(layout.seals):
        issues = []
        a, b = p.allowed, p.proposed
        if p.page > count or p.page > layout.expected_pages:
            issues.append("missing_page")
        elif reader.pages[p.page - 1].rotation % 360:
            issues.append("rotated_page")
        if not (
            a.left <= b.left
            and a.top <= b.top
            and a.right >= b.right
            and a.bottom >= b.bottom
        ):
            issues.append("outside_zone")
        if not p.protected:
            issues.append("content_map_missing")
        if any(b.overlaps(r) for r in p.protected):
            issues.append("obscured_content")
        if any(
            i != j and other.page == p.page and b.overlaps(other.proposed)
            for j, other in enumerate(layout.seals)
        ):
            issues.append("seal_collision")
        results.append({"index": i + 1, "page": p.page, "issues": issues})
    return {
        "actual_pages": count,
        "expected_pages": layout.expected_pages,
        "page_count_changed": count != layout.expected_pages,
        "placements": results,
        "manual_review": True,
        "signing_allowed": False,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="kind", required=True)
    response = commands.add_parser("responses")
    for key in ("view", "before", "after"):
        response.add_argument(key, type=Path)
    pages = commands.add_parser("positions")
    for key in ("layout", "pdf"):
        pages.add_argument(key, type=Path)
    args = cli.parse_args()
    try:
        if args.kind == "positions":
            layout = Layout.model_validate_json(bounded(args.layout, 2_000_000))
            result = check_pdf(bounded(args.pdf, 32_000_000), layout)
        else:
            result = compare(
                json.loads(bounded(args.view, 2_000_000)),
                bounded(args.before, partner.LIMIT),
                bounded(args.after, partner.LIMIT),
            )
    except (
        ValueError,
        TypeError,
        OSError,
        KeyError,
        IndexError,
        AttributeError,
        PdfReadError,
        partner.BadZipFile,
        partner.DefusedXmlException,
        partner.CompressionError,
        partner.ParseError,
        RecursionError,
        OverflowError,
    ):
        cli.error(
            "Cannot verify this input. Recheck the export, layout and file versions."
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
