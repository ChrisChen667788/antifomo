"""Recheck the synthetic six-clause publications with pdftotext and only the standard library."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def compact(text):
    return "".join(text.split())


def inspect(directory):
    receipts = json.loads((directory / "receipt.json").read_text())
    result = {}
    assert set(receipts) == {"bid_summary", "bid_technical"}
    assert len({rec["manifest"]["receipt_id"] for rec in receipts.values()}) == 1
    for template, state in receipts.items():
        manifest = state["manifest"]
        assert state["stage"] == "issued" and state["prepared_by"] != state["reviewed_by"]
        assert manifest["template"] == template and len(manifest["rows"]) == 6
        for fmt in ("docx", "pdf"):
            assert sha256((directory / (template + "." + fmt)).read_bytes()).hexdigest() == state[fmt + "_sha256"]
        with ZipFile(directory / (template + ".docx")) as docx:
            xml = ET.fromstring(docx.read("word/document.xml"))
            word = compact("".join(xml.itertext()))
        pdf = subprocess.check_output(["pdftotext", "-layout", str(directory / (template + ".pdf")), "-"])
        pages = [compact(s) for s in pdf.decode().split("\f") if s.strip()]
        assert len(pages) == state["visual_checks"]["pages"]
        for text in (word, "".join(pages)):
            assert manifest["receipt_id"] in text and manifest["business_sha256"] in text
            assert "内部笔记哨兵" not in text and "独立测评" not in text
            assert "模板版本" + str(manifest["template_revision"]) in text

        def page(anchor):
            matches = [n for n, p in enumerate(pages, 1) if compact(anchor) in p]
            assert len(matches) == 1, anchor
            return matches[0]

        positions = []
        for i, row in enumerate(manifest["rows"], 1):
            heading = f"第{i}条·{row['heading']}"
            quote = "采购要求" + row["pin"]["quote"]
            reply = ("对应答复" + row["heading"]) if template == "bid_summary" else ("应答" + row["wording"])
            locator = "核查位置" + row["locator"]
            assert all(compact(field) in word for field in [heading, quote, reply, locator])
            positions.append([page(field) for field in [heading, quote, reply, locator]])
        result[template] = dict(
            version=manifest["template_revision"], pages=len(pages), page_numbers=positions,
            split_clauses=[i for i, p in enumerate(positions, 1) if len(set(p)) > 1],
        )
    return result


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "docs/r16"
    before = inspect(root / "2.161.2-proof")
    after = inspect(Path(sys.argv[1]) if len(sys.argv) > 1 else root / "2.163.3-presales/artifacts")
    assert before["bid_technical"]["split_clauses"] == [4]
    assert all(r["version"] == 2 and not r["split_clauses"] for r in after.values())
    print(json.dumps(dict(fields=["heading", "requirement", "response", "locator"], before=before, after=after),
                     ensure_ascii=False, indent=2))
