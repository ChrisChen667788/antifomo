"""No private material, external services or GUI needed."""

from __future__ import annotations

import json

import numpy as np
import pytest
from PIL import Image

from . import layers


def _plates():
    data = {}
    for i, name in enumerate(layers.GROUPS):
        x = Image.new("RGBA", (64, 64), (255, 255, 255, 0))
        x.paste(
            (50 * i, 65, 143, 132 if i == 2 else 255), (4 + i * 5, 5 + i * 4, 56, 55)
        )
        data[name] = layers._clean(x)
    return data


def test_transparent_hidden_color_and_order():
    data = _plates()
    result = layers._compose(data)
    assert result.getpixel((0, 0)) == (0, 0, 0, 0)
    assert result.getpixel((23, 32))[3] == 255
    with pytest.raises(ValueError):
        layers._compose(dict(reversed(list(data.items()))))


@pytest.mark.parametrize("kind", ["blank", "edge", "opaque", "rgb"])
def test_reject_bad_artwork(kind):
    x = Image.new("RGBA", (64, 64), (255, 255, 255, 255 if kind == "opaque" else 0))
    if kind == "edge":
        x.putpixel((63, 12), (0, 0, 0, 255))
    if kind == "rgb":
        x = x.convert("RGB")
    with pytest.raises(ValueError):
        layers._clean(x)


def test_denoising_preserves_glass_independence():
    plates = _plates()
    full = layers._compose(plates)
    lens = plates[layers.GROUPS[-1]].copy()
    # Alternate positive and negative stochastic alpha errors. A single
    # outlier is not the Cycles sampling pattern and blurring it can worsen MAE.
    for i in range(23, 38):
        for j in range(23, 38):
            lens.putpixel((i, j), (100, 65, 143, 132 + (52 if (i + j) % 2 else -52)))
    noisy = {**plates, layers.GROUPS[-1]: lens}
    repaired = layers._recover_glass(noisy, full)
    old = layers._difference(full, layers._compose(noisy))
    new = layers._difference(full, layers._compose(repaired))
    assert new["dark"]["mean"] < old["dark"]["mean"]
    assert tuple(repaired[layers.GROUPS[-1]].getpixel((27, 27))[:3]) == (100, 65, 143)
    assert np.array_equal(
        np.asarray(lens)[:, :, 3] == 0,
        np.asarray(repaired[layers.GROUPS[-1]])[:, :, 3] == 0,
    )


def test_psd_real_roundtrip_singles_and_merged(tmp_path):
    pytest.importorskip("psd_tools.composite")
    result = layers._write_psd(tmp_path / "probe.psd", _plates())
    assert result["isolated_layers_verified"] == 3
    assert result["rebuilt"]["light"]["peak"] <= 2
    assert result["stored_preview"]["dark"]["peak"] <= 2


def test_incomplete_input_never_publishes(tmp_path):
    work = tmp_path / "work"
    src = work / layers.FINISHES[0]
    src.mkdir(parents=True)
    (src / "render.json").write_text(json.dumps({"finish": "other", "groups": []}))
    out = tmp_path / "deliver"
    with pytest.raises(ValueError):
        layers.package(work, out)
    assert not out.exists()
    out.mkdir()
    with pytest.raises(ValueError):
        layers.package(work, out)


def test_worker_uses_only_isolated_factory_settings(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        layers.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw))
    )
    monkeypatch.setenv("SOME_PRIVATE_VARIABLE", "local")
    layers.run_blender(tmp_path / "Blender", tmp_path / "job", 768, 16)
    assert len(calls) == 2
    for cmd, kw in calls:
        assert cmd[1:4] == ["-b", "--factory-startup", "--disable-autoexec"]
        assert "SOME_PRIVATE_VARIABLE" not in kw["env"]
        assert kw["env"]["TMPDIR"] == str(kw["cwd"])
        assert kw["check"]


def test_portable_layer_comparison_contains_only_inline_rasters(tmp_path):
    pytest.importorskip("psd_tools.composite")
    for name in layers.FINISHES:
        layers._write_psd(tmp_path / (name + ".psd"), _plates())
    layers.preview(tmp_path, layers.FINISHES, layers.GROUPS)
    html = (tmp_path / "compare.html").read_text()
    assert html.count('src="data:image/png;base64,') == 6
    assert "64 × 64" in html
    assert "__CARDS__" not in html and "<script" not in html and "https:" not in html
    assert all(html.count(f'class="z{i}"') == 2 for i in range(3))
