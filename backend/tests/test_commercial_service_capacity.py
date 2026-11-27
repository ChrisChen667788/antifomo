"""Authenticated 120-case benchmark; optional R5_SERVICE_CAPACITY_RECEIPT writes aggregate results."""

import json
import os
import secrets
from pathlib import Path
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from statistics import median
from time import perf_counter
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.main import app
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_business as business, commercial_work_record as records, commercial_service_queue as queue
from app.services import commercial_delivery as delivery
from app.services import commercial_service_cases as cases
from app.services.commercial_identity import bootstrap_identity
from app.services.commercial_runtime import digest
from test_commercial_service_cases import service_basis
from test_r5_commercial_journey import team


def test_authenticated_service_reads_share_only_current_visible_frozen_scopes(
    service_basis, tmp_path
):
    call, ids, path, inp, source = service_basis
    seed = call("editor", "POST", path, inp)
    personal = call(
        "editor",
        "POST",
        path + "/" + seed["id"] + "/reviews",
        {
            "expected_revision": seed["revision"],
            "idempotency_key": "private",
            "action": "draft",
            "cause": "仅原作者可见的原因",
            "scope": "private",
        },
    )
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    password = secrets.token_urlsafe(24)
    oid = UUID(seed["opportunity_id"])
    sid = UUID(ids["space"])
    with Session(engine) as db:
        bootstrap_identity(
            db,
            username="r5.capacity.service",
            password=password,
            name="轮值服务",
            space_id=sid,
            persona="service",
            role="reviewer",
        )
    expected = {seed["id"]}

    def seed_rows(values, for_deal=oid):
        with Session(engine) as db:
            for overrides in values:
                record_id = uuid4()
                body = {**personal["data"], **overrides}
                row = WorkRecord(
                    id=record_id,
                    space_id=sid,
                    opportunity_id=for_deal,
                    kind=cases.KIND,
                    object_key=str(record_id),
                    revision=1,
                )
                db.add(row)
                db.flush()
                db.add(
                    WorkRecordRevision(
                        record_id=record_id,
                        revision=1,
                        actor_id=UUID(ids["editor"]),
                        request_key=str(record_id),
                        request_digest=digest(body),
                        data=body,
                    )
                )
                yield str(record_id)
            db.commit()

    expected.update(seed_rows({"title": f"隔离容量演练 {n}"} for n in range(119)))
    qpath = "/api/commercial/spaces/" + str(sid)
    receipt = {
        "database": "isolated SQLite",
        "persona": "service",
        "role": "reviewer",
        "visible_cases": 120,
        "fixture": "1 HTTP case and 119 synthetic direct SQL copies of its authenticated revision, one project and one authorized frozen item. Private draft belongs to another account.",
        "timing": "FastAPI TestClient request plus JSON decode in process; 3 requests per endpoint per configuration, median wall time in ms. SQL counts include authentication and ACL.",
    }
    receipt_path = os.environ.get("R5_SERVICE_CAPACITY_RECEIPT")

    def checkpoint():
        if receipt_path:
            Path(receipt_path).write_text(
                json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
            )

    with TestClient(app) as client:
        auth = client.post(
            "/api/commercial/auth/login",
            json={"username": "r5.capacity.service", "password": password},
        )
        assert auth.status_code == 200
        headers = {"Authorization": "Bearer " + auth.json()["access_token"]}

        def measure(suffix, visible):
            counts = [0]

            def count(conn, cursor, statement, parameters, context, executemany):
                if str(conn.engine.url.database) == str(tmp_path / "r5.sqlite"):
                    counts[0] += 1

            event.listen(Engine, "before_cursor_execute", count)
            try:
                with patch.object(
                    delivery, "checked_snapshot", wraps=delivery.checked_snapshot
                ) as reads:
                    start = perf_counter()
                    response = client.get(qpath + suffix, headers=headers)
                    payload = response.json()
                    elapsed = (perf_counter() - start) * 1000
                assert response.status_code == 200, response.text
                if suffix == "/service-cases":
                    assert len(payload["items"]) == visible and {
                        v["id"] for v in payload["items"]
                    } == (expected if visible else set())
                    assert all(
                        v["data"]["reviews"] == []
                        and v["baseline"]["acceptance"] == "连续三条回执"
                        for v in payload["items"]
                    )
                else:
                    assert (
                        payload["service"]["cases"]
                        == payload["service"]["unknown_target"]
                        == visible
                    )
                return {
                    "sql": counts[0],
                    "frozen_reads": reads.call_count,
                    "ms": round(elapsed, 1),
                    "visible_cases": visible,
                }
            finally:
                event.remove(Engine, "before_cursor_execute", count)

        def sample():
            result = {}
            for suffix in ("/service-cases", "/quality"):
                runs = [measure(suffix, 120) for _ in range(3)]
                result[suffix] = {
                    "sql": [r["sql"] for r in runs],
                    "frozen_reads": [r["frozen_reads"] for r in runs],
                    "duration_ms": [r["ms"] for r in runs],
                    "median_ms": median(r["ms"] for r in runs),
                }
            return result

        # Reproduce the original per-case read cost on the same records and authorization path.
        def per_case(db, actor, space, **filters):
            from app.services.commercial_service_clocks import clocks
            for row in db.scalars(select(WorkRecord).where(WorkRecord.space_id == space, WorkRecord.kind == cases.KIND)):
                opp = business._opportunity(db, actor, row.opportunity_id)
                _, ver = records.lookup(db, actor, space, cases.KIND, row.id, opp.id)
                data = ver.data
                snap = delivery.frozen_for_opportunity(db, actor, opp, UUID(data["delivery_id"]), data["delivery_revision"], data["purpose"])
                yield opp, records.output(row, ver), snap, clocks(data), ver.created_at.isoformat()

        with patch.object(queue, "visible", per_case):
            receipt["before"] = sample()
        checkpoint()
        assert all(v["frozen_reads"] == [120] * 3 for v in receipt["before"].values())
        receipt["after"] = sample()
        assert all(v["frozen_reads"] == [1] * 3 for v in receipt["after"].values())
        for k in receipt["after"]:
            assert (
                max(receipt["after"][k]["sql"]) < min(receipt["before"][k]["sql"]) / 5
            )
        # Check separate purposes/revisions, and a historical invalid item inside the same scope.
        list(
            seed_rows(
                [
                    {"item_id": str(uuid4())},
                    {"purpose": "customer"},
                    {"delivery_revision": 1},
                    {"delivery_id": str(uuid4())},
                ]
            )
        )
        other_account = call(
            "admin",
            "POST",
            "/api/commercial/accounts",
            {
                "name": "另一容量演练客户",
                "space_id": str(sid),
                "signal_ids": [source["id"]],
                "idempotency_key": "other-capacity-account",
            },
            code=201,
        )
        other_deal = call(
            "admin",
            "POST",
            "/api/commercial/opportunities",
            {
                "title": "另一个商机",
                "account_id": other_account["id"],
                "space_id": str(sid),
                "signal_id": source["id"],
                "owner_id": ids["admin"],
                "next_action": "查原文",
                "reason": "跨商机隔离",
                "idempotency_key": "other-capacity-opp",
            },
            code=201,
        )
        list(seed_rows([{}], for_deal=UUID(other_deal["id"])))
        receipt["invalid_historical_rows_hidden"] = [
            "item",
            "purpose",
            "revision",
            "delivery_id",
            "opportunity_id",
        ]
        controls = measure("/service-cases", 120)
        assert controls["frozen_reads"] == 3
        receipt["scope_control_reads"] = controls
        assert len(call("editor", "GET", path)["items"][0]["data"]["reviews"]) == 1
        snapshot = call(
            "admin",
            "GET",
            path.removesuffix("/service-cases")
            + "/delivery-projects/"
            + inp["delivery_id"]
            + "/snapshots/"
            + str(inp["delivery_revision"])
            + "?purpose=service",
        )
        link = snapshot["items"][0]["source"]
        call(
            "admin",
            "POST",
            "/api/commercial/knowledge-entries/" + link["entry_id"] + "/review",
            {
                "space_id": str(sid),
                "expected_revision": link["entry_revision"],
                "decision": "revoke",
                "reason": "撤销本条交付依据",
                "idempotency_key": "capacity-revoke",
            },
        )
        receipt["next_request_after_evidence_withdrawal"] = {
            s: measure(s, 0) for s in ("/service-cases", "/quality")
        }
        assert all(
            r["frozen_reads"] == 3
            for r in receipt["next_request_after_evidence_withdrawal"].values()
        )
        receipt["private_review_hidden_in_all_120"] = True
        checkpoint()
    engine.dispose()


def test_mixed_delivery_pins_check_each_revision_and_withdraw_only_dependent_cases(service_basis, team):

    call, ids, path, first, _ = service_basis
    sid = ids["space"]
    queue = f"/api/commercial/spaces/{sid}/service-cases"
    board = f"/api/commercial/spaces/{sid}/quality"
    first_case = call("editor", "POST", path, first)
    project = path.removesuffix("/service-cases") + "/delivery-projects/" + first["delivery_id"]
    original = call("admin", "GET", project + f"/snapshots/{first['delivery_revision']}?purpose=service")
    primary_pin = original["items"][0]["source"]

    second_source = call("admin", "POST", "/api/intelligence/sources", {
        "space_id": sid, "idempotency_key": "service-supplement", "name": "独立实施说明",
        "entry_url": "https://service.example", "approved_domains": ["service.example"],
        "authorization_ref": "owned-sample", "kind": "company", "status": "active",
    }, code=201)
    signal = call("admin", "POST", f"/api/intelligence/sources/{second_source['id']}/imports", {
        "url": "https://service.example/contract", "title": "隔离实施附件",
        "body": "采购人：合成工厂。\n现场容量验证单独记录。", "authorization_ref": "owned-sample",
        "idempotency_key": "supplement-body",
    })["signals"][0]
    span = signal["spans"][0]
    knowledge = {
        "space_id": sid, "usage_scope": "space", "title": "现场容量核对", "body": "演练环境容量",
        "scenario": "交付", "product_version": "1", "owner_id": ids["admin"],
        "sources": [{"signal_id": signal["id"], "revision_id": signal["revision_id"],
                     "span_id": span["id"], "quote": span["text"]}],
        "expires_at": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
    }
    url = "/api/commercial/knowledge-entries"
    entry = call("admin", "POST", url, {**knowledge, "expected_revision": 0, "idempotency_key": "draft-B"})
    entry_url = url + "/" + entry["id"]

    def approve(revision):
        return call("editor", "POST", entry_url + "/review", {
            "space_id": sid, "decision": "approve", "reason": "已核查隔离附件",
            "expected_revision": revision, "idempotency_key": f"approve-B-{revision}",
        })["revision"]

    def add_then_freeze(revision, pin_revision):
        pin = {"entry_id": entry["id"], "entry_revision": pin_revision}
        created = call("editor", "POST", project + "/handoffs", {
            "expected_revision": revision, "idempotency_key": f"add-B-{revision}", "source": pin,
            "owner_id": ids["admin"], "title": f"现场标准 {pin_revision}", "deliverable": "隔离核对项",
            "audience": "internal", "acceptance_criteria": f"容量基线 {pin_revision}",
        })
        item_id = created["data"]["items"][-1]["id"]
        accepted = call("admin", "POST", project + f"/handoffs/{item_id}/review", {
            "expected_revision": created["revision"], "idempotency_key": f"accept-B-{revision}",
            "decision": "accept", "reason": "已核对",
        })
        frozen = call("admin", "POST", project + "/freeze", {
            "expected_revision": accepted["revision"], "idempotency_key": f"freeze-B-{revision}",
            "purpose": "service", "reason": "转服务值班",
        })
        case = call("editor", "POST", path, {
            **first, "delivery_revision": frozen["revision"], "item_id": item_id,
            "idempotency_key": f"case-B-{revision}",
        })
        return frozen["revision"], case

    pin_v2 = approve(entry["revision"])
    middle_revision, middle_case = add_then_freeze(first["delivery_revision"], pin_v2)
    amendment = call("admin", "POST", entry_url + "/revisions", {
        **knowledge, "body": "演练环境复核容量", "expected_revision": pin_v2, "idempotency_key": "amend-B",
    })
    pin_v4 = approve(amendment["revision"])
    final_revision, final_case = add_then_freeze(middle_revision, pin_v4)
    expected = {first_case["id"], middle_case["id"], final_case["id"]}

    with patch.object(delivery, "basis", wraps=delivery.basis) as checked, patch.object(
        delivery, "checked_snapshot", wraps=delivery.checked_snapshot
    ) as frozen:
        items = call("editor", "GET", queue)["items"]
        assert {r["id"] for r in items} == expected
        assert {r["baseline"]["acceptance"] for r in items} == {
            "连续三条回执", f"容量基线 {pin_v2}", f"容量基线 {pin_v4}",
        }
        assert {c.args[4] for c in frozen.call_args_list} == {
            first["delivery_revision"], middle_revision, final_revision,
        }
        assert frozen.call_count == checked.call_count == 3
        assert {(c.args[3]["entry_id"], c.args[3]["entry_revision"]) for c in checked.call_args_list} == {
            (primary_pin["entry_id"], primary_pin["entry_revision"]), (entry["id"], pin_v2), (entry["id"], pin_v4),
        }
    assert call("editor", "GET", board)["service"]["cases"] == 3

    # Inject one damaged historical read. The migrated database enforces immutable revision rows.
    verify = delivery.checked_snapshot

    def corrupt_read(db, actor, opp, did, revision, purpose, data, current, read_basis):
        if str(did) == first["delivery_id"] and revision == final_revision:
            data = deepcopy(data)
            data["freezes"]["service"]["content_digest"] = "0" * 64
        return verify(db, actor, opp, did, revision, purpose, data, current, read_basis)

    with patch.object(delivery, "checked_snapshot", side_effect=corrupt_read):
        assert {r["id"] for r in call("editor", "GET", queue)["items"]} == {first_case["id"], middle_case["id"]}
        assert call("editor", "GET", board)["service"]["cases"] == 2

    call("admin", "PATCH", f"/api/intelligence/sources/{second_source['id']}", {
        **second_source["config"], "expected_revision": second_source["revision"], "access_revoked": True,
    })
    assert [r["id"] for r in call("editor", "GET", queue)["items"]] == [first_case["id"]]
    assert call("editor", "GET", board)["service"]["cases"] == 1
    request, _ = team
    assert request("admin", "DELETE", f"/api/commercial/spaces/{sid}/members/{ids['editor']}").status_code == 204
    call("editor", "GET", queue, code=403)
    call("editor", "GET", board, code=403)
    assert [r["id"] for r in call("admin", "GET", queue)["items"]] == [first_case["id"]]


def test_frozen_bid_authority_keeps_distinct_rows_versions_purposes_and_callers():
    from fastapi import HTTPException

    actor = object()
    other_actor = object()
    project = object()
    other_project = object()
    key = str(uuid4())
    visible = str(uuid4())
    private = str(uuid4())
    first = {"bid_id": key, "bid_revision": 1, "row_id": visible}

    def authorized(db, who, opp, ref, for_use):
        assert for_use is False
        if ref["row_id"] == private or who != actor or opp != project:
            raise HTTPException(403, "withheld")

    with patch.object(delivery, "basis", side_effect=authorized) as checked:
        read = delivery.frozen_basis_reader(None, actor, project)
        assert read("service", first)
        assert read("service", dict(reversed(list(first.items()))))
        assert not read("service", {**first, "row_id": private})
        assert not read("service", {**first, "row_id": private})
        assert read("service", {**first, "bid_revision": 2})
        assert read("customer", first)
        assert not delivery.frozen_basis_reader(None, other_actor, project)("service", first)
        assert not delivery.frozen_basis_reader(None, actor, other_project)("service", first)
        assert checked.call_count == 6
