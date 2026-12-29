"""Local fixtures for the aggregate-only technique learner."""

import json
from zipfile import ZipFile

import pytest

from .techniques import main, mine, read_line, summarize
from .test_pages import _deck, _slide, _text


def _line(path):
    return json.dumps([str(path), path.stat().st_size, path.suffix[1:].lower()])


def test_hidden_notes_and_media_not_leaked_or_double_counted(tmp_path):
    text = _text("private title", 32, "title") + _text("private paragraph", 16)
    text = text.replace(
        "<a:p>", '<a:p><a:pPr><a:lnSpc><a:spcPct val="125000"/></a:lnSpc></a:pPr>'
    )
    shown = _slide(text + _text("hidden private title", 50, "title", 1))
    hidden = _slide("<p:graphicFrame><a:tbl/></p:graphicFrame>", 0)
    a = _deck(tmp_path / "private.PPTX", [shown, hidden])
    b = _deck(tmp_path / "private.potx", [shown, hidden])
    with ZipFile(b, "a") as z:
        z.writestr("ppt/media/private.png", b"changed media")
    rows, counts = mine([_line(a), _line(b)])
    assert counts == {"accepted": 1, "duplicate_structure": 1}
    assert rows[0]["medians"]["global"]["title_pt"] == 32
    assert rows[0]["medians"]["global"]["body_pt"] == 16
    assert rows[0]["medians"]["global"]["title_ratio"] == 2
    assert rows[0]["medians"]["global"]["line_space"] == 1.25
    profile, report = summarize(rows, counts)
    assert profile["groups"]["data"]["pages"] == 0
    assert report["hidden_pages_excluded"] == 1
    assert report["pages_with"]["line_spacing"] == 1
    assert "private" not in json.dumps([rows, profile, report])
    assert str(tmp_path) not in json.dumps([rows, profile, report])


def test_group_transform_grid_and_track_gutter(tmp_path):
    def box(x):
        return (
            _text("eight characters here")
            .replace('x="1219200"', f'x="{x}"')
            .replace('cx="6096000"', 'cx="2000000"')
        )

    grp = (
        "<p:grpSp><p:nvGrpSpPr/><p:grpSpPr><a:xfrm>"
        '<a:off x="508000" y="0"/><a:ext cx="10160000" cy="6858000"/>'
        '<a:chOff x="400000" y="0"/><a:chExt cx="5080000" cy="6858000"/>'
        "</a:xfrm></p:grpSpPr>" + box(400000) + box(2527000) + "</p:grpSp>"
    )
    p = _deck(tmp_path / "deck.ppsx", [_slide(grp)])
    state, r = read_line(_line(p), set())
    assert state == "accepted" and r["flags"]["group"] == 1
    assert r["flags"]["matched_columns"] == 1
    metrics = r["medians"]["grid"]
    assert metrics["margin_pt"] == 40
    assert metrics["gutter_pt"] == 20
    assert metrics["anchor_share"] == 1
    assert 0.60 < metrics["whitespace"] < 0.75


def test_native_elements_and_category_priority(tmp_path):
    diagram = '<p:cxnSp><p:nvCxnSpPr><a:stCxn/></p:nvCxnSpPr><p:spPr><a:custGeom/><a:ln><a:headEnd type="triangle"/></a:ln></p:spPr></p:cxnSp>'
    data = "<p:graphicFrame><a:graphic><c:chart/></a:graphic></p:graphicFrame>"
    pic = '<p:pic><p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="6096000" cy="6858000"/></a:xfrm></p:spPr><a:alpha val="70000"/><a:srcRect r="20"/></p:pic>'
    slides = [
        _slide(pic),
        _slide(pic + diagram),
        _slide(pic + diagram + data).replace(
            "</p:sld>", "<p:transition/><p:timing/></p:sld>"
        ),
    ]
    a = _deck(tmp_path / "deck.pptx", slides)
    with ZipFile(a, "a") as z:
        z.writestr("ppt/slideMasters/slideMaster1.xml", b"never opened")
        z.writestr("ppt/slides/slide44.xml", b"undeclared")
    state, r = read_line(_line(a), set())
    assert state == "accepted"
    assert r["parts"]["masters"] == 1
    assert r["kinds"] == {"global": 3, "hero": 1, "diagram": 1, "data": 1}
    assert all(r["flags"][k] == 3 for k in ["crop", "alpha", "picture"])
    assert all(
        r["flags"][k] == 2
        for k in ["connector", "arrow", "anchored", "custom_geometry"]
    )
    assert all(r["flags"][k] == 1 for k in ["timing", "transition", "chart"])


@pytest.mark.parametrize(
    "issue",
    ["external", "traversal", "doctype", "overcompression", "malformed", "hidden"],
)
def test_ignores_unsafe_or_unusable_packages(tmp_path, issue):
    opts = {}
    slide = _slide("", 0 if issue == "hidden" else 1)
    if issue == "traversal":
        opts["target"] = "../slides/slide1.xml"
    elif issue == "external":
        opts["mode"] = "External"
    elif issue == "doctype":
        slide = '<!DOCTYPE test [<!ENTITY data "private">]>' + slide
    elif issue == "overcompression":
        slide = _slide(" " * 240000)
    elif issue == "malformed":
        slide = slide[:-5]
    a = _deck(tmp_path / "broken.pptx", [slide], **opts)
    assert read_line(_line(a), set()) == ("unreadable_or_unsupported", None)


def test_equal_deck_weight_and_fallback():
    def row(v, pages):
        return {
            "flags": {},
            "parts": {},
            "hidden": 0,
            "kinds": {"global": pages},
            "medians": {"global": {"title_pt": v, "margin_pt": 1}},
        }

    small = [row(33, 1) for _ in range(7)]
    profile, report = summarize(small, {"accepted": 7})
    assert report["metrics"]["global"]["title_pt"]["fallback"]
    assert profile["groups"]["global"]["title_pt"] == 30
    profile, report = summarize([*small, row(70, 1000)], {"accepted": 8})
    assert profile["groups"]["global"]["title_pt"] == 33
    assert profile["groups"]["global"]["margin_pt"] == 30
    assert report["metrics"]["global"]["margin_pt"]["median"] == 1
    assert report["metrics"]["global"]["body_pt"]["support"] == 0


def test_cli_rejects_symlinks_changed_sizes_and_overwrite(tmp_path):
    p = _deck(tmp_path / "ok.pptx", [_slide("")])
    source = tmp_path / "source.jsonl"
    link = tmp_path / "alias.pptx"
    link.symlink_to(p)
    source.write_text(
        "\n".join([_line(p), _line(link), json.dumps([str(p), 100, "pptx"]), "invalid"])
    )
    out = tmp_path / "aggregate"
    args = ["--inventory", str(source), "--out", str(out), "--jobs", "2"]
    main(args)
    report = json.loads((out / "report.json").read_text())
    assert report["counts"] == {
        "accepted": 1,
        "changed": 1,
        "path": 1,
        "unreadable_or_unsupported": 1,
    }
    with pytest.raises(SystemExit):
        main(args)


def test_replication_never_fits_held_out_block():
    rows = [
        {
            "kinds": {"global": 1},
            "parts": {},
            "hidden": 0,
            "flags": {},
            "medians": {"global": {"title_pt": (26, 26, 30, 36, 36)[i // 8]}},
        }
        for i in range(40)
    ]
    _, report = summarize(rows, {"accepted": 40})
    metric = report["metrics"]["global"]["title_pt"]
    assert metric["five_fold"] == {"decks": 40, "median_fit_mae": 6.2, "prior_mae": 4.0}
    assert "five_fold" not in report["metrics"]["global"]["body_pt"]


@pytest.mark.parametrize("name", ["slide", "alternate_4-5"])
def test_unnumbered_native_slide_name(tmp_path, name):
    p = _deck(
        tmp_path / "package.pptx",
        [_slide(_text("Title", 28))],
        target=f"slides/{name}.xml",
    )
    with ZipFile(p, "a") as z:
        z.writestr(f"ppt/slides/{name}.xml", _slide(_text("Title", 28)))
    assert read_line(_line(p), set())[0] == "accepted"
