"""Render synthetic regional samples without loading external documents or user profiles."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path

from enterprise_pagination import font_match
from forecast_io import ensure
from lingua_doc import make_doc


def check(folder, region, language):
    stem = folder / f"{region}-{language}"
    source = stem.with_suffix(".docx")
    pdf = stem.with_suffix(".pdf")
    head = {"zh": "交接复核", "de": "Prüfung", "en": "Scope review"}[language]
    rows = [f"{head} AF-{n:03d}" for n in range(1, 91)]
    blob, spec = make_doc(region, language, rows)
    with source.open("xb") as fp:
        fp.write(blob)
    font_dir = os.getenv("AF_REGION_FONT_DIR")
    if font_dir:
        # Use local template fonts only inside the temporary profile.
        private = folder / "lo/user/fonts"
        private.mkdir(parents=True)
        for name in ("Calibri.ttf", "msyh.ttc"):
            path = Path(font_dir) / name
            ensure(path.is_file() and not path.is_symlink())
            shutil.copyfile(path, private / name)
    subprocess.run(
        [
            "soffice",
            "-env:UserInstallation=" + (folder / "lo").as_uri(),
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(folder),
            str(source),
        ],
        check=True,
        capture_output=True,
        timeout=240,
    )

    def read(*cmd):
        return subprocess.check_output([*cmd, str(pdf)], timeout=60).decode()

    info = read("pdfinfo")
    size = re.search(r"Page size:\s+([\d.]+) x ([\d.]+) pts", info)
    ensure(
        size
        and all(
            abs(float(v) - e / 20) < 1
            for v, e in zip(size.groups(), spec["size_twips"], strict=True)
        )
    )
    font_table = read("pdffonts")
    fonts = [
        line.split()[0].split("+")[-1]
        for line in font_table.splitlines()[2:]
        if line.strip()
    ]
    text = subprocess.check_output(
        ["pdftotext", "-layout", str(pdf), "-"], timeout=60
    ).decode()
    pages = [s.strip() for s in text.split("\f") if s.strip()]
    ensure(len(pages) > 1)
    ensure(re.findall(r"AF-\d{3}", text) == [f"AF-{n:03d}" for n in range(1, 91)])
    ensure(all(p.splitlines()[-1].strip() == str(i) for i, p in enumerate(pages, 1)))
    flat = re.sub(r"\s+", "", text)
    ensure(
        all(
            re.sub(r"\s+", "", label + row) in flat
            for label, row in zip(spec["numbering"], rows, strict=True)
        )
    )
    return {
        "source_sha256": spec["digest"],
        "pdf_sha256": sha256(pdf.read_bytes()).hexdigest(),
        "pages": len(pages),
        "verified_rows": len(rows),
        "numbering": True,
        "page_field": True,
        "size_twips": spec["size_twips"],
        "program": "LibreOffice headless",
        "declared_font": spec["font"],
        "pdf_fonts": sorted(set(fonts)),
        "declared_font_found": not font_match(font_table, [spec["font"]]),
    }


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    root.mkdir(mode=0o700)
    result = {}
    for region, language in (("SG", "en"), ("US", "en"), ("GB", "de"), ("CN", "zh")):
        with tempfile.TemporaryDirectory(dir=root) as directory:
            result[region] = check(Path(directory), region, language)
        print(json.dumps({region: result[region]}, ensure_ascii=False), flush=True)
    (root / "receipt.json").write_text(json.dumps(result, indent=2) + "\n")
