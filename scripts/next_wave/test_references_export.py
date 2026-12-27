import os
import sys
from pathlib import Path

import pytest

if os.getenv("AF_REFERENCE_EXPORT_TEST") != "1":
    pytest.skip("requires isolated backend fixtures", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/tests"))
from references import plan, resolve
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


def test_reference_read_rebinds_to_native_ledger(desk):  # noqa: F811
    d = desk
    d.edition(text="Training. Training.")
    ok(post(d, get(d)))
    current, update, _ = paths(d)
    before = current()
    state = ok(update(before, "rebuild", before["snapshot"]))
    row = next(r for r in state["entries"] if r["kind"] == "bid")
    root = d.url.split("/bidroom")[0]
    ids = {"space_id": d.c["ids"]["space"], "project_id": root.rsplit("/", 1)[1]}
    data = {
        "projects": [{**ids, "ledger": state}],
        "legacy": [
            {**ids, "lot": row["lot"], "document": row["document"], "ref": row["ref"]}
        ],
    }
    address = plan(data)["rows"][0]["address"]
    request = resolve(data["projects"], address, 10, 18)
    assert (
        ok(d.req("admin", "POST", root + "/reference-read", request["body"]))[
            "selection"
        ]
        == "Training"
    )
    data["projects"][0]["ledger"] = ok(
        update(state, "withdraw", row["ref"], sequence=8)
    )
    with pytest.raises(ValueError):
        resolve(data["projects"], address, 10, 18)
    assert (
        d.req("admin", "POST", root + "/reference-read", request["body"]).status_code
        == 409
    )
