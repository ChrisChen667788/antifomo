"""Round-trip a matched paragraph through an isolated native ledger and withdraw it."""

import os
import sys
from pathlib import Path

import pytest

if os.getenv("AF_REFERENCE_EXPORT_TEST") != "1":
    pytest.skip("requires isolated backend fixtures", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/tests"))
from find import execute
from references import resolve
from test_commercial_reference_ledger import (  # noqa: F401
    channel,
    desk,
    enabled,
    get,
    ok,
    paths,
    post,
    team,
)


def test_search_result_requires_native_read_after_lookup_and_withdrawal(desk):  # noqa: F811
    desk.edition(text="📋 清单\n预算金额：8万元")
    ok(post(desk, get(desk)))
    current, update, _ = paths(desk)
    before = current()
    ledger = ok(update(before, "rebuild", before["snapshot"]))
    row = next(r for r in ledger["entries"] if r["kind"] == "bid")
    root = desk.url.split("/bidroom")[0]
    ids = {"space_id": desk.c["ids"]["space"], "project_id": root.rsplit("/", 1)[1]}

    def exported(value):
        return {
            "projects": [{**ids, "ledger": value}],
            "role": "presales",
            "scope": {**ids, "lot": row["lot"], "revision": value["snapshot"]},
        }

    corpus = exported(ledger)
    anchor = execute("query", {"corpus": corpus, "tree": "预算金额"})["hits"][0][
        "anchor"
    ]
    result = execute("locate", {"corpus": corpus, "anchor": anchor})
    assert result["status"] == "exact"
    assert not result["access_granted"]
    command = resolve(
        corpus["projects"], result["address"], result["start"], result["end"]
    )

    def read():
        return desk.req("admin", "POST", root + "/reference-read", command["body"])

    assert ok(read())["selection"] == "预算金额：8万元"
    denied = exported(ok(update(ledger, "withdraw", row["ref"], sequence=8)))
    assert not execute("query", {"corpus": denied, "tree": "预算金额"})["hits"]
    assert read().status_code == 409
