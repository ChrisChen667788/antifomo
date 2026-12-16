"""Render the application's own Word export in a disposable profile and check Chinese ink."""

from __future__ import annotations

from math import ceil, floor
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from threading import BoundedSemaphore
from xml.etree import ElementTree

from PIL import Image

_conversions = BoundedSemaphore(2)
_cjk = re.compile(r"^[\u3400-\u9fff]{2,}$")


class PreviewUnavailable(RuntimeError):
    """An authorized user can retry or download the exact Word revision."""


def _run(*args: str) -> bytes:
    return subprocess.run(args, check=True, capture_output=True, timeout=45).stdout


def verify_pdf(pdf: Path, work: Path) -> dict:
    fonts = _run("pdffonts", str(pdf)).decode()
    # The three yes/no columns are embedded, subset and Unicode map.
    if not any(
        re.search(r"\s+yes\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
        and re.search(r"Noto.*(CJK|Hans|SC)|SourceHan|DroidSansFallback", line, re.I)
        for line in fonts.splitlines()
    ):
        raise PreviewUnavailable("missing_embedded_cjk_font")
    pages = ElementTree.fromstring(_run("pdftotext", "-bbox", str(pdf), "-")).findall(
        ".//{*}page"
    )
    if not pages:
        raise PreviewUnavailable("empty_document")
    count = 0
    for number, page in enumerate(pages, 1):
        words = [w for w in page.findall(".//{*}word") if _cjk.fullmatch(w.text or "")]
        if not words:
            continue  # e.g. a continuation page of IDs; the whole file still needs Chinese text
        prefix = work / f"ink-{number}"
        _run(
            "pdftoppm",
            "-f",
            str(number),
            "-l",
            str(number),
            "-singlefile",
            "-scale-to",
            "1200",
            "-gray",
            "-png",
            str(pdf),
            str(prefix),
        )
        with Image.open(prefix.with_suffix(".png")) as raster:
            gray = raster.convert("L")
            sx = gray.width / float(page.attrib["width"])
            sy = gray.height / float(page.attrib["height"])
            for word in words:
                box = (
                    floor(float(word.get("xMin")) * sx),
                    floor(float(word.get("yMin")) * sy),
                    ceil(float(word.get("xMax")) * sx),
                    ceil(float(word.get("yMax")) * sy),
                )
                pixels = gray.crop(box)
                if sum(pixels.histogram()[:185]) < max(
                    2, pixels.width * pixels.height * 0.012
                ):
                    raise PreviewUnavailable("missing_visible_chinese")
        count += len(words)
    if not count:
        raise PreviewUnavailable("missing_chinese_text")
    return {"pages": len(pages), "visible_chinese_word_boxes": count}


def _fonts() -> set[Path]:
    directory = os.environ.get("COMMERCIAL_PDF_FONT_DIR")
    if directory:
        return {
            p
            for p in Path(directory).iterdir()
            if p.suffix.lower() in {".otf", ".ttf", ".ttc"}
        }
    result = set()
    for family in ("Noto Sans S Chinese", "Noto Sans CJK SC", "Source Han Sans CN"):
        for style in ("Regular", "Bold"):
            match = (
                _run("fc-match", "-f", "%{family}|%{file}", f"{family}:style={style}")
                .decode()
                .split("|")
            )
            if len(match) == 2 and family.casefold() in match[0].casefold():
                result.add(Path(match[1]))
        if result:
            break
    return result


def render_pdf(docx: bytes) -> bytes:
    if not _conversions.acquire(blocking=False):
        raise PreviewUnavailable("preview_busy")
    try:
        with tempfile.TemporaryDirectory(prefix="commercial-word-") as tmp:
            work = Path(tmp)
            profile = work / "profile"
            fonts = profile / "user" / "fonts" / "truetype"
            fonts.mkdir(parents=True)
            paths = _fonts()
            if not paths:
                raise PreviewUnavailable("no_cjk_fonts")
            for path in paths:
                shutil.copyfile(path, fonts / path.name)
            word = work / "document.docx"
            word.write_bytes(docx)
            _run(
                "soffice",
                f"-env:UserInstallation={profile.as_uri()}",
                "--headless",
                "--convert-to",
                "pdf:writer_pdf_Export",
                "--outdir",
                str(work),
                str(word),
            )
            pdf = work / "document.pdf"
            verify_pdf(pdf, work)
            return pdf.read_bytes()
    except subprocess.TimeoutExpired as error:
        raise PreviewUnavailable("converter_timeout") from error
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        ElementTree.ParseError,
    ) as error:
        raise PreviewUnavailable("converter_unavailable") from error
    finally:
        _conversions.release()
