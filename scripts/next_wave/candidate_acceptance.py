"""Explicit profile acceptance. Uses real team sessions, isolated temporary databases."""

# ruff: noqa: F401, F811
from uuid import uuid4

import pytest
from app.db.session import get_db
from app.main import app
from fastapi.testclient import TestClient
from team_candidate import create_app, evidence_app, host_app, partner_app
from test_commercial_v3_volumes import channel, desk, reader, team
from test_commercial_wave_partner import lab, office, partner


def client(factory):
    candidate = factory()
    candidate.dependency_overrides[get_db] = app.dependency_overrides[get_db]
    return TestClient(candidate)


def auth(response):
    return {"Authorization": response.request.headers["Authorization"]}


@pytest.mark.parametrize(
    "major,audience",
    [(2, None), (True, None), (5, "internal"), (4, "partner"), (4.0, None), (5, "")],
)
def test_no_fallback(major, audience):
    with pytest.raises(ValueError):
        create_app(major, audience=audience)


def test_conversion_and_navigation(reader):
    reader.new("Invoice reference", "Another section")
    path = reader.desk.url.removesuffix("/bidroom")
    url = path + "/review-lab/evidence"
    with client(evidence_app) as c:
        assert c.get(url).status_code == 401
        c.headers.update(auth(reader.desk.req("admin", "GET", url)))
        for leaf in ("/reference-preview", "/reference-ledger"):
            for method in ("GET", "POST"):
                r = c.request(method, path + leaf, json={"old": "confidential"})
                assert r.status_code == 410 and "confidential" not in r.text
                assert r.json()["detail"]["endpoint"] == url
        read = c.get(url)
        assert read.headers["X-AF-Contract"] == "4.49.0-alpha.1"
        assert read.headers["X-AF-Audience"] == "internal"
        body = {"lot": "A", "revision": read.json()["lots"][0]["revision"]}
        hit = c.post(
            url, json={**body, "action": "search", "terms": ["Invoice"]}
        ).json()["hits"][0]["address"]
        bad = c.post(
            url, json={**body, "action": "open", "address": {"ref": hit["ref"]}}
        )
        assert bad.status_code == 422 and hit["ref"] not in bad.text
        ok = c.post(
            url,
            json={
                **body,
                "action": "convert",
                "legacy": [{"document": hit["document"], "ref": hit["ref"]}],
            },
        )
        address = ok.json()["conversion"]["rows"][0]["address"]
        assert address == hit
        assert (
            c.post(url, json={**body, "action": "open", "address": address}).json()[
                "source"
            ]["text"]
            == "Invoice reference"
        )
        for route in (
            path + "/review-lab/partner",
            reader.desk.url,
            "/docs",
            "/openapi.json",
            url + "/",
        ):
            r = c.get(route, follow_redirects=False)
            assert r.status_code == 404 and "no-store" in r.headers["cache-control"]


def test_partner_domain_and_consent(partner):
    p = partner
    url = p.url
    with client(host_app) as host, client(partner_app) as guest:
        assert guest.get(url).status_code == 401
        a, b = [auth(p.req(who, "GET", url)) for who in ("admin", "legal")]
        assert guest.get(url, headers=b).status_code == 403
        p.bind()
        for c, allowed, denied, audience in (
            (host, a, b, "host"),
            (guest, b, a, "partner"),
        ):
            r = c.get(url, headers=allowed)
            assert r.status_code == 200
            assert r.headers["X-AF-Contract"] == "5.8.0-alpha.1"
            assert r.headers["X-AF-Audience"] == audience
            assert c.get(url, headers=denied).status_code == 403
            assert c.get(p.lab.url, headers=allowed).status_code == 404
            assert (
                c.get(url.replace("partner", "evidence"), headers=allowed).status_code
                == 404
            )
            assert (
                c.post(
                    url,
                    headers=denied,
                    json={
                        "action": "accept",
                        "revision": 0,
                        "params": {},
                        "idempotency_key": uuid4().hex,
                    },
                ).status_code
                == 403
            )
        params = {"invite": p.iid, "registration": "GB:BBB", "confirmed": True}
        body = {
            "action": "accept",
            "revision": guest.get(url, headers=b).json()["revision"],
            "idempotency_key": uuid4().hex,
            "params": params,
        }
        accepted = guest.post(url, headers=b, json=body)
        assert accepted.status_code == 200 and "migration" not in accepted.json()
        assert (
            guest.post(
                url,
                headers=b,
                json={
                    **body,
                    "action": "bind",
                    "idempotency_key": uuid4().hex,
                    "revision": accepted.json()["revision"],
                },
            ).status_code
            == 403
        )

        p.lab.directory(p.lab.row("legal", "partner", enabled=False), watermark=2)
        for attempt in (
            guest.get(url, headers=b),
            guest.post(url, headers=b, json=body),
        ):
            assert attempt.status_code == 403 and "GB:BBB" not in attempt.text
            assert "no-store" in attempt.headers["cache-control"]


@pytest.mark.parametrize(
    "major,audience,label",
    [
        (3, "internal", "3.40.0-alpha.1"),
        (4, "internal", "4.49.0-alpha.1"),
        (5, "host", "5.8.0-alpha.1"),
        (5, "partner", "5.8.0-alpha.1"),
    ],
)
def test_surfaces(major, audience, label):
    with TestClient(create_app(major, audience=audience)) as c:
        page = c.get("/console")
        assert page.status_code == 200 and "text/html" in page.headers["content-type"]
        assert "no-store" in page.headers["cache-control"]
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert (
            page.headers["X-AF-Contract"] == label
            and page.headers["X-AF-Audience"] == audience
        )
        routes = c.app.openapi()["paths"]

        def has(leaf):
            return any(p.endswith("/" + leaf) for p in routes)

        for leaf in (
            "issue-snapshot",
            "proof-inbox",
            "delta",
            "escalate-team",
            "legacy.json",
        ):
            assert has(leaf) == (major == 3)
        for leaf in (
            "retention",
            "evidence",
            "index",
            "scan-team",
            "counterexample",
            "runtime-check",
        ):
            assert has(leaf) == (major == 4)
        assert has("partner") == (major == 5)
        assert has("partner-departure") == (audience == "host")
        assert not any(has(leaf) for leaf in ("login", "organizations", "withdrawals"))
