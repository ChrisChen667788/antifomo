import json
import subprocess
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from lingua import Packet, Term, review, sample
from lingua_days import amount, catalog, resolve, validate_pack
from lingua_doc import make_doc


@pytest.fixture
def packet():
    return sample()


def inspect(data, out=None):
    return review(Packet.model_validate(data), out)


def test_actual_catalog_reports_valid_coverage():
    rows = catalog()
    assert set(rows) == {"zh-TW", "en", "ko", "ja"}
    for result in rows.values():
        assert result["source_count"] >= 1 and result["ready"] == (not result["issues"])


@pytest.mark.parametrize(
    "source,target,reason",
    [
        ("{n}", "{m}", "placeholder"),
        ("{x} {x}", "{x}", "placeholder"),
        ("%d", "%s", "placeholder"),
        ("{{due}}", "{due}", "placeholder"),
        ("cost", "  ", "missing"),
        ("{name", "{name", "placeholder"),
    ],
)
def test_pack_tokens(source, target, reason):
    assert validate_pack({"a": source}, {"a": target})["issues"] == {"a": reason}


def test_pack_reordered():
    assert validate_pack({"a": "{n} / {m}"}, {"a": "{m} of {n}"})["ready"]


def test_changed_term_does_not_replace_original(packet, tmp_path):
    packet["proposed_terms"] = {"t1": "Tender notice"}
    output = inspect(packet, tmp_path / "proof")
    assert output["terms"][0]["translation"] == "Invitation to Tender"
    assert output["terms"][0]["proposed"] == "Tender notice"
    assert output["blocked"] == ["terminology"] and output["term_test"] is None
    assert not (tmp_path / "proof").exists()


def test_reapproval_required_for_changed_scope(packet):
    packet["terms"][1].update(scope="other")
    out = inspect(packet)
    assert "proof" not in out and out["terms"][1]["review_needed"]


def test_procurement_calendar_and_exceptions(packet):
    info = inspect(packet)["schedule"]
    assert info["deadline_local"] == "2030-05-10T16:00:00+08:00"
    assert info["internal_due_date"] == "2030-05-07"
    assert (
        "2030-05-09" in info["delivery_open"]
        and "2030-05-09" not in info["customer_open"]
    )
    assert info["shared_dates"] == ["2030-05-07", "2030-05-10"]
    packet["customer"].update(holidays=[], week=[1, 2, 3, 4])
    assert inspect(packet)["schedule"]["internal_due_date"] == "2030-05-08"


def test_holiday_weekend_exception_and_midnight(packet):
    packet.update(deadline="2030-05-11T18:00:00Z", lead_days=1)
    packet["customer"]["extra"] = ["2030-05-11"]
    assert inspect(packet)["schedule"]["internal_due_date"] == "2030-05-11"


def test_dst_calendar(packet):
    packet["customer"]["region"] = "GB"
    packet.update(deadline="2030-05-10T23:10:00Z")
    assert inspect(packet)["schedule"]["deadline_local"] == "2030-05-11T00:10:00+01:00"


@pytest.mark.parametrize(
    "value,code,expected",
    [
        ("1050.0300", "en", "EUR 1,050.0300"),
        ("1050.0300", "de", "1.050,0300 EUR"),
        ("-0.55", "zh", "EUR -0.55"),
        ("0", "de", "0 EUR"),
    ],
)
def test_no_loss(value, code, expected):
    r = amount(value, "EUR", code)
    assert r["source"] == value and r["display"] == expected and r["currency"] == "EUR"


@pytest.mark.parametrize(
    "value", ["001", "1.0000000", "10,000", "3E4", "INF", "1 000", "5."]
)
def test_unsafe_amount(value):
    with pytest.raises(ValueError):
        amount(value, "ZAR", "en")


def test_day_month_confirmation(packet):
    assert resolve("05/06/2030", "US")["date"] == "2030-05-06"
    assert resolve("05/06/2030", "SG")["date"] == "2030-06-05"
    assert resolve("23/02/2030")["date"] == "2030-02-23"
    assert resolve("2030-02-23")["date"] == "2030-02-23"
    packet["confirmed_region"] = None
    result = inspect(packet)
    assert result["blocked"] == ["date"] and result["date"]["date"] is None


@pytest.mark.parametrize(
    "value", ["31/04/2030", "02/29/2029", "2030-02-30", "01/01/00"]
)
def test_invalid_date(value):
    with pytest.raises(ValueError):
        resolve(value)


def test_terms_and_bilingual_measurement(packet):
    out = inspect(packet)
    assert out["terms"][0]["source_class"] == "demo-notice"
    assert out["terms"][0]["scope"] == "procurement"
    assert out["term_test"]["zh"]["recall_at_1"] == 1
    assert out["term_test"]["en"]["recall_at_1"] == 0.5
    assert out["term_test"]["en"]["error_rate"] == pytest.approx(1 / 3)
    assert out["term_test"]["en"]["runs"][2]["result"] is None


def test_dont_guess_ambiguous_alias(packet):
    t = packet["terms"][1]
    t["aliases"].append("ITT")
    t["approved_digest"] = Term.model_validate(t).digest()
    query = inspect(packet)["term_test"]["en"]["runs"][0]
    assert query["result"] is None and query["ambiguous"]


def test_different_question_sets_rejected(packet):
    packet["questions"][0]["versions"].pop("en")
    with pytest.raises(ValueError):
        inspect(packet)


@pytest.mark.parametrize(
    "region,language,width,number",
    [
        ("CN", "zh", 11906, "第 1 项"),
        ("SG", "en", 11906, "SG-01"),
        ("GB", "en", 11906, "GB-01"),
        ("US", "en", 12240, "US-01"),
    ],
)
def test_template_and_roundtrip(region, language, width, number):
    blob, metadata = make_doc(region, language, ["example & <text>"])
    assert metadata["size_twips"][0] == width and metadata["numbering"] == [number]
    assert make_doc(region, language, ["example & <text>"])[0] == blob
    with ZipFile(BytesIO(blob)) as archive:
        assert b"&amp; &lt;text&gt;" in archive.read("word/document.xml")
        assert b"PAGE" in archive.read("word/footer1.xml")


@pytest.mark.parametrize(
    "change",
    [
        {"language": "de"},
        {"project": "p2"},
        {"recipient": "outside"},
        {"region": "GB"},
        {"audience": "internal"},
    ],
)
def test_scoped_export_skips_other_recipients(packet, tmp_path, change):
    packet["lines"][0].update(change)
    dest = tmp_path / "preview"
    result = inspect(packet, dest)
    assert result["written"] and not result["sent"] and not result["proof"]["rendered"]
    path = dest / "partner-proof.docx"
    assert sha256(path.read_bytes()).hexdigest() == result["proof"]["digest"]
    with ZipFile(path) as archive:
        text = archive.read("word/document.xml")
        assert (
            b"Excluded recipient" not in text
            and b"delivery scope" not in text
            and b"assigned lot" in text
        )
    with pytest.raises(FileExistsError):
        inspect(packet, dest)


def test_changed_text_invalidates_approval(packet):
    packet["lines"][0]["content"] = "Modified"
    out = inspect(packet)
    assert out["blocked"] == ["recipient_review"] and "Modified" not in json.dumps(out)


def test_cli_pack_blocks_proof(packet, tmp_path):
    packet["translations"] = {}
    path = tmp_path / "input.json"
    path.write_text(json.dumps(packet))
    dest = tmp_path / "output"
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-E",
            str(Path(__file__).with_name("lingua.py").resolve()),
            "review",
            str(path),
            "--out",
            str(dest),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert (
        result.returncode == 3
        and not dest.exists()
        and json.loads(result.stdout)["blocked"] == ["language_pack"]
    )


def test_positional_tokens_cannot_swap():
    assert not validate_pack({"a": "%s %d"}, {"a": "%d %s"})["ready"]


def test_unrendered_field_cannot_be_in_handover(packet):
    packet["lines"][0]["content"] = "Due by {deadline}"
    assert "unresolved_placeholder" in inspect(packet)["blocked"]


def test_native_import_reads_proof_content(tmp_path, packet, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "backend"))
    from app.services.commercial_bid_documents import inspect_document

    out = tmp_path / "proof"
    report = inspect(packet, out)
    raw = (out / "partner-proof.docx").read_bytes()
    parsed = inspect_document("partner-proof.docx", raw)
    assert report["proof"]["digest"] == parsed["digest"]
    assert parsed["rows"][1]["text"] == "SG-01  Review the delivery scope & evidence."
    assert len(parsed["rows"]) == 3 and all(
        "Excluded" not in r["text"] for r in parsed["rows"]
    )
