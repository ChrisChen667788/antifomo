"""Studio deck -> Office -> editor, including strict chart workbook scope."""

from copy import deepcopy
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from pydantic import ValidationError

from app.api.commercial_slides import Deck
from app.services import commercial_slides_master as master
from app.services import commercial_slides_planner as planner
from app.services import commercial_slides_pptx as io
from app.services import commercial_slides_provider as provider
from app.services import commercial_slides_remote as remote


def example():
    return {
        "title": "交付演练",
        "warnings": [],
        "theme": "midnight",
        "slides": [
            {
                "title": "怎么复核？",
                "layout": "evidence",
                "body": [
                    "核对一次",
                    "上报｜材料不全就退回",
                    "留痕｜保留工单",
                    "请确认。",
                ],
                "source": "原文",
                "image": "",
                "locked": False,
                "notes": "内部演练",
                "chart": {
                    "kind": kind,
                    "series": "用时",
                    "unit": "小时",
                    "points": [
                        {"label": "初次", "value": 2.3},
                        {"label": "复测", "value": 0.05},
                    ],
                },
                "transition": effect,
            }
            for kind, effect in (("column", "fade"), ("line", "push"), ("line", "wipe"))
        ],
    }


def test_office_native_roundtrip_and_chart_scope():
    d = example()
    payload = io.export_pptx(Deck.model_validate(d).model_dump())
    with ZipFile(BytesIO(payload)) as archive:
        assert len([x for x in archive.namelist() if x.endswith(".xlsx")]) == 3
        for n, page in enumerate(d["slides"], 1):
            root = ET.fromstring(archive.read(f"ppt/slides/slide{n}.xml"))
            node = root.find("p:transition", io._NS)
            assert node.get("advClick") == "1" and "advTm" not in node.attrib
            assert node[0].tag == io._P + page["transition"]
    assert io.import_pptx(payload)["slides"] == d["slides"]
    assert (
        planner.plan({"mode": "beautify", "prompt": "排版", "deck": d})["deck"][
            "slides"
        ][1]["chart"]
        == d["slides"][1]["chart"]
    )


def test_chart_data_not_sent_for_rewriting(monkeypatch):
    d = example()
    d["slides"][0]["chart"]["series"] = "PRIVATE_METRIC"

    def stop(p, system, content, **kw):
        assert "PRIVATE_METRIC" not in content and "2.3" not in content
        raise provider.ProviderError("timeout")

    monkeypatch.setattr(provider, "chat", stop)
    with pytest.raises(provider.ProviderError, match="timeout"):
        remote.plan(
            {
                "mode": "revise",
                "prompt": "请帮我调整措辞",
                "deck": d,
                "index": 0,
                "use_ai": True,
                "lang": "zh",
                "material": "",
            },
            object(),
        )


def mutate(payload, mode):
    out = BytesIO()
    with ZipFile(BytesIO(payload)) as src, ZipFile(out, "w", ZIP_DEFLATED) as dst:
        for name in src.namelist():
            data = src.read(name)
            if mode == "missing_marker" and name == "ppt/slides/slide1.xml":
                data = data.replace(b"af:chart", b"chart")
            if mode == "shared" and name.endswith("chart2.xml.rels"):
                data = data.replace(b"Sheet2.xlsx", b"Sheet1.xlsx")
            if mode == "bad_type" and name.endswith("chart1.xml.rels"):
                data = data.replace(b'/package"', b'/image"')
            if mode == "invalid" and name.endswith("Sheet1.xlsx"):
                data = b"broken"
            if mode in ("stale_label", "stale_value") and name.endswith("Sheet1.xlsx"):
                changed = BytesIO()
                with (
                    ZipFile(BytesIO(data)) as book,
                    ZipFile(changed, "w", ZIP_DEFLATED) as output,
                ):
                    for part in book.namelist():
                        xml = book.read(part)
                        if mode == "stale_label" and part.endswith("sharedStrings.xml"):
                            xml = xml.replace("初次".encode(), "二次".encode())
                        if mode == "stale_value" and part.endswith("sheet1.xml"):
                            xml = xml.replace(b">2.3<", b">2.4<")
                        output.writestr(part, xml)
                data = changed.getvalue()
            dst.writestr(name, data)
        if mode == "orphan":
            dst.writestr("ppt/embeddings/Microsoft_Excel_Sheet8.xlsx", b"unused")
    return out.getvalue()


@pytest.mark.parametrize(
    "mode",
    [
        "missing_marker",
        "shared",
        "bad_type",
        "invalid",
        "orphan",
        "stale_label",
        "stale_value",
    ],
)
def test_reject_invalid_embedded_relationships(mode):
    bad = mutate(io.export_pptx(example()), mode)
    with pytest.raises(ValueError):
        io.import_pptx(bad)


@pytest.mark.parametrize(
    "change", [{"image": "x"}, {"transition": "auto"}, {"chart": {"points": []}}]
)
def test_bad_chart_contract(change):
    d = example()
    d["slides"][0].update(change)
    with pytest.raises(ValidationError):
        Deck.model_validate(d)


def test_empty_chart_and_effect_fields_do_not_change_old_decks():
    d = example()
    for row in d["slides"]:
        del row["chart"], row["transition"]
    assert Deck.model_validate(d).model_dump() == d
    before = deepcopy(d)
    assert io.import_pptx(io.export_pptx(d))["slides"] == before["slides"]


@pytest.mark.parametrize(
    ("values", "unit", "expected"),
    [
        ([-5, 20], "", (-10, 30, 10)),
        ([0, 0], "", (0, 1, 0.2)),
        ([12.2, 98], "%", (0, 100, 20)),
        ([0.1, 0.3], "", (0, 0.4, 0.1)),
    ],
)
def test_master_axis_matches_preview(values, unit, expected):
    assert master.axis(values, unit) == expected


def test_literal_excel_escape_and_duplicate_series_label():
    d = example()
    chart = d["slides"][0]["chart"]
    chart["points"][0]["label"] = chart["series"] = "_x0041_"
    assert io.import_pptx(io.export_pptx(d))["slides"] == d["slides"]


def test_cover_art_is_native_and_keeps_copy_editable():
    d = example()
    page = d["slides"][0]
    page["layout"] = "cover"
    del page["chart"]
    pptx = io.export_pptx(d)
    with ZipFile(BytesIO(pptx)) as archive:
        root = ET.fromstring(archive.read("ppt/slides/slide1.xml"))
        assert not root.findall(".//p:pic", io._NS)
        assert len(root.findall(".//p:sp", io._NS)) >= 10
    assert io.import_pptx(pptx)["slides"][0] == page
