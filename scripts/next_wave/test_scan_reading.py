import json
from hashlib import sha256

import pytest
from PIL import Image
from scan import example, review
from scan_reading import candidates, distance


@pytest.fixture
def batch(tmp_path):
    input_dir = tmp_path / "source"
    example(input_dir)
    return input_dir / "source.json"


def run(batch, modify=lambda p: None):
    data = json.loads(batch.read_text())
    modify(data["pages"][0])
    batch.write_text(json.dumps(data))
    return review(batch, batch.parent.parent / "review")


def test_read_columns_votes_and_quality(batch):
    result = run(batch)
    view = result["pages"][1]["layout"]
    assert [(b["block"], b["column"]) for b in view["reading"]] == [(2, 1), (1, 2)]
    assert view["source_text"] == "B-01\nC-12"
    assert [b["raw"] for b in view["margin_notes"]] == ["note"]
    assert "B-O1" in [c["candidate"] for c in view["reading"][0]["candidates"]]
    assert view["reading"][0]["raw"] == "B-01"
    stats = result["assessment"]
    assert stats["quality"][0]["cer"] is None
    stratum = stats["quality"][1]
    assert stratum["noise"] == "<5" and stratum["dpi"] == "300+"
    assert stratum["cer"] == 1 / 8 and stratum["errors"] == 1
    assert stats["pairs"] == stats["disagreements"] == 1 and stats["agreement"] == 0
    assert len(stats["needs_third"]) == 1 and stats["needs_third"][0]["block"] == 2


def test_resolved_still_remembers_original_disagreement(batch):
    def modify(p):
        votes = p["blocks"][1]["votes"]
        votes.append(dict(votes[1], reviewer="C"))

    result = run(batch, modify)
    stats = result["assessment"]
    entry = result["pages"][1]["layout"]["reading"][0]
    assert entry["decision"] == "adjudicated" and entry["choice"] == "reject"
    assert [v["choice"] for v in entry["votes"]] == ["accept", "reject", "reject"]
    assert not stats["needs_third"] and stats["disagreements"] == 1


def test_agreed_and_conflicted_pairs(batch):
    def modify(p):
        p["blocks"][1]["votes"][1]["choice"] = "accept"

    stats = run(batch, modify)["assessment"]
    assert stats["agreement"] == 1 and stats["needs_third"] == []


@pytest.mark.parametrize(
    "transform,code",
    [
        (lambda p: p["blocks"][1].update(raw="B-02"), "stale_vote"),
        (lambda p: p["blocks"][1].update(kind="note"), "stale_vote"),
        (
            lambda p: p["blocks"][1]["votes"][1].update(reviewer="Ａ"),
            "duplicate_reviewer",
        ),
        (
            lambda p: p["blocks"][1]["votes"][1].update(reviewer="a"),
            "duplicate_reviewer",
        ),
        (lambda p: p.update(gutter=150), "gutter_outside"),
        (lambda p: p["blocks"][0].update(rect=[43, 42, 84, 58]), "ambiguous_column"),
        (lambda p: p.update(background={"rect": [1, 1, 3, 3]}), "small_noise_sample"),
        (lambda p: p["blocks"].append(p["blocks"][0]), "duplicate_block"),
    ],
)
def test_boundaries(batch, transform, code):
    with pytest.raises(ValueError, match=code):
        run(batch, transform)


def test_reject_unnecessary_tie_breaker(batch):
    def unnecessary(p):
        votes = p["blocks"][1]["votes"]
        votes[1]["choice"] = votes[0]["choice"]
        votes.append(dict(votes[0], choice="reject", reviewer="C"))

    with pytest.raises(ValueError, match="unnecessary_adjudication"):
        run(batch, unnecessary)


def test_standalone_reading_view_escapes_values(batch):
    def adversarial(p):
        p["blocks"][0]["raw"] = "<script>alert('a')</script>"

    run(batch, adversarial)
    html = (batch.parent.parent / "review" / "review.html").read_text()
    assert "&lt;script&gt;" in html and "<script>" not in html
    assert "page-001-review.png" in html and "page-002-review.png" in html
    assert "待第三人裁定" in html and "手写批注" in html


def test_noise_and_missing_reference_not_counted_as_success(batch):
    def noisy(p):
        image = Image.new("RGB", (96, 144), "white")
        for x in range(82, 92, 2):
            for y in range(102, 112):
                image.putpixel((x, y), (0, 0, 0))
        target = batch.parent / p["file"]
        image.save(target)
        p.update(sha256=sha256(target.read_bytes()).hexdigest(), dpi=120)
        p["blocks"][1].update(votes=[])
        p["blocks"][0].pop("truth")

    group = run(batch, noisy)["assessment"]["quality"][1]
    assert group["noise"] == "15+" and group["dpi"] == "<200"
    assert group["cer"] == 1 / 4 and group["unlabelled"] == 1


def test_ambiguous_identifier_keeps_index():
    versions = candidates("中０-1")
    assert {v["candidate"] for v in versions} == {"中0-1", "中O-1", "中０-I", "中０-l"}
    assert {v["offset"] for v in versions} == {1, 3}


@pytest.mark.parametrize(
    "text,truth,expected",
    [("中A", "中", 1), ("", "中A", 2), ("分包甲", "分包乙", 1), ("123", "1", 2)],
)
def test_cer_counts_unicode_and_insertions(text, truth, expected):
    assert distance(text, truth) == expected
