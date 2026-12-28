"""Exercise a live legacy manifest and a revision-specific counterexample."""

# ruff: noqa: F401,F811
from uuid import uuid4

import retrieval_trial
from candidate_acceptance import auth, client, evidence_app
from team_candidate import operations_app
from test_commercial_reference_preview import (
    channel,
    desk,
    enable_rehearsal,
    get,
    post,
    team,
)


def test_old_documents(desk):
    desk.edition()
    old = get(desk)
    route = desk.url.removesuffix("/bidroom") + "/review-lab/legacy.json"
    with client(operations_app) as c:
        a = auth(desk.req("admin", "GET", desk.url))
        b = auth(desk.req("editor", "GET", desk.url))
        assert c.get(route, headers=b).status_code == 403
        live = c.get(route, headers=a)
        assert (
            live.status_code == 200
            and "attachment" in live.headers["content-disposition"]
        )
        assert live.json()["pending"] and all(
            len(r["document"]) == 64 for r in live.json()["pending"]
        )
        assert post(desk, old).status_code == 200
        after = c.get(route, headers=a).json()
        assert after["mapped"] > live.json()["mapped"] and len(after["pending"]) < len(
            live.json()["pending"]
        )


def test_counterexample():
    with retrieval_trial.sandbox(reviewer=True) as t, client(evidence_app) as c:
        published = t.publish()
        url = t.target + "/lessons/methods"
        path = t.w["path"] + "/review-lab/counterexample"
        staff = t.target + "/staffing"
        revision = t.req("admin", "GET", staff).json()["revision"]
        grant = t.req(
            "admin",
            "POST",
            staff,
            {
                "action": "grant",
                "role": "manager",
                "user_id": t.w["ids"]["manager"],
                "expected_revision": revision,
                "idempotency_key": uuid4().hex,
            },
        )
        assert grant.status_code == 200
        data = {"version": 2, "region": "CN", "method_id": published["id"]}

        def send(action, revision, who="admin"):
            r = t.req(
                who,
                "POST",
                url,
                {
                    **data,
                    "idempotency_key": uuid4().hex,
                    "action": action,
                    "expected_revision": revision,
                    "outcome": "unknown" if revision == 0 else "rework",
                },
            )
            assert r.status_code == 200, r.text[:115]
            return r.json()

        a, b = (auth(t.req(role, "GET", url)) for role in ("admin", "manager"))
        used = send("select", 0)
        body = {
            "method": published["id"],
            "version": 2,
            "target": str(t.oid),
            "use": used["id"],
            "idempotency_key": uuid4().hex,
        }
        send("verify", 1)
        assert c.post(path, headers=b, json=body).status_code == 409
        send("review", 2, "manager")
        assert c.post(path, headers=a, json=body).status_code in [403, 409]
        assert c.post(path, headers=b, json={**body, "version": 1}).status_code == 409
        result = c.post(path, headers=b, json=body)
        assert result.status_code == 200, result.text[:120]
        assert result.json()["revision"] == 3
        assert c.post(path, headers=b, json=body).json() == result.json()
        assert not t.req("admin", "GET", url).json()["suggestions"]
        assert retrieval_trial.summary(t)["methods"] == 0
