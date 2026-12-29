"""Small synthetic OOXML fixtures only. Do not open local presentations."""

import json
from hashlib import sha256
from zipfile import ZipFile

import pytest

from .field_source import extract, main, paragraphs


def _shape(content, flags="", props=""):
    return (
        f"<p:sp><p:nvSpPr><p:cNvPr {flags}/><p:nvPr>{props}</p:nvPr></p:nvSpPr>"
        f"<p:txBody><a:p>{content}</a:p></p:txBody></p:sp>"
    )


def _run(text):
    return f"<a:r><a:t>{text}</a:t></a:r>"


def _fixture(tmp_path, *, visible=True, title="", title_content=None):
    path = tmp_path / "synthetic.pptx"
    parts = [
        _shape(_run("甲")),
        _shape(title_content or _run("合成标题"), props=title),
        _shape(_run("隐去示例"), 'hidden="true"'),
        (
            '<p:grpSp><p:nvGrpSpPr><p:cNvPr hidden="1"/></p:nvGrpSpPr>'
            "<p:grpSp>" + _shape(_run("子组文字")) + "</p:grpSp></p:grpSp>"
        ),
        _shape(_run("限额 10") + "<a:br/>" + _run("20 天")),
        _shape('<a:fld type="datetime"><a:t>下月生效</a:t></a:fld>'),
        _shape(_run("占位示例"), props='<p:ph type="sldNum"/>'),
        _shape(_run("原句") + _run("续写")),
        _shape(_run("  条款 ２  ")),
        _shape(_run("内容丙")),
        _shape(_run("HTTP://example.invalid")),
        _shape(_run("０１０－１２３４－５６７８")),
        _shape(_run("演示＠本地")),
        _shape(_run("断行&#10;文字")),
        _shape(_run("内文" * 56)),
    ]
    with ZipFile(path, "w") as z:
        z.writestr(
            "ppt/presentation.xml",
            (
                '<presentation xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sldIdLst><sldId r:id="rId4"/></sldIdLst></presentation>'
            ),
        )
        z.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<Relationships><Relationship Id="rId4" Target="slides/slide7.xml"/></Relationships>',
        )
        z.writestr(
            "ppt/slides/slide7.xml",
            f'<p:sld xmlns:p="urn:p" xmlns:a="urn:a" show="{int(visible)}">'
            "<p:cSld><p:spTree>" + "".join(parts) + "</p:spTree></p:cSld></p:sld>",
        )
    return path


def _spec(path):
    return [
        {
            "path": path,
            "project": "P01",
            "sha256": sha256(path.read_bytes()).hexdigest(),
            "pages": [
                {
                    "page": 1,
                    "role": "presales",
                    "axis": "layout",
                    "title": 0,
                    "items": [[6], [7], [8]],
                }
            ],
        }
    ]


def test_same_indices_and_wording_with_unselected_unsafe_paragraphs(tmp_path):
    path = _fixture(tmp_path)
    with ZipFile(path) as archive:
        assert paragraphs(archive, 1) == [
            "合成标题",
            *([None] * 5),
            "原句续写",
            "条款 ２",
            "内容丙",
            *([None] * 5),
        ]
    spec = _spec(path)
    [row] = extract(spec)
    assert row["title"] == "合成标题"
    assert row["items"] == [("原句续写",), ("条款 ２",), ("内容丙",)]
    assert row["source"] == spec[0]["sha256"]


@pytest.mark.parametrize("idx", [1, 2, 3, 4, 5, 9, 10, 11, 12, 13])
def test_no_hidden_or_joined_text_in_errors_or_selection(tmp_path, idx):
    path = _fixture(tmp_path)
    spec = _spec(path)
    spec[0]["pages"][0]["items"][0] = [idx, 6]
    with pytest.raises(
        ValueError, match=f"^review blocked paragraph locally: P01 page 1 index {idx}$"
    ):
        extract(spec)


def test_pin_approval_before_using_indices(tmp_path):
    path = _fixture(tmp_path)
    spec = _spec(path)
    del spec[0]["sha256"]
    with pytest.raises(ValueError, match="sha256"):
        extract(spec)
    spec = _spec(path)
    with ZipFile(path, "a") as archive:
        archive.writestr("comment.xml", "<changed/>")
    with pytest.raises(ValueError, match="sha256 mismatch"):
        extract(spec)


def test_preview_is_explicit_and_blocked_text_stays_private(tmp_path, capsys):
    path = _fixture(tmp_path)
    args = [str(path)]
    main(args)
    assert json.loads(capsys.readouterr().out) == {"sha256": _spec(path)[0]["sha256"]}
    main([*args, "--page", "1"])
    out = json.loads(capsys.readouterr().out)
    assert all("text" not in row for row in out["paragraphs"])
    assert [r["reason"] for r in out["paragraphs"][:6]] == [
        None,
        "hidden",
        "hidden",
        "break",
        "field",
        "placeholder",
    ]
    main([*args, "--page", "1", "--show-local-text"])
    out = json.loads(capsys.readouterr().out)
    assert [
        (row["index"], row["text"]) for row in out["paragraphs"] if "text" in row
    ] == [(0, "合成标题"), (6, "原句续写"), (7, "条款 ２"), (8, "内容丙")]
    with pytest.raises(SystemExit):
        main([*args, "--show-local-text"])
    assert not capsys.readouterr().out


def test_explicit_preview_cannot_show_hidden_slide(tmp_path, capsys):
    path = _fixture(tmp_path, visible=False)
    with pytest.raises(SystemExit):
        main([str(path), "--page", "1", "--show-local-text"])
    captured = capsys.readouterr()
    assert not captured.out and "合成标题" not in captured.err


@pytest.mark.parametrize(
    "type_", ["title", "ctrTitle", "subTitle", "body", "obj", None]
)
def test_static_text_in_normal_placeholders_is_eligible(tmp_path, type_):
    tag = f'<p:ph type="{type_}"/>' if type_ else "<p:ph/>"
    path = _fixture(tmp_path, title=tag)
    assert extract(_spec(path))[0]["title"] == "合成标题"


@pytest.mark.parametrize(
    "tag,content",
    [
        ('<p:ph type="dt"/>', None),
        ('<p:ph type="ftr"/>', None),
        ('<p:ph type="sldNum"/>', None),
        ('<p:ph type="body" hasCustomPrompt="1"/>', None),
        ('<p:ph type="title"/>', '<a:fld type="datetime"><a:t>发布日期</a:t></a:fld>'),
        ('<p:ph type="body"/>', _run("段落一") + "<a:br/>" + _run("段落二")),
    ],
)
def test_placeholder_cannot_override_fields_or_prompt(tmp_path, tag, content):
    path = _fixture(tmp_path, title=tag, title_content=content)
    with pytest.raises(ValueError, match="blocked paragraph"):
        extract(_spec(path))
