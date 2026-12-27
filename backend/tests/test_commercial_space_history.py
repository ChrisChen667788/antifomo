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


@pytest.mark.parametrize(
    "rows",
    [
        [("a", 2, 1), ("b", 1, 1)],
        [("a", 3, 1), ("a", 3, 3)],
        [("a", 1, None)],
        [(("s", "url1"), None, 1), (("s", "url2"), None, 2)],
        [("a", None, 1), ("a", None, 1)],
        [("a", 1, 1), ("a", 1, 2)],
    ],
)
def test_preexisting_holes_are_not_a_valid_baseline(rows):
    with pytest.raises(history.HTTPException) as failure:
        history._chain(rows)
    assert failure.value.status_code == 409


def test_signal_without_revision_and_independent_attachment_urls():
    history._chain([("a", 0, None), ("b", 1, 1)], optional=True)
    history._chain(
        [(("s", "a"), None, 1), (("s", "a"), None, 2), (("s", "b"), None, 1)]
    )


def test_invalid_source_head_blocks_first_batch(desk, team, monkeypatch):  # noqa: F811
    req, ids = team
    url = "/api/commercial/spaces/" + ids["space"] + "/reference-history"
    monkeypatch.setattr(
        history.marking.get_settings(), "commercial_reference_rehearsal", True
    )
    before = ok(req("admin", "GET", url))
    gen = app.dependency_overrides[get_db]()
    db = next(gen)
    try:
        source = db.scalars(
            select(history.SourceRegistration).where(
                history.SourceRegistration.space_id == UUID(ids["space"])
            )
        ).first()
        source.revision += 1
        db.commit()
    finally:
        gen.close()
    assert req("admin", "GET", url).status_code == 409
    assert (
        req(
            "admin",
            "POST",
            url,
            {"plan_id": before["plan_id"], "idempotency_key": str(uuid4())},
        ).status_code
        == 409
    )


@pytest.mark.parametrize("fault", ["extra_revision", "project_binding"])
def test_invalid_page_blocks_resume(desk, team, monkeypatch, fault):  # noqa: F811
    req, ids = team
    sid = UUID(ids["space"])
    url = "/api/commercial/spaces/" + ids["space"] + "/reference-history"
    monkeypatch.setattr(
        history.marking.get_settings(), "commercial_reference_rehearsal", True
    )

    def apply(plan):
        return req(
            "admin",
            "POST",
            url,
            {"plan_id": plan["plan_id"], "idempotency_key": str(uuid4())},
        )

    # A smaller batch size must still accept pages produced by an earlier run.
    before = ok(req("admin", "GET", url))
    after = ok(apply(before))
    assert after["verified"] > 1
    monkeypatch.setattr(history, "LIMIT", 1)
    resumed = ok(req("admin", "GET", url))
    assert resumed["verified"] == after["verified"]
    gen = app.dependency_overrides[get_db]()
    db = next(gen)
    try:
        page, rev = db.execute(
            select(WorkRecord, WorkRecordRevision)
            .join(WorkRecordRevision)
            .where(WorkRecord.space_id == sid, WorkRecord.kind == history.KIND)
        ).one()
        if fault == "extra_revision":
            db.add(
                WorkRecordRevision(
                    record_id=page.id,
                    revision=2,
                    actor_id=rev.actor_id,
                    request_key=str(uuid4()),
                    request_digest=rev.request_digest,
                    data=rev.data,
                )
            )
        else:
            page.opportunity_id = db.scalar(
                select(history.Opportunity.id).where(
                    history.Opportunity.space_id == sid
                )
            )
        db.commit()
    finally:
        gen.close()
    assert req("admin", "GET", url).status_code == 409
    assert apply(resumed).status_code == 409


def test_legacy_page_capacity_is_independent_of_batch_size(monkeypatch):
    sid = uuid4()
    monkeypatch.setattr(history, "LIMIT", 1)

    class PageRows:
        def execute(self, query):
            data = {"space": str(sid), "links": links}
            yield history.digest(data), None, 1, 1, data

    links = {history.digest(["key", i]): history.digest(["seal", i]) for i in range(80)}
    assert history.existing(PageRows(), sid) == links
    links[history.digest(["key", 80])] = history.digest(["seal", 80])
    with pytest.raises(history.HTTPException) as failure:
        history.existing(PageRows(), sid)
    assert failure.value.status_code == 409
