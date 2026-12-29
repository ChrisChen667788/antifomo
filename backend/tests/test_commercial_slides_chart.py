"""Native charts and the tiny, literal, input-only Excel workbook boundary."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt

from app.services import commercial_slides_chart as native
from app.services import commercial_slides_master as master


def chart_spec(kind="column", unit="分钟", values=(12.5, -4.1, 0.25)):
    return {
        "kind": kind,
        "series": "复核 & 交接",
        "unit": unit,
        "points": [
            {"label": f"批次{i + 1}", "value": value} for i, value in enumerate(values)
        ],
    }


def export(spec, theme="azure"):
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    frame = native.add_chart(slide, spec, theme)
    assert frame.has_chart and frame.name == "af:chart"
    assert (frame.left, frame.top, frame.width, frame.height) == tuple(
        map(Pt, (40, 114, 574, 331))
    )
    stream = BytesIO()
    deck.save(stream)
    with ZipFile(stream) as z:
        data = z.read("ppt/charts/chart1.xml")
        workbook = z.read("ppt/embeddings/Microsoft_Excel_Sheet1.xlsx")
    return data, workbook, frame.chart


@pytest.mark.parametrize("kind", ["column", "line"])
@pytest.mark.parametrize(
    "theme, unit, values",
    [
        ("azure", "分钟", (1, 2)),
        ("midnight", "%", (12.5, 99.25, 100)),
        (
            "jade",
            "",
            (-1_000_000_000, -999_999_999.9999, -0.0001, 0, 0.0002, 1_000_000_000),
        ),
    ],
)
def test_native_chart_and_literal_workbook(kind, theme, unit, values):
    spec = chart_spec(kind, unit, values)
    data, workbook, chart = export(spec, theme)
    assert native.read_chart(data) == spec
    assert chart.has_title is False
    assert chart.has_legend is False
    native.validate_workbook(workbook)
    with ZipFile(BytesIO(workbook)) as z:
        sheet = z.read("xl/worksheets/sheet1.xml")
        assert b"<f>" not in sheet
        if unit == "%":
            assert b"<v>12.5</v>" in sheet
    assert chart.series[0].values == values
    assert "%" not in chart.plots[0].data_labels.number_format
    ax = chart.value_axis
    assert (ax.minimum_scale, ax.maximum_scale, ax.major_unit) == master.axis(
        list(values), unit
    )
    if kind == "column":
        assert chart.chart_type == XL_CHART_TYPE.COLUMN_CLUSTERED
        assert chart.series[0].invert_if_negative is False
        assert b'<c:invertIfNegative val="0"' in data
    else:
        assert chart.chart_type == XL_CHART_TYPE.LINE_MARKERS
        assert chart.series[0].smooth is False


def test_tick_precision_and_cached_changes():
    data, _, chart = export(chart_spec(values=(0, 0)))
    assert chart.value_axis.tick_labels.number_format == "0.0"
    data, _, _ = export(chart_spec())
    edited = data.replace(b"<c:v>12.5</c:v>", b"<c:v>5.125</c:v>")
    assert native.read_chart(edited)["points"][0]["value"] == 5.125


def test_labels_are_literals_not_excel_instructions():
    spec = chart_spec()
    spec["series"] = "https://example.org/test"
    spec["points"][0]["label"] = "{=A1+B2}"
    data, workbook, _ = export(spec)
    assert native.read_chart(data) == spec
    native.validate_workbook(workbook)
    with ZipFile(BytesIO(workbook)) as z:
        assert b"{=A1+B2}" in z.read("xl/sharedStrings.xml")
        assert b"<hyperlink" not in z.read("xl/worksheets/sheet1.xml")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda v: v.update(kind="pie"),
        lambda v: v.update(unit=" " * 3),
        lambda v: v.update(series="a" * 29),
        lambda v: v.update(unit="k" * 9),
        lambda v: v.update(series="+999"),
        lambda v: v.update(points=v["points"][:1]),
        lambda v: v.update(points=v["points"] * 3),
        lambda v: v["points"][1].update(label="批次1"),
        lambda v: v["points"][0].update(label="A\nB"),
        lambda v: v["points"][0].update(label="@cmd"),
        lambda v: v["points"][0].update(value=True),
        lambda v: v["points"][0].update(value=1e-5),
        lambda v: v["points"][0].update(value=1_000_000_001),
        lambda v: v["points"][0].update(value=float("inf")),
        lambda v: v["points"][0].update(value=float("nan")),
        lambda v: v.update(url="file"),
    ],
)
def test_invalid_values(mutate):
    spec = chart_spec()
    mutate(spec)
    with pytest.raises(ValueError):
        native.validate_chart(spec)


@pytest.fixture(scope="module")
def parts():
    return export(chart_spec())[:2]


@pytest.mark.parametrize(
    "before,after",
    [
        (b"<c:barChart>", b"<c:lineChart/><c:barChart>"),
        (b'<c:barDir val="col"', b'<c:barDir val="bar"'),
        (b"<c:ser>", b"<c:ser/><c:ser>"),
        (b'<c:ptCount val="3"', b'<c:ptCount val="2"'),
        (b'<c:pt idx="2">', b'<c:pt idx="1">'),
        (b"<c:v>12.5</c:v>", b"<c:v>nan</c:v>"),
        (b"<c:v>12.5</c:v>", b"<c:v>1e-300</c:v>"),
        (b"Sheet1!", b"[Other.xlsx]Sheet1!"),
        (b"<c:chartSpace", b"<!DOCTYPE foo><c:chartSpace"),
        (b"urn:anti-fomo:slides:chart:1", b"unknown"),
        (b'<c:autoUpdate val="0"', b'<c:autoUpdate val="1"'),
    ],
)
def test_untrusted_chart(parts, before, after):
    data = parts[0]
    assert before in data
    with pytest.raises(ValueError):
        native.read_chart(data.replace(before, after))


@pytest.mark.parametrize(
    "name,before,after",
    [
        ("xl/worksheets/sheet1.xml", b"<v>12.5</v>", b"<f>1+2</f><v>12.5</v>"),
        ("xl/workbook.xml", b"<sheets>", b"<definedName/><sheets>"),
        (
            "_rels/.rels",
            b'Target="xl/workbook.xml"',
            b'Target="xl/workbook.xml" TargetMode="External"',
        ),
        (
            "xl/_rels/workbook.xml.rels",
            b'Target="styles.xml"',
            b'Target="../other.xml"',
        ),
        (
            "[Content_Types].xml",
            b"spreadsheetml.sheet.main+xml",
            b"macroEnabled.main+xml",
        ),
        ("xl/sharedStrings.xml", b"<sst", b"<!DOCTYPE foo><sst"),
        ("xl/macros.bin", b"", b"content"),
        ("xl/huge.xml", b"", b"x" * 300_000),
    ],
)
def test_reject_unsafe_workbook(parts, name, before, after):
    out = BytesIO()
    with (
        ZipFile(BytesIO(parts[1])) as z,
        ZipFile(out, "w", compression=ZIP_DEFLATED) as target,
    ):
        for path in z.namelist():
            data = z.read(path)
            if path == name:
                assert before in data
                data = data.replace(before, after)
            target.writestr(path, data)
        if not before:
            target.writestr(name, after)
    with pytest.raises(ValueError):
        native.validate_workbook(out.getvalue())


@pytest.mark.parametrize("bad", [b"broken", b"x" * (native.MAX_PART_BYTES + 1)])
def test_unreadable_or_unbounded_parts(bad):
    with pytest.raises(ValueError):
        native.read_chart(bad)
    with pytest.raises(ValueError):
        native.validate_workbook(bad)
