"""Synthetic, structurally identical volume projections. No live data."""

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from clauses import digest, review

NOW = datetime(2026, 12, 1, tzinfo=UTC)
TEXTS = [
    "T1 | 4.2 | 需提交完整报告，续下页 | 3份",
    "T1 | 4.2 | 接上页：含部署说明，续下页 | 3份",
    "T1 | 4.2 | 接上页：以及交付清单 | 3份",
]


def uid(n):
    return str(UUID(int=n))


def fixture(texts=None, lot="A", key=10):
    texts = texts or TEXTS
    basis = digest(["basis"])
    volume = uid(key)
    part = {
        "version": "volume-1/test",
        "digest": digest(texts),
        "part": 1,
        "start": 1,
        "end": len(texts),
        "status": "done",
        "readable": True,
        "count": len(texts),
    }
    rows = [
        {
            "ref": digest([basis, volume, part["digest"], part["version"], i]),
            "status": "respond",
            "text": text,
            "page": i,
            "part": 1,
            "line": i,
        }
        for i, text in enumerate(texts, 1)
    ]
    vol = {
        "id": volume,
        "lot": lot,
        "basis": basis,
        "block": None,
        "invalid_prior": [],
        "missing": [],
        "manifest_missing": [],
        "total": len(texts),
        "parts": [part],
        "rows": rows,
    }
    view = {
        "roles": ["sales"],
        "basis": basis,
        "revision": 1,
        "lot_access": {"restricted": False},
        "as_of": "2026-11-30T00:00:00Z",
        "volumes": [vol],
    }
    plan = {
        "basis": basis,
        "revision": 1,
        "groups": [
            {
                "volume": volume,
                "lot": lot,
                "column": 3,
                "refs": [r["ref"] for r in rows],
            }
        ],
    }
    return view, plan


def check(view, plan):
    return review(view, plan, now=NOW)["items"][0]


def test_every_page_is_bound_to_part_and_line():
    view, plan = fixture()
    item = check(view, plan)
    assert item["joined"] == "需提交完整报告 含部署说明 以及交付清单"
    assert [r["page"] for r in item["pages"]] == [1, 2, 3]
    assert [r["ref"] for r in item["pages"]] == plan["groups"][0]["refs"]
    assert all(
        r["source_sha256"] == view["volumes"][0]["parts"][0]["digest"]
        for r in item["pages"]
    )


@pytest.mark.parametrize(
    "change",
    [
        ("T1", "T2"),
        ("4.2", "5.3"),
        ("3份", "4份"),
        ("接上页：", ""),
        ("续下页", ""),
        ("含部署说明", "不得提交说明"),
        ("含部署说明", "if required"),
        ("含部署说明", "延迟≤100ms"),
        ("含部署说明", "报告 | 另列"),
        ("含部署说明", ""),
        ("含部署说明", "\ufffd"),
    ],
)
def test_refuses_ambiguous_conditions(change):
    texts = TEXTS.copy()
    texts[1] = texts[1].replace(*change)
    result = check(*fixture(texts))
    assert result["status"] == "manual" and "joined" not in result


@pytest.mark.parametrize(
    "field", ["missing", "manifest_missing", "invalid_prior", "block"]
)
def test_incomplete_volumes(field):
    view, plan = fixture()
    view["volumes"][0][field] = [2]
    assert check(view, plan)["status"] == "manual"


def test_skipped_page_and_wrong_part_digest():
    view, plan = fixture()
    plan["groups"][0]["refs"].pop(1)
    assert check(view, plan)["reason"] == "nonadjacent"
    view, plan = fixture()
    view["volumes"][0]["parts"][0]["digest"] = "f" * 64
    assert check(view, plan)["reason"] == "reference"


def test_duplicate_refs_and_wrong_scope():
    view, plan = fixture()
    plan["groups"] *= 2
    with pytest.raises(ValueError):
        check(view, plan)
    view, plan = fixture()
    plan["groups"][0]["lot"] = "B"
    with pytest.raises(ValueError):
        check(view, plan)
    view, plan = fixture()
    view["lot_access"] = {"restricted": True, "expires": NOW.isoformat()}
    with pytest.raises(ValueError):
        check(view, plan)


def test_cli_suppresses_content_by_default(tmp_path):
    view, plan = fixture()
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text(json.dumps(view))
    b.write_text(json.dumps(plan))
    cmd = [
        sys.executable,
        str(Path(__file__).with_name("clauses.py")),
        "--volumes",
        str(a),
        "--plan",
        str(b),
    ]
    assert "joined" not in json.loads(subprocess.check_output(cmd))["items"][0]
    assert (
        "joined"
        in json.loads(subprocess.check_output(cmd + ["--include-text"]))["items"][0]
    )


def test_repeated_header_demands_explicit_reference_and_matching_columns():
    names = "Table | ID | Requirement | QTY"
    view, plan = fixture([names, TEXTS[0], names, TEXTS[2]])
    volume = view["volumes"][0]
    volume["total"] = volume["parts"][0]["end"] = 2
    for i, row in enumerate(volume["rows"]):
        row["page"] = 1 + i // 2
    group = plan["groups"][0]
    group["refs"] = group["refs"][1::2]
    assert check(view, plan)["reason"] == "not_boundary"
    group["headers"] = [r["ref"] for r in volume["rows"][::2]]
    assert check(view, plan)["status"] == "candidate"
    volume["rows"][2]["text"] = names.replace("QTY", "USD")
    assert check(view, plan)["reason"] == "header_changed"


def test_unreadable_fails_closed_even_if_dependent_rows_present():
    view, plan = fixture()
    view["volumes"][0]["parts"][0].update(readable=False)
    assert check(view, plan)["reason"] == "unreadable"


@pytest.mark.parametrize("snippet", ["不必提交说明", "No extra equipment", "仅限报价"])
def test_restrictive_continuations_remain_unjoined(snippet):
    texts = TEXTS.copy()
    texts[1] = texts[1].replace("含部署说明", snippet)
    assert check(*fixture(texts))["reason"] == "manual_condition"


def test_unknown_project_role_never_receives_a_candidate():
    view, plan = fixture()
    view["roles"] = ["external"]
    with pytest.raises(ValueError):
        check(view, plan)
