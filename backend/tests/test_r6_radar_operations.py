"""Isolated team HTTP and collector replay. No remote HTTP transport is used."""

import base64
import io
import json
from zipfile import ZipFile
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select

from app.models.commercial_intelligence import SourceRegistration
from app.models.commercial_runtime import CommercialStageCheckpoint
from app.schemas.commercial_intelligence import FetchRequest
from app.services import (
    commercial_intelligence as intel,
    commercial_radar_operations as radar,
)
from test_commercial_intelligence import ctx, html, source
from test_r5_commercial_journey import team


def ok(resp):
    assert resp.is_success, resp.text
    return resp.json()


def test_cross_page_change_withdrawal_subscription_receipts_and_revocation(team):
    request, ids = team
    sid = ids["space"]
    host = "https://notice.example"
    root = f"/api/commercial/spaces/{sid}/radar-operations"
    config = {
        "space_id": sid,
        "idempotency_key": "synthetic-column",
        "name": "演练公告",
        "entry_url": host + "/public",
        "column_name": "新增和变更",
        "operator_id": ids["editor"],
        "path_prefixes": ["/public"],
        "authorization_ref": "isolated-fixture-only",
        "approved_domains": ["notice.example"],
        "kind": "procurement",
        "status": "active",
        "readable_scope": "body_and_attachments",
    }
    src = ok(request("admin", "POST", "/api/intelligence/sources", config))

    def ingest(key, title, body, path=None, day=1, source_id=None):
        return request(
            "editor",
            "POST",
            f"/api/intelligence/sources/{source_id or src['id']}/imports",
            {
                "url": host + (path or "/public/" + key),
                "title": title,
                "body": body,
                "idempotency_key": key,
                "authorization_ref": "isolated-fixture-only",
                "published_at": f"2028-04-{day:02d}T09:00:00+08:00",
            },
        )

    base = "采购人：海潮合成工厂\n统一社会信用代码：91310000000000020X\n项目编号：SYN-W8\n包号：01\n"
    title = "港口数字项目采购公告"
    body = (
        base
        + "上海港口开展视觉识别改造。\n资格要求：必须具备合成乙类证书\n投标截止时间：2028年05月22日 16:00\n详见附件清单。"
    )
    assert ingest("outside", title, body, "/outside/item").status_code == 422
    sig = ok(ingest("s1", title, body))["signals"][0]
    assert ok(ingest("s1", title, body))["captured"] == 0
    assert ok(ingest("s1-other", title, body, "/public/s1"))["captured"] == 0
    ok(
        ingest(
            "s2", title, body.replace("包号：01", "包号：02").replace("上海", "宁波")
        )
    )
    ok(
        ingest(
            "s3",
            title,
            body.replace("统一社会信用代码：91310000000000020X\n", "").replace(
                "上海", "温州"
            ),
        )
    )
    account = ok(
        request(
            "editor",
            "POST",
            "/api/commercial/accounts",
            {
                "space_id": sid,
                "name": "海潮合成工厂",
                "signal_ids": [sig["id"]],
                "idempotency_key": "account",
            },
        )
    )
    opp = ok(
        request(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": sid,
                "account_id": account["id"],
                "signal_id": sig["id"],
                "title": "视觉改造",
                "owner_id": ids["editor"],
                "next_action": "核新公告",
                "reason": "演练",
                "idempotency_key": "deal",
            },
        )
    )
    purchase_url = "/api/commercial/opportunities/" + opp["id"] + "/procurement"
    purchase = lambda: ok(request("editor", "GET", purchase_url))
    other = ok(
        request(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {**config, "idempotency_key": "alternative", "name": "更正栏"},
        )
    )
    ok(
        ingest(
            "unrelated",
            "港口数字项目终止公告",
            base.replace("包号：01", "包号：02"),
            day=2,
            source_id=other["id"],
        )
    )
    assert purchase()["deadline_status"] == "upcoming"
    watch = {
        "name": "上海港口视觉",
        "source_ids": [src["id"]],
        "industries": ["港口"],
        "regions": ["上海"],
        "capabilities": ["视觉识别"],
        "qualifications": ["合成乙类证书", "丙类资质"],
        "idempotency_key": "interest",
    }
    sub = ok(request("editor", "POST", root + "/subscriptions", watch))
    url = root + "/subscriptions/" + sub["id"]
    read = lambda: ok(request("editor", "GET", root))
    origin = read()
    assert len(origin["groups"]) == 3 and origin["my_updates"] == []
    assert origin["sources"][0]["operator_name"] == "方案负责人"
    assert (
        next(s for s in origin["sources"] if s["id"] == src["id"])["metrics"][
            "manual_requests"
        ]
        == 4
    )
    assert (
        next(s for s in origin["sources"] if s["id"] == src["id"])["metrics"][
            "manual_repeated_revisions"
        ]
        == 1
    )
    match = origin["subscriptions"][0]["matches"][0]
    assert set(match["reasons"]) == {"industries", "regions", "capabilities"}
    assert match["qualifications"][0]["revision_id"] == sig["revision_id"]
    assert (
        "qualification_unconfirmed:丙类资质" in match["gaps"]
        and "attachment_evidence_missing" in match["gaps"]
    )
    assert match["state"] == "needs_evidence"

    def deliver(rev, key):
        return request(
            "editor",
            "POST",
            url + "/refresh",
            {"expected_revision": rev, "idempotency_key": key},
        )

    first = ok(deliver(1, "r1"))
    assert first["new"] == 1 and ok(deliver(1, "r1")) == first
    assert ok(deliver(2, "r2"))["repeated"] == 1
    assert deliver(2, "stale").status_code == 409
    assert (
        request(
            "admin",
            "POST",
            url + "/refresh",
            {"expected_revision": 3, "idempotency_key": "private"},
        ).status_code
        == 404
    )
    assert request("external", "GET", root).status_code == 403
    amendment = ok(
        ingest(
            "change",
            "港口数字项目更正公告",
            base
            + "答疑截止时间：2028年05月28日 10:00\n投标截止时间：2028年06月08日 14:00\n资格要求：不要求合成乙类证书",
            day=4,
        )
    )["signals"][0]
    changed = read()
    assert [u["opportunity_id"] for u in changed["my_updates"]] == [opp["id"]]
    assert ok(request("admin", "GET", root))["my_updates"] == []
    lot = next(
        g for g in changed["groups"] if g["key"] == sig["project"]["package_key"]
    )
    assert (
        len(lot["events"]) == 2
        and lot["events"][-1]["revision_id"] == amendment["revision_id"]
    )
    assert (
        lot["events"][-1]["deadlines"]["question"]["at"]
        != lot["events"][-1]["deadlines"]["submission"]["at"]
    )
    proc = purchase()
    assert proc["lot_sources"] == [
        {
            "signal_id": amendment["id"],
            "revision_id": amendment["revision_id"],
            "title": amendment["title"],
            "url": amendment["url"],
            "notice_kind": "correction",
        }
    ]
    assert next(d for d in proc["notice_deadlines"] if d["kind"] == "submission")[
        "at"
    ].startswith("2028-06-08")
    competing = ok(
        ingest(
            "competing",
            "港口数字项目更正公告",
            base + "投标截止时间：2028年06月09日 14:00",
            day=4,
            source_id=other["id"],
        )
    )["signals"][0]
    assert (
        purchase()["deadline_status"] == "unknown" and purchase()["lot_review_required"]
    )
    queue = lambda: ok(
        request("editor", "GET", f"/api/commercial/today?space_id={sid}")
    )
    priority = next(i for i in queue()["evidence_needed"] if i["id"] == opp["id"])[
        "followup_priority"
    ]
    ordering = {
        "idempotency_key": "case-order",
        "expected_revision": 0,
        "preference": "later",
        "basis": priority["basis"],
        "reason": "该标包的两份时间依据冲突，复核后再联系。",
    }
    rank_url = f"/api/commercial/opportunities/{opp['id']}/followup-priority"
    rank = ok(request("editor", "POST", rank_url, ordering))
    assert ok(request("editor", "POST", rank_url, ordering))["id"] == rank["id"]

    def archive():
        response = request(
            "admin", "GET", f"/api/commercial/spaces/{sid}/pilot/archive"
        )
        assert response.is_success, response.text
        with ZipFile(io.BytesIO(response.content)) as bundle:
            return json.loads(bundle.read("manifest.json"))["objects"]

    assert any(
        o["kind"] == "followup_priority" and o["id"] == rank["id"] for o in archive()
    )
    # The second column is revoked; later reads no longer show its values or fall back to the original date.
    ok(
        request(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + other["id"],
            {**other["config"], "expected_revision": 1, "access_revoked": True},
        )
    )
    proc = purchase()
    assert (
        proc["deadline_status"] == "unknown"
        and not proc["notice_deadlines"]
        and competing["revision_id"] not in str(proc)
    )
    assert not any(s["signal_id"] == competing["id"] for s in proc["lot_sources"])
    assert read()["subscriptions"][0]["matches"][0]["submission"] is None
    assert request("editor", "POST", rank_url, ordering).status_code == 409
    assert not any(o["kind"] == "followup_priority" for o in archive())
    after = next(i for i in queue()["evidence_needed"] if i["id"] == opp["id"])[
        "followup_priority"
    ]
    assert after["requires_review"] and not after["reason"]
    match = changed["subscriptions"][0]["matches"][0]
    assert (
        match["submission"]["at"].startswith("2028-06-08")
        and not match["qualifications"]
    )
    assert ok(deliver(3, "corrected"))["new"] == 1
    file_url = f"/api/intelligence/signals/{amendment['id']}/attachments"

    def attachment(ver, date, readers):
        raw = ("投标截止时间：" + date + "\n资格要求：附件落款待核").encode()
        return ok(
            request(
                "admin",
                "POST",
                file_url,
                {
                    "revision_id": amendment["revision_id"],
                    "url": host + "/public/changes.txt",
                    "filename": "条款修订.txt",
                    "expected_version": ver,
                    "reader_ids": readers,
                    "page_no": 1,
                    "content_base64": base64.b64encode(raw).decode(),
                },
            )
        )

    f1 = attachment(0, "2028年06月09日 14:00", [])
    f2 = attachment(1, "2028年06月10日 14:00", [])
    with_file = read()
    ev = next(
        g for g in with_file["groups"] if g["key"] == sig["project"]["package_key"]
    )["events"][-1]
    assert [v["sha256"] for v in ev["attachment_files"]] == [f2["sha256"], f1["sha256"]]
    m = with_file["subscriptions"][0]["matches"][0]
    assert m["submission"] is None and "attachment_deadline_needs_review" in m["gaps"]
    attachment(2, "2028年06月11日 14:00", [ids["admin"]])
    restricted = read()
    assert f2["sha256"] not in str(restricted) and "条款修订.txt" not in str(restricted)
    withdrawal = ok(
        ingest("withdraw", "港口数字项目撤稿公告", base + "本包撤回采购。", day=7)
    )["signals"][0]
    assert purchase()["deadline_status"] == "ended"
    last = read()
    assert last["subscriptions"][0]["matches"][0]["state"] == "withdrawn"
    assert last["my_updates"][0]["latest_revision_id"] == withdrawal["revision_id"]
    patch = {
        **src["config"],
        "expected_revision": src["revision"],
        "access_revoked": True,
    }
    ok(request("admin", "PATCH", "/api/intelligence/sources/" + src["id"], patch))
    withdrawn = read()
    assert (
        not withdrawn["groups"]
        and not withdrawn["my_updates"]
        and not withdrawn["sources"]
    )
    assert (
        not withdrawn["subscriptions"][0]["matches"]
        and not withdrawn["subscriptions"][0]["source_ids"]
    )


def test_source_fresh_denominators_and_legacy_checkpoints(ctx):
    src = source(ctx, path_prefixes=["/start"])
    real_id = UUID(src["id"])

    def run(key, response):
        with ctx["factory"]() as db:
            db.get(SourceRegistration, real_id).next_due_at = intel.now() - timedelta(
                minutes=1
            )
            db.commit()
            queued = intel.queue_fetch(
                db, ctx["owner"], real_id, FetchRequest(idempotency_key=key)
            )

        def transport(url, config, limit):
            if isinstance(response, dict):
                return response
            return {
                "url": url,
                "body": response,
                "bytes": len(response.encode()),
                "mime": "text/html",
            }

        try:
            intel.execute_source_run(
                ctx["factory"],
                run_id=UUID(queued["id"]),
                worker_id="offline",
                transport=transport,
            )
        except intel.runtime.RuntimeFailure:
            assert isinstance(response, dict)
        return UUID(queued["id"])

    run(
        "1",
        html(
            "采购人：合成用户\n项目编号：CC-1\n本项目为合成工厂视觉检测平台采购。\n发布时间：2020年06月18日 09:00（北京时间）"
        ),
    )
    second = run(
        "2",
        html(
            "采购人：合成用户\n项目编号：CC-1\n本项目为合成工厂视觉检测平台采购。\n发布时间：2020年06月18日 09:00（北京时间）"
        ),
    )
    run("3", {"error": "fixture_timeout"})
    with ctx["factory"]() as db:
        result = radar.metrics(db, src)
        assert (
            result["success"],
            result["failed"],
            result["finished"],
            result["latency_n"],
        ) == (2, 1, 3, 3)
        assert (
            result["late_documents"],
            result["measured_publications"],
            result["unknown_publication_lag"],
        ) == (1, 1, 0)
        assert (
            result["duplicates"] == 1
            and result["documents"] == 2
            and result["median_queue_to_finish_seconds"] >= 0
        )
        stage = db.scalar(
            select(CommercialStageCheckpoint).where(
                CommercialStageCheckpoint.run_id == second,
                CommercialStageCheckpoint.stage_key == "intelligence_record",
            )
        )
        stage.output_payload = {
            k: v for k, v in stage.output_payload.items() if k != "document_count"
        }
        db.commit()
        assert radar.metrics(db, src)["duplicates"] == 1


def test_column_does_not_follow_sibling_or_escape():
    import pytest
    from fastapi import HTTPException

    cfg = {"approved_domains": ["a.example"], "path_prefixes": ["/open/a"]}
    assert intel.column_url("https://a.example/open/a/123", cfg).endswith("/123")
    for path in (
        "/open/ab",
        "/open/a/../secret",
        "/open/a/%2e%2e/secret",
        "/open/a/%252e%252e",
    ):
        with pytest.raises(HTTPException):
            intel.column_url("https://a.example" + path, cfg)


def test_weak_identity_mirrors_respect_manual_split(ctx):
    from app.schemas.commercial_intelligence import ManualImport
    from app.schemas.commercial_radar_operations import Interest, RefreshInterest
    from app.schemas.commercial_signal_evidence import DuplicateChoice
    from app.services import commercial_signal_evidence as filing

    actor, space = ctx["editor"], ctx["space"]
    s1, s2 = source(ctx, kind="policy"), source(
        ctx, kind="policy", idempotency_key="mirror"
    )

    def add(db, src, url):
        return intel.manual_import(
            db,
            actor,
            UUID(src["id"]),
            ManualImport(
                idempotency_key="doc",
                url=url,
                title="测试区域改造通知",
                authorization_ref="synthetic",
                body="实施地点：云港\n工作范围：低温仓储设备改造。",
            ),
        )["signals"][0]

    with ctx["factory"]() as db:
        first = add(db, s1, "https://fixture.example/original")
        sub = radar.set_interest(
            db,
            actor,
            space,
            Interest(
                idempotency_key="my",
                source_ids=[s1["id"], s2["id"]],
                regions=["云港"],
                name="试点区",
            ),
        )

        def refresh(rev):
            return radar.refresh(
                db,
                actor,
                space,
                UUID(sub["id"]),
                RefreshInterest(expected_revision=rev, idempotency_key=str(rev)),
            )

        assert refresh(1)["new"] == 1
        second = add(db, s2, "https://fixture.example/mirror")
        replay = refresh(2)
        assert (replay["new"], replay["repeated"], replay["suppressed_copies"]) == (
            0,
            1,
            1,
        )
        filing.decide(
            db,
            actor,
            UUID(first["id"]),
            DuplicateChoice(
                other_signal_id=second["id"],
                decision="separate",
                reason="演练人工拆分",
                expected_version=0,
            ),
        )
        split = refresh(3)
        assert split["matches"] == 2 and split["new"] == 1 and split["repeated"] == 1


def test_column_limits_apply_to_legacy_config_edits_and_http_descendants(ctx):
    import pytest
    from app.schemas.commercial_intelligence import SourceCreate, SourceUpdate

    with ctx["factory"]() as db:
        base = {
            "name": "限列演练",
            "entry_url": "https://fixture.example/start",
            "kind": "procurement",
            "approved_domains": ["fixture.example"],
            "authorization_ref": "synthetic",
            "status": "active",
            "max_pages": 2,
        }
        config = SourceCreate(
            **base,
            space_id=ctx["space"],
            column_name="授权目录",
            operator_id=ctx["editor"].user_id,
            path_prefixes=["/start"],
            idempotency_key="column",
        )
        src = intel.create_source(db, ctx["owner"], config)
        after = intel.update_source(
            db, ctx["owner"], UUID(src["id"]), SourceUpdate(**base, expected_revision=1)
        )
        for k in ("column_name", "operator_id", "path_prefixes"):
            assert after["config"][k] == src["config"][k]
        queued = intel.queue_fetch(
            db,
            ctx["owner"],
            UUID(src["id"]),
            FetchRequest(idempotency_key="test-boundary"),
        )
    visits = []

    def transport(url, *args):
        visits.append(url)
        body = html(
            "此页面正文仅用于采集路径的授权边界检查，任何出列链接均不得读取。",
            next_url="/other/secret",
        )
        return {"url": url, "body": body, "bytes": len(body.encode())}

    with pytest.raises(
        intel.runtime.RuntimeFailure, match="source_column_outside_grant"
    ):
        intel.execute_source_run(
            ctx["factory"],
            run_id=UUID(queued["id"]),
            worker_id="offline",
            transport=transport,
        )
    assert visits == ["https://fixture.example/start"]
