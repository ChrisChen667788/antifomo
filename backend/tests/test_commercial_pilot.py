"""Four genuine HTTP identities in isolated SQLite verify pilot results, restore and exit."""

import base64
import json
import secrets
import sys
from io import BytesIO
from pathlib import Path
from uuid import UUID
from zipfile import ZipFile

import pytest
from app.api import (
    commercial_auth,
    commercial_business,
    commercial_intelligence,
    commercial_pilot,
    commercial_quality,
    commercial_runs,
    commercial_r7_outcomes,
    commercial_advisory,
    commercial_r7_sales,
    commercial_playbook,
)
from app.db.base import Base
from app.db.session import configure_sqlite_connection, get_db
from app.services.commercial_identity import bootstrap_identity
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy import event as sql_event
from sqlalchemy.orm import sessionmaker
from test_commercial_playbook import imported
from test_commercial_quality import valid_policy
from test_commercial_service_cases import post, service_basis  # noqa: F401
from test_r5_commercial_journey import team  # noqa: F401

from app import models  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import r5_workspace_archive as reader


@pytest.fixture()
def trial(tmp_path, request):
    engine = create_engine(
        "sqlite:///" + str(tmp_path / "isolated.sqlite"),
        connect_args={"check_same_thread": False},
    )
    sql_event.listen(engine, "connect", configure_sqlite_connection)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    password = secrets.token_urlsafe(24)
    ids = {}
    with factory() as db:
        owner, space = bootstrap_identity(
            db, username="sales", password=password, name="销售", space_name="试点"
        )
        sid = space.id
        ids["sales"] = str(owner.id)
        extras = ["product"] if getattr(request, "param", None) == "council" else []
        for role in ["sa", "delivery", "service", *extras]:
            user, _ = bootstrap_identity(
                db,
                username=role,
                password=password,
                name=role,
                space_id=sid,
                role="editor",
                persona=role,
            )
            ids[role] = str(user.id)
        _, separate = bootstrap_identity(
            db,
            username="another",
            password=password,
            name="独立空间",
            space_name="对照",
        )
        second = str(separate.id)
    from app.api import commercial_poc
    app = FastAPI()
    for api in [
        commercial_poc,
        commercial_auth,
        commercial_business,
        commercial_intelligence,
        commercial_runs,
        commercial_pilot,
        commercial_quality,
        commercial_r7_outcomes,
        commercial_advisory,
        commercial_r7_sales,
        commercial_playbook,
    ]:
        app.include_router(api.router)

    def sessions():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = sessions
    with TestClient(app) as client:
        auth = {}
        for username in [*ids, "another"]:
            r = client.post(
                "/api/commercial/auth/login",
                json={"username": username, "password": password},
            )
            auth[username] = {"Authorization": "Bearer " + r.json()["access_token"]}

        def req(user, method, url, data=None):
            return client.request(method, url, headers=auth[user], json=data)

        try:
            yield req, ids, str(sid), second, factory
        finally:
            engine.dispose()


def checked(res):
    assert res.is_success, res.text
    return res.json()


def prepare(trial, kind="space", space=None, actor="sales", suffix=""):
    req, ids, sid, _, _ = trial
    sid = space or sid
    tag = actor + kind + suffix
    src = checked(
        req(
            actor,
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": sid,
                "name": "资料" + tag,
                "kind": "company",
                "entry_url": "https://pilot.invalid",
                "approved_domains": ["pilot.invalid"],
                "authorization_ref": "synthetic",
                "status": "active",
                "readable_scope": "body_and_attachments",
                "audience": kind,
                "idempotency_key": tag,
            },
        )
    )
    imported = checked(
        req(
            actor,
            "POST",
            "/api/intelligence/sources/" + src["id"] + "/imports",
            {
                "title": "实测样本" + tag,
                "body": "本项目需要核对现场设备和数据。" + tag,
                "url": "https://pilot.invalid/" + tag,
                "authorization_ref": "synthetic",
                "idempotency_key": "import",
            },
        )
    )
    signal = imported["signals"][0]
    acct = checked(
        req(
            actor,
            "POST",
            "/api/commercial/accounts",
            {
                "space_id": sid,
                "name": "示例" + tag,
                "signal_ids": [signal["id"]],
                "idempotency_key": tag,
            },
        )
    )
    oids = []
    for n in range(3):
        chosen = (
            signal
            if n == 0
            else checked(
                req(
                    actor,
                    "POST",
                    "/api/intelligence/sources/" + src["id"] + "/imports",
                    {
                        "title": f"独立证据{n}{tag}",
                        "body": f"不同业务事项和应用部门{n}{tag}。",
                        "url": f"https://pilot.invalid/{tag}/{n}",
                        "authorization_ref": "synthetic",
                        "idempotency_key": "import" + str(n),
                    },
                )
            )["signals"][0]
        )
        o = checked(
            req(
                actor,
                "POST",
                "/api/commercial/opportunities",
                {
                    "space_id": sid,
                    "account_id": acct["id"],
                    "signal_id": chosen["id"],
                    "title": str(n) + tag,
                    "next_action": "复核客户条件",
                    "owner_id": ids[actor],
                    "reason": "试点练习",
                    "idempotency_key": tag + str(n),
                },
            )
        )
        oids.append(o["id"])
    return signal, oids


def pilot_payload(ids, oids, environment):
    return {
        "title": "一阶段业务接力",
        "environment": environment,
        "start_date": "2026-11-18",
        "end_date": "2026-12-18",
        "data_permission": "隔离数据",
        "baseline_tool": "原岗位记录",
        "success_criteria": "各岗独立办完并记录错漏",
        "exit_procedure": "空间负责人收回调度",
        "participants": ids,
        "cases": [
            {"opportunity_id": oid, "kind": k, "difficulty": "complex"}
            for oid, k in zip(oids, ["ai", "digital", "insufficient"])
        ],
        "idempotency_key": environment,
    }


@pytest.mark.parametrize("env", ["internal", "rehearsal"])
def test_four_roles_cannot_attest_for_each_other_or_promote_a_rehearsal(
    trial, env, monkeypatch
):
    req, ids, sid, _, _ = trial
    _, oids = prepare(trial)
    path = f"/api/commercial/spaces/{sid}/pilot"
    payload = pilot_payload(ids, oids, env)
    pilot = checked(req("sales", "POST", path, payload))
    assert pilot["revision"] == 1
    assert checked(req("sales", "POST", path, payload))["id"] == pilot["id"]
    route = path + "/" + pilot["id"]
    assert req("another", "GET", path).status_code == 403
    assert (
        req(
            "sa",
            "POST",
            route + "/decision",
            {
                "idempotency_key": "no",
                "expected_revision": 1,
                "decision": "expand",
                "reason": "好",
                "next_review": "下周",
            },
        ).status_code
        == 403
    )
    bad = {
        "idempotency_key": "premature",
        "expected_revision": 1,
        "decision": "expand",
        "reason": "尝试扩大",
        "next_review": "复核",
    }
    assert req("sales", "POST", route + "/decision", bad).status_code == 422
    observe = {
        "idempotency_key": "obs",
        "expected_revision": 1,
        "opportunity_id": oids[0],
        "outcome": "completed",
        "baseline": 10,
        "result": 8,
        "maintenance_minutes": 1,
        "note": "人工更正了1项",
        "baseline_minutes": 10, "assisted_minutes": 8, "missed_items": 0,
        "rework_count": 1, "human_checks": 1, "actual_cost_fen": 0,
    }
    assert req("sa", "POST", route + "/observation", observe).status_code == 409
    rev = 1
    for i, role in enumerate(ids):
        cmd = {
            "idempotency_key": "confirm",
            "expected_revision": rev,
            "attestation": "rehearsal" if env == "rehearsal" else "participant",
            "note": "范围和验收已核对",
        }
        rev = checked(req(role, "POST", route + "/confirm", cmd))["revision"]
        assert (
            req(
                role, "POST", route + "/confirm", {**cmd, "idempotency_key": "stale"}
            ).status_code
            == 409
        )
        rev = checked(
            req(
                role,
                "POST",
                route + "/observation",
                {**observe, "expected_revision": rev, "opportunity_id": oids[i % 3]},
            )
        )["revision"]
    listed = checked(req("delivery", "GET", path))["items"][0]
    assert (
        listed["metrics"]["sales"]["deltas"] == [-2.0]
        and len(listed["data"]["confirmations"]) == 4
    )
    response = req(
        "sales", "POST", route + "/decision", {**bad, "expected_revision": rev}
    )
    assert response.status_code == 422
    revised = checked(
        req(
            "sales",
            "POST",
            route + "/decision",
            {**bad, "decision": "revise", "expected_revision": rev},
        )
    )
    assert revised["data"]["status"] == "active"
    assert revised["data"]["decisions"][-1]["quality"]["status"] == "insufficient"
    # The authorization gate also requires real observations tied to this pilot's own case IDs.
    from app.services import commercial_quality

    monkeypatch.setattr(
        commercial_quality,
        "dashboard",
        lambda *_, **_kwargs: {
            "policy": {"revision": 1},
            "samples": [
                {
                    "id": o,
                    "revision": 2,
                    "data": {
                        "opportunity_id": o,
                        "policy_revision": 1,
                        "provenance": "authorized_internal",
                        "observations": [
                            {"workflow": "assisted", "outcome": "completed"}
                        ],
                    },
                }
                for o in oids
            ],
            "gates": {"status": "observed", "reasons": [], "missing": []},
        },
    )
    missing_capacity = req("sales", "POST", route + "/decision",
                           {**bad, "expected_revision": revised["revision"], "idempotency_key": "missing-capacity"})
    assert missing_capacity.status_code == 422
    if env == "internal":
        assert "24小时" in missing_capacity.json()["detail"]
    from app.services import commercial_pilot_capacity
    monkeypatch.setattr(commercial_pilot_capacity, "readiness", lambda *_: {"ready": True, "checks": {}})
    final = req(
        "sales",
        "POST",
        route + "/decision",
        {**bad, "expected_revision": revised["revision"], "idempotency_key": "final"},
    )
    if env == "internal":
        assert checked(final)["data"]["decisions"][-1]["basis"] == "paired"
    else:
        assert final.status_code == 422


def test_workspace_export_restores_files_versions_acl_and_references_and_stops_only_this_space(
    trial, tmp_path
):
    req, ids, sid, other, factory = trial
    signal, oids = prepare(trial)
    hidden, private_oids = prepare(trial, kind="owner")
    import app.services.commercial_playbook as plans
    from app.schemas.commercial_playbook import AssignmentCreate, PlaybookSave
    from app.services.commercial_identity import Principal

    owner = Principal(UUID(ids["sales"]))
    quality = f"/api/commercial/spaces/{sid}/quality"
    checked(req("sales", "POST", quality + "/policy", valid_policy()))
    quality_cmd = {
        "question": "示例采购人？",
        "role": "sales",
        "answerable": True,
        "evidence_quote": "本项目",
        "baseline_tool": "逐页核对",
        "authorization_ref": "synthetic",
        "difficulty": "routine",
    }
    shared_sample = checked(
        req(
            "sales",
            "POST",
            quality + "/samples",
            {**quality_cmd, "opportunity_id": oids[0], "idempotency_key": "visible"},
        )
    )
    private_sample = checked(
        req(
            "sales",
            "POST",
            quality + "/samples",
            {
                **quality_cmd,
                "opportunity_id": private_oids[0],
                "idempotency_key": "hidden",
            },
        )
    )
    from app.models.commercial_intelligence import SourceRegistration

    with factory() as db:
        # The source belonged to this member before their current editor role.
        db.get(SourceRegistration, UUID(hidden["source_id"])).owner_id = UUID(
            ids["delivery"]
        )
        db.commit()
        _, migration_item = imported((db, UUID(sid), (owner,)), "formal-report.json")
        plan = plans.save(
            db,
            owner,
            UUID(oids[0]),
            PlaybookSave(
                migration_item_id=migration_item,
                expected_revision=0,
                idempotency_key="pilot-plan",
            ),
        )
        assignment = plans.assign_card(
            db,
            owner,
            UUID(oids[0]),
            AssignmentCreate(
                playbook_id=plan["id"],
                action_type="visit_sequence",
                in_focus=True,
                idempotency_key="pilot-task",
            ),
        )
    from app.schemas.commercial_signal_evidence import AttachmentImport
    from app.schemas.commercial_workspace import StrictModel as Strict
    from app.services import commercial_work_record as records
    from app.services.commercial_signal_evidence import add_attachment

    class Note(Strict):
        idempotency_key: str

    with factory() as db:
        file = add_attachment(
            db,
            Principal(UUID(ids["sales"])),
            UUID(signal["id"]),
            AttachmentImport(
                revision_id=signal["revision_id"],
                url="https://pilot.invalid/spec.txt",
                filename="需求说明.txt",
                expected_version=0,
                reader_ids=[ids["sa"]],
                content_base64=base64.b64encode("接口样本".encode()).decode(),
            ),
        )
        for ver in range(2):
            records.write(
                db,
                Principal(UUID(ids["sales"])),
                space_id=UUID(sid),
                opportunity_id=UUID(oids[0]),
                kind="meeting",
                object_key="visit",
                expected=ver,
                command=Note(idempotency_key=str(ver)),
                create_data=lambda *_, sequence=ver + 1: {
                    "result": "拜访第" + str(sequence) + "版"
                },
            )

    def run_body(s, key):
        return {
            "space_id": s,
            "workflow_key": "synthetic",
            "stages": [{"key": "read", "version": "1"}],
            "idempotency_key": key,
        }

    run = checked(req("sales", "POST", "/api/commercial/runs", run_body(sid, "queued")))
    active = checked(
        req("sales", "POST", "/api/commercial/runs", run_body(sid, "inflight"))
    )
    from app.models.commercial_runtime import CommercialToolCall
    from app.services.commercial_runtime import utcnow

    with factory() as db:
        inflight = CommercialToolCall(
            run_id=UUID(active["id"]),
            stage_key="read",
            tool_key="fixture",
            idempotency_key="reserved",
            input_digest="0" * 64,
            fence=0,
            effect="read",
            status="reserved",
            cost_ceiling=0,
            actual_cost=0,
            created_at=utcnow(),
        )
        db.add(inflight)
        db.commit()
        call_id = str(inflight.id)
    path = "/api/commercial/spaces/" + sid + "/pilot"
    assert req("another", "GET", path + "/archive").status_code == 403
    assert req("sa", "GET", path + "/archive").status_code == 403
    stopped = checked(
        req(
            "sales",
            "POST",
            path + "/exit",
            {
                "reason": "阶段结束",
                "reconciliation_owner_id": ids["sa"],
                "idempotency_key": "exit",
            },
        )
    )
    assert stopped["data"]["erased_objects"] == 0
    assert stopped["data"]["unresolved"] == [
        {"kind": "tool", "id": call_id, "run_id": active["id"]}
    ]
    resolved = checked(
        req(
            "sales",
            "POST",
            "/api/commercial/runs/" + active["id"] + "/reconcile",
            {
                "tool_call_id": call_id,
                "resolution": "succeeded",
                "actual_cost": 0,
                "evidence_ref": "fixture receipt",
                "note": "独立核对",
            },
        )
    )
    assert resolved["status"] == "cancelled"
    assert (
        checked(req("sales", "GET", "/api/commercial/runs/" + run["id"]))["status"]
        == "cancelled"
    )
    assert (
        req("sales", "POST", "/api/commercial/runs", run_body(sid, "new")).status_code
        == 409
    )
    assert (
        req(
            "another", "POST", "/api/commercial/runs", run_body(other, "allowed")
        ).status_code
        == 201
    )
    archive = req("sales", "GET", path + "/archive")
    assert archive.is_success, archive.text[:200]
    with ZipFile(BytesIO(archive.content)) as z:
        manifest = reader.verify(z)
        assert (
            hidden["id"] not in str(manifest)
            and other not in str(manifest)
            and private_sample["id"] not in str(manifest)
        )
        assert not any(b"password_hash" in z.read(k) for k in z.namelist())
        tampered = BytesIO()
        with ZipFile(tampered, "w") as changed:
            for name in z.namelist():
                payload = z.read(name)
                changed.writestr(
                    name, payload + b"X" if name.startswith("blobs/") else payload
                )
        with pytest.raises(ValueError, match="hash"):
            reader.restore(tampered, tmp_path / "damaged")
        assert not (tmp_path / "damaged").exists()
    restored = tmp_path / "restored"
    receipt = reader.restore(BytesIO(archive.content), restored)
    assert (
        receipt["digest"] == archive.headers["X-Content-Digest"]
        and receipt["counts"]["meeting"] == 2
    )
    with pytest.raises(FileExistsError):
        reader.restore(BytesIO(archive.content), restored)
    with reader.open_reader(restored) as db:
        credential = json.loads(
            (restored / "credentials" / (ids["sa"] + ".json")).read_text()
        )
        reader_id = reader.member_for(db, credential["token"])
        assert (
            len(
                reader.read(db, reader_id, "playbook", plan["id"], 1)["content"][
                    "cards"
                ]
            )
            == 6
        )
        task = reader.read(db, reader_id, "assignment", assignment["id"], 1)
        assert task["content"]["title"] == assignment["title"]
        assert {"kind": "playbook", "target_id": plan["id"]} in task["references"]
        assert (
            reader.read(db, reader_id, "quality_sample", shared_sample["id"], 1)[
                "content"
            ]["data"]["question"]
            == "示例采购人？"
        )
        with pytest.raises(KeyError):
            reader.read(db, reader_id, "quality_sample", private_sample["id"], 1)
        assert (
            reader.read(db, reader_id, "attachment", file["id"], 1, True)
            == "接口样本".encode()
        )
        assert reader.entries(db, ids["service"], "attachment") == []
        with pytest.raises(KeyError):
            reader.read(db, ids["service"], "attachment", file["id"], 1, True)
        with pytest.raises(PermissionError):
            reader.member_for(db, "unissued")
        doc = reader.read(db, reader_id, "opportunity", oids[0], 1)
        assert {"kind": "signal", "target_id": signal["id"]} in doc["references"]
    cmd = {
        "idempotency_key": "plan",
        "expected_revision": 0,
        "action": "propose",
        "reason": "核对保留范围",
        "manifest_digest": receipt["digest"],
    }
    plan = checked(req("sales", "POST", path + "/erasure-review", cmd))
    assert plan["data"]["status"] == "proposed"
    approval = {
        **cmd,
        "idempotency_key": "approve",
        "expected_revision": 1,
        "action": "approve",
    }
    assert req("sales", "POST", path + "/erasure-review", approval).status_code == 403
    approved = checked(req("delivery", "POST", path + "/erasure-review", approval))
    assert (
        approved["data"]["status"] == "approved"
        and approved["data"]["erased_objects"] == 0
    )
    assert (
        checked(req("sales", "GET", "/api/commercial/opportunities/" + oids[0]))["id"]
        == oids[0]
    )


def test_portable_service_membership_redaction_including_historical_reviews(
    service_basis,  # noqa: F811
    team,  # noqa: F811
    tmp_path,
):
    call, ids, path, inp, _ = service_basis
    req, _ = team
    engine = create_engine("sqlite:///" + str(tmp_path / "r5.sqlite"))
    with sessionmaker(engine)() as db:
        other, _ = bootstrap_identity(
            db,
            username="third",
            password=secrets.token_urlsafe(24),
            name="独立读者",
            space_id=UUID(ids["space"]),
            role="viewer",
            persona="service",
        )
        third = str(other.id)
    engine.dispose()
    row = call("editor", "POST", path, inp)
    detail = path + "/" + row["id"]
    for action in ("resolve", "verify"):
        row = post(
            call,
            "editor",
            detail + "/events",
            row,
            {"action": action, "note": "测试工单核对"},
        )
    fields = {
        "measure": "重复三次",
        "verification": "三次通过",
        "remaining": "周五巡检",
        "conditions": "测试环境",
        "reviewer_id": ids["admin"],
    }
    marker = "other-person-private-only"
    row = post(
        call,
        "editor",
        detail + "/reviews",
        row,
        {"action": "draft", "scope": "private", "cause": marker, **fields},
    )
    row = post(
        call,
        "editor",
        detail + "/reviews",
        row,
        {"action": "submit", "scope": "team", "cause": "public-approved", **fields},
    )
    rid = row["data"]["reviews"][-1]["id"]
    row = post(
        call,
        "admin",
        detail + "/reviews",
        row,
        {"action": "approve", "review_id": rid, "reason": "检验通过"},
    )
    row = post(
        call,
        "editor",
        detail + "/reviews",
        row,
        {
            "action": "submit",
            "scope": "team",
            "cause": "assigned-review-only",
            **fields,
        },
    )
    endpoint = f"/api/commercial/spaces/{ids['space']}/pilot/archive"
    assert req("external", "GET", endpoint).status_code == 403
    assert req("editor", "GET", endpoint).status_code == 403
    response = req("admin", "GET", endpoint)
    assert response.is_success, response.text[:160]
    with ZipFile(BytesIO(response.content)) as z:
        for name in z.namelist():
            assert marker.encode() not in z.read(name)
    dest = tmp_path / "restored-service"
    reader.restore(BytesIO(response.content), dest)
    with reader.open_reader(dest) as db:

        def read_for(uid):
            creds = json.loads((dest / "credentials" / (uid + ".json")).read_text())
            doc = reader.read(
                db,
                reader.member_for(db, creds["token"]),
                "service_case",
                row["id"],
                row["revision"],
            )
            assert doc["content"]["baseline"]["acceptance"] == "连续三条回执"
            return {review["cause"] for review in doc["content"]["data"]["reviews"]}

        assert (
            read_for(ids["admin"])
            == read_for(ids["editor"])
            == {"assigned-review-only", "public-approved"}
        )
        assert read_for(third) == {"public-approved"}
