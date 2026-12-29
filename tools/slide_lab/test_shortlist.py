"""Private preview integrity, tested on synthetic data only."""

import io

import pytest
from PIL import Image

from .curate import _review_queue
from .shortlist import write_review


def test_offline_review_is_inert_and_unknown_pictures_explicit(tmp_path):
    key = ("a" * 64, 10)
    queue = _review_queue(
        [{"id": key[0], "page": 10, "kind": "brief", "bin": 1}], None
    )[0]
    out = tmp_path / "votes.html"
    with pytest.raises(ValueError):
        write_review(queue, {key: ("/private/test.pptx", None)}, out)
    with pytest.raises(ValueError):
        write_review({**queue, "batch": "changed"}, {key: ("test.pptx", None)}, out)
    assert write_review(queue, {key: ("raw<svg>.pptx", None)}, out) == 0
    html = out.read_text()
    assert "<svg>" not in html and "未能生成可靠预览" in html
    assert "default-src 'none'" in html and "__PRIVATE_REVIEW__" not in html
    assert "fetch(" not in html and "localStorage" not in html
    with pytest.raises(ValueError):
        write_review(queue, {key: ("x.pptx", None)}, out)


def test_local_preview_embeds_only_rendered_jpeg(tmp_path):
    key = ("b" * 64, 3)
    queue = _review_queue(
        [{"id": key[0], "page": 3, "kind": "layers", "bin": 1}], None
    )[0]
    out = tmp_path / "page.html"
    pic = Image.new("RGB", (50, 25))
    stream = io.BytesIO()
    pic.save(stream, format="PNG")
    with pytest.raises(ValueError):
        write_review(queue, {key: ("test.pptx", stream.getvalue())}, out)
    stream = io.BytesIO()
    pic.save(stream, format="JPEG")
    assert write_review(queue, {key: ("test.pptx", stream.getvalue())}, out) == 1
    assert "data:image/jpeg;base64," in out.read_text()
