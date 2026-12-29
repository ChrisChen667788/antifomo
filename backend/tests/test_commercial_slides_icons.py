"""Optional single-image review never requires model weights in CI."""

from __future__ import annotations

import base64
from io import BytesIO

import pytest
from PIL import Image
from test_r5_commercial_journey import sample_opportunity, team  # noqa: F401

from app.services import commercial_slides_icons as icons


def picture(fmt="PNG", width=128):
    image = Image.new("RGB", (width, 128), "white")
    data = BytesIO()
    image.save(data, format=fmt)
    return (
        f"data:image/{fmt.lower()};base64," + base64.b64encode(data.getvalue()).decode()
    )


class Model:
    def inspect(self, png, *, text):
        with Image.open(BytesIO(png)) as image:
            assert image.format == "PNG" and not image.info
        assert text == "客服接听"
        return {
            "status": "conflict",
            "observed": "gate",
            "intent": {"label": "headset", "margin": 0.1},
            "issues": ["text_icon_mismatch"],
            "private": "discard",
        }


def test_off_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("AF_SLIDES_ICON_DINO", raising=False)
    assert not icons.configuration()
    with pytest.raises(icons.Unavailable):
        icons.review("", picture())
    monkeypatch.setenv("AF_SLIDES_ICON_DINO", str(tmp_path))
    monkeypatch.setenv("AF_SLIDES_ICON_GALLERY", str(tmp_path))
    assert not icons.configuration()
    (tmp_path / "model.safetensors").write_bytes(b"not a model")
    with pytest.raises(icons.Unavailable):
        icons._local(tmp_path, tmp_path, None)


@pytest.mark.parametrize("format_name", ["PNG", "JPEG"])
def test_decode_review_and_busy(monkeypatch, format_name):
    monkeypatch.setattr(icons, "configuration", lambda: ("m", "i", None))
    monkeypatch.setattr(icons, "_local", lambda *_: Model())
    with icons._guard, pytest.raises(icons.Busy):
        icons.review("客服接听", picture())
    assert icons.review("小图", picture(width=16))["issues"] == ["low_resolution"]
    with pytest.raises(ValueError):
        icons.review("无效", "data:image/png;base64,!!!!")
    assert icons.review("客服接听", picture(format_name)) == {
        "status": "conflict",
        "observed": "gate",
        "intent": "headset",
        "issues": ["text_icon_mismatch"],
    }


def test_project_boundary_and_sanitized_error(team, monkeypatch):  # noqa: F811
    call, _ = team
    _, proj = sample_opportunity(team)
    base = f"/api/commercial/opportunities/{proj['id']}/review-lab/slides"
    path = base + "/icon-review"
    body = {"title": "客服接听", "revision": proj["revision"], "image": picture()}
    monkeypatch.setattr(icons, "configuration", lambda: None)
    assert "icon_review" not in call("editor", "GET", base).json()
    assert call("editor", "POST", path, body).status_code == 503
    monkeypatch.setattr(icons, "configuration", lambda: ("m", "i", None))
    assert call("editor", "GET", base).json()["icon_review"]
    monkeypatch.setattr(icons, "_local", lambda *_: Model())
    assert call("external", "POST", path, body).status_code in (403, 404)
    assert (
        call(
            "editor", "POST", path, {**body, "revision": proj["revision"] + 1}
        ).status_code
        == 409
    )
    for extra in ({"image": "invalid"}, {"title": "\x00"}, {"notes": "PRIVATE"}):
        response = call("editor", "POST", path, {**body, **extra})
        assert response.status_code == 422
        assert "PRIVATE" not in response.text and body["title"] not in response.text
    response = call("editor", "POST", path, body)
    assert response.is_success and response.json()["status"] == "conflict"
    assert "no-store" in response.headers["Cache-Control"]
    with icons._guard:
        assert call("editor", "POST", path, body).status_code == 429

    def error(*_):
        raise OSError("local-secret")

    monkeypatch.setattr(icons, "_local", error)
    response = call("editor", "POST", path, body)
    assert response.status_code == 503 and "local-secret" not in response.text
