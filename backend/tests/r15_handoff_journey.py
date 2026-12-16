"""2.156.1-C. Synthetic seven-step handoff, for the isolated candidate worker only.

No startup, migrations, session reuse or domain-row fixtures. Create new users and
a new space on every run. The sole permission change removes a synthetic user.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
from contextlib import closing, contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID, uuid4
from xml.etree import ElementTree
from zipfile import ZipFile

from fastapi.testclient import TestClient
from r15_bid_fixture import finalize, offers
from sqlalchemy import create_engine, delete, event, select
from sqlalchemy.orm import Session
from test_commercial_bid_publication import conversion
from test_commercial_bid_publication import request as issue
from test_commercial_r7_radar import capture, ok, ref

from app.core.config import get_settings
from app.db.session import configure_sqlite_connection, get_db
from app.main import app
from app.models.commercial_work_record import WorkRecord
from app.models.decision_studio_entities import KnowledgeSpaceMembership
from app.services.commercial_bid_publication import KIND, key
from app.services.commercial_identity import bootstrap_identity
from app.services.commercial_pdf_preview import verify_pdf


def _digest(value):
    return sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


@contextmanager
def _team(engine, run_id):
    ids = {}
    password = secrets.token_urlsafe(32)
    roles = {
        "admin": "sales",
        "editor": "sa",
        "delivery": "delivery",
        "service": "service",
        "former": "sales",
    }
    prefix = f"h.{run_id}.{uuid4().hex[:10]}."
    with Session(engine) as db:
        for actor, persona in roles.items():
            where = (
                {"space_name": "合成交接 " + run_id}
                if not ids
                else {"space_id": UUID(ids["space"]), "role": "editor"}
            )
            user, space = bootstrap_identity(
                db,
                username=prefix + actor,
                password=password,
                name="演练 " + actor,
                persona=persona,
                **where,
            )
            ids[actor] = str(user.id)
            ids["space"] = str(space.id)

    def session():
        with Session(engine) as db:
            yield db

    # Do not run the interactive app's lifespan or background workers.
    with (
        patch.dict(app.dependency_overrides, {get_db: session}),
        closing(TestClient(app)) as client,
    ):
        auth = {}
        for actor in roles:
            login = client.post(
                "/api/commercial/auth/login",
                json={"username": prefix + actor, "password": password},
            )
            assert login.status_code == 200
            auth[actor] = {"Authorization": "Bearer " + login.json()["access_token"]}

        def req(actor, method, url, body=None):
            if not url.startswith("/api/"):
                raise ValueError("Only the local synthetic API is permitted")
            return client.request(method, url, json=body, headers=auth[actor])

        yield req, ids


def _card(team, lot, step, pending_engine=None):
    req, ids = team
    signal = lot["notice"]
    scope = "?project_id=" + lot["deal"]["id"]
    base = f"/api/commercial/spaces/{ids['space']}/memories"
    pin = {
        "resource_type": "evidence",
        "resource_id": signal["revision_id"],
        "revision": signal["version"],
        "content_digest": signal["content_sha256"],
    }
    text = (
        "适用岗位：售前\n适用情形：投标前审计材料核验\n停止或转人工的条件：缺失审计原件\n办理步骤：\n"
        "先核包号再核对报告授权范围\n交给下一岗的产物：偏离清单\n先问一句：谁负责验收？\n替代动作：请采购人澄清"
    )
    card = ok(
        req(
            "editor",
            "POST",
            base + "/candidates" + scope,
            {
                "content": text,
                "kind": "procedure",
                "audience": "project",
                "source_refs": [pin],
                "idempotency_key": "brief",
            },
        )
    )
    assert card["skill_fields"]["steps"] == "先核包号再核对报告授权范围"
    step(
        "create_card", "sa", _digest(text), _digest(card["content"]), card_id=card["id"]
    )
    if pending_engine is not None:
        # Simulate a lost provider acknowledgement. Never call a provider here.
        from app.models.commercial_memory_entities import CommercialMemoryReceipt

        item = ok(req("editor", "POST", base + "/candidates" + scope, {
            "content": text, "kind": "procedure", "audience": "project",
            "source_refs": [pin], "destination": "memos", "idempotency_key": "unknown",
        }))
        with Session(pending_engine) as db:
            db.add(CommercialMemoryReceipt(
                id=uuid4(), memory_id=UUID(item["id"]), provider="memos",
                operation_key="lost-ack-" + uuid4().hex, binding_key="disconnected",
                status="unknown", remote_ids=[],
            ))
            db.commit()
    path = base + "/" + card["id"]
    review = ok(req("editor", "POST", path + "/review" + scope))
    action = "/api/reviews/" + review["id"]
    body = {
        "expected_revision": review["draft_revision"],
        "expected_digest": review["content_digest"],
        "decision": "approved",
        "reason": "核对 A 包审计要求",
    }
    assert req("editor", "POST", action + "/decision", body).status_code == 403
    preview = ok(req("admin", "GET", action + "/experience"))
    assert preview["record"]["id"] == card["id"]
    evidence = req(
        "admin",
        "GET",
        "/api/intelligence/evidence/"
        + signal["revision_id"]
        + "?memory_id="
        + card["id"],
    )
    assert evidence.status_code == 200 and "授权审计报告" in evidence.text
    assert ok(req("admin", "POST", action + "/decision", body))["effective"]
    accepted = ok(
        req(
            "editor",
            "POST",
            path + "/approve" + scope,
            {
                "expected_digest": card["content_digest"],
                "expected_revision": 1,
                "review_id": review["id"],
            },
        )
    )
    assert accepted["reviewer_user_id"] == ids["admin"] != accepted["owner_user_id"]
    step(
        "independent_review",
        "sales",
        card["content_digest"],
        accepted["content_digest"],
        self_approval_denied=True,
        original_checked=True,
    )


def _publish(engine, team, lot, scratch, step):
    req, ids = team
    signed = finalize(lot)
    command, state = conversion(lot, signed, "bid_technical")
    manifest = state["manifest"]
    assert manifest["receipt_id"] == signed["id"] and manifest["package_key"] == "A"
    assert (
        manifest["book_revision"] == command["revision"]
        and manifest["lot_id"] == lot["notice"]["id"]
    )
    checked = {}
    for ext in ("docx", "pdf"):
        file = issue(lot, "/issued/" + ext, command)
        assert file.headers["X-Content-Digest"] == signed["sha256"]
        assert sha256(file.content).hexdigest() == state[ext + "_sha256"]
        assert issue(lot, "/issued/" + ext, command, "former").content == file.content
        (scratch / ("issued." + ext)).write_bytes(file.content)
        checked[ext] = file.headers["X-Content-SHA256"]
    with ZipFile(BytesIO((scratch / "issued.docx").read_bytes())) as doc:
        word = "".join(ElementTree.fromstring(doc.read("word/document.xml")).itertext())
    pdf = scratch / "issued.pdf"
    with TemporaryDirectory(dir=scratch) as work:
        visibility = verify_pdf(pdf, Path(work))
    text = subprocess.run(
        ["pdftotext", str(pdf), "-"], check=True, capture_output=True, timeout=45
    ).stdout.decode()
    for rendered in (word, text):
        compact = "".join(rendered.split())
        assert signed["sha256"] in compact and "内部笔记哨兵" not in compact
        for row in manifest["rows"]:
            assert (
                "".join(row["pin"]["quote"].split()) in compact
                and "".join(row["wording"].split()) in compact
            )

    with Session(engine) as db:
        rid = db.scalars(
            select(WorkRecord.id).where(
                WorkRecord.space_id == UUID(ids["space"]),
                WorkRecord.kind == KIND,
                WorkRecord.object_key == key(manifest),
            )
        ).one()
        result = db.execute(
            delete(KnowledgeSpaceMembership).where(
                KnowledgeSpaceMembership.space_id == UUID(ids["space"]),
                KnowledgeSpaceMembership.member_id == ids["former"],
            )
        )
        assert result.rowcount == 1
        db.commit()
    rejected = []
    for ext in ("docx", "pdf"):
        url = lot["url"] + "/formats/issued/" + ext
        response = req("former", "POST", url, command)
        assert response.status_code in (403, 404)
        rejected.append(response.status_code)
        assert (
            sha256(issue(lot, "/issued/" + ext, command, "admin").content).hexdigest()
            == checked[ext]
        )
    step(
        "issue_word_pdf",
        "sa+sales",
        _digest({e: state[e + "_sha256"] for e in checked}),
        _digest(checked),
        version=manifest["book_revision"],
        revoked_statuses=rejected,
        **visibility,
    )
    return {
        "issued_version": manifest["book_revision"],
        "receipt_id": str(rid),
        "business_receipt_id": signed["id"],
        "word_sha256": checked["docx"],
        "pdf_sha256": checked["pdf"],
        "issued_command": command,
        "issued_url": lot["url"] + "/formats/issued",
        "approved_downloads": len(checked),
        "revoked_downloads": sum(200 <= status < 300 for status in rejected),
    }, signed


def _win(team, lot):
    req, ids = team
    target = "/api/commercial/opportunities/" + lot["deal"]["id"]
    buyer = capture(
        req,
        lot["kb"],
        "访谈确认",
        "customer",
        "合成甲方确认审计追溯问题、授权样本、决策人与采购窗口。",
    )
    fit = capture(
        req, lot["kb"], "能力验真", "fit", "合成测评确认能够交付可追溯的审计报告。"
    )
    award = capture(
        req, lot["kb"], "合成合同签收", "won", "合成甲方已签约采购 A 包审计服务。"
    )
    need = ref(buyer, "授权样本")
    proof = ref(fit, "审计报告")
    draft = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/drafts",
            {
                "space_id": ids["space"],
                "title": "审计能力",
                "kind": "capability",
                "content": {"evidence": proof},
                "idempotency_key": "fit",
            },
        )
    )
    review = ok(
        req(
            "admin",
            "POST",
            "/api/reviews",
            {"draft_id": draft["id"], "expected_revision": 1},
        )
    )
    ok(
        req(
            "admin",
            "POST",
            "/api/reviews/" + review["id"] + "/decision",
            {
                "expected_revision": 1,
                "expected_digest": draft["content_digest"],
                "decision": "approved",
                "reason": "核实合成审计报告",
            },
        )
    )
    facts = {
        k: {"value": "yes", "evidence": [need]}
        for k in ("pain_value", "data_authorized", "stakeholder_path", "timing")
    }
    facts["capability_fit"] = {"value": "yes", "evidence": [proof]}
    deal = ok(req("admin", "GET", target))
    ok(
        req(
            "admin",
            "POST",
            target + "/assessments",
            {
                "expected_revision": deal["revision"],
                "idempotency_key": "assess",
                "problem": "核准审计追溯范围",
                "problem_type": "process",
                "facts": facts,
                "capability_review_id": review["id"],
                "memory_mode": "none",
            },
        )
    )
    deal = ok(req("admin", "GET", target))
    for stage in ("discovery", "qualified", "solution", "proposal", "won"):
        evidence = ref(award, "已签约") if stage == "won" else need
        deal = ok(
            req(
                "editor",
                "POST",
                target + "/stage",
                {
                    "expected_revision": deal["revision"],
                    "stage": stage,
                    "reason": "核实合成 A 包签约进展",
                    "exit_evidence": [evidence],
                    "idempotency_key": "stage-" + stage,
                },
            )
        )
    assert deal["stage"] == "won"
    return target


def _delivery(team, endpoint, signed, step):
    req, ids = team
    base = endpoint + "/delivery-projects"
    delivery = ok(
        req(
            "editor",
            "POST",
            base,
            {
                "delivery_owner_id": ids["delivery"],
                "title": "合成 A 包交付",
                "idempotency_key": "lead",
            },
        )
    )
    path = base + "/" + delivery["id"]
    items = ok(req("editor", "GET", path + "/signed-commitments"))["items"]
    assert (
        len(items) == 1
        and items[0]["package_key"] == "A"
        and items[0]["sha256"] == signed["sha256"]
    )
    source = items[0]["source"]
    assert source["receipt_id"] == signed["id"]

    def send(actor, part, **body):
        nonlocal delivery
        delivery = ok(
            req(
                actor,
                "POST",
                path + part,
                dict(
                    expected_revision=delivery["revision"],
                    idempotency_key=str(uuid4()),
                    **body,
                ),
            )
        )
        return delivery["data"]

    metric = {
        "metric": "审计报告",
        "unit": "份",
        "threshold": 1,
        "statistic": "count",
        "comparison": "at_least",
        "baseline": "原先无报告",
        "environment": "模拟审计环境",
        "sample": "A 包授权样本",
    }
    proposed = send(
        "editor",
        "/signed-commitments",
        source=source,
        owner_id=ids["delivery"],
        measurement=metric,
        acceptance_criteria="提交至少一份审计报告",
        expected_sha256=signed["sha256"],
    )
    item = proposed["items"][0]["id"]
    accepted = send(
        "delivery",
        "/handoffs/" + item + "/review",
        decision="accept",
        reason="核实 A 包承诺与审计报告口径",
    )["items"][0]
    assert (
        accepted["receiver_id"] == ids["delivery"] and accepted["status"] == "accepted"
    )
    send("delivery", "/freeze", purpose="service", reason="移交服务跟进")
    step(
        "delivery_accept",
        "delivery",
        _digest(source),
        _digest(accepted["source"]),
        accepted_items=1,
    )
    return {
        "delivery_id": delivery["id"],
        "delivery_revision": delivery["revision"],
        "item_id": item,
        "purpose": "service",
    }


def _service(team, endpoint, scope, step):
    req, ids = team
    path = endpoint + "/service-cases"
    case = ok(
        req(
            "delivery",
            "POST",
            path,
            {
                **scope,
                "title": "审计报告显示异常",
                "impact": "授权团队暂不可见",
                "owner_id": ids["service"],
                "idempotency_key": "case",
            },
        )
    )
    route = path + "/" + case["id"] + "/events"
    first = {
        "expected_revision": case["revision"],
        "action": "respond",
        "note": "已受理，将与交付核查报告权限",
        "idempotency_key": "first",
    }
    reply = ok(req("service", "POST", route, first))
    assert (
        ok(req("service", "POST", route, first))["revision"] == reply["revision"] == 2
    )
    responses = [row for row in reply["data"]["events"] if row["action"] == "respond"]
    assert len(responses) == 1
    step(
        "service_first_response",
        "service",
        _digest([ids["service"], first["note"]]),
        _digest([responses[0]["actor_id"], responses[0]["note"]]),
        response_count=len(responses),
    )
    return case["id"]


def run_case(db_file: Path, scratch: Path, *, run_id: str) -> dict:
    """No caller-provided identities, remote systems or author intervention."""
    if (
        __debug__ is False
        or run_id not in {"empty", "restored", "rollback"}
        or not db_file.is_file()
        or db_file.name != "business.sqlite"
        or db_file.is_symlink()
        or scratch.is_symlink()
        or scratch.resolve().parent != db_file.resolve().parent
        or any(scratch.iterdir())
        or os.environ.get("DATABASE_URL") != "sqlite:///" + str(db_file)
        or not get_settings().commercial_team_mode
        or app.state.commercial_memory_runtime.bindings
    ):
        raise ValueError(
            "Expected an isolated, migrated handoff worker database with no external providers"
        )
    steps = []
    last_marker = time.monotonic_ns()

    def step(step_id, role, expected, actual, **details):
        nonlocal last_marker
        now = time.monotonic_ns()
        elapsed_ms = round((now - last_marker) / 1e6, 3)
        last_marker = now
        if expected != actual:
            raise ValueError("Digest mismatch in " + step_id)
        steps.append(
            dict(
                step_id=step_id,
                elapsed_ms=elapsed_ms,
                operator_role=role,
                result="passed",
                help_count=0,
                manual_repairs=0,
                expected_digest=expected,
                actual_digest=actual,
                **details,
            )
        )

    engine = create_engine(
        os.environ["DATABASE_URL"], connect_args={"check_same_thread": False}
    )
    event.listen(engine, "connect", configure_sqlite_connection)
    try:
        with (
            _team(engine, run_id) as team,
            patch(
                "app.services.commercial_memory_transport.MemoryHTTPTransport.__call__",
                side_effect=RuntimeError("No external memory transport"),
            ) as external,
        ):
            req, ids = team

            def claim(notices):
                url = (
                    f"/api/commercial/spaces/{ids['space']}/radar-work/signals/"
                    + notices["A"]["id"]
                    + "/actions"
                )
                call = {
                    "action": "claim",
                    "expected_revision": 0,
                    "idempotency_key": "claim",
                }
                claimed = ok(req("admin", "POST", url, call))
                assert claimed["work_revision"] == 1
                assert (
                    req(
                        "editor", "POST", url, {**call, "idempotency_key": "duplicate"}
                    ).status_code
                    == 409
                )
                inbox = ok(
                    req(
                        "admin",
                        "GET",
                        f"/api/commercial/signal-inbox?space_id={ids['space']}&view=mine",
                    )
                )
                step(
                    "claim",
                    "sales",
                    _digest([notices["A"]["id"]]),
                    _digest([r["signal_id"] for r in inbox["items"]]),
                    duplicates_blocked=1,
                )
                ok(
                    req(
                        "admin",
                        "POST",
                        url,
                        {
                            "action": "handoff",
                            "expected_revision": 1,
                            "idempotency_key": "assign",
                            "role": "presales",
                            "recipient_id": ids["editor"],
                            "note": "核验 A 包审计资质",
                        },
                    )
                )
                ok(
                    req(
                        "editor",
                        "POST",
                        url,
                        {
                            "action": "accept",
                            "expected_revision": 2,
                            "idempotency_key": "receive",
                        },
                    )
                )

            a, b = offers(team, 1, before_project=claim)
            docs = [w["read"]() for w in (a, b)]
            pins = [set(doc["rows"][0]["source_keys"]) for doc in docs]
            assert all(pins) and pins[0].isdisjoint(pins[1])
            step(
                "check_lot",
                "sa",
                _digest(["A", "B"]),
                _digest([doc["package_key"] for doc in docs]),
                separate_sources=True,
            )
            simulate = run_id == "empty" and os.environ.get("AF_REHEARSE_LOST_ACK") == "1"
            _card(team, a, step, engine if simulate else None)
            publication, signed = _publish(engine, team, a, scratch, step)
            target = _win(team, a)
            delivery = _delivery(team, target, signed, step)
            case_id = _service(team, target, delivery, step)
            trace = ok(req("service", "GET", target + "/service-cases/" + case_id + "?trace_revision=2"))
            assert trace["signing"]["receipt_id"] == signed["id"]
            assert not trace["applies"] and trace["recognized_revenue"] is None
            steps[-1]["signed_source_verified"] = True
            assert not external.call_count and len(steps) == 7
            return dict(
                steps=steps,
                memory_requests=external.call_count,
                space_id=ids["space"],
                opportunity_id=a["deal"]["id"],
                owner_id=ids["admin"],
                member_id=ids["service"],
                service_case_id=case_id,
                **publication,
            )
    finally:
        engine.dispose()
