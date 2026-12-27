"""Signed bid wording survives the win; current proof and permissions still gate its use."""

from datetime import UTC, datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from math import ceil
import json
import os
from pathlib import Path
from time import perf_counter
from uuid import UUID, uuid4

from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from app.models.commercial_business import CommercialOpportunity
from app.services import commercial_business, commercial_r12_bid
from test_commercial_r12_bid import build_workflow, split_and_review
from test_commercial_r7_radar import capture, ok, ref, restrict
from test_r5_commercial_journey import team  # noqa: F401


def measure_candidate_reads(request, path, output):
    """Optional on-demand local ASGI stress sample; neither network nor staff time."""
    levels = []
    actors = ("admin", "editor", "external", "editor")

    def visit(actor):
        t0 = perf_counter()
        response = request(actor, "GET", path)
        latency = 1000 * (perf_counter() - t0)
        if actor == "external":
            assert (
                response.status_code in (403, 404)
                and "签发章节" not in response.text
                and "提交审计报告" not in response.text
            )
        else:
            assert response.status_code == 200 and len(response.json()["items"]) == 2, response.text
        return response.status_code, latency

    for concurrency in (1, 4, 8):
        t0 = perf_counter()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            rows = list(pool.map(visit, actors * 4))
        elapsed = perf_counter() - t0
        authorized = sorted(latency for code, latency in rows if code == 200)
        levels.append(
            {
                "concurrency": concurrency,
                "requests": len(rows),
                "authorized_reads": len(authorized),
                "correct_denials": len(rows) - len(authorized),
                "elapsed_seconds": round(elapsed, 3),
                "mixed_requests_per_second": round(len(rows) / elapsed, 2),
                "authorized_p50_ms": round(authorized[ceil(len(authorized) * 0.5) - 1], 1),
                "authorized_p95_ms": round(authorized[ceil(len(authorized) * 0.95) - 1], 1),
            }
        )
    Path(output).write_text(
        json.dumps(
            {
                "scope": "local FastAPI TestClient and SQLite, synthetic dataset, two signed sections, three principals",
                "quantile": "nearest rank; authorized latency and mixed throughput",
                "levels": levels,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )


def test_win_handoff_replay_return_scope_loss_and_no_stale_freeze(team, tmp_path, monkeypatch):
    request, ids = team
    w = build_workflow(team)
    cid = split_and_review(w)
    for heading, wording in [("审计报告", "提交审计报告。"), ("回放", "交付回放样本。")]:
        draft = w["send"]("paragraph", criteria=[cid], heading=heading, wording=wording)
    signed = w["send"]("sign", actor="admin", expected_sha256=draft["sha256"])
    receipt = signed["receipts"][-1]
    opp = w["op"]
    path = "/api/commercial/opportunities/" + opp["id"]

    # Preload only the synthetic stage; the win, creation, handoff, return and freeze use HTTP.
    engine = create_engine(f"sqlite:///{tmp_path / 'r5.sqlite'}")
    with Session(engine) as db:
        db.execute(
            update(CommercialOpportunity)
            .where(CommercialOpportunity.id == UUID(opp["id"]))
            .values(stage="proposal")
        )
        db.commit()
    engine.dispose()
    result = capture(
        request, w["src"], "中标结果公告", "award", w["header"] + "中标结果：审计项目获选，双方安排交接。"
    )
    ok(
        request(
            "editor",
            "POST",
            path + "/stage",
            {
                "expected_revision": opp["revision"],
                "stage": "won",
                "exit_evidence": [ref(result, "获选")],
                "reason": "模拟中标结果已核对",
                "idempotency_key": "won",
            },
        )
    )
    project = ok(
        request(
            "editor",
            "POST",
            path + "/delivery-projects",
            {
                "title": "审计交接",
                "delivery_owner_id": ids["editor"],
                "idempotency_key": "assign",
            },
        )
    )
    base = path + "/delivery-projects/" + project["id"]
    choices = base + "/signed-commitments"

    def read(user="editor"):
        return ok(request(user, "GET", choices))

    candidates = read()["items"]
    assert len(candidates) == 2, read()
    assert all(
        s["sha256"] == receipt["sha256"] and s["source"]["receipt_id"] == receipt["id"] for s in candidates
    )
    assert {s["wording"] for s in candidates} == {"提交审计报告。", "交付回放样本。"}
    assert all(s["requirement_quote"] == w["text"] and s["package_key"] == "A" for s in candidates)
    assert not ok(request("editor", "GET", w["url"] + "/verify/" + receipt["id"]))["valid"]
    assert request("external", "GET", choices).status_code in (403, 404)
    benchmark = os.getenv("AF_R13_HANDOFF_BENCHMARK")
    if benchmark:
        measure_candidate_reads(request, choices, benchmark)

    future = datetime.now(UTC) + timedelta(days=13)

    class Future(datetime):
        @classmethod
        def now(cls, tz=None):
            return future.astimezone(tz)

    monkeypatch.setattr(commercial_business, "datetime", Future)
    monkeypatch.setattr(commercial_r12_bid, "datetime", Future)
    assert len(read()["items"]) == 2
    assert request("editor", "GET", w["url"] + "/download?receipt_id=" + receipt["id"]).status_code == 409

    def body(c, revision, key):
        return {
            "source": c["source"],
            "expected_revision": revision,
            "owner_id": ids["editor"],
            "idempotency_key": key,
            "acceptance_criteria": "独立复核三份样本",
        }

    tampered = body(candidates[0], project["revision"], "wrong")
    tampered["source"] = {**tampered["source"], "section_id": str(uuid4())}
    assert request("editor", "POST", choices, tampered).status_code == 409
    first = body(candidates[0], project["revision"], "first")
    current = ok(request("admin", "POST", choices, first))
    assert ok(request("admin", "POST", choices, first)) == current
    assert (
        request("admin", "POST", choices, body(candidates[0], current["revision"], "duplicate")).status_code
        == 409
    )
    first_id = current["data"]["items"][0]["id"]
    assert read()["items"][0]["imported_item_id"] == first_id
    current = ok(request("admin", "POST", choices, body(candidates[1], current["revision"], "second")))
    second_id = current["data"]["items"][1]["id"]

    def act(suffix, fields, who="editor"):
        nonlocal current
        current = ok(
            request(
                who,
                "POST",
                base + suffix,
                {**fields, "expected_revision": current["revision"], "idempotency_key": str(uuid4())},
            )
        )
        return current

    act("/handoffs/" + first_id + "/review", {"decision": "accept", "reason": "已核对条件"})
    act("/handoffs/" + second_id + "/review", {"decision": "return", "reason": "补验收样本"})
    assert [i["status"] for i in current["data"]["items"]] == ["accepted", "returned"]
    act(
        "/handoffs/" + second_id + "/resubmit",
        {
            "owner_id": ids["editor"],
            "source": candidates[1]["source"],
            "title": "客户端自拟标题",
            "deliverable": "伪造的对客措辞",
            "acceptance_criteria": "复核两组回放样本",
        },
        "admin",
    )
    assert current["data"]["items"][1]["deliverable"] == "交付回放样本。"
    assert current["data"]["items"][1]["acceptance_criteria"] == "复核两组回放样本"
    assert (
        request(
            "editor",
            "POST",
            choices + "/" + first_id + "/exclude",
            {
                "expected_revision": current["revision"],
                "idempotency_key": "exclude-current",
                "reason": "尝试移除仍然有效的承诺",
            },
        ).status_code
        == 409
    )
    assert (
        request(
            "editor",
            "POST",
            base + "/freeze",
            {
                "purpose": "service",
                "reason": "未接收",
                "expected_revision": current["revision"],
                "idempotency_key": "freeze-pending",
            },
        ).status_code
        == 409
    )
    act("/handoffs/" + second_id + "/review", {"decision": "accept", "reason": "补件后同意接收"})
    act("/freeze", {"purpose": "service", "reason": "记录交接基线"})
    frozen_route = base + "/snapshots/" + str(current["revision"]) + "?purpose=service"
    assert len(ok(request("editor", "GET", frozen_route))["items"]) == 2
    restrict(request, w["supplier"])
    hidden = read()
    assert hidden["items"] == [] and {s["item_id"] for s in hidden["affected"]} == {first_id, second_id}
    assert "审计报告" not in str(hidden) and receipt["sha256"] not in str(hidden)
    assert request("editor", "GET", frozen_route).status_code in (403, 409)
    assert (
        request(
            "editor",
            "POST",
            base + "/freeze",
            {
                "purpose": "service",
                "reason": "不可复用失效签发",
                "expected_revision": current["revision"],
                "idempotency_key": "freeze-invalid",
            },
        ).status_code
        == 409
    )
    assert "提交审计报告" not in str(ok(request("editor", "GET", path + "/delivery-projects")))
    # The lead can record a disposition without seeing the inaccessible source text.
    act("/signed-commitments/" + first_id + "/exclude", {"reason": "已记录撤回，等待新授权"})
    assert len(read()["affected"]) == 1
    assert read()["dispositions"][0]["reason"] == "已记录撤回，等待新授权"
    assert not read("admin")["dispositions"]
    role_scope = ok(request("admin", "GET", "/api/intelligence/sources?space_id=" + ids["space"]))
    source = next(s for s in role_scope if s["id"] == w["supplier"]["id"])
    ok(
        request(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + source["id"],
            {
                **source["config"],
                "expected_revision": source["revision"],
                "audience": "space",
            },
        )
    )
    restored = next(c for c in read()["items"] if c["was_excluded"])
    current = ok(request("editor", "POST", choices, body(restored, current["revision"], "restore")))
    assert len(current["data"]["items"]) == 2 and current["data"]["items"][0]["id"] == first_id
    assert current["data"]["items"][0]["status"] == "pending"
    # A new correction for the same package invalidates the signed basis even for the source owner.
    capture(
        request, w["src"], "项目更正公告", "amendment", w["header"] + "资格要求更正：需另行提供有效授权。"
    )
    assert read("admin")["items"] == []
