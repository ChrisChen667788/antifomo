"""Download during a concurrent authorization or revision change must never release the body."""
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

import pytest
from sqlalchemy import event, update

from app.models.commercial_identity import CommercialSession
from app.models.commercial_intelligence import SourceRegistration
from app.models.commercial_work_record import WorkRecord
from app.models.decision_studio_entities import KnowledgeSpaceMembership
from app.services import commercial_bid_publication as publication
from app.services import commercial_pdf_queue as queue
from app.services.commercial_list_scope import ListScope
from test_commercial_bid_publication import conversion, finalize, offers
from test_r12_radar import db_factory
from test_r5_commercial_journey import team as team


@pytest.fixture
def issued(team, monkeypatch):
    monkeypatch.setattr(queue, "render_pdf", lambda word: b"%PDF-synthetic" + sha256(word).digest())
    offer, _ = offers(team, 2)
    cmd, state = conversion(offer, finalize(offer), "bid_technical")
    url = offer["url"] + "/formats/issued/"

    def read(actor="editor", ext="zip"):
        return offer["req"](actor, "POST", url + ext, cmd)

    return offer, state, read


def test_same_request_reuse_preserves_signed_digest_and_excludes_other_principals(issued):
    _, state, read = issued
    statements = []
    engine = db_factory().kw["bind"]

    def count(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(1)

    event.listen(engine, "before_cursor_execute", count)
    try:
        result = read()
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert 0 < len(statements) <= 70
    assert result.status_code == 200 and sha256(result.content).hexdigest() == state["zip_sha256"]
    assert "no-store" in result.headers["Cache-Control"].split(", ")
    assert read("external").status_code in (403, 404)
    assert read("admin").content == result.content
    for ext in ("docx", "pdf"):
        assert sha256(read(ext=ext).content).hexdigest() == state[ext + "_sha256"]


def test_final_revocation_recheck_covers_every_download_dependency(issued, monkeypatch):
    offer, _, read = issued
    original = ListScope.verify
    models = {"bid_package", "r12_bid_book", "bid_publication"}
    results = {"session": 401, "source": 409, "membership": 409, **{kind: 409 for kind in models}}

    def intervene(scope):
        actor = scope.actor
        assert actor.session_id is not None
        if reason == "session":
            statement = update(CommercialSession).where(CommercialSession.id == actor.session_id).values(
                revoked_at=datetime.now(UTC))
        elif reason == "source":
            statement = update(SourceRegistration).where(SourceRegistration.id == UUID(offer["kb"]["id"])).values(
                access_revoked=True)
        elif reason == "membership":
            statement = update(KnowledgeSpaceMembership).where(
                KnowledgeSpaceMembership.space_id == scope.opp.space_id,
                KnowledgeSpaceMembership.member_id == str(actor.user_id),
            ).values(role="viewer")
        else:
            statement = update(WorkRecord).where(
                WorkRecord.id.in_(scope.records), WorkRecord.kind == reason,
            ).values(revision=WorkRecord.revision + 1)
        assert scope.db.execute(statement).rowcount == 1
        return original(scope)

    monkeypatch.setattr(ListScope, "verify", intervene)
    # Inject immediately before the final scope read. Each failed request rolls back its own injection.
    for reason, expected in results.items():
        response = read()
        assert response.status_code == expected, (reason, response.status_code)
        assert "content-disposition" not in response.headers and "X-Content-SHA256" not in response.headers
        assert not response.content.startswith(b"PK")
    monkeypatch.setattr(ListScope, "verify", original)
    assert read().status_code == 200


def test_expiry_after_render_and_transaction_switch_fail_closed(issued, monkeypatch):
    offer, _, read = issued
    deadline = datetime.fromisoformat(offer["read"]()["clock"])

    class Expired(datetime):
        @classmethod
        def now(cls, tz=None):
            return deadline.astimezone(tz)

    with monkeypatch.context() as patch:
        patch.setattr(publication, "datetime", Expired)
        assert read().status_code == 409
    original = publication._download

    def switch(db, *args):
        response = original(db, *args)
        db.rollback()
        return response

    with monkeypatch.context() as patch:
        patch.setattr(publication, "_download", switch)
        assert read().status_code == 409
    assert read().status_code == 200
