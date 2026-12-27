"""Text-only, stateless partner workbooks. No office process or calculation engine on import."""

import base64
import re
from io import BytesIO
from xml.etree.ElementTree import ParseError
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile
from zlib import error as CompressionError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from fastapi import HTTPException, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from pydantic import Field

from app.schemas.commercial_workspace import StrictModel
from app.services.commercial_runtime import digest

NAME = "Partner"
HEADER = ("问题编号", "已授权的问题（可留空）", "填写回复 · 仅限文本", "模板校验码")
LIMIT = 1_000_000
ALLOWED = re.compile(
    r"(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core)\.xml|"
    r"xl/(?:theme/theme1|sharedStrings|styles|workbook|worksheets/sheet1)\.xml|xl/_rels/workbook\.xml\.rels)"
)


class Request(StrictModel):
    sheet: str = Field(pattern="^[a-f0-9]{64}$")
    disclose: list[str] = Field(default_factory=list, max_length=500)
    content: str | None = Field(default=None, min_length=1, max_length=1_333_336)


def require(condition):
    if not condition:
        raise ValueError("invalid partner sheet")


def export(sheet, prompts, disclose):
    selected = set(disclose)
    require(len(selected) == len(disclose) and selected <= prompts.keys())
    book = Workbook()
    ws = book.active
    ws.title = NAME
    ws.freeze_panes = "B2"
    ws.append(HEADER)
    for cell in ws[1]:
        cell.fill = PatternFill("solid", fgColor="1747A6")
        cell.font = Font(color="FFFFFF", bold=True)
    ws.row_dimensions[1].height = 25
    for column, width in zip("ABCD", [41, 50, 60, 24], strict=True):
        ws.column_dimensions[column].width = width
    for key, text in prompts.items():
        prompt = text if key in selected else ""
        require(
            len(prompt) <= 2000 and not prompt.strip().startswith(("=", "@", "+", "-"))
        )
        ws.append([key, prompt, "", digest([sheet, key, prompt])])
        ws.row_dimensions[ws.max_row].height = 58
        for cell in ws[ws.max_row]:
            cell.data_type = "s"
            cell.number_format = "@"
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        ws.cell(ws.max_row, 3).fill = PatternFill("solid", fgColor="EAF3FF")
    out = BytesIO()
    book.save(out)
    require(len(out.getvalue()) <= LIMIT)
    return Response(
        out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": 'attachment; filename="questions.xlsx"',
        },
    )


def tag(node):
    return node.tag.rsplit("}", 1)[-1]


def read_parts(content):
    data = base64.b64decode(content, validate=True)
    require(len(data) <= LIMIT)
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        require(
            1 <= len(entries) <= 12 and len(set(archive.namelist())) == len(entries)
        )
        require(sum(i.file_size for i in entries) <= 6_000_000)
        parts = {}
        for entry in entries:
            require(ALLOWED.fullmatch(entry.filename) and not entry.flag_bits & 1)
            require(
                entry.compress_type in {ZIP_DEFLATED, ZIP_STORED}
                and entry.file_size <= 4_000_000
            )
            root = fromstring(archive.read(entry), forbid_dtd=True)
            for node in root.iter():
                require(
                    tag(node)
                    not in {
                        "f",
                        "formula",
                        "formula1",
                        "formula2",
                        "definedName",
                        "hyperlink",
                        "mergeCell",
                        "externalReference",
                        "oleObject",
                    }
                )
                require(node.get("TargetMode", "Internal") == "Internal")
                require("macroenabled" not in node.get("ContentType", "").lower())
            parts[entry.filename] = root
        names = [n for n in parts["xl/workbook.xml"].iter() if tag(n) == "sheet"]
        require(
            len(names) == 1
            and names[0].get("name") == NAME
            and names[0].get("state", "visible") == "visible"
        )
        return parts


def strings(element):
    return "".join(n.text or "" for n in element.iter() if tag(n) == "t")


def decode(sheet, prompts, content):
    parts = read_parts(content)
    shared = [
        strings(n) for n in parts.get("xl/sharedStrings.xml", []) if tag(n) == "si"
    ]
    table = {}
    for row in parts["xl/worksheets/sheet1.xml"].iter():
        if tag(row) != "row":
            continue
        pos = int(row.get("r", "0"))
        require(
            1 <= pos <= len(prompts) + 1
            and pos not in table
            and row.get("hidden", "0") in {"0", "false"}
        )
        values = {}
        for cell in row:
            ref = cell.get("r", "")
            require(
                tag(cell) == "c"
                and re.fullmatch("[A-D]" + str(pos), ref)
                and ref[0] not in values
            )
            kind = cell.get("t", "n")
            if kind == "s":
                index = int(cell.findtext("{*}v", "-1"))
                require(0 <= index < len(shared))
                value = shared[index]
            elif kind == "inlineStr":
                value = strings(cell)
            else:
                require(kind == "n" and len(cell) == 0)
                value = ""
            require(
                len(value) <= 2000
                and not value.strip().startswith(("=", "+", "@", "-"))
            )
            values[ref[0]] = value
        table[pos] = tuple(values.get(c, "") for c in "ABCD")
    require(table.pop(1) == HEADER and len(table) == len(prompts))
    rows = {}
    for key, text, answer, stamp in table.values():
        require(key in prompts and key not in rows and text in ("", prompts[key]))
        require(stamp == digest([sheet, key, text]))
        rows[key] = answer.strip()
    return {
        "sheet": sheet,
        "rows": [{"id": key, "answer": rows[key]} for key in prompts],
    }


def handle(view, command):
    sheet = view["sheet"]
    if command.sheet != sheet["sheet"]:
        raise HTTPException(409, {"code": "collaboration_changed"})
    allowed = {r["id"] for r in sheet["rows"]}
    prompts = {r["id"]: r["check"] for r in view["matrix"] if r["id"] in allowed}
    try:
        require(0 < len(prompts) <= 500 and len(allowed) == len(prompts))
        if command.content is None:
            return export(command.sheet, prompts, command.disclose)
        require(not command.disclose)
        return decode(command.sheet, prompts, command.content)
    except (
        BadZipFile,
        ValueError,
        KeyError,
        IndexError,
        ParseError,
        DefusedXmlException,
        CompressionError,
        NotImplementedError,
        RuntimeError,
        EOFError,
        LookupError,
        OverflowError,
    ) as exc:
        raise HTTPException(422, {"code": "invalid_partner_sheet"}) from exc
