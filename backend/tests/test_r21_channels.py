"""All fixtures are synthetic. FTS HTTP is intercepted before any access to the public network."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.services import commercial_channels as service
from app.services import commercial_channels_uk as uk
from test_commercial_r7_radar import capture, ok, project, restrict, source
from test_r5_commercial_journey import team  # noqa: F401

STAMP = datetime(2026, 6, 1, tzinfo=UTC)
OCID = "ocds-h6vhtk-123456"


def notice(number=1, tag="tender", status="active"):
    return {
        "id": f"{number:06d}-2026",
        "ocid": OCID,
        "date": f"2026-05-{number:02d}T13:00:00+01:00",
        "tag": [tag],
        "parties": [{"name": "Not shared"}],
        "tender": {
            "status": status,
            "title": "Example procurement",
            "value": {"amount": 104.23, "amountGross": 119, "currency": "GBP"},
            "lots": [
                {"id": "Lot 1", "title": "Test"},
                {"id": "2", "value": {"amount": 79.5, "currency": "EUR"}},
            ],
            "items": [{"relatedLot": "Lot 1"}],
            "tenderPeriod": {"endDate": "2026-11-30T10:20:00Z"},
            "enquiryPeriod": {"endDate": "2026-07-12T09:01:30+01:00"},
        },
    }


def raw(*rows, **overrides):
    return json.dumps(
        dict(
            {"uri": uk.fts.ENDPOINT + "/" + OCID, "version": "1.1", "releases": rows},
            **overrides,
        )
    ).encode()


def test_linked_process_preserves_identity_money_dates_scope():
    former, current = notice(), notice(2, "tenderUpdate")
    current["tender"]["value"]["amount"] = 118
    current["tender"]["lots"][0]["tenderPeriod"] = {"endDate": "2026-12-08T00:05:00Z"}
    current["tender"]["lots"].pop()
    item = uk.projection(raw(current, former), OCID)
    assert item["fingerprint"] == uk.projection(raw(former, current), OCID)["fingerprint"]
    assert "Not shared" not in str(item)
    first = item["notices"][0]
    assert first["budget"] == {
        "currency": "GBP",
        "amount": "104.23",
        "amount_gross": "119",
    }
    assert first["lots"][0]["budget"] is None
    assert first["lots"][1]["budget"] == {
        "currency": "EUR",
        "amount": "79.5",
        "amount_gross": None,
    }
    assert first["lots"][0]["enquiry"].endswith("+01:00")
    result = uk.triage(item, STAMP)
    lead, gone = result["current"]
    assert result["budget_changed"] and "deadline" in lead["changes"]
    assert lead["lot"] == "Lot 1" and lead["decision"] == "review_change"
    assert gone["decision"] == "missing_lot" and not gone["deadline"]


def test_ambiguous_release_never_treated_as_actionable():
    first, other = notice(), notice(2)
    other["date"] = first["date"]
    assert uk.triage(uk.projection(raw(first, other), OCID), STAMP)["current"][0]["decision"] == "ambiguous"
    for data in (
        raw(first, first),
        raw(first, links={"next": "https://example.org"}),
        raw(other, uri="https://example.org"),
        raw(dict(first, ocid=OCID + "x")),
    ):
        with pytest.raises(ValueError):
            uk.projection(data, OCID)
    for value in (
        "2026-01-01T12:00:00",
        "2026-01-01T12:00:00-00:00",
        "2026-05-01",
        "bogus",
    ):
        assert uk.clock(value) is None
    with pytest.raises(ValueError):
        uk.capture_process("../x")


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("planning", "watch"),
        ("tender", "screen"),
        ("award", "closed"),
        ("tenderUpdate", "review_change"),
        ("tenderCancellation", "withdrawn"),
    ],
)
def test_queue_stages(tag, expected):
    x = uk.projection(raw(notice(tag=tag)), OCID)
    assert uk.triage(x, STAMP)["current"][0]["decision"] == expected


def test_different_lot_cutoffs():
    row = notice()
    row["tender"]["lots"][1]["tenderPeriod"] = {"endDate": "2026-11-03T15:00"}
    x = uk.projection(raw(row), OCID)
    at = datetime.fromisoformat("2026-11-30T10:20:00Z")
    assert [r["decision"] for r in uk.triage(x, at)["current"]] == [
        "past",
        "missing_time",
    ]


@pytest.fixture
def channel(team, monkeypatch):  # noqa: F811
    req, ids = team
    tender = source(team, "procurement")
    signal = capture(req, tender, "测试投标", "published", "模拟的海外采购项目，交由销售跟踪。")
    deal = project(team, signal)
    path = "/api/commercial/opportunities/" + deal["id"]
    url = path + "/channels"
    values = {
        "req": req,
        "ids": ids,
        "source": tender,
        "deal": deal,
        "url": url,
        "preview": url + "/uk/" + OCID,
        "rows": [notice()],
    }
    monkeypatch.setattr(service, "clock", lambda: STAMP)
    monkeypatch.setattr(uk, "capture_process", lambda process: raw(*values["rows"]))
    initial = req("admin", "GET", url)
    assert "no-store" in initial.headers["Cache-Control"]
    data = ok(initial)

    def cmd(action, actor="admin", code=200, **kw):
        body = {
            "expected_revision": data["revision"],
            "signal_revision": data["signal_revision"],
            "idempotency_key": uuid4().hex,
            "action": action,
        }
        body.update(kw)
        response = req(actor, "POST", url, body)
        assert response.status_code == code, response.text
        if code == 200:
            data.update(ok(response))
            return deepcopy(data)
        return response.json()

    def staff(person, role, action="grant"):
        route = path + "/staffing"
        rev = ok(req("admin", "GET", route))["revision"]
        return ok(
            req(
                "admin",
                "POST",
                route,
                {
                    "user_id": ids[person],
                    "role": role,
                    "action": action,
                    "expected_revision": rev,
                    "idempotency_key": uuid4().hex,
                },
            )
        )

    values.update(cmd=cmd, staff=staff)
    return values


INVITE = {
    "network": "aws",
    "partner": "CL-1",
    "reference": "IN-42",
    "expires": "2026-06-02T08:00:00+08:00",
    "permission": "status_only",
}


def test_uk_link_rechecks_and_blocks_revoked_sources(channel):
    c = channel
    req, cmd = c["req"], c["cmd"]
    assert req("external", "GET", c["url"]).status_code in (403, 404)
    assert req("editor", "GET", c["url"]).status_code == 403
    assert req("admin", "GET", c["preview"]).status_code == 409
    cmd("region", market="GB")
    preview = ok(req("admin", "GET", c["preview"]))
    linked = cmd("link", ocid=OCID, fingerprint=preview["fingerprint"])
    assert linked["uk"]["current"][0]["decision"] == "screen"
    item = cmd("invite", **INVITE, lot="Lot 1")["referrals"][0]
    cmd("region", code=409, market="SG")
    c["rows"].append(notice(2, "tenderCancellation"))
    cmd("link", ocid=OCID, fingerprint=preview["fingerprint"], code=409)
    latest = ok(req("admin", "GET", c["preview"]))
    saved = cmd("link", ocid=OCID, fingerprint=latest["fingerprint"])
    assert saved["referrals"][0]["issue"] == "changed"
    cmd("take", code=409, referral=item["id"])
    cmd("recheck", code=409, referral=item["id"])
    cmd("invite", code=409, **dict(INVITE, reference="IN-22"), lot="2")
    c["staff"]("editor", "partner")
    assert ok(req("editor", "GET", c["url"]))["uk"]["current"][0]["decision"] == "withdrawn"
    restrict(req, c["source"])
    assert req("editor", "GET", c["url"]).status_code in (403, 404)
    assert req("editor", "GET", c["preview"]).status_code in (403, 404)
    cmd("withdraw", actor="editor", referral=item["id"], code=403)


def test_invite_retry_and_competing_partners(channel):
    c = channel
    cmd = c["cmd"]
    cmd("region", market="SG")
    body = dict(**INVITE, idempotency_key="retry", expected_revision=1)
    first = cmd("invite", **body)
    assert cmd("invite", **body)["revision"] == 2
    cmd("invite", code=409, **dict(INVITE, partner="SECOND", reference="in-42"))
    one = first["referrals"][0]["id"]
    two = cmd("invite", **dict(INVITE, partner="SECOND", reference="other"))["referrals"][1]["id"]
    cmd("take", referral=one)
    cmd("take", referral=two, code=409)
    cmd("withdraw", referral=one)
    assert cmd("take", referral=two)["referrals"][1]["state"] == "taken"
    cmd("take", referral=one, code=409)
    cmd("decline", referral=two, code=409)


@pytest.mark.parametrize("holder", ["ours", "partner"])
def test_registration_check_requires_legal_authority(channel, holder):
    c = channel
    cmd = c["cmd"]
    cmd("region", market="SG")
    rid = cmd("invite", **INVITE)["referrals"][0]["id"]
    cmd("take", referral=rid)
    review = {"referral": rid, "approval": "FILE42", "contracting": holder}
    cmd("attest", code=403, **review)
    c["staff"]("admin", "legal")
    cmd("attest", code=403, **review)
    c["staff"]("editor", "legal")
    cmd("attest", "editor", **review)
    cmd("eligible", code=403, referral=rid)
    c["staff"]("admin", "partner")
    if holder == "partner":
        cmd("eligible", code=409, referral=rid)
    else:
        done = cmd("eligible", referral=rid)
        assert done["referrals"][0]["internal_status"] and not done["external_action"]
        c["staff"]("editor", "legal", "deny")
        changed = ok(c["req"]("admin", "GET", c["url"]))["referrals"][0]
        assert changed["issue"] == "changed" and changed["internal_status"] is None
        renewed = cmd("recheck", referral=rid)["referrals"][0]
        assert "approval" not in renewed and renewed["state"] == "received"
    removed = cmd("withdraw", referral=rid)["referrals"][0]
    assert removed["issue"] == "withdrawn" and removed["internal_status"] is None


def test_expiry_and_minimisation(channel, monkeypatch):
    c = channel
    cmd = c["cmd"]
    cmd("region", market="SG")
    cmd("invite", code=422, **dict(INVITE, expires="2026-06-01T12:00"))
    cmd("invite", code=422, **dict(INVITE, expires="2026-06-01T08:00+08:00"))
    cmd("invite", code=422, **dict(INVITE, customer_name="not allowed"))
    cmd("invite", code=422, **dict(INVITE, partner="name@example.org"))
    item = cmd("invite", **INVITE)["referrals"][0]
    monkeypatch.setattr(service, "clock", lambda: STAMP + timedelta(days=1))
    cmd("take", referral=item["id"], code=409)
    assert ok(c["req"]("admin", "GET", c["url"]))["referrals"][0]["issue"] == "expired"


def test_same_provider_reference_across_projects(channel):
    c = channel
    req, deal = c["req"], c["deal"]
    c["cmd"]("region", market="SG")
    c["cmd"]("invite", **INVITE)
    independent = capture(req, c["source"], "第二批试点", "independent", "第二批样例，验证伙伴单号去重。")
    other = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": c["ids"]["space"],
                "account_id": deal["account_id"],
                "signal_id": independent["id"],
                "title": "独立项目",
                "owner_id": c["ids"]["editor"],
                "next_action": "核实资格",
                "reason": "合成演练",
                "idempotency_key": "opp_other",
            },
        )
    )
    assert other["id"] != deal["id"]
    url = f"/api/commercial/opportunities/{other['id']}/channels"
    initial = ok(req("admin", "GET", url))
    base = {
        "signal_revision": initial["signal_revision"],
        "expected_revision": 0,
        "idempotency_key": "region",
    }
    ok(req("admin", "POST", url, dict(base, action="region", market="GB")))
    body = dict(base, action="invite", expected_revision=1, idempotency_key="dupe", **INVITE)
    result = req("admin", "POST", url, dict(body, reference="in-42"))
    assert result.status_code == 409 and deal["id"] not in result.text
    ok(req("admin", "POST", url, dict(body, network="direct", idempotency_key="ok")))


def test_unusual_public_lot_references_keep_history_without_disclosing_names():
    old, new = notice(), notice(2, "tenderUpdate")
    odd = "Synthetic training organisation (regional), division A & B" + " North" * 4 + "\u00a0"
    for item in (old, new):
        item["tender"]["lots"][0].update(id=odd, title=odd)
        item["tender"]["items"][0]["relatedLot"] = odd
    old["tender"]["lots"][0]["status"] = "cancelled"
    history = uk.projection(raw(new, old), OCID)
    assert "Synthetic training" not in str(history)
    prior, current = history["notices"]
    first = prior["lots"][0]
    assert first["lot"].startswith("~") and first["lot"] == current["lots"][0]["lot"]
    assert first["stage"] == "withdrawn" and current["stage"] == "update" and not first["unmapped"]
    assert uk.lot_reference(OCID + "a", odd) != first["lot"] != uk.lot_reference(OCID, odd.strip())
    assert uk.triage(history, STAMP)["current"][0]["decision"] == "verify_reference"
    assert not service._lot_state({"uk": history}, first["lot"], STAMP)
    standalone = uk.triage(uk.projection(raw(old), OCID), STAMP)
    assert [r["decision"] for r in standalone["current"]] == ["withdrawn", "screen"]
    for bad in (odd + "\n", "~fakelabel", "x" * 193, None, "https://example.org", odd):
        invalid = deepcopy(new)
        invalid["tender"]["lots"][1]["id"] = bad
        with pytest.raises(ValueError):
            uk.projection(raw(invalid), OCID)
