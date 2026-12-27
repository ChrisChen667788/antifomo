"""Organization HTTP tests, ephemeral migrated team only. No external grant or send."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.services import commercial_v5_org as org
from fastapi import HTTPException
from test_r5_commercial_journey import team  # noqa: F401
from test_r21_promises import office  # noqa: F401


def uid():
    return str(uuid4())


def later(hours=1):
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


@pytest.fixture
def lab(office):  # noqa: F811
    w = office
    ids = w["ids"]
    url = f"/api/commercial/spaces/{ids['space']}/organizations"
    a, b = uid(), uid()
    request = w["request"]
    oid = w["opp"]["id"]

    def read(person="admin", org_id=a, status=200):
        r = request(person, "GET", url + ("?organization=" + org_id if org_id else ""))
        assert r.status_code == status, r.text
        if status == 200:
            assert "no-store" in r.headers["cache-control"]
        return r.json()

    def send(kind, person="admin", status=200, org_id=a, rev=None, **fields):
        view = read("admin", org_id if kind != "init" else None)
        r = request(
            person,
            "POST",
            url,
            {
                "organization": org_id,
                "expected_revision": rev if rev is not None else view["revision"],
                "authority_revision": view.get("authority_revision", 0),
                "idempotency_key": uid(),
                "change": {"kind": kind, **fields},
            },
        )
        assert r.status_code == status, (kind, r.text)
        return r.json()

    admin = send("init", name="North")["membership"]

    def row(name, role="staff", **kw):
        return {
            "external": "hr-" + name,
            "account": ids[name],
            "display": name,
            "unit": "Unit",
            "role": role,
            **kw,
        }

    def directory(*rows, watermark=1, complete=False, org_id=a):
        v = send(
            "directory",
            source="HR",
            members=rows,
            watermark=watermark,
            complete=complete,
            org_id=org_id,
        )
        key = next(reversed(v["proposals"]))
        return send("confirm", proposal=key, org_id=org_id)

    def setup():
        v = directory(
            row("editor", "reviewer"),
            row("manager", "reviewer"),
            row("service"),
            row("legal", "partner"),
            row("finance", "partner"),
        )
        mapped = {m["display"]: i for i, m in v["members"].items() if i != admin}
        mapped["admin"] = admin
        for name, i in mapped.items():
            send(
                "verify",
                "editor" if name == "admin" else "admin",
                member=i,
                natural=name,
                evidence="HR ticket",
            )
        send("project", project=oid)
        return mapped

    return type("Lab", (), locals())


def test_500_501_isolation_directory_preview_and_recovery(lab):
    l = lab
    before = l.send("backup")
    assert before["backup_count"] > 0
    for _ in range(2):
        assert l.send("backfill")["legacy_count"] == before["backup_count"]
    paused = l.send("rollback")
    assert paused["paused"] and not paused["legacy_count"]
    l.send("backup", status=409)
    assert l.send("resume")["backup_count"] == before["backup_count"]
    v = l.directory(l.row("editor", display="same"), l.row("service", display="same"))
    assert len(v["members"]) == 3
    v = l.directory(l.row("editor", display="changed"), watermark=2)
    assert len(v["members"]) == 3 and all(m["active"] for m in v["members"].values())
    l.send(
        "directory",
        source="HR",
        watermark=2,
        complete=False,
        members=[l.row("editor")],
        status=409,
    )
    l.send("init", name="North", org_id=l.b)
    l.read("editor", l.b, 403)
    assert len(l.read("editor", None)["organizations"]) == 1
    l.send("backfill", status=409)
    assert all(
        e["organization"] == l.a and e["delivery"] == "disabled"
        for e in l.read()["events"]
    )
    l.read("external", l.a, 403)


def test_502_503_movement_stale_proposal_departure_handover(lab):
    l = lab
    ids = l.setup()
    v = l.send("duty", project=l.oid, duty="approval", owner=ids["service"])
    duty = next(iter(v["duties"]))
    v = l.send(
        "move",
        member=ids["service"],
        unit="Operations",
        starts=later(-1),
        ends=later(1),
    )
    move = next(iter(v["proposals"]))
    assert v["proposals"][move]["affected"] == [duty]
    v = l.directory(l.row("service", enabled=False), watermark=2)
    assert v["duties"][duty]["needs_owner"]
    l.send("confirm", proposal=move, status=409)
    l.read("service", l.a, 403)
    l.send("handover", duty=duty, candidate=ids["editor"], until=later())
    l.send("receive", "manager", duty=duty, status=403)
    assert (
        l.send("receive", "editor", duty=duty)["duties"][duty]["owner"] == ids["editor"]
    )
    v = l.send(
        "move", member=ids["editor"], unit="Ops", starts=later(-1), ends=later(1)
    )
    confirmed = l.send("confirm", proposal=next(iter(v["proposals"])))
    assert confirmed["members"][ids["editor"]]["unit"] == "Ops"


def test_504_505_508_509_emergency_audit_and_history(lab):
    l = lab
    ids = l.setup()
    field = "delivery_note"
    v = l.send(
        "emergency", grantee=ids["service"], project=l.oid, field=field, until=later()
    )
    key = next(iter(v["emergency"]))
    l.send("approve", "editor", request=key)
    use = {"request": key, "project": l.oid, "field": field, "note": "handover"}
    l.send("use", "service", status=403, **use)
    l.send(
        "verify", member=ids["manager"], natural="service", evidence="alternate account"
    )
    l.send("approve", "manager", status=403, request=key)
    v = l.send("approve", "admin", request=key)
    rev = v["revision"]
    l.send("use", "service", **use)
    l.send("use", "service", rev=rev, status=409, **use)
    l.send("use", "service", status=403, **use)
    v = l.send("audit", until=later())
    audit = next(iter(v["audits"]))
    l.send("attest", "editor", audit=audit, members=[ids["editor"]], status=403)
    l.send("attest", "editor", audit=audit, members=[ids["service"]])
    old = next(e for e in l.read()["events"] if e["kind"] == "use")

    def replay(key):
        r = l.request("admin", "GET", f"{l.url}?organization={l.a}&event_id={key}")
        assert r.status_code == 200, r.text
        return r.json()

    assert replay(old["id"])["project"] == l.oid
    assert replay(uid()) == {"decision": "unknown"}
    assert "events" not in l.read("service")


def test_506_507_local_shifts_dst_leave_and_exclusive_loan(lab):
    l = lab
    for local in ("2026-03-08T02:10", "2026-11-01T01:10"):
        with pytest.raises(HTTPException):
            org.resolve(local, "America/New_York", None)
    assert org.resolve("2026-11-01T01:10", "America/New_York", -240) != org.resolve(
        "2026-11-01T01:10", "America/New_York", -300
    )
    l.send("init", org_id=l.b, name="South")
    day = datetime.now(UTC).replace(
        hour=22, minute=0, second=0, microsecond=0
    ) + timedelta(days=3)
    end = day + timedelta(hours=6)
    v = l.send(
        "shift",
        member=l.admin,
        starts=day.replace(tzinfo=None).isoformat(),
        ends=end.replace(tzinfo=None).isoformat(),
        zone="UTC",
    )
    shift = next(iter(v["shifts"]))
    assert len(v["shifts"][shift]["segments"]) == 2
    l.send("leave", shift=shift, day=end.date().isoformat())
    l.send(
        "loan",
        shift=shift,
        borrower=l.b,
        starts=day.isoformat(),
        ends=end.isoformat(),
        status=409,
    )
    for _ in range(2):
        l.send(
            "loan",
            shift=shift,
            borrower=l.b,
            starts=day.isoformat(),
            ends=(day + timedelta(hours=1)).isoformat(),
        )
    inbound = l.read("admin", l.b)["inbound"]
    assert all(r["available"] and "member" not in r for r in inbound)
    l.send("book", org_id=l.b, lender=l.a, loan=inbound[0]["loan"])
    l.send("book", org_id=l.b, lender=l.a, loan=inbound[1]["loan"], status=409)


def test_510_514_partner_overlap_consortium_and_isolated_material(lab):
    l = lab
    ids = l.setup()
    keys = []
    for name in ("legal", "finance"):
        v = l.send(
            "agreement",
            partner=name,
            name="same",
            region="GB",
            product="AI",
            until=later(6),
        )
        args = {
            "agreement": next(reversed(v["agreements"])),
            "member": ids[name],
            "project": l.oid,
            "lot": "A",
            "process": "P",
            "region": "GB",
            "product": "AI",
            "until": later(3),
            "actions": ["read", "claim", "supply"],
        }
        l.send("invite", status=422, **{**args, "region": "SG"})
        v = l.send("invite", **args)
        iid = next(reversed(v["invitations"]))
        keys.append(iid)
        partner = l.send("claim", name, invite=iid)
        assert list(partner["invitations"]) == [iid] and "agreements" not in partner
    winner, _other = keys
    assert all(r["conflict"] for r in l.read()["invitations"].values())
    l.send("award", invite=winner, explanation="Original relationship")
    agreement = l.read()["invitations"][winner]["agreement"]
    parties = [
        {"agreement": agreement, "duty": d, "certificate_until": later(4)}
        for d in ["lead", "sign", "implement", "service"]
    ]
    l.send(
        "consortium", invite=winner, through=later(1), parties=parties[1:], status=422
    )
    l.send(
        "consortium",
        invite=winner,
        through=later(1),
        parties=[*parties[:-1], {**parties[-1], "parent": agreement}],
        status=422,
    )
    l.send("consortium", invite=winner, through=later(1), parties=parties)
    signal = l.w["signal"]
    args = {
        "invite": winner,
        "source_revision": signal["revision_id"],
        "span": signal["spans"][0]["id"],
        "template": "Evidence",
        "clause": "independent verification",
    }
    l.send("request", status=422, **{**args, "clause": "invented"})
    v = l.send("request", **args)
    key = next(iter(v["requests"]))
    l.send("supply", "finance", status=403, request=key, text="not my lot")
    l.send("supply", "legal", request=key, text="own certificate")
    l.send("review", "editor", request=key, approved=True, internal_note="private")
    partner = l.read("legal")
    assert partner["requests"][key]["status"] == "checked" and "private" not in str(
        partner
    )
    l.send("withdraw", invite=winner)
    assert not l.read("legal")["invitations"]
    l.send("supply", "legal", request=key, text="old tab", status=403)


def test_515_519_rate_delivery_least_disclosure_and_retirement(lab):
    l = lab
    ids = l.setup()
    v = l.send(
        "agreement",
        partner="agent",
        name="ACME",
        region="GB",
        product="AI",
        until=later(10),
    )
    aid = next(iter(v["agreements"]))
    v = l.send(
        "invite",
        agreement=aid,
        member=ids["legal"],
        project=l.oid,
        lot="A",
        process="P",
        region="GB",
        product="AI",
        actions=["read", "claim", "supply", "price", "report"],
        until=later(8),
    )
    iid = next(iter(v["invitations"]))
    l.send("claim", "legal", invite=iid)
    l.send("award", invite=iid, explanation="Original relationship")
    parties = [
        {"agreement": aid, "duty": d, "certificate_until": later(7)}
        for d in ["lead", "sign", "implement", "service"]
    ]
    l.send("consortium", invite=iid, through=later(6), parties=parties)
    l.send("correct", invite=iid, until=later(2), zone="Europe/London")
    l.send(
        "rate",
        invite=iid,
        tier="A",
        currency="GBP",
        low=20,
        high=30,
        floor=40,
        until=later(3),
        status=422,
    )
    l.send(
        "rate",
        invite=iid,
        tier="A",
        currency="GBP",
        low=20,
        high=30,
        floor=10,
        until=later(3),
    )
    assert "floor" not in l.read("legal")["rates"][iid]
    b = l.send("dispatch", invite=iid, batch="01", recipient=ids["editor"])
    batch = next(iter(b["deliveries"]))
    l.send("accept", "editor", batch=batch, status=403)
    l.send("report", "legal", batch=batch)
    assert l.send("accept", "editor", batch=batch)["deliveries"][batch]["accepted"]
    preview = l.send("package", invite=iid, columns=["currency", "low"], until=later())
    key = next(iter(preview["packets"]))
    l.send("sign", package=key)
    l.send("deliver", package=key, status=403)
    l.send("sign", "editor", package=key)
    l.send("deliver", package=key)
    assert l.read("legal")["packets"][key]["content"] == {"currency": "GBP", "low": 20}
    retired = l.send("retire", agreement=aid)
    assert retired["packets"][key]["status"] == "recall_pending"
    assert l.read("legal")["packets"] == {}


def test_520_529_isolated_exchange_dedup_retry_merge_and_switch(lab):
    l = lab
    l.setup()
    config = {
        "purpose": "pilot",
        "object_type": "deal",
        "columns": ["stage", "currency", "amount", "deadline"],
        "zone": "Asia/Singapore",
    }
    one = l.send("instance", name="primary", **config)
    iid = next(iter(one["instances"]))
    m = l.send("map", instance=iid, project=l.oid, external="X", until=later(10))
    key = next(iter(m["mappings"]))
    l.send("draft", mapping=key, values={"amount": "0"}, reason="bad", status=422)
    l.send("draft", mapping=key, values={"status": "open"}, reason="bad", status=422)
    values = {"currency": "SGD", "amount": "0", "deadline": "2030-05-04T12:00:00+01:00"}
    v = l.send("draft", mapping=key, values=values, reason="Confirm quote")
    event = next(iter(v["outbox"]))
    assert v["outbox"][event]["values"]["amount"] == "0.00"
    assert v["outbox"][event]["values"]["deadline"] == "2030-05-04T19:00:00+08:00"
    l.send("authorise", event=event, status=403)
    l.send("authorise", "editor", event=event)
    assert not l.send("dispatch_event", event=event, simulate_timeout=True)["receipts"]
    assert len(l.send("retry", event=event)["receipts"]) == 1
    assert len(l.send("retry", event=event)["receipts"]) == 1

    def inbound(seq, amount):
        return l.send(
            "receive_event",
            mapping=key,
            external_event="id" + str(seq),
            sequence=seq,
            values={"amount": amount, "currency": "SGD"},
        )["mappings"][key]

    assert inbound(2, "20")["watermark"] == 0
    assert inbound(1, "10")["local"]["amount"] == "20.00"
    assert inbound(2, "20")["watermark"] == 2
    l.send(
        "draft",
        mapping=key,
        values={"currency": "SGD", "amount": "25"},
        reason="New quote",
    )
    delta = inbound(3, "30")
    assert delta["conflicts"]["amount"] == {
        "local": "25.00",
        "remote": "30.00",
        "base": "20.00",
    }
    l.send(
        "resolve",
        mapping=key,
        field="amount",
        basis="stale",
        choice="local",
        status=409,
    )
    l.send(
        "resolve", mapping=key, field="amount", basis=delta["basis"], choice="remote"
    )
    v = l.send("instance", name="secondary", shadow_of=iid, **config)
    other = next(reversed(v["instances"]))
    l.send("control", instance=iid, interval=0, maximum=3, paused=True)
    l.send("switch", instance=iid, target=other, status=409)
    l.send("map", instance=other, project=l.oid, external="X", until=later(12))
    v = l.send("switch", instance=iid, target=other)
    assert v["instances"][other]["active"] and not v["instances"][iid]["active"]
    l.send("control", instance=other, paused=True, interval=0, maximum=3)
    l.send("switch", instance=other, target=iid)
    assert inbound(3, "9")["quarantine"] == ["id3"]
