"""Authenticated, synthetic R15 list/preview tests with request-scoped SQL counters."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID

import test_r5_commercial_journey as journey
from sqlalchemy import event, update
from test_commercial_playbook import imported
from test_commercial_r7_radar import capture, ok, ref, restrict
from test_commercial_r12_bid import build_workflow, signed
from test_r12_radar import db_factory

from app.models.commercial_business import CommercialOpportunity
from app.models.commercial_intelligence import IntelligenceSignalRevision
from app.models.commercial_playbook import PlaybookRevision
from app.models.decision_studio_entities import KnowledgeSpaceMembership
from app.services import commercial_playbook as plans
from app.services.commercial_identity import Principal

team = journey.team


def sample(req, url):
    with db_factory()() as db:
        engine = db.get_bind()
    statements = []

    def count(connection, cursor, sql, *args):
        statements.append(sql)

    event.listen(engine, "before_cursor_execute", count)
    try:
        res = req("editor", "GET", url)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    payload = ok(res)
    assert statements and all(sql.lstrip().upper().startswith("SELECT") for sql in statements)
    print(
        url.split("/")[-1],
        len(statements),
        "sql",
        len(res.content),
        "bytes",
        len(payload["items"]),
        "items",
    )
    return payload, len(statements), len(res.content)


def seed_plans(oid, people):
    admin = Principal(UUID(people["admin"]))
    with db_factory()() as db:
        space = UUID(people["space"])
        mid, item = imported((db, space, (admin,)), "formal-report.json")
        opp = db.get(CommercialOpportunity, UUID(oid))
        plan = plans.compile_plan(db, admin, opp, item)
        for i in range(1, 26):
            db.add(
                PlaybookRevision(
                    opportunity_id=opp.id,
                    actor_id=admin.user_id,
                    revision=i,
                    request_key=f"plan-{i}",
                    request_digest="b" * 64,
                    migration_item_id=item,
                    content=plan,
                )
            )
        db.commit()
    return mid


def win(req, people, w, base):
    opp = w["op"]
    with db_factory()() as db:
        db.execute(
            update(CommercialOpportunity)
            .where(CommercialOpportunity.id == UUID(opp["id"]))
            .values(stage="proposal")
        )
        db.commit()
    award = capture(
        req, w["src"], "中标结果公告", "award", w["header"] + "中标结果：审计项目获选，双方安排交接。"
    )
    ok(
        req(
            "editor",
            "POST",
            base + "/stage",
            dict(
                expected_revision=opp["revision"],
                stage="won",
                exit_evidence=[ref(award, "获选")],
                reason="模拟中标结果已核对",
                idempotency_key="won",
            ),
        )
    )
    project = ok(
        req(
            "editor",
            "POST",
            base + "/delivery-projects",
            dict(title="审计交接", delivery_owner_id=people["editor"], idempotency_key="assign"),
        )
    )
    return base + "/delivery-projects/" + project["id"] + "/signed-commitments"


def test_list_budgets_for_three_paths(team):
    req, people = team
    w = build_workflow(team)
    base = "/api/commercial/opportunities/" + w["op"]["id"]
    for i in range(1, 20):
        other = ok(
            req(
                "admin",
                "POST",
                base + "/bids",
                dict(package_key=f"B{i}", title=f"分包{i}", idempotency_key=f"pkg-{i}"),
            )
        )
    mid = seed_plans(w["op"]["id"], people)
    src = ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                **w["src"]["config"],
                "name": "答复",
                "space_id": people["space"],
                "idempotency_key": "reply-src",
            },
        )
    )
    replies = []
    for i in range(500):
        if i < 30:
            replies.append(
                capture(
                    req, src, "采购人答复", f"right-{i}", w["header"] + f"采购人答复：审计报告第{i}条。"
                )
            )
        else:
            capture(
                req,
                src,
                "无关采购人答复",
                f"noise-{i}",
                f"采购人：机构{i}\n项目编号：D-{i}\n包号：B{i % 19 + 1}\n采购人答复：例行维护。",
            )
    with db_factory()() as db:
        db.execute(
            update(IntelligenceSignalRevision)
            .where(IntelligenceSignalRevision.revision_id.in_([UUID(x["revision_id"]) for x in replies]))
            .values(created_at=datetime(2026, 1, 1, tzinfo=UTC))
        )
        db.commit()
    _, receipt = signed(w)
    signed_url = win(req, people, w, base)
    replies_url = w["url"] + "/clarifications"
    plan_url = base + "/playbooks"
    summary = "?summary=true&limit=25"
    legacy_reads = [sample(req, u) for u in (replies_url + "?limit=25", plan_url, signed_url)]
    legacy = [r[0] for r in legacy_reads]
    assert len(legacy[0]["items"]) == 25 and len(legacy[1]["items"]) == 25 and len(legacy[2]["items"]) == 1

    budgets = [sample(req, u + summary) for u in (replies_url, plan_url, signed_url)]
    for baseline, (actual, count, size), limit in zip(legacy, budgets, [20, 20, 65]):
        assert count <= limit and size < 65536
        assert len(actual["items"]) == len(baseline["items"]) <= 25
    pages, plans_page, commitments = [x[0] for x in budgets]
    assert pages["items"] == legacy[0]["items"]
    assert commitments["delivery_owner_id"] == people["editor"]
    assert all(row["title"] and row["actor_id"] == people["admin"] for row in plans_page["items"])
    assert "cards" not in str(plans_page["items"][0].keys())
    assert plans_page["current_revision"] == 25
    assert all(row["card_count"] == 6 for row in plans_page["items"])
    assert [row["id"] for row in plans_page["items"]] == [row["id"] for row in legacy[1]["items"]]
    assert ok(req("editor", "GET", plan_url + "?revision=25")) == legacy[1]["items"][0]
    assert ok(req("editor", "GET", plan_url + "?revision=1")) == legacy[1]["items"][-1]
    slot = commitments["items"][0]
    assert slot["sha256"] == receipt["sha256"]
    assert slot["criterion"] == legacy[2]["items"][0]["criterion"][:64]
    assert "wording" not in slot and "requirement_quote" not in slot
    detail_path = signed_url + "?" + urlencode({"detail_key": slot["detail_key"]})
    assert ok(req("editor", "GET", detail_path)) == legacy[2]["items"][0]
    assert req("admin", "GET", detail_path).status_code == 404
    assert req("external", "GET", detail_path).status_code == 403
    # All 30 answers have the same timestamp, so stable tie-breaking is essential.
    tail = ok(
        req("editor", "GET", replies_url + summary + "&" + urlencode({"after": pages["next_cursor"]}))
    )
    entries = pages["items"] + tail["items"]
    assert len(entries) == 30 and tail["next_cursor"] is None
    assert len({row["id"] for row in entries}) == 30
    assert {row["revision_id"] for row in entries} == {row["revision_id"] for row in replies}
    assert [row["id"] for row in entries] == sorted((row["id"] for row in entries), reverse=True)
    more = replies_url + summary + "&" + urlencode({"after": pages["next_cursor"]})
    assert req("admin", "GET", more).status_code == 422
    assert req("editor", "GET", more + "&query=test").status_code == 422
    other_url = base + "/response-book/" + other["id"] + "/clarifications"
    assert req("editor", "GET", more.replace(replies_url, other_url)).status_code == 422
    assert ok(req("editor", "GET", other_url + summary))["items"] == []
    for role, expected in [("reviewer", 422), ("editor", 200)]:
        with db_factory()() as db:
            db.execute(
                update(KnowledgeSpaceMembership)
                .where(
                    KnowledgeSpaceMembership.space_id == UUID(people["space"]),
                    KnowledgeSpaceMembership.member_id == people["editor"],
                )
                .values(role=role)
            )
            db.commit()
        assert req("editor", "GET", more).status_code == expected
    preview_path = replies_url + "/" + entries[0]["id"]
    assert ok(req("editor", "GET", preview_path))["revision_id"] == entries[0]["revision_id"]
    restrict(req, src)
    assert req("editor", "GET", preview_path).status_code == 404
    assert ok(req("editor", "GET", replies_url + summary))["items"] == []
    seen = []
    url = plan_url + "?summary=true&limit=4"
    while url:
        page = ok(req("editor", "GET", url))
        seen.extend(row["revision"] for row in page["items"])
        token = page["next_cursor"]
        url = plan_url + "?summary=true&limit=4&" + urlencode({"after": token}) if token else None
        if url:
            assert req("admin", "GET", url).status_code == 422
    assert seen == list(range(25, 0, -1))
    ok(req("admin", "POST", f"/api/commercial/migrations/batches/{mid}/withdraw"))
    assert ok(req("editor", "GET", plan_url + summary))["items"] == []
    assert req("editor", "GET", plan_url + "?revision=1").status_code == 403
    restrict(req, w["supplier"])
    assert ok(req("editor", "GET", signed_url + summary))["items"] == []
    assert req("editor", "GET", detail_path).status_code == 404
    assert ok(req("admin", "GET", signed_url + summary))["items"][0]["sha256"] == receipt["sha256"]

    # Explicit export only. Persist synthetic keys, counts and hashes, never content or credentials.
    if output := os.getenv("R15_LIST_METRICS"):

        def record(results):
            return {
                label: {
                    "selects": count,
                    "bytes": size,
                    "ordered_keys": [row["id"] if "id" in row else row["source"] for row in data["items"]],
                }
                for label, (data, count, size) in zip(("answers", "plans", "signed"), results)
            }

        snapshot = {
            "scope": "isolated SQLite, synthetic data, authenticated ASGI, uncompressed JSON",
            "legacy_shape": record(legacy_reads),
            "summary": record(budgets),
            "all_answers_ordered": [row["id"] for row in entries],
            "all_plan_revisions_ordered": seen,
            "signed_sha256": receipt["sha256"],
        }
        Path(output).write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")


def test_independent_signed_pages_and_inflight_revoke(team, monkeypatch):
    from test_commercial_r12_bid import split_and_review

    from app.models.commercial_intelligence import SourceRegistration
    from app.services.commercial_list_scope import ListScope

    req, people = team
    w = build_workflow(team)
    cid = split_and_review(w)
    for heading in ("甲", "乙"):
        draft = w["send"]("paragraph", criteria=[cid], heading=heading, wording=f"交付服务{heading}")
    signed_doc = w["send"]("sign", actor="admin", expected_sha256=draft["sha256"])
    url = win(req, people, w, "/api/commercial/opportunities/" + w["op"]["id"])
    full = ok(req("editor", "GET", url))["items"]
    first = ok(req("editor", "GET", url + "?summary=true&limit=1"))
    second = ok(
        req("editor", "GET", url + "?summary=true&limit=1&" + urlencode({"after": first["next_cursor"]}))
    )
    assert len(first["items"]) == len(second["items"]) == 1
    assert second["next_cursor"] is None
    for index, row in enumerate(first["items"] + second["items"]):
        assert row["sha256"] == signed_doc["receipts"][-1]["sha256"]
        assert (
            ok(req("editor", "GET", url + "?" + urlencode({"detail_key": row["detail_key"]})))
            == full[index]
        )
    original = ListScope.verify

    def revoke(self):
        self.db.execute(
            update(SourceRegistration)
            .where(SourceRegistration.id == UUID(w["supplier"]["id"]))
            .values(access_revoked=True)
        )
        return original(self)

    monkeypatch.setattr(ListScope, "verify", revoke)
    result = req("editor", "GET", url + "?summary=true")
    assert result.status_code == 409 and "交付服务" not in result.text and "detail_key" not in result.text
