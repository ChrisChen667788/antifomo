"""Team-scoped, database-backed evidence retention and legacy inventory."""

# ruff: noqa: F811, F401
from uuid import uuid4

from candidate_acceptance import auth, client, evidence_app
from test_commercial_v3_volumes import channel, desk, reader, team
from test_commercial_wave_partner import lab, office, partner


def test_legal_conflict_delivered_to_owner(reader, monkeypatch):
    reader.new("Invoice reference", "Another section")
    path = reader.desk.url.removesuffix("/bidroom") + "/review-lab/"
    url = path + "retention"
    with client(evidence_app) as c:
        a, b = (
            auth(reader.desk.req(role, "GET", path + "evidence"))
            for role in ("admin", "editor")
        )
        basis = c.get(path + "evidence", headers=a).json()["lots"][0]["revision"]
        hit = c.post(
            path + "evidence",
            headers=a,
            json={
                "lot": "A",
                "revision": basis,
                "action": "search",
                "terms": ["Invoice"],
            },
        ).json()["hits"][0]["address"]
        body = {
            "action": "report",
            "address": hit,
            "idempotency_key": uuid4().hex,
            "keep_until": "2035-01-01T00:00:00Z",
            "erase_by": "2030-01-01T00:00:00+08:00",
        }
        assert (
            c.post(url, json={**body, "keep_until": None}, headers=b).status_code == 422
        )
        assert (
            c.post(
                url, json={**body, "erase_by": "2031-01-01T00:00:00"}, headers=b
            ).status_code
            == 422
        )
        assert (
            c.post(
                url, json={**body, "address": {**hit, "revision": "0" * 64}}, headers=b
            ).status_code
            == 409
        )
        assert (
            c.post(
                url,
                json={**body, "address": {**hit, "project_id": str(uuid4())}},
                headers=b,
            ).status_code
            == 403
        )
        sent = c.post(url, json=body, headers=b)
        assert sent.status_code == 200, sent.text[:150]
        assert sent.json() == c.post(url, json=body, headers=b).json()
        assert c.get(url, headers=b).status_code == 403
        notice = c.get(url, headers=a)
        assert "Invoice" not in notice.text and len(notice.json()["items"]) == 1
        row = notice.json()["items"][0]
        assert (
            row["current"] and not row["acknowledged"] and row["recipient"] == "owner"
        )
        ack = {
            "action": "ack",
            "ticket": row["ticket"],
            "expected": 1,
            "idempotency_key": uuid4().hex,
        }
        assert c.post(url, json=ack, headers=b).status_code == 403
        receipt = c.post(url, json=ack, headers=a).json()
        assert (
            receipt["acknowledged"]
            and receipt["status"] == "frozen"
            and not receipt["can_delete"]
        )
        assert (
            c.post(
                url, json={**ack, "idempotency_key": uuid4().hex}, headers=a
            ).status_code
            == 409
        )
        assert c.delete(url, headers=a).status_code == 405
        assert c.get(url, headers=a).json()["items"][0]["revision"] == 2
        endpoint = (
            "/api/commercial/spaces/"
            + hit["space_id"]
            + "/review-lab/partner-migration"
        )
        response = c.get(endpoint, headers=a)
        assert response.status_code == 200
        assert "Invoice" not in response.text
        info = next(
            x for x in response.json()["projects"] if x["project"] == hit["project_id"]
        )
        assert hit["document"] in info["volumes"][0]["documents"]
        assert c.get(endpoint, headers=b).status_code == 403
        from app.services import commercial_wave_evidence as live

        old = live.snapshot

        def changed(*args):
            _, rows = old(*args)["A"]
            return {"A": ("0" * 64, rows)}

        monkeypatch.setattr(live, "snapshot", changed)
        assert c.post(url, json=ack, headers=a).status_code == 409
        assert not c.get(url, headers=a).json()["items"][0]["current"]
        monkeypatch.setattr(live, "snapshot", old)
        assert (
            c.get(endpoint, params={"after": hit["project_id"]}, headers=a).json()[
                "projects"
            ]
            == []
        )


def test_visible_invites_in_migration(partner):
    p = partner
    endpoint = (
        "/api/commercial/spaces/"
        + p.lab.w["ids"]["space"]
        + "/review-lab/partner-migration"
    )
    with client(evidence_app) as c:
        owner = auth(p.req("admin", "GET", p.url))
        guest = auth(p.req("legal", "GET", p.url))
        assert c.get(endpoint, headers=guest).status_code == 403
        result = c.get(endpoint, headers=owner)
        assert result.status_code == 200
        assert not result.json()["mutated"]
        assert any("A" in x["legacy_lots"] for x in result.json()["projects"])
        assert c.get(endpoint, headers=owner, params={"limit": 51}).status_code == 422


def test_team_hold_survives_permission_snapshot(tmp_path):
    import derived_store as store
    import pytest
    from app.review.references import Address
    from test_derived_store import project as sample
    from test_derived_store import withdrawn

    doc = sample()
    path = tmp_path / "controlled"
    store.initialize(path, doc)
    store.sync(path, doc)
    address = Address.model_validate(doc["address"])
    with pytest.raises(ValueError):
        store.freeze_team_store(path, "not-owner", address)
    store.freeze_team_store(path, doc["subject"], address)
    doc["as_of"] = store.stamp(store.now())
    store.sync(path, doc)
    store.sync(path, withdrawn(doc))
    assert store.sweep(path) == {"held": True, "processed": 0}
    assert store.verify(path)["held"]
