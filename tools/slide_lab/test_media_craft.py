"""No raw text, paths, document IDs or pixel data in a shipped design prior."""

import io
import json

import pytest
from PIL import Image

from . import craft_profile, media_craft
from .test_material import glb, psd


def test_extraction_counts_failed_and_repeated_inputs_without_storing_payloads(
    tmp_path,
):
    slide = b'<svg viewBox="0 0 36 36"><g stroke-width="3" stroke-linejoin="round"><path d="M0 0L12 8"/></g><desc>PRIVATE-DATA</desc></svg>'
    buf = io.BytesIO()
    Image.new("RGBA", (96, 96), (110, 160, 225, 145)).save(buf, "PNG")
    manifest = []
    for i, (kind, raw) in enumerate(
        [
            ("svg", slide),
            ("svg", slide),
            ("svg", b"<svg><script/></svg>"),
            ("glb", glb()),
            ("psd", psd()),
            ("png", buf.getvalue()),
            ("blend", b"BLENDER-XX"),
            ("svg", b"<svg><path/></svg>"),
        ]
    ):
        f = tmp_path / f"PRIVATE-DATA{i}.{kind}"
        f.write_bytes(raw)
        manifest.append([str(f), len(raw), kind])
    symlink = tmp_path / "link.svg"
    symlink.symlink_to(f)
    manifest.append([str(symlink), len(raw), "svg"])
    out = media_craft.survey(manifest)
    assert out["unique"] == 5
    assert out["counts"]["svg"] == {"vector": 2, "repeat": 1, "unparsed": 2}
    assert out["features"]["vector"]["stroke_24"]["median"] == 2
    assert out["features"]["icon"]["coverage"]["median"] == pytest.approx(
        0.56863, abs=0.0001
    )
    assert out["features"]["layers"]["layers"]["mean"] == 1
    assert out["features"]["pbr"]["maps"]["mean"] == 1
    assert "PRIVATE-DATA" not in json.dumps(out)
    assert f.read_bytes() == raw


def test_weak_support_and_outliers_never_change_content_or_expand_geometry():
    slides = {
        "format": "af-technique-1",
        "groups": {"grid": {"decks": 9, "title_pt": 1000}},
    }
    cold = craft_profile.build(slides, {})
    profile = {
        "features": {
            "vector": {"stroke_24": {"median": 4, "n": 40}},
            "pbr": {"roughness": {"mean": 0.8, "n": 30}},
            "layers": {"opacity": {"mean": 0, "n": 300}},
        }
    }
    assert cold["heading"] == 25
    slides["groups"]["grid"]["decks"] = 1000
    new = craft_profile.build(slides, profile)
    assert new["heading"] == 28
    assert (
        new["stem"] == 3 and new["depth"] < cold["depth"] and new["rim"] < cold["rim"]
    )
    assert all(type(v) in (int, float) for v in new.values())
    with pytest.raises(ValueError, match="unexpected"):
        craft_profile.build({"format": "other"}, {})
