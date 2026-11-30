"""Bounded, source-addressable table rows for procurement attachments."""

import csv
from io import BytesIO, StringIO
from pathlib import PurePath
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

LOT = {
    "包号",
    "包件号",
    "标包",
    "标段",
    "采购包",
    "标包编号",
    "标段编号",
    "包件编号",
    "分包编号",
    "包组号",
}
MAX_ROWS = 250
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def tables(raw, ext):
    if ext == ".csv":
        yield "CSV", enumerate(csv.reader(StringIO(raw.decode("utf-8-sig"))), 1)
        return
    with ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 1000 or sum(item.file_size for item in entries) > 8_000_000:
            raise ValueError("table_size_limit")
        if ext == ".docx":
            doc = ElementTree.fromstring(archive.read("word/document.xml"))
            for index, table in enumerate(doc.iter(WORD + "tbl"), 1):
                rows = (
                    [
                        "".join(n.text or "" for n in cell.iter(WORD + "t"))
                        for cell in row.findall(WORD + "tc")
                    ]
                    for row in table.findall(WORD + "tr")
                )
                yield f"表 {index}", enumerate(rows, 1)
            return
        book = load_workbook(
            BytesIO(raw), read_only=True, data_only=True, keep_links=False
        )
        try:
            for sheet in book.worksheets:
                if sheet.sheet_state == "visible":
                    if (sheet.max_column or 0) > 128 or (sheet.max_row or 0) > 10000:
                        raise ValueError("table_size_limit")
                    yield sheet.title, enumerate(sheet.iter_rows(values_only=True), 1)
        finally:
            book.close()


def located_rows(raw, filename):
    ext = PurePath(filename).suffix.lower()
    if ext not in {".csv", ".docx", ".xlsx"}:
        return [], None
    result, scanned = [], 0
    try:
        for sheet, rows in tables(raw, ext):
            header = None
            lot_col = None
            for number, values in rows:
                scanned += 1
                if scanned > MAX_ROWS:
                    return result, "table_row_limit"
                cells = [
                    str(value).strip() if value is not None else "" for value in values
                ]
                if not any(cells):
                    continue
                if len(cells) > 128 or sum(map(len, cells)) > 4000:
                    return result, "table_row_limit"
                candidates = [i for i, label in enumerate(cells) if label in LOT]
                if len(candidates) == 1:
                    header, lot_col = cells, candidates[0]
                    continue
                if header is None or lot_col >= len(cells) or not cells[lot_col]:
                    continue
                quote = " ｜ ".join(
                    f"{name}：{value}"
                    for name, value in zip(header, cells)
                    if name and value
                )
                result.append(
                    {
                        "table": sheet,
                        "row": number,
                        "lot": cells[lot_col],
                        "quote": quote,
                    }
                )
    except (
        BadZipFile,
        KeyError,
        ValueError,
        OverflowError,
        IndexError,
        OSError,
        RuntimeError,
        TypeError,
        csv.Error,
        InvalidFileException,
        DefusedXmlException,
        ParseError,
    ):
        return [], "table_unreadable"
    return result, None
