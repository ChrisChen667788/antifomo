"""Proof only freshly authored local examples using a private Office profile."""

from __future__ import annotations

import re
import shutil
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from .blueprint_proof import _inspect
from .catalog import save


def _profile(folder: Path, fonts: Path | None):
    profile = folder / "profile"
    if fonts is None:
        return profile
    dest = profile / "user" / "fonts"
    dest.mkdir(parents=True)
    # Point only the disposable profile at an explicitly supplied font directory.
    # No font installation, copying of font files, or change to desktop settings.
    for name in ("msyh.ttc", "msyhbd.ttc"):
        src = fonts / name
        if not src.is_file() or src.is_symlink():
            raise ValueError("微软雅黑字体目录须同时含 msyh.ttc 与 msyhbd.ttc")
        (dest / name).symlink_to(src.resolve())
    return profile


def _overview(frames, out):
    w, h, gap = 752, 423, 16
    cols = 1 if len(frames) in (1, 3) else 2
    rows = (len(frames) + cols - 1) // cols
    sheet = Image.new(
        "RGB", (cols * (w + gap) + gap, rows * (h + gap) + gap), "#D8E0EB"
    )
    for i, path in enumerate(frames):
        with Image.open(path, formats=["PNG"]) as img:
            thumb = img.resize((w, h), Image.Resampling.LANCZOS)
            sheet.paste(
                thumb, (gap + (i % cols) * (w + gap), gap + (i // cols) * (h + gap))
            )
    sheet.save(out / "overview.png")


def _font_names(proof, folder, deadline):
    binary = shutil.which("pdffonts")
    if not binary:
        return None
    with (folder / "fonts.txt").open("wb") as fp:
        proof._run([binary, "blueprint.pdf"], folder, deadline, output=fp)
    lines = (folder / "fonts.txt").read_text().splitlines()[2:]
    return sorted({line.split()[0].split("+")[-1] for line in lines if line.strip()})


def render(payload: bytes, out: Path, *, stem="field-deck", fonts: Path | None = None):
    """Use the existing geometry, line, overlap and contrast checks for every slide."""
    from app.services import commercial_slides_proof as proof

    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", stem):
        raise ValueError("无效的输出文件名")
    tools = proof._tools()
    deadline = time.monotonic() + 85
    with TemporaryDirectory(dir=out, prefix="office-") as tmp:
        folder = Path(tmp).resolve()
        profile = _profile(folder, fonts)
        (folder / "blueprint.pptx").write_bytes(payload)
        proof._run(
            [
                tools.office,
                "-env:UserInstallation=" + profile.as_uri(),
                "--headless",
                "--norestore",
                "--nodefault",
                "--nofirststartwizard",
                "--convert-to",
                "pdf",
                "--outdir",
                str(folder),
                "blueprint.pptx",
            ],
            folder,
            deadline,
        )
        proof._run(
            [tools.bitmap, "-scale-to", "1920", "-png", "blueprint.pdf", "page"],
            folder,
            deadline,
        )
        report = _inspect(payload, folder, deadline)
        report["pdf_fonts"] = names = _font_names(proof, folder, deadline)
        if fonts is not None and names is not None:
            report["font_match"] = bool(names) and all(
                name.startswith("MicrosoftYaHei") for name in names
            )
            report["passed"] &= report["font_match"]
        frames = sorted(folder.glob("page-*.png"))
        _overview(frames, out)
        (folder / "blueprint.pdf").rename(out / f"{stem}.pdf")
        for path in frames:
            path.rename(out / path.name)
        save(out / "proof.json", report)
        if not report["passed"]:
            raise ValueError("渲染核对有异常，请查看输出目录下的 proof.json 和对应页")
    return report
