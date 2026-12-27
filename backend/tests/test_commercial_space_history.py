"""Owner-only shadow migration through the real team-mode API."""

from uuid import UUID, uuid4

import pytest
from app.db.session import get_db
from app.main import app
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_space_history as history
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import capture, channel, ok, project  # noqa: F401
from test_r22_bids import desk  # noqa: F401


def test_space_rehearsal_resume_and_integrity(desk, team, monkeypatch):  # noqa: F811
    d = desk
    req, ids = team
    url = "/api/commercial/spaces/" + ids["space"] + "/reference-history"

    def read(actor="admin"):
        return req(actor, "GET", url)

    def post(plan, actor="admin"):
        return req(
            actor,
            "POST",
            url,
            {"plan_id": plan["plan_id"], "idempotency_key": str(uuid4())},
        )

    monkeypatch.setattr(
        history.marking.get_settings(), "commercial_reference_rehearsal", False
    )
    assert read().status_code == 404
    monkeypatch.setattr(
        history.marking.get_settings(), "commercial_reference_rehearsal", True
    )
    monkeypatch.setattr(history, "LIMIT", 3)
    assert read("external").status_code == read("editor").status_code == 403
    d.edition(text="Secret clause on two pages\nAdditional training required")
    first = ok(read())
    assert first["projects"] == 1 and first["history"] > 0 and first["verified"] == 0
    assert "Secret clause" not in str(first)
    signal = capture(
        req,
        d.c["source"],
        "Second municipal project",
        "notice-two",
        "Two different notices",
    )

    def second(actor, method, path, body=None):
        if body:
            body = {**body, "idempotency_key": "second-" + body["idempotency_key"]}
            if path.endswith("/accounts"):
                body["name"] = "第二采购人"
        return req(actor, method, path, body)

    project((second, ids), signal)
    assert post(first).status_code == 409
    current = ok(read())
    assert current["projects"] == 2
    assert post(current, "editor").status_code == 403
    after = ok(post(current))
    assert after["verified"] == 3 and post(current).status_code == 409
    current = ok(read())
    for _ in range(30):
        if current["state"] != "pending":
            break
        current = ok(post(current))
    assert current["state"] == "verified", current
    assert current["verified"] == current["history"] and current["live_mapped"] >= 2
    assert ok(post(current)) == current
    gen = app.dependency_overrides[get_db]()
    db = next(gen)
    row = db.scalars(
        select(WorkRecordRevision)
        .join(WorkRecord)
        .where(
            WorkRecord.space_id == UUID(ids["space"]), WorkRecord.kind != history.KIND
        )
    ).first()
    row.data = {"changed": True}
    with pytest.raises(IntegrityError, match="append-only"):
        db.commit()
    db.rollback()
    gen.close()
    real = history.hashes

    def damaged(db, sid):
        for family, identity, _ in real(db, sid):
            yield family, identity, "0" * 64

    monkeypatch.setattr(history, "hashes", damaged)
    assert read().status_code == 409
