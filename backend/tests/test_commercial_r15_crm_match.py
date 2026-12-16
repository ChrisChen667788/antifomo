"""No configured external CRM. Simulate revocation, conflicts and lot identity."""

from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from app.services import commercial_crm_match as matches
from app.main import app
from test_commercial_business import ctx, opportunity  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401
from test_commercial_r7_radar import ok, capture, source, project


class Reader:
    environment = "loopback"
    system = "fixture"

    def __init__(self, sid):
        self.sid = str(sid)
        self.enabled = True
        self.writes = self.reads = 0
        self.timeout = False
        self.items = []

    def allows(self, sid, field):
        return sid == self.sid and self.enabled and field in ("account_lookup", "opportunity_lookup")

    def candidates(self, sid, filters):
        assert sid == self.sid and set(filters) == {
            "account_name",
            "identifier_scheme",
            "identifier_value",
            "opportunity_title",
            "lots",
        }
        self.reads += 1
        if self.timeout:
            raise TimeoutError("sensitive")
        return self.items


def candidate(key="one", lot=None, **values):
    return {
        "object_type": "opportunity" if lot else "account",
        "external_id": key,
        "external_revision": 1,
        "lot_id": lot,
        "account_ref": "one" if lot else None,
        "name": "同名候选客户",
        "owner": "外部负责人" + key,
        "updated_at": "2026-12-01T10:00:00Z",
        "contact": "隐藏联系人",
        "amount": 99,
        **values,
    }


def command(row, action="confirm"):
    return matches.Decision(
        action=action,
        external_id=row["external_id"],
        object_type=row["object_type"],
        snapshot=row["snapshot"],
        idempotency_key=str(uuid4()),
    )


def test_two_lots_and_owner_without_external_writes(team, monkeypatch):
    req, ids = team
    opp = project(
        team,
        capture(
            req,
            source(team, "procurement"),
            "采购招标公告",
            "crm-notice",
            "采购人：示例单位。服务范围为设备实施和维护。",
        ),
    )
    url = "/api/commercial/opportunities/" + opp["id"]
    for lot in ("A", "B"):
        ok(
            req(
                "editor",
                "POST",
                url + "/bids",
                {"title": "项目" + lot, "package_key": lot, "idempotency_key": lot},
            )
        )

    def query():
        return ok(req("admin", "POST", url + "/crm-match/query"))

    reader = Reader(ids["space"])
    reader.items = [candidate(), candidate("first", "A"), candidate("second", "B")]
    monkeypatch.setattr(app.state, "crm_read_adapter", reader, raising=False)

    def submit(cmd):
        return req("admin", "POST", url + "/crm-match/decision", cmd.model_dump(mode="json"))

    start = query()
    assert start["local"]["lots"] == ["A", "B"] and "隐藏联系人" not in str(start)
    assert submit(command(start["items"][1])).status_code == 409
    for i in range(3):
        cmd = command(query()["items"][i])
        assert ok(submit(cmd)) == ok(submit(cmd)) == {"state": "confirmed", "revision": 1}
    items = query()["items"]
    assert [r["state"] for r in items] == ["confirmed"] * 3
    assert {r["lot_id"]: r["owner"] for r in items[1:]} == {"A": "外部负责人first", "B": "外部负责人second"}
    reader.items[1]["external_revision"] = 2
    assert query()["items"][1]["state"] == "recheck"
    assert submit(command(items[1])).status_code == 409
    assert ok(submit(command(query()["items"][1])))["revision"] == 2
    assert reader.writes == 0
    assert req("external", "POST", url + "/crm-match/query").status_code in (403, 404)


def test_occupied_name_branch_timeout_revocation_and_empty(ctx):
    db, sid, (owner, _, viewer, _), *_ = ctx
    first, second = (UUID(opportunity(ctx, key=k)[0]["id"]) for k in ("a", "b"))
    reader = Reader(sid)
    reader.items = [candidate()]

    def query(oid):
        return matches.query(db, owner, oid, reader)

    matches.decide(db, owner, first, command(query(first)["items"][0]), reader)
    occupied = query(second)["items"][0]
    assert occupied["state"] == "occupied"
    assert matches.decide(db, owner, second, command(occupied, "reject"), reader)["state"] == "rejected"
    with pytest.raises(HTTPException) as err:
        matches.decide(db, owner, second, command(occupied), reader)
    assert err.value.status_code == 409
    reader.items = [candidate("branch", branch=True)]
    row = query(first)["items"][0]
    assert row["difference"] == "hierarchy" and not row["can_confirm"]
    reader.items = []
    assert query(first)["items"] == []
    reader.timeout = True
    result = query(first)
    assert (
        result["status"] == "timeout"
        and result["last_checked"]
        and result["items"] == []
        and "sensitive" not in str(result)
    )
    prior = reader.reads
    reader.enabled = False
    assert query(first) == {"status": "unavailable", "items": []} and reader.reads == prior
    with pytest.raises(HTTPException):
        matches.query(db, viewer, first, reader)
    assert reader.writes == 0
    assert len(matches.saved(db, sid)) == 2


def test_strong_identity_first_and_mid_query_revocation(ctx):
    db, sid, (owner, *_), *_ = ctx
    oid = UUID(opportunity(ctx, key="strong")[0]["id"])
    opp = matches.business._opportunity(db, owner, oid)
    acc = db.get(matches.CommercialAccount, opp.account_id)
    acc.identifier_scheme = "registration"
    acc.identifier_value = "synthetic-unique"
    db.commit()
    reader = Reader(sid)
    reader.items = [
        candidate("a"),
        candidate("unique", identifier_scheme="registration", identifier_value="synthetic-unique"),
    ]
    result = matches.query(db, owner, oid, reader)
    assert result["items"][0]["external_id"] == "unique" and result["items"][0]["needs_ops"]

    def revoke(sid, filters):
        reader.enabled = False
        return reader.items

    reader.candidates = revoke
    assert matches.query(db, owner, oid, reader) == {"status": "unavailable", "items": []}
