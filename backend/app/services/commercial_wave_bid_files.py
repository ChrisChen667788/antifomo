"""Read authorised formats from a live release. Never issue, sign, send or import."""

import base64
from datetime import UTC, datetime
from difflib import SequenceMatcher
from hashlib import sha256
from io import BytesIO
from typing import Annotated, Literal
from zipfile import ZIP_STORED, BadZipFile, ZipFile, ZipInfo

from fastapi import HTTPException
from pydantic import Field, model_validator
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.services import commercial_response_collaboration as joint
from app.services import commercial_response_delivery as delivery
from app.services import commercial_response_sheet as sheets
from app.services.commercial_runtime import digest
from app.services.commercial_wave_bid_quote import Strict

FORMATS = ("bid_summary", "bid_technical", "bid_sources")
Fraction = Annotated[float, Field(ge=0, le=1)]
Key = Annotated[str, Field(min_length=1, max_length=100)]
Hash = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


def current(test):
    if not test:
        raise HTTPException(409, "bid_review_changed")


class Area(Strict):
    left: Fraction
    top: Fraction
    right: Fraction
    bottom: Fraction

    @model_validator(mode="after")
    def validate_area(self):
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("geometry")
        return self

    def intersects(self, b):
        return (
            self.left < b.right
            and b.left < self.right
            and self.top < b.bottom
            and b.top < self.bottom
        )


class Placement(Strict):
    page: int = Field(ge=1, le=3000)
    allowed: Area
    proposed: Area
    protected: list[Area] = Field(max_length=100)


class Layout(Strict):
    document: Literal["bid_summary", "bid_technical", "bid_sources"]
    seals: list[Placement] = Field(min_length=1, max_length=100)


class Terms(Strict):
    scope: list[Key] = Field(min_length=1, max_length=100)
    acceptance: list[Key] = Field(min_length=1, max_length=100)
    exclusions: list[Key] = Field(max_length=100)


class Sheets(Strict):
    before: str = Field(min_length=1, max_length=1_333_336)
    after: str = Field(min_length=1, max_length=1_333_336)


def workbook_diff(view, pair):
    def parse(text):
        rows = sheets.handle(
            view, sheets.Request(sheet=view["sheet"]["sheet"], content=text)
        )
        return rows["rows"], sha256(base64.b64decode(text, validate=True)).hexdigest()

    old, a = parse(pair.before)
    new, b = parse(pair.after)
    items = []
    for index, (left, right) in enumerate(zip(old, new, strict=True), 1):
        current(left["id"] == right["id"])
        x, y = left["answer"], right["answer"]
        if x == y and x:
            continue
        state = (
            "blank"
            if x == y
            else "added"
            if not x
            else "cleared"
            if not y
            else "changed"
        )
        # Return paragraph ranges only, to keep partner content out of the receipt.
        xp, yp = x.splitlines(), y.splitlines()
        if max(len(xp), len(yp)) > 100:
            changes = None
        else:
            changes = [
                {"before": [i + 1, j - i], "after": [s + 1, t - s]}
                for code, i, j, s, t in SequenceMatcher(
                    None, xp, yp, autojunk=False
                ).get_opcodes()
                if code != "equal"
            ]
        items.append(
            {"line": index, "question": left["id"], "state": state, "changes": changes}
        )
    return {
        "original": a,
        "returned": b,
        "count": len(old),
        "items": items,
        "write_allowed": False,
    }


def authorised_release(view):
    item = view.get("release")
    receipt = view.get("receipt")
    return bool(
        item
        and receipt
        and item["live"]
        and item.get("approved")
        and item.get("by")
        and item["approved"] != item["by"]
        and not item.get("revoked")
        and item["receipt"] == receipt["id"]
        and datetime.fromisoformat(item["expires"]) > datetime.now(UTC)
    )


def checked_package(db, actor, oid, bid_id, view):
    current(authorised_release(view))
    item = view["release"]
    dispatch = joint.Dispatch(
        recipient=item["recipient"], dispatch_revision=view["dispatch_revision"]
    )
    data = delivery.download(db, actor, oid, bid_id, dispatch)
    lines = item["manifest"]
    current(data.headers["X-Manifest-Digest"] == digest(lines))
    current(
        item["files"] == [x["sha256"] for x in lines]
        and view["receipt"]["sha256"] == lines[0]["sha256"]
    )
    return data.body


def seal_checks(data, view, layout):
    name = layout.document + ".pdf"
    line = next((r for r in view["release"]["manifest"] if r["name"] == name), None)
    current(line)
    try:
        with ZipFile(BytesIO(data)) as package:
            raw = package.read(name)
        current(sha256(raw).hexdigest() == line["sha256"])
        reader = PdfReader(BytesIO(raw), strict=True)
        current(not reader.is_encrypted)
        pages = len(reader.pages)
        findings = []
        for n, placement in enumerate(layout.seals, 1):
            page = placement.page
            allowed, proposed = placement.allowed, placement.proposed
            issues = []
            if page > pages or page > line["pages"]:
                issues.append("missing_page")
            elif reader.pages[page - 1].rotation % 360:
                issues.append("rotated_page")
            if not (
                allowed.left <= proposed.left
                and allowed.top <= proposed.top
                and proposed.right <= allowed.right
                and proposed.bottom <= allowed.bottom
            ):
                issues.append("outside_zone")
            if not placement.protected:
                issues.append("content_map_missing")
            if any(proposed.intersects(block) for block in placement.protected):
                issues.append("obscured_content")
            if any(
                other is not placement
                and other.page == page
                and proposed.intersects(other.proposed)
                for other in layout.seals
            ):
                issues.append("seal_collision")
            findings.append({"number": n, "page": page, "issues": issues})
    except (BadZipFile, PyPdfError, EOFError) as exc:
        raise ValueError("document") from exc
    return {
        "filename": name,
        "hash": line["sha256"],
        "count": pages,
        "count_changed": pages != line["pages"],
        "placements": findings,
        "signing_allowed": False,
    }


def freeze(view, bid_id, terms):
    current(
        authorised_release(view)
        and not view["stops"]
        and not any(c["status"] == "different" for c in view["commitments"])
    )
    item = view["release"]
    lines = item["manifest"]
    current(len(item["formats"]) == 3 and set(item["formats"]) == set(FORMATS))
    expected = [
        "response.md",
        *(f"{f}.{ext}" for f in item["formats"] for ext in ("docx", "pdf")),
    ]
    current([r["name"] for r in lines] == expected)
    current(
        all(
            r["bytes"] > 0
            and (r["pages"] > 0 if r["name"].endswith(".pdf") else r["pages"] is None)
            for r in lines
        )
    )
    sections = {r["id"]: r for r in view["sections"]}
    groups = terms.model_dump()
    selected = [key for items in groups.values() for key in items]
    if (
        not len(sections)
        == len(view["sections"])
        == len(selected)
        == len(set(selected))
        or set(selected) != sections.keys()
    ):
        raise ValueError("term_selection")
    current(all(s["wording"].strip() for s in sections.values()))
    mapped = {
        field: [
            {"section": k, "wording_digest": digest(sections[k]["wording"])}
            for k in keys
        ]
        for field, keys in groups.items()
    }
    basis = digest(
        [
            str(bid_id),
            view["lot"],
            view["revision"],
            view["bid_revision"],
            view["dispatch_revision"],
            item["receipt"],
            item["recipient"],
            item["approved"],
            item["by"],
            item["expires"],
            view["sections"],
            view["commitments"],
        ]
    )
    snapshot = {"terms": mapped, "basis": basis, "manifest": digest(lines)}
    return {**snapshot, "snapshot": digest(snapshot)}


def reconstruct(data, view, freeze_result, expected):
    """An archive must reproduce the exact release bytes, including file order."""
    current(freeze_result["snapshot"] == expected)
    rebuilt = BytesIO()
    lines = view["release"]["manifest"]
    try:
        with ZipFile(BytesIO(data)) as z, ZipFile(rebuilt, "w") as dest:
            current(z.namelist() == [r["name"] for r in lines])
            for row, member in zip(lines, z.infolist(), strict=True):
                current(
                    member.compress_type == ZIP_STORED
                    and not member.flag_bits & 1
                    and member.file_size == row["bytes"]
                )
                body = z.read(member)
                current(sha256(body).hexdigest() == row["sha256"])
                dest.writestr(ZipInfo(member.filename), body)
    except BadZipFile as exc:
        raise ValueError("package") from exc
    current(data == rebuilt.getvalue() and authorised_release(view))
    return {
        "archive": sha256(data).hexdigest(),
        "snapshot": expected,
        "inventory": [
            {key: r[key] for key in ("name", "bytes", "pages", "sha256")} for r in lines
        ],
        "reproduced": True,
    }
