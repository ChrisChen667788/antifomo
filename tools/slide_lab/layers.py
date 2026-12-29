"""Build and verify an original layered search icon. No user assets are opened.

python -m tools.slide_lab.layers WORK DELIVERY --blender /path/to/Blender
Use a new work folder on the chosen disk. To reassemble from prior geometry
renders, omit --blender and supply a new delivery folder. Requires Blender
5.3, Pillow, NumPy and psd-tools[composite] 1.29.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from .catalog import digest, save
from .layers_preview import preview

FINISHES = ("sapphire", "porcelain")
LIGHTS = ("diffuse", "edge")
RIMS = ("satin", "polish")
GROUPS = ("01-Plinth", "02-Clause", "03-Search")


def _clean(image):
    """Keep unassociated alpha. Prevent hidden background RGB from bleeding into resize."""
    if (
        image.mode != "RGBA"
        or image.width != image.height
        or not 64 <= image.width <= 2048
    ):
        raise ValueError("invalid icon dimensions")
    alpha = image.getchannel("A")
    if alpha.getextrema()[0] != 0 or not alpha.getbbox():
        raise ValueError("missing transparency or empty layer")
    x, y, right, bottom = alpha.getbbox()
    if min(x, y, image.width - right, image.height - bottom) < 2:
        raise ValueError("clipped layer")
    out = image.copy()
    out.paste((0, 0, 0, 0), (0, 0, *out.size), alpha.point([255] + [0] * 255))
    return out


def _read(path, size):
    if path.is_symlink() or path.stat().st_size > 32 * 1024**2:
        raise ValueError("invalid icon source")
    with Image.open(path, formats=("PNG",)) as src:
        if src.size != (size, size) or getattr(src, "is_animated", False):
            raise ValueError("inconsistent layer dimensions")
        return _clean(src)


def _compose(layers):
    if tuple(layers) != GROUPS:
        raise ValueError("invalid layer order")
    out = Image.new("RGBA", layers[GROUPS[0]].size)
    for layer in layers.values():
        out = Image.alpha_composite(out, layer)
    return _clean(out)


def _difference(a, b):
    """Compare RGB composited over light and dark, ignoring hidden color outside alpha."""
    if a.size != b.size or a.mode != "RGBA" or b.mode != "RGBA":
        raise ValueError("incompatible composite")
    alpha = np.maximum(np.asarray(a.getchannel("A")), np.asarray(b.getchannel("A")))
    occupied = alpha > 0
    if not occupied.any():
        raise ValueError("empty composite")
    metrics = {}
    for tone in (0, 255):

        def matte(image, tone=tone):
            base = Image.new("RGBA", image.size, (tone, tone, tone, 255))
            return np.asarray(
                Image.alpha_composite(base, image).convert("RGB"), dtype=np.int16
            )

        delta = abs(matte(a) - matte(b))[occupied]
        metrics["light" if tone else "dark"] = {
            "mean": round(float(delta.mean()), 4),
            "peak": int(delta.max()),
            "fraction_over_24": round(float((delta.max(axis=1) > 24).mean()), 5),
        }
    return metrics


def _recover_glass(layers, full):
    """Denoise sampled glass transparency away from silhouette edges.

    The intact scene fits one global opacity factor only. Solving RGB per
    pixel would burn an imprint of the document into the removable lens.
    """
    base = Image.alpha_composite(layers[GROUPS[0]], layers[GROUPS[1]])
    lens = layers[GROUPS[2]]
    top = np.array(lens)
    alpha = lens.getchannel("A")
    mask = (
        (top[:, :, 3] > 0)
        & (top[:, :, 3] < 255)
        & (np.asarray(base.getchannel("A")) == 255)
        & (np.asarray(full.getchannel("A")) == 255)
        & (np.asarray(alpha.filter(ImageFilter.MinFilter(5))) > 0)
    )
    if not mask.any():
        return layers
    ground = np.asarray(base)[mask, :3].astype(np.float32)
    target = np.asarray(full)[mask, :3].astype(np.float32) - ground
    opacity = alpha.filter(ImageFilter.GaussianBlur(max(0.5, lens.width / 300)))
    smooth = np.asarray(opacity)[mask].astype(np.float32)
    color = lens.convert("RGB").filter(
        ImageFilter.GaussianBlur(max(0.6, lens.width / 460))
    )
    interior = mask & (np.asarray(alpha.filter(ImageFilter.MaxFilter(5))) < 255)
    top[interior, :3] = np.asarray(color)[interior]
    effect = (top[mask, :3] - ground) * smooth[:, None] / 255
    k = np.sum(effect * target) / max(1, np.sum(effect**2))
    top[mask, 3] = np.rint(smooth * np.clip(k, 0.8, 1.2)).clip(1, 254).astype(np.uint8)
    candidate = {**layers, GROUPS[2]: Image.fromarray(top)}
    if (
        _difference(_compose(candidate), full)["dark"]["mean"]
        > _difference(_compose(layers), full)["dark"]["mean"]
    ):
        return layers
    return candidate


def _write_psd(path, layers):
    from psd_tools import PSDImage
    from psd_tools.api.layers import PixelLayer

    expected = _compose(layers)
    psd = PSDImage.new("RGBA", expected.size)
    # An opaque background otherwise gets baked into the PSD preview on save.
    psd.background_color = None
    for name, layer in layers.items():
        PixelLayer.frompil(layer, psd, name=name)
    psd.save(path)
    readback = PSDImage.open(path)
    if tuple(layer.name for layer in readback) != GROUPS:
        raise ValueError("PSD layer order changed")
    for group, source in zip(readback, layers.values(), strict=True):
        if not group.visible or not np.array_equal(
            np.asarray(group.topil()), np.asarray(source)
        ):
            raise ValueError("PSD component changed")
    merged = _difference(expected, readback.topil())
    actual = _difference(expected, readback.composite(force=True))
    if any(m["peak"] > 4 for result in (merged, actual) for m in result.values()):
        raise ValueError("PSD round trip changed pixels")
    # Independently check all three visibility states, including the partial
    # alpha glass layer, without persisting test edits in the released file.
    for layer in readback:
        layer.visible = False
    for layer in readback:
        layer.visible = True
        isolated = readback.composite(force=True)
        drift = _difference(layers[layer.name], isolated)
        if any(m["peak"] > 4 for m in drift.values()):
            raise ValueError("PSD visibility mismatch")
        layer.visible = False
    return {
        "stored_preview": merged,
        "rebuilt": actual,
        "isolated_layers_verified": len(layers),
    }


def _package(folder, out, finish):
    if folder.is_symlink():
        raise ValueError("expected a local work directory")
    recipe = json.loads((folder / "render.json").read_text())
    if recipe["finish"] != finish or recipe["groups"] != list(GROUPS):
        raise ValueError("inconsistent source recipe")
    size = recipe["size"]
    if type(size) is not int or not 64 <= size <= 2048:
        raise ValueError("invalid size")
    blend = folder / (finish + ".blend")
    full = _read(folder / "full.png", size)
    layers = {name: _read(folder / (name + ".png"), size) for name in GROUPS}
    before = _difference(_compose(layers), full)
    layers = _recover_glass(layers, full)
    image = _compose(layers)
    scene = _difference(image, full)
    if any(
        v["mean"] > min(4, before[key]["mean"] + 0.01) or v["fraction_over_24"] > 0.03
        for key, v in scene.items()
    ):
        raise ValueError("separate render differs from intact scene")
    stem = out / finish
    image.save(stem.with_suffix(".png"))
    proof = _write_psd(stem.with_suffix(".psd"), layers)
    source_id = digest(blend)
    shutil.copyfile(blend, stem.with_suffix(".blend"))
    if digest(stem.with_suffix(".blend")) != source_id:
        raise ValueError("editable source changed")
    return {
        "recipe": recipe,
        "layers": proof,
        "before_glass_recovery": before,
        "scene_vs_layers": scene,
        "files": {p.name: digest(p) for p in out.glob(finish + ".*")},
    }


def _pair(lighting, rims):
    if lighting and rims:
        raise ValueError("vary one lighting or material axis at a time")
    return RIMS if rims else (LIGHTS if lighting else FINISHES)


def package(work, out, *, lighting=False, rims=False):
    finishes = _pair(lighting, rims)
    if out.exists() or out.is_symlink():
        raise ValueError("use a fresh delivery directory")
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp)
        results = {
            finish: _package(work / finish, folder, finish) for finish in finishes
        }
        if rims:
            a, b = (results[k]["recipe"] for k in RIMS)
            if (
                any(
                    a[k] != b[k]
                    for k in ("size", "samples", "material", "rig", "world", "blender")
                )
                or len(a["roughness_overrides"]) != 5
                or a["roughness_overrides"].keys() != b["roughness_overrides"].keys()
                or set(a["roughness_overrides"].values()) != {0.44}
                or set(b["roughness_overrides"].values()) != {0.14}
            ):
                raise ValueError("unmatched material comparison")
        preview(folder, finishes, GROUPS)
        save(folder / "verification.json", results)
        folder.rename(out)
    return results


def run_blender(executable, work, size, samples, *, lighting=False, rims=False):
    work.mkdir(mode=0o700, parents=True)
    scratch = work.resolve() / "tmp"
    scratch.mkdir(mode=0o700)
    env = {
        key: os.environ[key]
        for key in ("PATH", "LANG", "SYSTEMROOT")
        if key in os.environ
    }
    env.update(
        dict.fromkeys(
            ["HOME", "TMP", "TEMP", "TMPDIR", "BLENDER_USER_RESOURCES"], str(scratch)
        )
    )
    worker = Path(__file__).with_name("layers_blender.py").resolve()
    for finish in _pair(lighting, rims):
        subprocess.run(
            [
                str(executable.resolve()),
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "3",
                "--python",
                str(worker),
                "--",
                "--out",
                str(work.resolve() / finish),
                "--size",
                str(size),
                "--samples",
                str(samples),
                "--finish",
                finish,
            ],
            cwd=scratch,
            check=True,
            env=env,
            timeout=1800,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("delivery", type=Path)
    parser.add_argument("--blender", type=Path)
    parser.add_argument("--size", type=int, choices=(256, 512, 768, 1024), default=768)
    parser.add_argument("--samples", type=int, choices=(4, 8, 16, 32), default=16)
    parser.add_argument(
        "--lighting",
        action="store_true",
        help="Keep cobalt materials fixed and compare two lighting rigs",
    )
    parser.add_argument(
        "--rims", action="store_true", help="Compare bezel roughness under fixed lights"
    )
    args = parser.parse_args()
    _pair(args.lighting, args.rims)
    if args.blender:
        run_blender(
            args.blender,
            args.work,
            args.size,
            args.samples,
            lighting=args.lighting,
            rims=args.rims,
        )
    package(args.work, args.delivery, lighting=args.lighting, rims=args.rims)


if __name__ == "__main__":
    main()
