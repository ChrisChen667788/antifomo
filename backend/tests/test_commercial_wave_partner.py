"""Permission checks through the application router on a migrated isolated team."""

from datetime import timedelta
from uuid import uuid4

import pytest
from app.services import commercial_v5_org as org
from test_commercial_v5_org import lab as lab  # noqa: PLC0414
from test_commercial_v5_org import later
from test_commercial_v5_org import office as office  # noqa: PLC0414
from test_commercial_v5_org import team as team  # noqa: PLC0414


@pytest.fixture
def partner(lab):
    ids = lab.setup()
    url = f"/api/commercial/opportunities/{lab.oid}/review-lab/partner"
    req = lab.w["request"]

    def check(r, status):
        assert r.status_code == status, r.text
        if status == 200:
            assert "no-store" in r.headers["cache-control"]
        return r.json()

    def get(person="admin", status=200):
        return check(req(person, "GET", url), status)

    def invite(person="legal", lot="A", partner="reseller"):
        view = lab.send(
            "agreement",
            partner=partner,
            name="North",
            region="GB",
            product="AI",
            until=later(5),
        )
        view = lab.send(
            "invite",
            agreement=next(reversed(view["agreements"])),
            member=ids[person],
            project=lab.oid,
            lot=lot,
            process="P1",
            region="GB",
            product="AI",
            actions=["read", "claim", "report", "supply", "price"],
            until=later(3),
        )
        return next(reversed(view["invitations"]))

    iid = invite()

    def send(action, who="admin", status=200, rev=None, key=None, **fields):
        payload = {
            "action": action,
            "revision": get()["revision"] if rev is None else rev,
            "idempotency_key": key or str(uuid4()),
            "params": {"invite": iid, **fields},
        }
        return check(req(who, "POST", url, payload), status)

    def bind(**kwargs):
        return send(
            "bind",
            **{
                "host_registration": "GB:AAA",
                "partner_registration": "GB:BBB",
                "template": "joint_bid",
                "evidence_ref": "local ticket",
                "verified": True,
                **kwargs,
            },
        )

    def accept():
        return send("accept", "legal", registration="GB:BBB", confirmed=True)

    return type("Partner", (), locals())


def test_binding_rejects_implicit_grants_forwarding_and_registry_conflicts(partner):
    p = partner
    assert p.get()["migration"]["legacy_lots"] == ["A"]
    assert not p.get("legal")["items"]
    p.send("accept", "legal", 403, registration="GB:BBB", confirmed=True)
    p.bind(partner_registration="GB:AAA", status=409)
    p.bind(who="editor", status=403)
    p.bind(verified=False, status=403)
    assert p.bind()["items"][0]["status"] == "pending"
    pending = p.get("legal")
    assert "GB:BBB" not in str(pending) and "migration" not in pending
    p.send("accept", "finance", 403, registration="GB:BBB", confirmed=True)
    p.send("accept", "legal", 403, registration="GB:XXX", confirmed=True)
    view = p.accept()["items"][0]
    assert view["actions"] == ["claim", "read"]
    assert not p.get("finance")["items"]
    p.send("record", "legal", 403, right="price", reference="no")
    p.send("record", "legal", right="claim", reference="sample")
    p.send("revoke")
    assert not p.get("legal")["items"]
    p.send("accept", "legal", 403, registration="GB:BBB", confirmed=True)


def test_signed_file_replacement_withdrawal_and_audit_projection(partner):
    p = partner
    p.bind()
    p.accept()

    def attach(text):
        f = p.send("attach", text=text, reviewed=True)["items"][0]["file"]
        return {"link": f["link"], "version": f["version"]}

    f = attach("Authorised offer")
    p.send("open", "finance", 403, **f)
    assert p.send("open", "legal", **f)["body"] == "Authorised offer"
    p.send("ack", "legal", **f)
    new = attach("Replacement")
    p.send("ack", "legal", 409, **f)
    p.send("open", "legal", 409, **f)
    v = p.get("legal")["items"][0]
    assert not v["file"]["acknowledged"] and "body" not in str(v)
    assert all("member" not in e for e in v["audit"]["events"])
    assert all("member" in e for e in p.get()["items"][0]["audit"]["events"])
    p.send("withdraw", **new)
    p.send("open", "legal", 409, **new)
    assert "file" not in p.get("legal")["items"][0]


def test_native_revocation_and_departure_prevent_reads_and_replays(partner):
    p = partner
    p.bind()
    p.accept()
    key = str(uuid4())
    v = p.send("attach", text="Do not leak", reviewed=True, key=key)
    f = v["items"][0]["file"]
    ref = {"link": f["link"], "version": f["version"]}
    p.lab.directory(p.lab.row("legal", "partner", enabled=False), watermark=2)
    assert not p.get("legal")["items"]
    p.send("open", "legal", 403, **ref)
    p.send(
        "attach",
        text="Do not leak",
        reviewed=True,
        key=key,
        rev=v["revision"] - 1,
        status=403,
    )


def test_subcontract_extension_requires_two_different_identities_and_expires(
    partner, monkeypatch
):
    p = partner
    p.lab.send("claim", "legal", invite=p.iid)
    p.lab.send("award", invite=p.iid, explanation="Award")
    p.bind(template="subcontract")
    assert p.accept()["items"][0]["actions"] == ["read", "report"]
    pending = p.send("request", right="price", minutes=1)["items"][0]["temporary"]
    p.send("approve", extension=pending["id"], status=403)
    p.send("record", "legal", 403, right="price", reference="synthetic")
    v = p.send("approve", "editor", extension=pending["id"])
    assert "price" in v["items"][0]["actions"]
    p.send("record", "legal", right="price", reference="synthetic")
    later_at = org.clock() + timedelta(minutes=2)
    monkeypatch.setattr(org, "clock", lambda: later_at)
    assert p.get("legal")["items"][0]["temporary"]["state"] == "expired"
    p.send("record", "legal", 403, right="price", reference="synthetic")
    p.lab.send("withdraw", invite=p.iid)
    assert not p.get("legal")["items"]


def test_existing_link_closes_on_invitation_expiry_and_host_and_partner_audits_differ(
    partner, monkeypatch
):
    p = partner
    p.bind()
    p.accept()
    initial = p.send("attach", text="Never exported", reviewed=True)
    f = initial["items"][0]["file"]
    ref = {"link": f["link"], "version": f["version"]}
    external = p.send("audit", "legal")
    internal = p.send("audit")
    assert external["audience"] == "partner" and internal["audience"] == "host"
    assert "member" in str(internal) and "member" not in str(external)
    assert "Never exported" not in str((internal, external))
    p.send("audit", "finance", 403)
    p.send("audit", "legal", 422, mode="host")
    past = org.clock() + timedelta(hours=4)
    monkeypatch.setattr(org, "clock", lambda: past)
    p.send("open", "legal", 403, **ref)
    p.send("audit", "legal", 403)
    assert not p.get("legal")["items"]


def test_binding_collision_missing_project_and_optimistic_revision(partner):
    p = partner
    p.bind()
    new = p.invite("finance", "B", "new")
    p.bind(invite=new, status=409)
    p.bind(invite=new, partner_registration="GB:CCC")
    assert len(p.get()["items"]) == 2
    assert len(p.get("finance")["items"]) == 1
    p.send("accept", "legal", 409, rev=0, registration="GB:BBB", confirmed=True)
    p.accept()
    p.send("attach", text="Private", reviewed=False, status=403)
    p.send("attach", text="Not a text file\x00", reviewed=True, status=422)
    p.send("attach", text="first", reviewed=True)
    p.send("attach", text="second", reviewed=True, rev=3, status=409)
    p.send("attach", "finance", 403, text="wrong enterprise", reviewed=True)
    p.lab.send("withdraw", invite=p.iid)
    assert not p.get("legal")["items"] and p.get("finance")["items"][0]["lot"] == "B"
