import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest
from PIL import Image, ImageChops
from scan import MAX_PIXELS, Batch, example, picture, review
from scan_rows import fen, inspect, merge, parse_day, uppercase


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "input"
    example(folder)
    return folder


def update(source, transform, name="source.json"):
    p = source / name
    raw = json.loads(p.read_text())
    transform(raw)
    p.write_text(json.dumps(raw))
    return p


def test_corrected_order_source_preserved_and_continued_rows(source):
    before = {f.name: f.read_bytes() for f in source.iterdir()}
    out = source.parent / "clean"
    report = review(source / "source.json", out)
    assert json.loads((out / "review.json").read_text())["authorization"] is False
    assert report["input_order"] == [2, 1]
    a, b = report["pages"]
    assert (
        a["clockwise"] == 90
        and a["encoded_size"] == (96, 144)
        and a["result_size"] == (144, 96)
    )
    assert b["result_size"] == (96, 144) and b["clockwise"] == 0
    table = report["table"]
    assert len(table["headings"]) == len(table["rows"]) == 2
    assert table["sum_fen"] == 2005 and table["agrees"] is True
    assert [r["issues"] for r in table["rows"]] == [
        [],
        ["uppercase_review", "invalid_start"],
    ]
    assert [f["page"] for f in table["rows"][0]["fragments"]] == [1, 2]
    assert table["rows"][0]["fragments"][0]["raw"][2] == "壹拾伍元"
    assert table["rows"][1]["cells"][3] == "2027-02-29"
    assert before == {f.name: f.read_bytes() for f in source.iterdir()}


def test_rescan_replaces_only_bound_region(source):
    left, right = source.parent / "base", source.parent / "patch"
    old = review(source / "source.json", left)["pages"][0]
    new = review(source / "replacement.json", right)["pages"][0]
    assert (
        old["sha256"] == new["sha256"]
        and new["derived_sha256"] != old["derived_sha256"]
    )
    region = new["regions"][0]
    assert region["review_required"] and region["text_hits"][0]["intersection"] == (
        20,
        15,
        56,
        29,
    )
    assert region["red_pixels"] > 0 and region["rescan"]["red_pixels"] == 0
    with (
        Image.open(left / old["derived"]) as a,
        Image.open(right / new["derived"]) as b,
        Image.open(source / "rescan.png") as tile,
    ):
        a.paste(tile, tuple(region["rect"]))
        assert ImageChops.difference(a, b).getbbox() is None


@pytest.mark.parametrize(
    "change,code",
    [
        (lambda a: a.update(file="../a.png"), "local_file_required"),
        (lambda a: a.update(sha256="1" * 64), "changed_file"),
        (lambda a: a.update(clockwise=45), "rotation"),
        (lambda a: a.update(order=2), "page_order"),
        (lambda a: a.update(text=[]), "stale_rescan"),
        (lambda a: a["seals"][0].update(rect=[19, 8, 55, 44]), "stale_rescan"),
        (lambda a: a["seals"][0].update(rect=[19, 8, 145, 44]), "outside_page"),
        (lambda a: a["seals"].append(a["seals"][0]), "overlapping_marks"),
        (
            lambda a: a["seals"][0]["rescan"].update(source_sha256="2" * 64),
            "stale_rescan",
        ),
        (lambda a: a["rows"][1].update(continuation=True), "disconnected_continuation"),
        (lambda a: a["rows"].append(a["rows"][0]), "ambiguous_header"),
    ],
)
def test_fails_closed(source, change, code):
    manifest = update(source, lambda raw: change(raw["pages"][1]), "replacement.json")
    out = source.parent / "derived"
    with pytest.raises(ValueError, match=code):
        review(manifest, out)
    assert not out.exists()


def test_ambiguous_amount(source):
    def second(raw):
        raw["pages"][0]["rows"][1]["cells"][1] = "0.00"

    manifest = update(source, second)
    with pytest.raises(ValueError, match="ambiguous_amount"):
        review(manifest, source.parent / "new")


def test_existing_directory_and_symlinks_rejected(source):
    manifest = source / "source.json"
    with pytest.raises(FileExistsError):
        review(manifest, source)
    assert manifest.exists()
    alias = source / "alias.png"
    alias.symlink_to(source / "a.png")
    update(source, lambda raw: raw["pages"][1].update(file=alias.name))
    with pytest.raises(ValueError, match="regular_file_required"):
        review(manifest, source.parent / "new")


def test_exif_and_pixel_budget(source):
    model = Batch.model_validate(json.loads((source / "source.json").read_text()))
    item = model.pages[0]
    photo = Image.new("RGB", (40, 80), "white")
    photo.putpixel((5, 4), (0, 0, 0))
    exif = photo.getexif()
    exif[274] = 6
    photo.save(source / item.file, exif=exif)
    item.sha256 = sha256((source / item.file).read_bytes()).hexdigest()
    upright, meta = picture(source, item, 0, MAX_PIXELS)
    assert meta["exif_orientation"] == 6 and upright.size == (80, 40)
    assert upright.getpixel((75, 5)) == (0, 0, 0)
    with pytest.raises(ValueError, match="pixel_budget"):
        picture(source, item, 0, 3199)


@pytest.mark.parametrize(
    "s,expected",
    [
        ("0", "零元整"),
        ("0.07", "零元柒分"),
        ("￥2.30", "贰元叁角整"),
        ("10.05", "壹拾元零伍分"),
        ("1,001", "壹仟零壹元整"),
        ("人民币 10,000.01", "壹万元零壹分"),
        ("100000001", "壹亿零壹元整"),
        ("100010001.02", "壹亿零壹万零壹元零贰分"),
        ("100100001", "壹亿零壹拾万零壹元整"),
        ("10010000", "壹仟零壹万元整"),
    ],
)
def test_uppercase(s, expected):
    assert uppercase(fen(s)) == expected


@pytest.mark.parametrize(
    "bad",
    ["1,23.00", "1.234", "01", "1e3", "-1", "12O.00", "12USD", "1000000000000", "1."],
)
def test_no_guess(bad):
    assert fen(bad) is None


@pytest.mark.parametrize(
    "s", ["2027/2/29", "2028.01-02", "2028.2.30", "0000-01-01", "2028年13月3日"]
)
def test_no_date_autocorrect(s):
    assert parse_day(s) is None


def test_valid_aliases_and_reversal():
    cells = ["A", "12.5", "人民币壹拾贰圆伍角", "2028年2月29日", "2028/02/28"]
    assert inspect(cells)["issues"] == ["reversed_interval"]


def test_unreadable_amount_blocks_sum(source):
    def bad(raw):
        raw["pages"][0]["rows"][2]["cells"][1] = "O.00"

    raw = Batch.model_validate(json.loads(update(source, bad).read_text()))
    data = merge(raw.pages[::-1], raw.declared_total)
    assert data["sum_fen"] is None and data["agrees"] is None
    assert "invalid_amount" in data["rows"][-1]["issues"]


def test_cli_isolated(source):
    path = Path(__file__).with_name("scan.py").resolve()
    result = subprocess.run(
        [
            sys.executable,
            "-E",
            "-B",
            str(path),
            "review",
            str(source / "source.json"),
            "--out",
            str(source.parent / "report"),
        ],
        cwd=source.parent,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["row_issues"] == 1
