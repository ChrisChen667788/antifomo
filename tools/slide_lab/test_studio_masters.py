"""Only invented brands and sample content; no user models or documents."""

import random
from collections import Counter
from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image
from pptx import Presentation

from . import studio_trial as trial
from .blueprint_proof import _flatten
from .catalog import save
from .field_deck_art import ICON_NAMES
from .panel_render import digest
from .studio_cases import cases
from .studio_masters import HOUSES, build, choose, create
from .studio_theme import project, sample


@pytest.mark.parametrize("name", HOUSES)
def test_real_native_inks_and_stable_copy(tmp_path, name):
    branding = pytest.importorskip("app.services.commercial_slides_brand")
    h = HOUSES[name]
    for key in ICON_NAMES:
        tile = Image.new("RGBA", (100, 100))
        tile.paste("blue", (10, 10, 90, 90))
        tile.save(tmp_path / f"{key}.png")
    rows = cases(name)
    copies = []
    for v in [0, 1]:
        native = build(name, rows, [v] * 6, tmp_path)
        b = branding.extract_brand(native)["brand"]
        assert (b["paper"], b["ink"], b["accent"]) == (h.background, h.ink, h.primary)
        assert {g["layer"] for g in b["graphics"]} == {"master", "layout"}
        assert len(b["themeColors"]) == 9
        book = Presentation(BytesIO(native))
        copies.append(
            [
                "".join(s.text for s in _flatten(p.shapes) if s.has_text_frame).replace(
                    " ", ""
                )
                for p in book.slides
            ]
        )
    assert copies[0] == copies[1] and len(copies[0]) == 6
    assert choose("contrast", h.background) == int(name == "tech")
    assert choose("contrast", h.background, override=1) == 1


def test_tone_and_balancing():
    with pytest.raises(ValueError):
        choose("contrast", "ABCDEF", override=True)
    with pytest.raises(ValueError):
        choose("unknown", "ABCDEF")
    plan = trial._plan(random.Random(0))
    assert len({(h, i) for h, i, _ in plan}) == 24
    assert set(Counter((h, v) for h, i, v in plan).values()) == {3}
    assert set(Counter((i, v) for h, i, v in plan).values()) == {2}


def test_sealed_ballot(tmp_path, monkeypatch):
    monkeypatch.setattr(trial, "_predict", lambda *a: "A")
    for h in HOUSES:
        for side in ("0", "1"):
            p = tmp_path / h / side
            p.mkdir(parents=True)
            for ext in ("pdf", "pptx"):
                (p / f"test.{ext}").write_bytes(b"demo")
            save(
                p / "proof.json",
                {
                    "passed": True,
                    "pages": [0] * 6,
                    "pdf_sha256": digest(b"demo"),
                    "pptx_sha256": digest(b"demo"),
                },
            )
            for i in range(1, 7):
                for prefix in ("model", "page"):
                    (p / f"{prefix}-{i}.png").write_text(h + side + str(i))
    batch = trial.seal(tmp_path, [1] * 17)
    session = trial.verify(tmp_path)
    html = (tmp_path / "blind/index.html").read_text()
    assert "weights" not in html and '"adaptive"' not in html

    def receipt(choice, rev=1):
        return {
            "format": trial.FORMAT,
            "batch": batch,
            "confirmed": True,
            "votes": [{"q": "Q001", "revision": rev, "choice": choice, "reasons": []}],
        }

    result = trial.score(session, [receipt("A"), receipt("tie", 2)])
    assert result["overall"]["n"] == 0 and result["unanswered"] == 23
    assert trial.score(session, [receipt("A")])["overall"]["baseline"] == 1
    with pytest.raises(ValueError):
        trial.score(session, [receipt("A"), receipt("B")])
    with pytest.raises(ValueError):
        trial.score(session, [{**receipt("A"), "batch": "bad"}])
    with pytest.raises(ValueError):
        trial.seal(tmp_path, [1] * 17)
    (tmp_path / "blind/assets/Q002-B.png").write_bytes(b"changed")
    with pytest.raises(ValueError):
        trial.verify(tmp_path)
    (tmp_path / "finance/0/test.pdf").write_bytes(b"changed")
    with pytest.raises(ValueError, match="office source"):
        trial.verify(tmp_path)


def test_pure_theme_only(tmp_path):
    pytest.importorskip("app.services.commercial_slides_brand")
    deck = create("industry")
    path = tmp_path / "source.pptx"
    deck.save(path)
    with ZipFile(path, "a") as z:
        z.writestr("ppt/media/unused.jpg", "PRIVATE-ASSET")
        z.writestr("ppt/slides/slide1.xml", "SECRET-DRAFT")
    for tone in ("light", "dark"):
        out = sample(project(path, tone=tone))
        with ZipFile(BytesIO(out)) as safe:
            for file in safe.namelist():
                assert b"PRIVATE-ASSET" not in safe.read(file)
                assert b"SECRET-DRAFT" not in safe.read(file)
    with pytest.raises(ValueError):
        project(path, tone="assume")
    with pytest.raises(ValueError):
        project(path, tone="dark", number=65)
    with ZipFile(path, "a") as z:
        z.writestr("PPT/THEME/theme1.xml", "duplicate")
    with pytest.raises(ValueError):
        project(path, tone="dark")
