from hashlib import sha256
from io import BytesIO
from zipfile import BadZipFile

import pytest
from office_review import Layout, check_pdf, compare, partner
from openpyxl import load_workbook
from pypdf import PdfWriter


def workbook(values):
    raw = partner.export(
        "1" * 64, {"k1": "Question A", "k2": "Question B"}, ["k1"]
    ).body
    book = load_workbook(BytesIO(raw))
    for key, value in values.items():
        book.active[key] = value
    out = BytesIO()
    book.save(out)
    return out.getvalue()


VIEW = {
    "sheet": {"sheet": "1" * 64, "rows": [{"id": "k1"}, {"id": "k2"}]},
    "matrix": [
        {"id": "k1", "check": "Question A"},
        {"id": "k2", "check": "Question B"},
    ],
}


@pytest.mark.parametrize(
    "old,new,kind",
    [
        ("x", "x", "unchanged"),
        ("x", "y", "changed"),
        ("x", "", "cleared"),
        ("", "u", "added"),
        ("", "", "blank"),
    ],
)
def test_native_xlsx(old, new, kind):
    result = compare(VIEW, workbook({"C2": old}), workbook({"C2": new}))
    assert result["items"][0]["state"] == kind
    assert "Question" not in str(result) and not result["write_allowed"]


@pytest.mark.parametrize(
    "bad", [{"C2": "=A3"}, {"A2": "k2"}, {"B2": "wrong"}, {"D2": "changed"}]
)
def test_template_edit_blocked(bad):
    with pytest.raises((ValueError, BadZipFile)):
        compare(VIEW, workbook({}), workbook(bad))


def sample(rotation=0):
    writer = PdfWriter()
    writer.add_blank_page(612, 792).rotate(rotation)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def area(x):
    return {"left": x, "top": 0.1, "right": x + 0.1, "bottom": 0.2}


def layout(data, seals):
    return Layout(document=sha256(data).hexdigest(), expected_pages=1, seals=seals)


def test_pdf_check_distinguishes_collisions_from_missing_pages():
    data = sample()
    seal = {
        "page": 1,
        "allowed": area(0.2),
        "proposed": area(0.2),
        "protected": [area(0.7)],
    }
    assert not check_pdf(data, layout(data, [seal]))["placements"][0]["issues"]
    changed = [
        seal,
        {**seal, "proposed": area(0.25), "protected": [area(0.26)]},
        {**seal, "page": 2},
    ]
    report = check_pdf(data, layout(data, changed))
    assert set(report["placements"][1]["issues"]) == {
        "outside_zone",
        "obscured_content",
        "seal_collision",
    }
    assert (
        report["placements"][2]["issues"] == ["missing_page"]
        and not report["signing_allowed"]
    )
    rotated = sample(90)
    with pytest.raises(ValueError):
        check_pdf(rotated, layout(data, [seal]))
    assert (
        "rotated_page"
        in check_pdf(rotated, layout(rotated, [seal]))["placements"][0]["issues"]
    )


def test_cli_does_not_log_raw_invalid_workbook(tmp_path, monkeypatch, capsys):
    import json
    import sys

    from office_review import main

    paths = [tmp_path / name for name in ("view", "before", "after")]
    paths[0].write_text(json.dumps(VIEW))
    paths[1].write_bytes(workbook({}))
    paths[2].write_bytes(b"secret-test-only")
    monkeypatch.setattr(sys, "argv", ["office_review", "responses", *map(str, paths)])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "Cannot verify" in error and "secret-test-only" not in error
