"""Offline checks for the icon export path. Do not require Blender or a display."""

from __future__ import annotations

import json
import sys

import pytest
from PIL import Image, PngImagePlugin

from . import field_icons as icons


def _model(size=160, color="#305AC6"):
    im = Image.new("RGBA", (size, size))
    im.paste(color, (size // 4, size // 4, 3 * size // 4, 3 * size // 4))
    return im


def test_export_retains_exact_rgba_without_path_metadata(tmp_path):
    info = PngImagePlugin.PngInfo()
    info.add_text("File", "/Volumes/EXAMPLE/work/test.blend")
    path = tmp_path / "icon.png"
    original = _model()
    original.save(path, pnginfo=info)
    result = icons.raster(path, 160)
    assert result.tobytes() == original.tobytes()
    assert not result.info


@pytest.mark.parametrize("kind", ["blank", "opaque", "clipped", "mode", "size", "link"])
def test_reject_unusable_render(tmp_path, kind):
    image = _model()
    if kind in ("blank", "opaque"):
        image.putalpha(0 if kind == "blank" else 255)
    elif kind == "clipped":
        image.putpixel((0, 20), (255, 255, 255, 255))
    elif kind == "mode":
        image = image.convert("RGB")
    path = tmp_path / "icon.png"
    image.save(path)
    if kind == "link":
        path = tmp_path / "linked.png"
        path.symlink_to(tmp_path / "icon.png")
    with pytest.raises(ValueError):
        icons.raster(path, 128 if kind == "size" else 160)


def test_measure_independently_on_matched_and_contrasting_backgrounds():
    white = _model(color="#FFFFFF")
    matched = icons.slot(white, icons.LIGHT)
    contrasting = icons.slot(white, icons.DARK)
    assert matched["edge_px"] == contrasting["edge_px"] > 0
    assert matched["edge_delta_median"] == 0
    assert contrasting["edge_delta_median"] > 180


def test_native_edit_must_change_visible_pixels_and_match_source():
    base = _model()
    after = base.copy()
    after.paste((0, 0, 0, 0), (60, 61, 80, 81))
    check = icons.edit_check(base, base, after)
    assert check == {"mean_delta_160": 0, "changed_px_over_32": 400}
    invisible = base.copy()
    invisible.paste((255, 0, 45, 0), (0, 0, 20, 20))
    with pytest.raises(ValueError):
        icons.edit_check(base, base, invisible)
    with pytest.raises(ValueError):
        icons.edit_check(_model(color="#FFFFFF"), base, after)


@pytest.mark.parametrize(
    "marker", [b"/Users/example/", b"/Volumes/EXAMPLE/", b"C:\\Users\\example\\"]
)
def test_private_paths_rejected_inside_source_and_receipt(tmp_path, marker):
    path = tmp_path / "source.blend"
    path.write_bytes(b"BLENDER" + marker)
    with pytest.raises(ValueError, match="nonportable"):
        icons.source_bytes(path)
    path = tmp_path / "recipe.json"
    path.write_text(json.dumps({"name": marker.decode()}))
    with pytest.raises(ValueError, match="nonportable"):
        icons._metadata(path)


def test_compressed_source_checks_all_frames_without_rewriting(tmp_path):
    zstandard = pytest.importorskip("zstandard")
    compress = zstandard.ZstdCompressor().compress
    path = tmp_path / "source.blend"
    valid = compress(b"BLENDER") + compress(b"//icon-edit.png")
    path.write_bytes(valid)
    assert icons.source_bytes(path) == valid
    path.write_bytes(valid + compress(b"/home/example/example.blend"))
    with pytest.raises(ValueError, match="nonportable"):
        icons.source_bytes(path)


def _study(tmp_path):
    for key, value in icons.RIMS.items():
        folder = tmp_path / key
        folder.mkdir()
        _model(480, color="#3366DD" if key == "tight" else "#3377CC").save(
            folder / "headset.png"
        )
        (folder / "recipe.json").write_text(
            json.dumps(
                {
                    "size": 480,
                    "renders": [
                        {
                            "subject": "headset",
                            "lights": {"Rim": {"size": value, "watts": 740}},
                        }
                    ],
                }
            )
        )


@pytest.mark.parametrize(
    "defect", ["duplicate", "wrong_subject", "extra_variable", "wrong_size"]
)
def test_study_compares_same_subject_one_light_variable(tmp_path, defect):
    _study(tmp_path)
    assert tuple(icons.study(tmp_path)) == ("tight", "broad")
    path = tmp_path / "broad" / "recipe.json"
    meta = json.loads(path.read_text())
    record = meta["renders"][0]
    if defect == "duplicate":
        (path.parent / "headset.png").write_bytes(
            (tmp_path / "tight" / "headset.png").read_bytes()
        )
    elif defect == "wrong_subject":
        record["subject"] = "chip"
    elif defect == "wrong_size":
        record["lights"]["Rim"]["size"] = 1.6
    else:
        record["lights"]["Rim"]["watts"] = 320
    path.write_text(json.dumps(meta))
    out = tmp_path / "delivery"
    with pytest.raises(ValueError):
        icons.package(tmp_path, out, icons.FONT)
    assert not out.exists()


def test_worker_uses_new_private_environment_and_explicit_paths(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setenv("EXAMPLE_PRIVATE_FLAG", "value")
    monkeypatch.setattr(
        icons.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw))
    )
    icons.run_worker(tmp_path / "Blender", tmp_path, "final", "--size", 256)
    [(cmd, opts)] = calls
    assert cmd[1:4] == ["-b", "--factory-startup", "--disable-autoexec"]
    assert cmd[-2:] == ["--size", "256"]
    assert opts["check"] and opts["cwd"] == tmp_path
    assert opts["env"]["HOME"] == "."
    assert opts["env"]["TMPDIR"] == str(tmp_path)
    assert "EXAMPLE_PRIVATE_FLAG" not in opts["env"]


@pytest.mark.parametrize("case", ["reuse", "same", "nested", "inverse"])
def test_output_conflicts_detected_before_render(tmp_path, monkeypatch, case):
    tool = tmp_path / "fixture"
    tool.touch()
    work, out = tmp_path / "work", tmp_path / "out"
    if case == "same":
        out = work
    if case == "reuse":
        out.mkdir()
    if case == "nested":
        out = work / "sub"
    if case == "inverse":
        work = out / "sub"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "field_icons",
            str(work),
            str(out),
            "--blender",
            str(tool),
            "--font",
            str(tool),
        ],
    )
    monkeypatch.setattr(
        icons, "run_worker", lambda *args: pytest.fail("unexpected render")
    )
    with pytest.raises(SystemExit) as err:
        icons.main()
    assert err.value.code == 2
    assert not work.exists()
