"""Exercise the real reference provider against isolated synthetic team data."""

import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from uuid import UUID

import pytest

if os.getenv("AF_REFERENCE_EXPORT_TEST") != "1":
    pytest.skip("requires isolated backend fixtures", allow_module_level=True)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend/tests"))
from app.services import commercial_reference_ledger
from app.services.commercial_identity import Principal
from fastapi.encoders import jsonable_encoder
from references import plan
from retention import denied, example, restore, review
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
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
from test_r12_radar import db_factory


def test_retention_export_rechecks_native_retraction(desk, tmp_path):  # noqa: F811
    d = desk
    d.edition(text="Withdrawal drill")
    ok(post(d, get(d)))
    current, update, _ = paths(d)
    before = current()
    state = ok(update(before, "rebuild", before["snapshot"]))
    row = next(e for e in state["entries"] if e["kind"] == "bid")
    ids = {
        "space_id": d.c["ids"]["space"],
        "project_id": d.url.split("/bidroom")[0].rsplit("/", 1)[1],
    }

    def export(ledger):
        return {"projects": [{**ids, "ledger": ledger}]}

    first = export(state)
    address = plan(
        {
            **first,
            "legacy": [
                {
                    **ids,
                    "lot": row["lot"],
                    "document": row["document"],
                    "ref": row["ref"],
                }
            ],
        }
    )["rows"][0]["address"]
    assert address
    # Back up the isolated fixture while the reference is live. Reopen only
    # after changing the original to distinguish actual backup from a reread.
    backup = tmp_path / "retention.sqlite"
    with db_factory()() as db, closing(sqlite3.connect(backup)) as dest:
        db.connection().connection.driver_connection.backup(dest)
    request = {**example(), **first, "address": address}
    for item in [
        request["grant"],
        *request["rules"],
        *request["links"],
        *request["copies"],
    ]:
        item["address"] = address
    result = review(request)
    assert (
        result["decision"] == "freeze"
        and result["dependencies"][0]["kind"] == "contract"
    )
    after = export(ok(update(state, "withdraw", row["ref"], sequence=11)))
    assert review({**request, **after}) == denied()
    uri = backup.resolve().as_uri() + "?mode=ro&immutable=1"
    engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    try:
        with Session(engine, autoflush=False) as clone:
            assert clone.connection().exec_driver_sql(
                "PRAGMA integrity_check"
            ).all() == [("ok",)]
            actor = Principal(UUID(d.c["ids"]["admin"]))
            snapshot = commercial_reference_ledger.read(
                clone, actor, UUID(ids["project_id"])
            )
            independent = export(jsonable_encoder(snapshot))
    finally:
        engine.dispose()
    assert restore(first, independent)["matches"]
    mismatch = restore(after, independent)
    assert not mismatch["matches"] and mismatch["changed"] >= 1
