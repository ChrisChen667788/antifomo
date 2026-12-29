"""Generate a reproducible bilingual long tender fixture. Never accept an input document."""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from hashlib import sha256
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from forecast_io import ensure
from lingua_doc import R, W, make_doc


def sample(chapters=120):
    ensure(isinstance(chapters, int) and 1 <= chapters <= 300)
    rows = 30
    index_pages = (chapters + rows - 1) // rows

    def line(text, style="Normal", new=False):
        page = "<w:pageBreakBefore/>" if new else ""
        outline = '<w:outlineLvl w:val="0"/>' if style == "Heading1" else ""
        size = 32 if style == "Heading1" else 20
        height = {"Normal": 365, "Heading1": 860, "BodyText": 576}[style]
        return (
            f'<w:p><w:pPr><w:pStyle w:val="{style}"/>{page}'
            f'<w:spacing w:after="0" w:before="0" w:line="{height}" w:lineRule="exact"/>{outline}</w:pPr>'
            '<w:r><w:rPr><w:rFonts w:ascii="Microsoft YaHei" w:hAnsi="Microsoft YaHei" w:eastAsia="Microsoft YaHei"/>'
            f'<w:sz w:val="{size}"/></w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
        )

    headings = [f"第{i:03d}章  服务范围与验收条件" for i in range(1, chapters + 1)]
    document = []
    for n, title in enumerate(headings):
        if n % rows == 0:
            document.append(line("模拟标书  /  章节目录", new=n > 0))
        document.append(
            line(f"{title}.............................{index_pages + n + 1}")
        )
    clauses = (
        "复核原始需求与适用范围",
        "确认交接责任与交付边界",
        "异常时提交待补材料清单",
        "双方复验后才能关闭服务单",
    )
    for n, title in enumerate(headings, 1):
        document.append(line(title, "Heading1", True))
        for j in range(1, 17):
            document.append(
                line(
                    f"B{n:03d}-{j:02d}   {clauses[(j - 1) % 4]}   REF-{n:03d}-{j:02d}",
                    "BodyText",
                )
            )
    core, _ = make_doc("CN", "zh", [])
    with ZipFile(io.BytesIO(core)) as archive:
        parts = {f: archive.read(f).decode() for f in archive.namelist()}
    xml = parts["word/document.xml"]
    parts["word/document.xml"] = (
        xml.split("<w:body>")[0]
        + "<w:body>"
        + "".join(document)
        + xml[xml.index("<w:sectPr>") :]
    )
    parts["word/styles.xml"] = (
        f'<w:styles xmlns:w="{W}">'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
        '<w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="BodyText"><w:name w:val="Body Text"/><w:basedOn w:val="Normal"/></w:style></w:styles>'
    )
    key = "word/_rels/document.xml.rels"
    parts[key] = parts[key].replace(
        "</Relationships>",
        f'<Relationship Id="rId2" Type="{R}/styles" Target="styles.xml"/></Relationships>',
    )
    key = "[Content_Types].xml"
    parts[key] = parts[key].replace(
        "</Types>",
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>',
    )
    out = io.BytesIO()
    with ZipFile(out, "w") as z:
        for key, text in parts.items():
            z.writestr(ZipInfo(key), text.encode(), compress_type=ZIP_DEFLATED)
    return out.getvalue()


def render(root):
    root.mkdir(mode=0o700)
    doc = root / "fixture.docx"
    doc.write_bytes(sample())
    pdf = root / "fixture.pdf"
    with tempfile.TemporaryDirectory(dir=root) as temp:
        profile = Path(temp) / "office"
        private = profile / "user/fonts"
        private.mkdir(parents=True)
        for font in ("Calibri.ttf", "msyh.ttc"):
            src = Path(os.environ["AF_REGION_FONT_DIR"]) / font
            ensure(src.is_file() and not src.is_symlink())
            shutil.copyfile(src, private / font)
        args = ["soffice", "-env:UserInstallation=" + profile.as_uri(), "--headless"]
        version = (
            subprocess.check_output([*args, "--version"], timeout=180).decode().strip()
        )
        subprocess.run(
            [*args, "--convert-to", "pdf", "--outdir", str(root), str(doc)],
            check=True,
            capture_output=True,
            timeout=420,
        )
        ensure(pdf.is_file())
    result = {
        "synthetic": True,
        "application": version,
        "version": re.search(r"\d+\.\d+[^\s]*", version).group(),
        "source": sha256(doc.read_bytes()).hexdigest(),
        "proof": sha256(pdf.read_bytes()).hexdigest(),
    }
    (root / "render.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    render(Path(sys.argv[1]).resolve())
