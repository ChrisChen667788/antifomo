import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from pptx import Presentation
from pydantic import ValidationError

from . import field_director
from .blueprint_proof import _flatten
from .field_director import Preset, Story, direct, export


@pytest.fixture
def document(tmp_path):
    path = Path(__file__).resolve().parents[2] / "docs/slide-studio/field-story.json"
    story = Story.model_validate_json(path.read_bytes())
    for page in story.pages:
        pic = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        pic.paste("blue", (24, 24, 104, 104))
        pic.save(tmp_path / f"{page.metaphor}.png")
    return story


def test_caller_must_enable_preset_and_can_override(tmp_path, document):
    policy = Preset(layout=0, contrast=0, focus=1)
    _, rows = direct(document, tmp_path)
    assert [r["method"] for r in rows] == ["standard"] * 3
    assert [r["design"] for r in rows] == ["list", "list", "light"]
    data, rows = direct(document, tmp_path, policy)
    assert [r["design"] for r in rows] == ["feature", "list", "light"]
    assert not any(
        p.title in json.dumps(rows, ensure_ascii=False) for p in document.pages
    )
    for slide, page in zip(
        Presentation(BytesIO(data)).slides, document.pages, strict=True
    ):
        text = "".join(x.text for x in _flatten(slide.shapes) if x.has_text_frame)
        assert page.title in text and all(pt.detail in text for pt in page.points)
    doc = document.model_dump()
    doc["pages"][0]["override"] = 0
    _, rows = direct(Story.model_validate(doc), tmp_path, policy)
    assert rows[0]["design"] == "list" and rows[0]["method"] == "explicit"


@pytest.mark.parametrize("value", ["0", True, 2, -1])
def test_preset_has_no_implicit_truthiness(value):
    with pytest.raises(ValidationError):
        Preset(layout=value, contrast=0, focus=0)


def test_export_cannot_replace_or_publish_unproven_content(
    tmp_path, document, monkeypatch
):
    with pytest.raises(ValueError):
        export(document, tmp_path, tmp_path)

    def broken(*args, **kwargs):
        raise ValueError("blocked by proof")

    monkeypatch.setattr(field_director, "render", broken)
    with pytest.raises(ValueError, match="blocked by proof"):
        export(document, tmp_path, tmp_path / "fresh")
    assert not (tmp_path / "fresh").exists()
