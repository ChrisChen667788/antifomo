"""Synthetic page batches and grant changes through authenticated HTTP."""

import base64
import json
from hashlib import sha256
from io import BytesIO

import pytest
from app.services import commercial_wave_scan as scan
from app.services.commercial_wave_scan_rows import HEAD
from PIL import Image, ImageDraw
from test_commercial_v3_volumes import channel, desk, reader, team  # noqa: F401
from test_commercial_v3_volumes_access import member, policy


def request(client, data=None, role="admin", status=200):
    path = client.desk.url.removesuffix("/bidroom") + "/review-lab/scan"
    res = client.desk.req(role, "POST", path, data or {})
    assert res.status_code == status, res.text[:120]
    assert "no-store" in res.headers["cache-control"]
    if status == 200:
        body = res.json()
        assert body["manual_review"] and not body["write_allowed"]
        return body
    assert "Q-O1" not in res.text
    return res


def bundle():
    files = {}

    def photo(name, img):
        stream = BytesIO()
        img.save(stream, format="PNG")
        raw = stream.getvalue()
        files[name] = base64.b64encode(raw).decode("ascii")
        return {"file": name, "sha256": sha256(raw).hexdigest()}

    a = Image.new("RGB", (220, 110), "white")
    ink = ImageDraw.Draw(a)
    ink.text((10, 10), "Price 45.30", fill="black")
    ink.rectangle((8, 10, 27, 29), outline="red")
    first = {
        **photo("original.png", a.rotate(90, expand=True)),
        "order": 1,
        "clockwise": 90,
        "text": [{"rect": [7, 7, 62, 22]}],
        "seals": [{"rect": [8, 10, 28, 30]}],
        "rows": [
            {"cells": HEAD},
            {"cells": ["设备", "45.30", "肆拾伍元", "2027-10-31", ""]},
        ],
    }
    second = {
        **photo("terms.png", Image.new("RGB", (110, 220), "white")),
        "order": 2,
        "gutter": 54,
        "dpi": 320,
        "background": {"rect": [70, 100, 95, 135]},
        "rows": [
            {"cells": HEAD},
            {"continuation": True, "cells": ["", "", "叁角", "", "2027-10-29"]},
            {"cells": ["套件", "9.20", "壹拾元整", "2027-02-29", "2027-03-01"]},
        ],
        "blocks": [
            {
                "kind": "body",
                "raw": "terms",
                "truth": "terms",
                "rect": [56, 8, 109, 26],
            },
            {"kind": "note", "raw": "not a promise", "rect": [3, 88, 74, 102]},
            {"kind": "code", "raw": "Q-O1", "truth": "Q-01", "rect": [3, 12, 36, 22]},
        ],
    }
    manifest = {
        "schema_version": "scan/1",
        "pages": [second, first],
        "declared_total": "54.50",
    }
    return files, manifest, photo


def command(stamp, files, manifest, **kw):
    return {
        "action": "inspect",
        "stamp": stamp,
        "lot": "A",
        "start": 1,
        "files": files,
        "manifest": json.dumps(manifest),
        **kw,
    }


def test_project_pages_rescan_and_disagreement(reader):  # noqa: F811
    reader.new("First page", "Second page", "Third page")
    visible = request(reader)
    assert visible["result"]["volumes"][0]["pages"] == 3
    files, source, photo = bundle()

    def inspect():
        return request(reader, command(visible["stamp"], files, source, start=2))[
            "result"
        ]

    result = inspect()
    assert result["input_order"] == [2, 1]
    a, b = result["pages"]
    assert (
        a["physical"] == 2 and a["clockwise"] == 90 and a["encoded_size"] == [110, 220]
    )
    assert a["result_size"] == [220, 110] and b["result_size"] == [110, 220]
    assert a["document"] == reader.book["parts"][0]["digest"]
    assert result["operator_mapping"] and not result["authenticated_votes"]
    row1, row2 = result["table"]["rows"]
    assert len(row1["fragments"]) == 2
    assert result["table"]["sum_fen"] == 5450 and result["table"]["agrees"]
    assert row1["issues"] == ["reversed_interval"]
    assert row2["issues"] == ["uppercase_review", "invalid_start"]
    mark = a["regions"][0]
    assert mark["text_hits"] and mark["red_pixels"] and not mark["rescan"]
    code, body = b["layout"]["reading"]
    assert code["column"] == 1 and body["column"] == 2
    assert any(v["candidate"] == "Q-01" for v in code["candidates"])
    assert b["layout"]["source_text"] == "Q-O1\nterms"
    assert b["layout"]["margin_notes"][0]["raw"] == "not a promise"
    quality = result["assessment"]["quality"][-1]
    assert (
        quality["cer"] == 1 / 9
        and quality["dpi"] == "300+"
        and quality["noise"] == "<5"
    )
    patch = {
        **photo("replace.png", Image.new("RGB", (20, 20), "white")),
        "target_sha256": mark["target_sha256"],
        "source_sha256": a["sha256"],
    }
    source["pages"][1]["seals"][0]["rescan"] = patch
    votes = [
        {"reviewer": p, "choice": v, "target_sha256": code["target_sha256"]}
        for p, v in [("r1", "accept"), ("r2", "reject")]
    ]
    source["pages"][0]["blocks"][2]["votes"] = votes
    updated = inspect()
    check = updated["pages"][0]
    assert check["before_jpeg"] == a["preview_jpeg"] != check["preview_jpeg"]
    assert check["regions"][0]["rescan"]["red_pixels"] == 0
    assert updated["assessment"]["needs_third"][0]["block"] == 3
    votes.append(
        {"reviewer": "r3", "choice": "reject", "target_sha256": code["target_sha256"]}
    )
    decided = inspect()["pages"][1]["layout"]["reading"][0]
    assert decided["decision"] == "adjudicated" and decided["votes"] == votes
    assert reader.read()["revision"] == reader.data["revision"]
    patch["target_sha256"] = "0" * 64
    request(reader, command(visible["stamp"], files, source), status=422)


def test_scan_scope_expiry_and_capacity(reader):  # noqa: F811
    reader.new("First page", "Second page")
    reader.new("Private file", lot="B")
    policy(reader, member(reader, "A"))
    scan1 = request(reader, role="editor")
    assert [v["lot"] for v in scan1["result"]["volumes"]] == ["A"]
    files, manifest, _ = bundle()
    inspect = command(scan1["stamp"], files, manifest)
    request(reader, {**inspect, "lot": "B"}, "editor", 403)
    request(reader, {**inspect, "start": 2}, "editor", 422)
    with scan.SLOTS:
        request(reader, inspect, "editor", 429)
    policy(reader, member(reader, "B"))
    request(reader, inspect, "editor", 409)


@pytest.mark.parametrize(
    "error",
    [
        "bytes",
        "repeated",
        "extra",
        "path",
        "overlap",
        "empty",
        "vote",
        "duplicate",
        "rescan",
    ],
)
def test_bad_inputs_rejected_before_projection(error):
    files, manifest, _ = bundle()
    b, a = manifest["pages"]
    if error == "bytes":
        files[b["file"]] = "AA"
    if error == "extra":
        files["new.png"] = "AAAA"
    if error == "repeated":
        a["order"] = 2
    if error == "path":
        files["../page.png"] = files.pop(a["file"])
        a["file"] = "../page.png"
    if error == "overlap":
        b["gutter"] = 58
    if error == "empty":
        b["rows"][1]["cells"] = [""] * 5
    if error == "vote":
        b["blocks"][0]["votes"] = [
            {"reviewer": "r", "choice": "accept", "target_sha256": "0" * 64}
        ]
    if error == "duplicate":
        b["rows"][1]["cells"][1] = "10"
    if error == "rescan":
        a["seals"][0]["rescan"] = {
            "file": a["file"],
            "sha256": a["sha256"],
            "source_sha256": a["sha256"],
            "target_sha256": "2" * 64,
        }
    cmd = scan.Inspect.model_validate(command("0" * 64, files, manifest))
    with pytest.raises(ValueError):
        scan.inspect(
            cmd,
            {
                "pages": 2,
                "parts": [{"start": 1, "end": 2, "part": 1, "digest": "1" * 64}],
                "id": "v",
            },
        )
