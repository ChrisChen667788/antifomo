"""Real logins and native directory transitions on a disposable in-memory copy."""

from uuid import UUID, uuid4

import pytest
from app.db.session import get_db
from app.main import app
from app.models.commercial_identity import (
    CommercialCredential as Credential,
)
from app.models.commercial_identity import (
    CommercialSession as Login,
)
from app.models.decision_studio_entities import (
    KnowledgeSpace,
)
from app.models.decision_studio_entities import (
    KnowledgeSpaceMembership as Member,
)
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from partner_departure import LocalLab, router
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from test_commercial_v5_org import lab, later, office, team  # noqa: F401


@pytest.fixture
def trial(lab, monkeypatch):  # noqa: F811
    # Clone only the migrated fixture allocated by pytest. No application DB is opened.
    src = lab.w["engine"]
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    with Session(src) as original, pytest.raises(HTTPException):
        LocalLab(original)
    with src.connect() as source, engine.connect() as dest:
        source.connection.driver_connection.backup(dest.connection.driver_connection)

    def session():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    surface = FastAPI()
    surface.include_router(router)
    surface.dependency_overrides[get_db] = session
    sid = UUID(lab.ids["space"])
    with Session(engine) as db:
        isolated = LocalLab(db)
        surface.state.partner_departure_lab = isolated
        uid, login_data = isolated.provision(db, sid, UUID(lab.a))
    lab.ids["dedicated"] = str(uid)
    url = f"/api/commercial/spaces/{sid}"
    entry = url + "/review-lab/partner-departure"
    people = url + "/people"
    request = lab.request
    client = lab.w["client"]

    def login(code=200):
        result = client.post("/api/commercial/auth/login", json=login_data)
        assert result.status_code == code
        if code == 200:
            return {"Authorization": "Bearer " + result.json()["access_token"]}

    first = login()
    second = login()

    def me(headers, code):
        assert client.get("/api/me", headers=headers).status_code == code

    def role(role, action):
        rev = request("admin", "GET", people).json()["revision"]
        resp = request(
            "admin",
            "POST",
            people,
            {
                "action": action,
                "role": role,
                "user_id": str(uid),
                "expected_revision": rev,
                "idempotency_key": uuid4().hex,
            },
        )
        assert resp.status_code == 200, resp.text[:180]

    lab.setup()
    role("sales", "deny")
    role("partner", "grant")
    view = lab.directory(lab.row("dedicated", "partner"), watermark=2)
    mid = next(
        member
        for member, row in view["members"].items()
        if row["display"] == "dedicated"
    )
    lab.send("verify", member=mid, natural="dedicated", evidence="HR test")
    contract = lab.send(
        "agreement",
        partner="lab-partner",
        name="Lab",
        region="GB",
        product="AI",
        until=later(4),
    )
    lab.send(
        "invite",
        agreement=next(reversed(contract["agreements"])),
        member=mid,
        project=lab.oid,
        lot="A",
        process="P1",
        region="GB",
        product="AI",
        actions=["read"],
        until=later(2),
    )

    def disable():
        lab.directory(lab.row("dedicated", "partner", enabled=False), watermark=3)

    payload = {"action": "preview", "organization": lab.a, "member": mid}
    auth = {
        name: request(name, "GET", "/api/me").request.headers["authorization"]
        for name in ("admin", "editor", "external")
    }
    with TestClient(surface) as route:

        def send(code=200, who="admin", **fields):
            headers = {"Authorization": auth[who]} if who else {}
            resp = route.post(entry, headers=headers, json={**payload, **fields})
            assert resp.status_code == code, resp.text[:170]
            if code == 200:
                assert "no-store" in resp.headers["cache-control"]
            assert str(uid) not in resp.text and login_data["username"] not in resp.text
            return resp.json()

        def command():
            return {
                "action": "revoke",
                "stamp": send()["stamp"],
                "confirmed": True,
                "idempotency_key": uuid4().hex,
            }

        yield type("Trial", (), locals())
    engine.dispose()


def test_real_disabled_partner_sessions_and_relogin(trial):
    t = trial
    t.send(409)
    t.me(t.first, 200)
    t.disable()
    assert t.send()["sessions"] == 2
    t.me(t.second, 200)
    cmd = t.command()
    t.send(409, **{**cmd, "confirmed": False})
    t.send(403, "editor", **cmd)
    t.send(403, "external", **cmd)
    t.send(401, None, **cmd)
    t.send(422, **cmd, account=str(t.uid))
    view = t.send(**cmd)
    assert view == {"local_only": True, "disabled": True, "revoked_sessions": 2}
    t.me(t.first, 401)
    t.me(t.second, 401)
    t.login(401)
    t.send(409, **cmd)
    with Session(t.engine) as db:
        assert db.get(Credential, t.uid).is_active is False
        assert all(db.scalars(select(Login.revoked_at).where(Login.user_id == t.uid)))
    assert t.request("admin", "GET", "/api/me").status_code == 200


def test_preview_invalidated_by_login_and_identity_change(trial):
    t = trial
    t.disable()
    cmd = t.command()
    t.me(t.login(), 200)
    t.send(409, **cmd)
    cmd = t.command()
    t.lab.directory(t.lab.row("dedicated", "partner"), watermark=4)
    t.send(409, **cmd)
    t.me(t.first, 200)


@pytest.mark.parametrize(
    "mode",
    [
        "other_space",
        "owner",
        "project",
        "other_org",
        "implicit",
        "workspace",
        "not_enrolled",
        "membership_epoch",
    ],
)
def test_fail_closed_other_memberships_and_grants(trial, mode):
    t = trial
    t.disable()
    cmd = t.command()
    if mode == "project":
        t.lab.w["grant"]("dedicated", "legal")
    elif mode == "other_org":
        t.lab.send("init", org_id=t.lab.b, name="Another enterprise")
        t.lab.directory(t.lab.row("dedicated", "partner"), org_id=t.lab.b)
    elif mode == "workspace":
        t.role("finance", "grant")
    elif mode == "implicit":
        t.role("sales", "revoke")
    elif mode == "not_enrolled":
        t.surface.state.partner_departure_lab = None
    else:
        with Session(t.engine) as db:
            if mode == "owner":
                db.add(KnowledgeSpace(owner_user_id=t.uid, name="Owned"))
            elif mode == "other_space":
                foreign = db.scalar(
                    select(KnowledgeSpace).where(KnowledgeSpace.id != t.sid)
                )
                db.add(Member(space_id=foreign.id, member_id=str(t.uid), role="viewer"))
            elif mode == "membership_epoch":
                db.scalar(
                    select(Member).where(Member.member_id == str(t.uid))
                ).id = uuid4()
            db.commit()
    t.send(403 if mode == "not_enrolled" else 409, **cmd)
    t.me(t.first, 200)
    t.me(t.login(), 200)


def test_active_native_binding_closes_before_explicit_local_revoke(trial):
    t = trial
    url = f"/api/commercial/opportunities/{t.lab.oid}/review-lab/partner"
    base = t.request("admin", "GET", url).json()
    invite = base["items"][0]["invite"]
    payload = {
        "action": "bind",
        "revision": base["revision"],
        "idempotency_key": uuid4().hex,
        "params": {
            "invite": invite,
            "host_registration": "GB:AAA",
            "partner_registration": "GB:BBB",
            "template": "joint_bid",
            "evidence_ref": "local test",
            "verified": True,
        },
    }
    binding = t.request("admin", "POST", url, payload)
    assert binding.status_code == 200
    accepted = t.client.post(
        url,
        headers=t.first,
        json={
            "action": "accept",
            "revision": binding.json()["revision"],
            "idempotency_key": uuid4().hex,
            "params": {"invite": invite, "registration": "GB:BBB", "confirmed": True},
        },
    )
    assert (
        accepted.status_code == 200
        and accepted.json()["items"][0]["status"] == "active"
    )
    t.disable()
    hidden = t.client.get(url, headers=t.first)
    assert hidden.status_code == 200 and not hidden.json()["items"]
    assert t.send(**t.command())["disabled"]
    assert t.client.get(url, headers=t.first).status_code == 401


def test_existing_account_or_same_natural_person_is_never_forced_out(trial):
    t = trial
    snapshot = t.lab.read()
    other = next(
        mid for mid, item in snapshot["members"].items() if item["display"] == "legal"
    )
    t.lab.directory(t.lab.row("legal", "partner", enabled=False), watermark=3)
    t.send(403, member=other)
    assert t.request("legal", "GET", "/api/me").status_code == 200
    t.lab.send("verify", member=t.mid, natural="finance", evidence="Ambiguous name")
    t.lab.directory(t.lab.row("dedicated", "partner", enabled=False), watermark=4)
    t.send(409)
    t.me(t.first, 200)
