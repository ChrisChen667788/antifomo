from base64 import b64encode
from io import BytesIO
from uuid import uuid4

import pytest
from app.services.commercial_response_sheet import decode, export
from openpyxl import load_workbook
from test_commercial_r12_bid import split_and_review, workflow  # noqa: F401
from test_commercial_response_collaboration import Joint
from test_r5_commercial_journey import team  # noqa: F401


def content(book):
    buf = BytesIO()
    book.save(buf)
    return b64encode(buf.getvalue()).decode()


def test_xlsx_id_order_disclosure_and_version():
    a, b = str(uuid4()), str(uuid4())
    prompts = {a: "公开授权条件", b: "内部问题不导出"}
    book = load_workbook(BytesIO(export("test", prompts, [a]).body))
    ws = book.active
    assert ws["B2"].value == prompts[a] and not ws["B3"].value
    ws["C2"] = "两个地区均须提交"
    for j in range(1, 5):
        x, y = ws.cell(2, j), ws.cell(3, j)
        x.value, y.value = y.value, x.value
    blob = content(book)
    assert decode("test", prompts, blob)["rows"] == [
        {"id": a, "answer": "两个地区均须提交"},
        {"id": b, "answer": ""},
    ]
    with pytest.raises(ValueError):
        decode("other", prompts, blob)
    ws["A2"] = a
    with pytest.raises(ValueError):
        decode("test", prompts, content(book))


@pytest.mark.parametrize(
    "bad",
    [
        "formula",
        "link",
        "hidden",
        "extra",
        "numeric",
        "changed",
        "unexpected",
        "macrotext",
    ],
)
def test_denies_nontext_or_modified_rows(bad):
    a = str(uuid4())
    prompts = {a: "已允许"}
    book = load_workbook(BytesIO(export("test", prompts, [a]).body))
    ws = book.active
    if bad == "formula":
        ws["C2"] = "=1+2"
    if bad == "link":
        ws["C2"].hyperlink = "https://example.invalid/"
    if bad == "hidden":
        ws.row_dimensions[2].hidden = True
    if bad == "extra":
        book.create_sheet()
    if bad == "numeric":
        ws["C2"] = 12
    if bad == "changed":
        ws["B2"] = "另一个问题"
    if bad == "unexpected":
        ws["E2"] = "其它内容"
    if bad == "macrotext":
        ws["C2"] = "  @SUM(1)"
    with pytest.raises(ValueError):
        decode("test", prompts, content(book))


def test_download_preview_confirm_recheck(workflow):  # noqa: F811
    cid = split_and_review(workflow)
    j = Joint(workflow)
    old = j.view["sheet"]["sheet"]

    def call(**data):
        return workflow["req"](
            "admin", "POST", j.url + "/sheet", {"sheet": old, **data}
        )

    assert call(disclose=[str(uuid4())]).status_code == 422
    assert call(content="!!!").status_code == 422
    r = call(disclose=[cid])
    assert r.status_code == 200 and "no-store" in r.headers["Cache-Control"]
    book = load_workbook(BytesIO(r.content))
    assert book.active["B2"].value == j.view["matrix"][0]["check"]
    book.active["C2"] = "填写后仍须负责人确认"
    blob = content(book)
    result = call(content=blob)
    assert result.status_code == 200 and "no-store" in result.headers["Cache-Control"]
    assert j.read()["revision"] == j.view["revision"]
    answers = {a["id"]: a["answer"] for a in result.json()["rows"] if a["answer"]}
    j.send("import_answers", sheet=old, answers=answers, confirm=True)
    assert j.view["sections"][0]["wording"] == answers[cid]
    assert call(content=blob).status_code == 409
