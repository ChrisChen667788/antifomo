"""Create and re-open a static scoped OpenXML proof. Does not launch Office."""

from hashlib import sha256
from io import BytesIO
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"


def make_doc(region, language, rows):
    font = "Microsoft YaHei" if language == "zh" else "Calibri"
    w, h = (12240, 15840) if region == "US" else (11906, 16838)

    def label(n):
        return f"第 {n} 项" if region == "CN" else f"{region}-{n:02d}"

    def paragraph(t):
        return f'<w:p><w:r><w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="Microsoft YaHei"/></w:rPr><w:t xml:space="preserve">{escape(t)}</w:t></w:r></w:p>'

    heading = {"zh": "交接样张", "en": "Handover proof", "de": "Übergabeentwurf"}[
        language
    ]
    body = paragraph(heading) + "".join(
        paragraph(label(i) + "  " + text) for i, text in enumerate(rows, 1)
    )
    doc = f'<w:document xmlns:w="{W}" xmlns:r="{R}"><w:body>{body}<w:sectPr><w:footerReference w:type="default" r:id="rId1"/><w:pgSz w:w="{w}" w:h="{h}"/><w:pgNumType w:start="1"/></w:sectPr></w:body></w:document>'
    footer = f'<w:ftr xmlns:w="{W}"><w:p><w:fldSimple w:instr="PAGE"><w:r><w:t>1</w:t></w:r></w:fldSimple></w:p></w:ftr>'
    files = {
        "[Content_Types].xml": """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/></Types>""",
        "_rels/.rels": f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{R}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": doc,
        "word/footer1.xml": footer,
        "word/_rels/document.xml.rels": f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{R}/footer" Target="footer1.xml"/></Relationships>',
    }
    out = BytesIO()
    with ZipFile(out, "w") as bundle:
        for name, xml in files.items():
            bundle.writestr(ZipInfo(name), xml.encode(), compress_type=ZIP_DEFLATED)
    blob = out.getvalue()
    with ZipFile(BytesIO(blob)) as arc:
        roots = {name: ET.fromstring(arc.read(name)) for name in files}
    main = roots["word/document.xml"]
    ns = {"w": W}
    if not (
        roots["word/footer1.xml"].find(".//w:fldSimple", ns).get("{" + W + "}instr")
        == "PAGE"
        and [t.text for t in main.findall(".//w:t", ns)]
        == [heading, *[label(i) + "  " + t for i, t in enumerate(rows, 1)]]
        and all(
            t.get("{" + W + "}ascii") == font for t in main.findall(".//w:rFonts", ns)
        )
    ):
        raise ValueError("failed_roundtrip")
    return blob, {
        "digest": sha256(blob).hexdigest(),
        "font": font,
        "size_twips": [w, h],
        "page_field": True,
        "numbering": [label(i) for i in range(1, len(rows) + 1)],
        "rendered": False,
    }
