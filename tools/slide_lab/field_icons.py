"""Render the field set or just the two same-subject rim-light proofs.

Run as python -m tools.slide_lab.field_icons WORK DELIVERY --blender BLENDER
with separate new paths. No external 3D assets or user UI state are needed.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont

from .catalog import digest, save

SUBJECTS = {
    "vault": "证据档案库",
    "gate": "授权钥匙",
    "headset": "客服耳麦",
    "chip": "推理芯片",
}
RIMS = {"tight": 1.6, "broad": 5.2}
DARK = "#102442"
LIGHT = "#FFFFFF"
FONT = Path("/System/Library/Fonts/Hiragino Sans GB.ttc")
_LOCAL = re.compile(
    rb"(/Users/|/Volumes/|/home/|/private/|[a-z]:[\\/]+Users[\\/])", re.IGNORECASE
)


def run_worker(blender, work, job, *arguments):
    # Blender persists the file browser's home in otherwise clean .blend files.
    # A relative HOME keeps that path out of the exported source.
    cmd = [
        str(blender.resolve()),
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "3",
        "--python",
        str(Path(__file__).with_name("field_icons_blender.py").resolve()),
        "--",
        "--out",
        str(work / job),
        *map(str, arguments),
    ]
    with (work / (job + ".log")).open("xb") as log:
        subprocess.run(
            cmd,
            check=True,
            timeout=900,
            cwd=work,
            stdout=log,
            stderr=subprocess.STDOUT,
            env={
                "PATH": os.defpath,
                "HOME": ".",
                "TMPDIR": str(work),
                "PYTHONDONTWRITEBYTECODE": "1",
                "WECHAT_AGENT_AUTO_START": "false",
                "WECHAT_URL_SEARCH_ENABLED": "false",
            },
        )


def raster(path, size):
    """Preserve the native RGBA samples, never Blender's path / EXIF / text fields."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024**2:
        raise ValueError("invalid render")
    with Image.open(path, formats=("PNG",)) as im:
        if (
            im.mode != "RGBA"
            or im.is_animated
            or im.size != (size, size)
            or not 96 <= size <= 2048
        ):
            raise ValueError("invalid PNG dimensions or mode")
        alpha = im.getchannel("A")
        if alpha.getextrema() != (0, 255):
            raise ValueError("missing opaque subject or transparency")
        left, top, right, bottom = alpha.getbbox()
        if min(left, top, size - right, size - bottom) < 2:
            raise ValueError("clipped render")
        return Image.frombytes("RGBA", im.size, im.tobytes())


def source_bytes(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16 * 1024**2:
        raise ValueError("invalid source")
    data = path.read_bytes()
    raw = data
    if data.startswith(b"\x28\xb5\x2f\xfd"):
        import zstandard

        with zstandard.ZstdDecompressor().stream_reader(
            data, read_across_frames=True
        ) as stream:
            raw = stream.read(32 * 1024**2 + 1)
    if len(raw) > 32 * 1024**2 or not raw.startswith(b"BLENDER") or _LOCAL.search(raw):
        raise ValueError("unrecognized or nonportable Blender source")
    return data


def _metadata(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024**2:
        raise ValueError("invalid metadata file")
    payload = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(payload, dict) or _LOCAL.search(
        json.dumps(payload, allow_nan=False).encode()
    ):
        raise ValueError("invalid or nonportable metadata")
    return payload


def slot(image, background):
    """Report a local visibility cue, not a human recognition score."""
    thumb = image.resize((64, 64), Image.Resampling.LANCZOS)
    alpha = thumb.getchannel("A")
    core = np.asarray(alpha) >= 192
    edge = core & (np.asarray(alpha.filter(ImageFilter.MinFilter(5))) < 64)
    if not edge.any():
        raise ValueError("no visible edge at 64 px")
    board = Image.new("RGB", thumb.size, background)
    board.paste(thumb, mask=thumb)
    delta = np.abs(
        np.asarray(board, dtype=np.int16)[edge] - ImageColor.getrgb(background)
    )
    return {
        "core_px": int(core.sum()),
        "edge_px": int(edge.sum()),
        "edge_delta_median": float(np.median(delta.max(axis=1))),
    }


def edit_check(image, base, hidden):
    # Compare premultiplied channels so invisible RGB noise never counts.
    def rgb_a(x):
        return np.asarray(x.convert("RGBa"), dtype=np.int16)

    reference = rgb_a(image.resize(base.size, Image.Resampling.LANCZOS))
    delta = float(np.abs(reference - rgb_a(base)).mean())
    change = int((np.abs(rgb_a(base) - rgb_a(hidden)).max(axis=2) > 32).sum())
    if delta > 10 or change < 100:
        raise ValueError("source differs from delivery or component edit not visible")
    return {"mean_delta_160": round(delta, 3), "changed_px_over_32": change}


def study(work):
    proofs = {}
    reference = None
    for key, value in RIMS.items():
        recipe = _metadata(work / key / "recipe.json")
        [scene] = recipe["renders"]
        if (
            recipe["size"] != 480
            or scene["subject"] != "headset"
            or not math.isclose(
                scene["lights"]["Rim"].pop("size"), value, abs_tol=0.001
            )
        ):
            raise ValueError("incorrect study subject or rim size")
        if reference and recipe != reference:
            raise ValueError("study changed other recorded settings")
        reference = recipe
        proofs[key] = raster(work / key / "headset.png", recipe["size"])
    if proofs["tight"].tobytes() == proofs["broad"].tobytes():
        raise ValueError("duplicate study render")
    return proofs


def sheet(images, labels, font, study_mode=False):
    """Set the supplied renders at exact screen sizes. No simulated reflections."""
    canvas = Image.new("RGB", (1440, 786), LIGHT)
    draw = ImageDraw.Draw(canvas)

    def text(x, y, label, size, fill, anchor="lm"):
        draw.text(
            (x, y),
            label,
            fill=fill,
            font=ImageFont.truetype(str(font), size),
            anchor=anchor,
            stroke_width=int(size >= 29),
            stroke_fill=fill,
        )

    ink = "#132D4E"
    sub = "#4C6785"
    text(
        64,
        53,
        "同一副耳麦，两种轮廓光" if study_mode else "证据、授权、服务与推理",
        34,
        ink,
    )
    detail = (
        "固定机位、材质与灯光功率，仅改变背光灯面的直径。"
        if study_mode
        else "钴蓝亮面与缎面银边     /     透明 PNG 与可编辑 Blender 模型"
    )
    text(64, 105, detail, 21, sub)
    text(
        1376,
        53,
        "01    /    LIGHT" if study_mode else "02    /    OBJECTS",
        19,
        "#1454BA",
        "rm",
    )
    draw.line((64, 147, 1376, 147), fill="#D2DCE6", width=2)
    draw.rectangle((0, 585, 1440, 786), fill=DARK)
    text(64, 185, "原始造型", 18, sub)
    text(64, 527, "64 px", 18, sub)
    text(64, 653, "64 px", 18, "#CDDFEE")
    for i, (key, im) in enumerate(images.items()):
        cx = 156 + round((i + 0.5) * 1224 / len(images))
        text(cx, 185, labels[key], 23, ink, "mm")
        for y, size in ((343, 248), (527, 64), (653, 64)):
            scaled = im.resize((size, size), Image.Resampling.LANCZOS)
            x = cx - (110 if study_mode and size > 64 else 0)
            canvas.paste(scaled, (x - size // 2, y - size // 2), scaled)
        if study_mode:
            # Exactly the same region of each 480 px proof at 2x.
            crop = im.crop((267, 21, 363, 117)).resize(
                (192, 192), Image.Resampling.LANCZOS
            )
            canvas.paste(crop, (cx + 40, 229), crop)
            draw.rectangle((cx + 40, 229, cx + 232, 421), outline="#D2DCE6")
            text(cx + 136, 448, "头梁局部    2×", 16, sub, "mm")
    summary = (
        "采用宽灯面。头梁的亮带更宽，缩到 64 像素后两种背光差异较小。"
        if study_mode
        else "缩小后观察档案分隔页、钥匙孔与双齿、耳麦的银色麦杆和芯片引脚。"
    )
    text(64, 739, summary, 20, "#D8E7F8")
    return canvas


def package(work, destination, font, study_only=False):
    """Assemble a fresh, local render job. No input paths are copied to reports."""
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    proofs = study(work)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as stage:
        out = Path(stage) / "bundle"
        out.mkdir()
        sheet(
            proofs,
            {"tight": "窄灯面    /    1.6 m", "broad": "宽灯面    /    5.2 m"},
            font,
            True,
        ).save(out / "rim-study.png")
        if not study_only:
            release(work, out, font)
        out.rename(destination)


def release(work, out, font):
    root = work / "final"
    recipe = _metadata(root / "recipe.json")
    checks = _metadata(work / "verify" / "checks.json")
    reference = _metadata(work / "broad" / "recipe.json")
    if (
        recipe["materials"] != reference["materials"]
        or recipe["blender"] != reference["blender"]
    ):
        raise ValueError("study and final renderer or materials differ")
    records = {row["subject"]: row for row in recipe["renders"]}
    if (
        len(recipe["renders"]) != 4
        or records.keys() != SUBJECTS.keys()
        or records.keys() != checks.keys()
        or records["headset"] != reference["renders"][0]
    ):
        raise ValueError("incomplete icon set")
    images = {}
    changes = {}
    for name in SUBJECTS:
        row = records[name]
        audit = checks[name]
        if not (
            audit["parts"] == len(row["parts"])
            and audit["lights"] == 4
            and 0 < audit["hidden_parts"] < audit["parts"]
            and audit["bevels"] > 0
            and row["lights"] == records["headset"]["lights"]
            and audit["size"] == recipe["size"]
            and audit["samples"] == recipe["samples"]
            and audit["roughness"]["Silver"] == 0.44
            and audit["roughness"]["Cobalt"] == 0.23
            and math.isclose(row["lights"]["Rim"]["size"], RIMS["broad"], abs_tol=0.001)
        ):
            raise ValueError("source settings drift")
        image = images[name] = raster(root / (name + ".png"), recipe["size"])
        changes[name] = tuple(
            raster(work / "verify" / (name + "-" + state + ".png"), 160)
            for state in ("base", "hidden")
        )
        audit["edit"] = edit_check(image, *changes[name])
        audit["slot64"] = {bg: slot(image, bg) for bg in (LIGHT, DARK)}
        image.save(out / (name + ".png"))
        (out / (name + ".blend")).write_bytes(source_bytes(root / (name + ".blend")))
    sheet(images, SUBJECTS, font).save(out / "preview.png")
    proof = Image.new("RGB", (1200, 518), LIGHT)
    draw = ImageDraw.Draw(proof)
    draw.rectangle((0, 286, 1200, 518), fill="#EFF4FA")
    title = ImageFont.truetype(str(font), 26)
    label = ImageFont.truetype(str(font), 18)
    draw.text((42, 24), "Blender    /    隐藏部件前后", font=title, fill=DARK)
    draw.text((42, 98), "原始模型", font=label, fill=DARK)
    draw.text((42, 312), "隐藏部件", font=label, fill=DARK)
    for i, (name, parts) in enumerate(changes.items()):
        x = 299 + i * 248
        for y, img in zip((120, 339), parts, strict=True):
            proof.paste(img, (x - 80, y), img)
        for y, text in ((101, SUBJECTS[name]), (320, checks[name]["changed_group"])):
            draw.text((x, y), text, font=label, fill=DARK, anchor="mm")
    proof.save(out / "edit-proof.png")
    save(out / "recipe.json", recipe)
    hashes = {p.name: digest(p) for p in sorted(out.iterdir())}
    save(out / "verification.json", {"subjects": checks, "sha256": hashes})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work", type=Path)
    cli.add_argument("delivery", type=Path)
    cli.add_argument("--blender", type=Path, required=True)
    cli.add_argument("--font", type=Path, default=FONT)
    cli.add_argument("--study-only", action="store_true")
    cli.add_argument("--size", type=int, default=1024)
    cli.add_argument("--samples", type=int, default=28)
    args = cli.parse_args()
    work = args.work.resolve()
    if (
        args.work.is_symlink()
        or args.work.exists()
        or args.delivery.exists()
        or args.delivery.is_symlink()
        or not args.blender.is_file()
        or not args.font.is_file()
        or not 256 <= args.size <= 2048
        or not 8 <= args.samples <= 256
        or work == args.delivery.resolve()
        or work in args.delivery.resolve().parents
        or args.delivery.resolve() in work.parents
    ):
        cli.error(
            "Use two separate new paths, an installed Blender, a Chinese font, 256–2048 px and 8–256 samples"
        )
    work.mkdir(parents=True, exist_ok=False)
    for key, rim in RIMS.items():
        run_worker(
            args.blender,
            work,
            key,
            "--subjects",
            "headset",
            "--size",
            480,
            "--samples",
            14,
            "--rim",
            rim,
        )
    if not args.study_only:
        run_worker(
            args.blender,
            work,
            "final",
            "--size",
            args.size,
            "--samples",
            args.samples,
            "--source",
            "--subjects",
            *SUBJECTS,
            "--rim",
            RIMS["broad"],
        )
        run_worker(args.blender, work, "verify", "--verify", work / "final")
    package(work, args.delivery, args.font, args.study_only)


if __name__ == "__main__":
    main()
