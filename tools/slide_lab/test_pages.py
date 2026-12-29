"""Synthetic page fixtures; no Office process, source documents or network needed."""

import json
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from .pages import _A, _C, _P, _R, _REL, extract


def _deck(path, bodies, *, target=None, mode="Internal", theme="", width=12192000):
    # Store slides in reverse physical order to catch ZIP-order readers.
    ids = "".join(f'<p:sldId r:id="r{n}"/>' for n in range(len(bodies)))
    rels = []
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as z:
        z.writestr(
            "ppt/presentation.xml",
            f'<p:presentation xmlns:p="{_P[1:-1]}" xmlns:r="{_R}">'
            f'<p:sldIdLst>{ids}</p:sldIdLst><p:sldSz cx="{width}" cy="6858000"/></p:presentation>',
        )
        for i in reversed(range(len(bodies))):
            name = f"slides/slide{len(bodies) - i}.xml"
            rels.append(
                f'<Relationship Id="r{i}" Type="{_R}/slide" TargetMode="{mode}" Target="{target or name}"/>'
            )
            z.writestr("ppt/" + name, bodies[i])
        z.writestr(
            "ppt/_rels/presentation.xml.rels",
            f'<Relationships xmlns="{_REL[1:-1]}">{"".join(rels)}</Relationships>',
        )
        if theme:
            z.writestr(
                "ppt/theme/theme1.xml",
                f'<a:theme xmlns:a="{_A[1:-1]}"><a:accent1><a:srgbClr val="{theme}"/></a:accent1></a:theme>',
            )
        z.writestr("ppt/notesSlides/notesSlide1.xml", b"private-notes")
        z.writestr("ppt/embeddings/file.bin", b"private-binary")
    return path


def _slide(body, show=1):
    return (
        f'<p:sld xmlns:p="{_P[1:-1]}" xmlns:a="{_A[1:-1]}" xmlns:c="{_C[1:-1]}" show="{show}">'
        f"<p:cSld><p:spTree>{body}</p:spTree></p:cSld></p:sld>"
    )


def _text(copy, pt=18, role="body", hidden=0):
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr hidden="{hidden}"/><p:nvPr><p:ph type="{role}"/></p:nvPr></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="1219200" y="685800"/><a:ext cx="6096000" cy="3429000"/></a:xfrm></p:spPr>'
        f'<p:txBody><a:p><a:r><a:rPr sz="{int(pt * 100)}"/><a:t>{copy}</a:t></a:r></a:p></p:txBody></p:sp>'
    )


def test_only_nonidentifying_features_and_visible_physical_pages(tmp_path):
    body = (
        _text("内部架构", 32, "title")
        + _text("内部流程", 18)
        + _text("请输入标题")
        + _text("Click to add title")
        + _text("secret", hidden=1)
        + _text("footer", role="ftr")
    )
    path = _deck(
        tmp_path / "private.pptx",
        [
            _slide(body),
            _slide(_text("secret"), "false"),
            _slide(_text("Process", 28, "title")),
        ],
        theme="158ccd",
    )
    raw = path.read_bytes()
    result = extract(path)
    assert [r["page"] for r in result] == [1, 3]
    assert result[0] == {
        "page": 1,
        "chars": 8,
        "blocks": 2,
        "pictures": 0,
        "shapes": 4,
        "charts": 0,
        "title_pt": 32.0,
        "body_pt": 18.0,
        "margin": 0.1,
        "ink": 0.25,
        "accent": "158CCD",
        "kind": "layers",
    }
    assert result[1]["kind"] == "journey"
    output = json.dumps(result, ensure_ascii=False)
    assert all(
        word not in output
        for word in ("private", "secret", "内部", "Process", "footer", ".pptx")
    )
    assert raw == path.read_bytes()


def test_object_bounds_group_and_no_double_count(tmp_path):
    group = (
        '<p:grpSp><p:grpSpPr><a:xfrm><a:off x="3048000" y="0"/><a:ext cx="6096000" cy="6858000"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="12192000" cy="6858000"/></a:xfrm></p:grpSpPr>'
        + _text("Example", 0, "title") * 2
        + "<p:pic/><p:graphicFrame><a:graphic><c:chart/></a:graphic></p:graphicFrame></p:grpSp>"
    )
    [page] = extract(_deck(tmp_path / "g.potx", [_slide(group)]))
    assert page["ink"] == 0.125 and page["margin"] == 0.3
    assert page["pictures"] == page["charts"] == 1
    assert page["title_pt"] == page["body_pt"] == 0
    assert page["kind"] == "evidence"


@pytest.mark.parametrize(
    ("title", "label"),
    [
        ("Architecture", "layers"),
        ("流程设计", "journey"),
        ("Comparison", "compare"),
        ("Before vs After", "compare"),
        ("复验", "evidence"),
        ("概览", "brief"),
        ("Demo", "cover"),
    ],
)
def test_normalized_fonts_and_labels(tmp_path, title, label):
    [r] = extract(
        _deck(
            tmp_path / "d.PPTX",
            [_slide(_text(title, 20, "title") + _text("Sample", 12))],
            width=6096000,
        )
    )
    assert r["title_pt"] == 40 and r["body_pt"] == 24
    assert r["kind"] == label


@pytest.mark.parametrize(
    ("target", "mode"),
    [
        ("https://example.invalid", "External"),
        ("slides/slide1.xml", "External"),
        ("../notesSlides/notesSlide1.xml", "Internal"),
    ],
)
def test_only_local_slide_parts(tmp_path, target, mode):
    d = _deck(tmp_path / "secret.pptx", [_slide("")], target=target, mode=mode)
    with pytest.raises(ValueError, match="^invalid_slide_deck$"):
        extract(d)


def test_limits_and_invalid_input_have_no_sensitive_output(tmp_path):
    d = tmp_path / "secret.pptx"
    with pytest.raises(ValueError, match="^invalid_slide_deck$"):
        extract(d)
    d.write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="^invalid_slide_deck$"):
        extract(d)
    for payload in [
        '<!DOCTYPE sld [<!ENTITY x "secret">]>' + _slide(_text("&x;")),
        _slide("<p:grpSp>" * 20 + "</p:grpSp>" * 20),
        _slide(_text("s" * 200000)),
    ]:
        with pytest.raises(ValueError, match="^invalid_slide_deck$"):
            extract(_deck(d, [payload]))
    f = tmp_path / "redirect.pptx"
    _deck(d, [_slide("")])
    f.symlink_to(d)
    with pytest.raises(ValueError, match="^invalid_slide_deck$"):
        extract(f)
