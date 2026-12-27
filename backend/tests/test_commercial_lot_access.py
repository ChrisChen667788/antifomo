from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.db.session import get_db
from app.main import app
from app.models.decision_studio_entities import KnowledgeSpaceMembership as Member
from app.services.commercial_reference_preview import get_settings
from sqlalchemy import delete, update
from test_commercial_reference_preview import get, post
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_channels import channel, ok, restrict  # noqa: F401
from test_r22_bids import desk  # noqa: F401


def test_lot_row_allowlist_and_live_revocation(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "commercial_reference_rehearsal", True)
    d = desk
    d.edition(text="Allowed row\nMust not be returned")
    ok(post(d, get(d)))
    url = d.url.replace("/bidroom", "/reference-lot")
    plan = ok(d.req("admin", "GET", url.replace("-lot", "-ledger")))
    row = next(r for r in plan["entries"] if r.get("text") == "Allowed row")
    uid = d.c["ids"]["editor"]

    def visible(actor="editor", lot="A"):
        return d.req(actor, "GET", url + "?lot=" + lot)

    def grant(actor="admin", revision=0, **kw):
        cmd = {
            "action": "grant",
            "lot": "A",
            "references": [row["ref"]],
            "member": uid,
            "expected_revision": revision,
            "snapshot": plan["snapshot"],
            "until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
            "idempotency_key": str(uuid4()),
        }
        return d.req(actor, "POST", url, {**cmd, **kw})

    assert grant("editor").status_code == 403
    assert grant().status_code == 403
    session = app.dependency_overrides[get_db]()
    db = next(session)
    db.execute(
        update(Member)
        .where(Member.space_id == UUID(d.c["ids"]["space"]), Member.member_id == uid)
        .values(role="viewer")
    )
    db.commit()
    session.close()
    assert visible().status_code == 404
    assert grant(lot="B").status_code == 409
    assert grant(until=datetime.now(UTC).isoformat()).status_code == 409
    assert ok(grant())["revision"] == 1
    assert visible(lot="B").status_code == visible("external").status_code == 404
    answer = visible()
    assert ok(answer)["entries"][0]["text"] == "Allowed row"
    assert len(answer.json()["entries"]) == 1 and "Must not" not in answer.text
    assert d.req("editor", "GET", d.url).status_code == 403
    assert d.req("editor", "GET", url.replace("-lot", "-ledger")).status_code == 403
    assert grant().status_code == 409
    assert ok(grant(action="revoke", revision=1, references=[], until=None))["revoked"]
    assert visible().status_code == 404
    assert ok(grant(revision=2))["revision"] == 3
    session = app.dependency_overrides[get_db]()
    db = next(session)
    sid = UUID(d.c["ids"]["space"])
    db.execute(delete(Member).where(Member.space_id == sid, Member.member_id == uid))
    db.commit()
    assert visible().status_code == 404
    db.add(Member(space_id=sid, member_id=uid, role="viewer"))
    db.commit()
    session.close()
    assert visible().status_code == 404
    assert ok(grant(revision=3))["revision"] == 4
    assert visible().status_code == 200
    restrict(d.req, d.c["source"])
    assert visible().status_code == 404
