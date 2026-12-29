"""Non-client tests for disjoint trials and per-source, native export."""

import random
from io import BytesIO

import pytest
from PIL import Image
from pptx import Presentation

from . import field_trial as trial
from .blueprint import _new_deck
from .blueprint_proof import _flatten
from .catalog import save
from .field_layout import _block, lines, manuscript
from .field_selection import _groups, _slide_id, _visual
from .field_source import AXES, ROLES
from .panel import FORMAT as SYNTHETIC


def _row(i):
    return {
        "project": f"P{i:02d}",
        "role": list(ROLES)[i % 2],
        "page": i + 1,
        "axis": AXES[i % 3],
        "mark": "gate",
        "source": f"proof{i}",
        "body": f"private{i}",
        "title": "交付前确认三项依据",
        "items": [
            ("权限", "只有得到授权的岗位才能读取当前记录。"),
            ("范围", "不承诺尚未核实的条件。"),
            ("证据", "附上有效版本。"),
        ],
    }


def _fixture(path, color, d=160):
    pic = Image.new("RGBA", (d, d), (255, 255, 255, 0))
    pic.paste(color, (15, 20, d - 15, d - 20))
    pic.save(path)
    return path


@pytest.mark.parametrize("axis", AXES)
def test_native_content_equivalence(tmp_path, axis):
    _fixture(tmp_path / "gate.png", "blue")
    row = {**_row(1), "axis": axis}
    text = []
    for v in [0, 1]:
        deck = Presentation(BytesIO(manuscript([row], v, tmp_path)))
        slide = deck.slides[0]
        text.append(
            "".join(sh.text for sh in _flatten(slide.shapes) if sh.has_text_frame)
        )
        assert row["title"] in text[-1]
        assert all(s in text[-1] for group in row["items"] for s in group)
        assert len(_slide_id(slide)[1]) == 1
    assert text[0] == text[1]


def test_long_token_retries_smaller_sizes():
    deck = _new_deck("复核")
    shapes = deck.slides.add_slide(deck.slide_layouts[6]).shapes
    _block(shapes, 0, 260, 268, 120, [("CustomerPortalServiceModule", False)], 20)
    assert shapes[0].text == "CustomerPortalServiceModule"
    assert shapes[0].text_frame.paragraphs[0].runs[0].font.size.pt < 20
    t = "当前 SLA 仅覆盖工作日，周末需要单独核实。"
    parts = lines(t, 160, 16)
    assert "".join(parts) == t and not any(p.startswith(("。", "，")) for p in parts)
    with pytest.raises(ValueError):
        _block(shapes, 0, 200, 150, 60, [("x" * 90, False)], 20)


def test_display_balance():
    rows = [_row(i) for i in range(24)]
    order = trial._order(rows, random.Random(115))
    assert sorted(idx for idx, _ in order) == list(range(24))
    for role in ROLES:
        for axis in AXES:
            assert sorted(
                k
                for i, k in order
                if rows[i]["axis"] == axis and rows[i]["role"] == role
            ) == [0, 0, 1, 1]


def _session():
    return {
        "batch": "test",
        "rows": [
            {
                **_row(i),
                "index": i,
                "q": f"Q{i + 1:03d}",
                "left": i % 2,
                "pick": "A" if i != 2 else "tie",
            }
            for i in range(6)
        ],
    }


def _receipt(*choices, revision=1):
    return {
        "batch": "test",
        "format": trial.FORMAT,
        "confirmed": True,
        "votes": [
            {"q": f"Q{i + 1:03d}", "choice": c, "revision": revision, "reasons": []}
            for i, c in enumerate(choices)
        ],
    }


def test_revoked_votes_and_position_do_not_change_training():
    s = _session()
    vote = _receipt("A", "B", "B", "skip", "tie")
    new = _receipt("withdraw", revision=2)
    report = trial.score(s, trial.merge(s, [new, vote, vote]))
    assert report["unanswered"] == 1 and report["training_updates"] == 0
    assert report["overall"]["hits"] == 0 and report["overall"]["decisive"] == 2
    assert (
        report["overall"]["standard"] == 1 and report["overall"]["model_abstained"] == 1
    )
    assert report["overall"]["macro"] == 0
    with pytest.raises(ValueError):
        trial.merge(s, [vote, _receipt("B")])
    assert trial.score(s, _receipt("skip"))["overall"]["macro"] is None


@pytest.mark.parametrize(
    "kw",
    [{"format": SYNTHETIC}, {"batch": "other"}, {"confirmed": False}, {"votes": []}],
)
def test_mixed_receipts_denied(kw):
    with pytest.raises(ValueError):
        trial.merge(_session(), [{**_receipt("A"), **kw}])


def test_comparison_is_out_of_sample_and_masked():
    s = _session()
    policy = {"layout": 0, "contrast": 0, "focus": 1}
    row = _row(7)
    prior = trial.compare(s, [row], policy)
    for k in ("source", "project", "body"):
        with pytest.raises(ValueError):
            trial.compare(s, [{**row, k: s["rows"][0][k]}], policy)
    assert (
        trial.score({**s, "comparison": prior}, _receipt("A", "B", "B"))["overall"][
            "policy_hits"
        ]
        == 3
    )
    assert "policy_hits" not in trial.score(s, _receipt("A"))["overall"]
    doc = trial._screen(s["rows"], s["batch"])
    assert "af-field-v1" in doc and "虚构" not in doc and "内部评审" in doc
    assert not any(
        x in doc
        for x in (
            "proof0",
            "private0",
            "P00",
            '"left":',
            '"pick":',
            s["rows"][0]["title"],
        )
    )


def test_tampering_and_duplicate_images(tmp_path):
    store = tmp_path / "trial"
    store.mkdir()
    model = {"weights": [1.0] * 17}
    save(store / "frozen.json", model)
    places = []
    for i, col in enumerate(["blue", "green"]):
        d = store / str(i)
        d.mkdir()
        places.append([_fixture(d / "model-1.png", col)])
    trial._seal(store, [_row(0)], model, places, places, rng=random.Random(0))
    assert trial.verify(store)["rows"][0]["index"] == 0
    save(store / "frozen.json", {"weights": [0] * 17})
    with pytest.raises(ValueError, match="checkpoint"):
        trial.verify(store)
    save(store / "frozen.json", model)
    _fixture(store / "blind/assets/Q001-B.png", "black")
    with pytest.raises(ValueError, match="proof mismatch"):
        trial.verify(store)
    with pytest.raises(ValueError, match="duplicate"):
        trial._seal(
            tmp_path / "other",
            [_row(0)],
            places,
            [places[0], places[0]],
            places,
            rng=random.Random(1),
        )


def test_source_isolation_and_exact_artwork(tmp_path):
    s = _session()
    rows = [_row(i) for i in range(6)]
    rows[1]["project"] = s["rows"][1]["project"] = rows[0]["project"]
    batches = _groups(s["rows"], _receipt("A", "B", "skip", "tie", "withdraw"), rows)
    assert len(batches) == 2
    rows[1]["page"] = 99
    with pytest.raises(ValueError):
        _groups(s["rows"], _receipt("A"), rows)
    _fixture(tmp_path / "gate.png", "blue")
    slide = Presentation(BytesIO(manuscript(rows[:1], 0, tmp_path))).slides[0]
    a = (tmp_path / "gate.png").read_bytes()
    b = _fixture(tmp_path / "other.png", "red").read_bytes()
    assert not _visual(a, a, slide)
    with pytest.raises(ValueError):
        _visual(a, b, slide)
