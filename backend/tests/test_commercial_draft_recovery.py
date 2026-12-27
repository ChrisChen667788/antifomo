"""R15 2.153.2 dry-run only, no copy API. Recheck live native data before a hypothetical decrypt."""

from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from test_commercial_service_cases import service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401

from app.models.commercial_workspace import CommercialDraft, CommercialReviewBinding
from app.schemas.commercial_workspace import DraftCreate, DraftUpdate
from app.services import commercial_workspace as workspace
from app.services.commercial_business import _opportunity
from app.services.commercial_identity import Principal


def _verify(db, actor, sid, oid, did, revision):
    row = workspace.draft_for_actor(db, actor, did, "editor")
    opp = _opportunity(db, actor, oid, "editor")
    if (
        row.owner_id != actor.user_id
        or row.space_id != sid
        or opp.space_id != sid
        or row.kind != "discovery_brief"
        or row.content.get("opportunity_id") != str(oid)
        or row.revision != revision
        or db.scalar(
            select(CommercialReviewBinding.review_id).where(
                CommercialReviewBinding.draft_id == did
            )
        )
        or not any(
            r["signal_id"] == str(opp.signal_id)
            for r in workspace._lineage_refs(row.content)
        )
        or not workspace._lineage_current(db, sid, row.content, actor)
    ):
        raise HTTPException(403, "Recovery not permitted")
    return row.content_digest


def test_original_remains_authoritative_after_cutoff(service_basis, tmp_path):  # noqa: F811
    call, ids, path, _, signal = service_basis
    sid, oid = UUID(ids["space"]), UUID(path.split("/")[-2])
    author = Principal(UUID(ids["editor"]), persona="sa")
    other = Principal(UUID(ids["admin"]))
    span = signal["spans"][0]
    content = {
        "opportunity_id": str(oid),
        "follow_up_owner": "待定",
        "unknowns": "范围",
        "ref": {
            "signal_id": signal["id"],
            "revision_id": signal["revision_id"],
            "span_id": span["id"],
            "quote": span["text"],
        },
    }
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    try:
        with Session(engine) as db:
            result = workspace.create_draft(
                db,
                author,
                DraftCreate(
                    space_id=sid,
                    title="模拟",
                    kind="discovery_brief",
                    content=content,
                    idempotency_key="r15-recovery",
                ),
            )
            did = UUID(result["id"])
            for i in range(1, 5):
                workspace.update_draft(
                    db,
                    author,
                    did,
                    DraftUpdate(
                        expected_revision=i,
                        content={**content, "unknowns": f"范围第{i + 1}版"},
                    ),
                )
            digest = _verify(db, author, sid, oid, did, 5)
            for user, space, project, rev in [
                (other, sid, oid, 5),
                (author, uuid4(), oid, 5),
                (author, sid, uuid4(), 5),
                (author, sid, oid, 4),
            ]:
                with pytest.raises(HTTPException):
                    _verify(db, user, space, project, did, rev)
            db.rollback()
        info = call(
            "admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"]
        )[0]
        call(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + signal["source_id"],
            {
                **info["config"],
                "expected_revision": info["revision"],
                "access_revoked": True,
            },
        )
        with Session(engine) as db:
            with pytest.raises(HTTPException):
                _verify(db, author, sid, oid, did, 5)
            row = db.get(CommercialDraft, did)
            assert row.revision == 5 and row.content_digest == digest
    finally:
        engine.dispose()
