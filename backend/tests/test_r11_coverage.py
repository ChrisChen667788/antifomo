"""Coverage operations on a signed-in disposable team and deterministic local inputs."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.db.session import get_db
from app.main import app
from app.models.commercial_runtime import CommercialRun
from app.services import commercial_track_subscriptions as tracks
from app.services.commercial_r11_coverage import (
    index_summary,
    run_diagnosis,
    source_summary,
)
from test_commercial_r7_radar import capture, ok, restrict, source
from test_r5_commercial_journey import team as team


def create(team):
    req, ids = team
    src = source(team, "procurement")
    path = f"/api/commercial/spaces/{ids['space']}"
    definition = {
        "name": "行业机会",
        "terms": ["知识库"],
        "source_ids": [src["id"]],
        "idempotency_key": "track",
    }
    tid = ok(req("admin", "POST", path + "/tracks", definition))["id"]
    return req, src, path, tid


def test_trial_identifies_changed_documents_rechecks_evidence_and_publishes(team):
    req, src, root, tid = create(team)
    base = root + "/coverage/tracks/" + tid
    assert req("external", "GET", base + "/report").status_code == 403
    assert req("external", "GET", root + "/coverage/tracks").status_code == 403
    rules = {"aliases": ["机器视觉"], "exclude_terms": ["服务器"], "regions": ["深圳"]}
    assert ok(req("editor", "POST", base + "/preview", rules))["sample_size"] == 0
    n1 = capture(req, src, "深圳采购公告", "one", "采购标的：机器视觉软件平台。")
    capture(req, src, "深圳公开招标", "two", "采购标的：知识库服务器。")
    capture(req, src, "河北采购公告", "three", "采购标的：知识库软件平台。")
    capture(req, src, "深圳采购意向", "four", "采购标的：知识库软件平台。")
    preview = ok(req("editor", "POST", base + "/preview", rules))
    assert preview["sample_size"] == 4 and preview["counts"] == {
        "added": 1,
        "lost": 2,
        "retained": 1,
    }
    assert {c["after"]["reason"] for c in preview["cases"]} == {
        "matched",
        "region",
        "excluded",
    }
    assert next(c for c in preview["cases"] if c["id"] == n1["id"])["after"][
        "terms"
    ] == ["机器视觉"]

    def command(result, key):
        return dict(
            rules=rules,
            as_of=result["as_of"],
            token=result["token"],
            expected_revision=result["revision"],
            idempotency_key=key,
        )

    cmd = command(preview, "adopt")
    capture(
        req,
        src,
        "深圳采购公告",
        "one",
        "采购标的：机器视觉及工厂分析软件。",
        "revision",
    )
    assert req("editor", "POST", base + "/adopt", cmd).status_code == 409
    new = ok(req("editor", "POST", base + "/preview", rules))
    cmd = command(new, "new")
    assert req("admin", "POST", base + "/adopt", cmd).status_code == 409
    assert (
        req("editor", "POST", base + "/adopt", {**cmd, "token": "0" * 64}).status_code
        == 409
    )
    assert (
        req(
            "editor",
            "POST",
            base + "/adopt",
            {**cmd, "as_of": (datetime.now(UTC) - timedelta(hours=1)).isoformat()},
        ).status_code
        == 409
    )
    adopted = ok(req("editor", "POST", base + "/adopt", cmd))
    assert adopted["revision"] == 2 and adopted["rules"] == rules
    assert ok(req("editor", "POST", base + "/adopt", cmd)) == adopted
    assert (
        req("editor", "POST", base + "/adopt", command(new, "other")).status_code == 409
    )
    track = ok(req("admin", "GET", root + "/tracks"))["items"][0]
    assert track["revision"] == 2 and track["data"]["aliases"] == rules["aliases"]
    report = ok(req("admin", "GET", base + "/report?days=1"))
    assert (
        report["current"]["documents"] == 0
        and not report["current"]["diagnoses"]
        and report["revision_runs"] == []
    )
    assert (
        req(
            "editor",
            "POST",
            base + "/preview",
            {**rules, "aliases": ["site:example.org"]},
        ).status_code
        == 422
    )
    restrict(req, src)
    hidden = ok(req("editor", "GET", base + "/report"))
    assert not hidden["can_trial"] and hidden["sources"] == []
    assert req("editor", "POST", base + "/adopt", cmd).status_code == 409
    assert req("editor", "POST", base + "/preview", rules).status_code == 409


def test_real_run_window_comparison_filters_old_sensitive_receipts(team, monkeypatch):
    req, src, root, tid = create(team)

    def transport(url, cfg, remaining, **kw):
        body = "<html><title>深圳采购公告</title><article>采购标的：知识库软件平台与实施服务，提供数据权限验证和知识管理能力。</article></html>"
        return {"url": url, "body": body, "bytes": len(body.encode()), "status": 200}

    monkeypatch.setattr(tracks.intel, "http_read", transport)
    path = root + "/tracks/" + tid + "/runs"
    a = ok(req("admin", "POST", path, {"idempotency_key": "one"}))
    generator = app.dependency_overrides[get_db]()
    db = next(generator)
    try:
        with Session(db.get_bind()) as sql:
            old = sql.get(CommercialRun, UUID(a["id"]))
            old.created_at = datetime.now(UTC) - timedelta(days=8)
            sql.commit()
    finally:
        generator.close()
    base = root + "/coverage/tracks/" + tid + "/report?days=7"
    report = ok(req("editor", "GET", base))
    assert (
        report["current"]["visible_runs"] == 0
        and report["previous"]["visible_runs"] == 1
    )
    assert report["previous"]["reached_sources"] == 1 and report["previous"][
        "diagnoses"
    ] == {"matches": 1}
    assert report["sources"][0]["previous"]["captured"] == 1
    restrict(req, src)
    protected = ok(req("editor", "GET", base))
    assert (
        protected["previous"]["restricted"] == 1
        and protected["previous"]["diagnoses"] == {}
        and protected["sources"] == []
    )
    assert src["id"] not in str(protected)


def test_queue_estimate_failure_and_domain_denominators():
    def run(status, pending=(), count=0, **extra):
        return {
            "sources": [
                {
                    "source_id": "src",
                    "status": status,
                    "documents": count,
                    "captured": int(bool(count)),
                    "cursor": {"pending": pending} if pending else None,
                }
            ],
            "candidates": [],
            "frozen_config": {"index_domains": ["example.org"]},
            "queries": [],
            **extra,
        }

    fresh = run(
        "succeeded",
        [["A", "detail"], ["A", "detail"], ["B", "listing"], ["C", "detail"]],
        2,
        queries=[{"domain": "example.org", "status": "no_results"}],
    )
    old = run("failed", skipped_domains=["example.org"])
    stats = source_summary([fresh, old], "src")
    assert stats["pending"] == {"details": 2, "lists": 1, "total": 3}
    assert stats["detail_cycles"] == 1 and stats["incident"] == "recovered"
    assert source_summary([old, run("skipped"), old], "src")["failure_streak"] == 2
    assert source_summary([old], "src")["pending"] is None
    assert (
        run_diagnosis({"status": "succeeded", "candidates": [], "coverage": "covered"})
        == "observed_zero"
    )
    assert (
        run_diagnosis({"status": "succeeded", "candidates": [], "coverage": "partial"})
        == "incomplete_zero"
    )
    assert index_summary([fresh, old], ["example.org"]) == [
        {
            "domain": "example.org",
            "eligible_runs": 2,
            "queries": 1,
            "empty": 1,
            "failed": 0,
            "skipped_runs": 1,
        }
    ]


def test_estimate_drives_bounded_rescan_and_new_revision_has_own_results(
    team, monkeypatch
):
    from app.models.commercial_intelligence import SourceRegistration

    req, ids = team
    root = "/api/commercial/spaces/" + ids["space"]
    entry = "https://tender.example/index"
    src = ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": ids["space"],
                "name": "采购窗口",
                "kind": "procurement",
                "parser_key": "rss",
                "approved_domains": ["tender.example"],
                "entry_url": entry,
                "authorization_ref": "隔离范围",
                "idempotency_key": "source",
                "max_items": 1,
                "status": "active",
            },
        )
    )
    tid = ok(
        req(
            "admin",
            "POST",
            root + "/tracks",
            {
                "name": "工业软件",
                "terms": ["知识库"],
                "source_ids": [src["id"]],
                "idempotency_key": "track",
            },
        )
    )["id"]
    urls = ["https://tender.example/one", "https://tender.example/two"]
    calls = []

    def transport(url, cfg, remaining):
        calls.append(url)
        if url == entry:
            body = (
                "<rss><channel>"
                + "".join("<item><link>" + u + "</link></item>" for u in urls)
                + "</channel></rss>"
            )
        else:
            body = "<html><title>深圳市采购公告</title><article>采购标的：工厂机器视觉软件平台与算法实施服务，含投产检验。<p>包号：02</p><p>投标截止时间：2030年12月8日 16:00</p></article></html>"
        return {"url": url, "body": body, "bytes": len(body.encode()), "status": 200}

    monkeypatch.setattr(tracks.intel, "http_read", transport)
    path = root + "/tracks/" + tid + "/runs"
    base = root + "/coverage/tracks/" + tid
    ok(req("admin", "POST", path, {"idempotency_key": "first"}))
    report = ok(req("admin", "GET", base + "/report"))
    assert report["current"]["diagnoses"] == {"incomplete_zero": 1}
    row = report["sources"][0]
    assert row["current"]["pending"] == {"details": 1, "lists": 0, "total": 1}
    assert row["current"]["detail_cycles"] == 1 and not report["resume_key"]
    gen = app.dependency_overrides[get_db]()
    db = next(gen)
    try:
        with Session(db.get_bind()) as sql:
            sql.get(SourceRegistration, UUID(src["id"])).next_due_at = datetime.now(
                UTC
            ) - timedelta(minutes=1)
            sql.commit()
    finally:
        gen.close()
    report = ok(req("admin", "GET", base + "/report"))
    assert report["sources"][0]["eligible"] and report["resume_key"]
    rules = {"aliases": ["机器视觉"], "exclude_terms": [], "regions": ["深圳"]}
    result = ok(req("admin", "POST", base + "/preview", rules))
    assert result["counts"] == {"added": 1}
    match = result["cases"][0]["after"]
    assert (
        match["stage"] == "invitation"
        and match["lot"] == "02"
        and "2030" in match["deadline"]
        and "机器视觉" in match["quote"]
    )
    cmd = {
        "as_of": result["as_of"],
        "expected_revision": 1,
        "token": result["token"],
        "rules": rules,
        "idempotency_key": "commit-terms",
    }
    ok(req("admin", "POST", base + "/adopt", cmd))
    assert not ok(req("admin", "GET", base + "/report"))["revision_runs"]
    key = report["resume_key"]
    queued = ok(req("admin", "POST", path, {"idempotency_key": "continue-" + key}))
    replay = ok(req("admin", "POST", path, {"idempotency_key": "continue-" + key}))
    assert queued["id"] == replay["id"]
    latest = ok(req("admin", "GET", base + "/report"))
    assert (
        latest["revision_runs"][0]["candidates"] == 1
        and latest["revision_runs"][0]["diagnosis"] == "matches"
    )
    assert latest["sources"][0]["current"]["pending"]["total"] == 0
    assert calls == [entry, urls[0], urls[1]]


def test_subscription_archive_exports_only_current_authorized_operating_configuration(
    team,
):
    from io import BytesIO
    import json
    from zipfile import ZipFile

    req, first, root, tid = create(team)
    second = source(team, "policy")
    config = {
        "name": "工业软件运营",
        "terms": ["保密主题词"],
        "aliases": ["内部技术别名"],
        "regions": ["内部区域条件"],
        "exclude_terms": ["内部客户排除"],
        "source_ids": [first["id"], second["id"]],
        "index_domains": ["private-index.example"],
        "stages": ["invitation", "未公开阶段条件"],
        "max_queries": 3,
        "schedule_enabled": True,
        "expected_revision": 1,
        "idempotency_key": "sensitive-request-key",
    }
    ok(req("admin", "PUT", root + "/tracks/" + tid, config))

    def snapshot():
        response = req("admin", "GET", root + "/pilot/archive")
        assert response.status_code == 200
        with ZipFile(BytesIO(response.content)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            found = [
                o
                for o in manifest["objects"]
                if o["kind"] == tracks.KIND and o["id"] == tid
            ]
            return [
                (
                    o,
                    {
                        reader: json.loads(archive.read("blobs/" + h))
                        for reader, h in o["views"].items()
                    },
                )
                for o in found
            ]

    [(obj, views)] = snapshot()
    _, ids = team
    assert obj["revision"] == 2 and set(views) == {ids["admin"], ids["editor"]}
    allowed = {
        "name",
        "enabled",
        "schedule_enabled",
        "timezone",
        "interval_minutes",
        "source_ids",
        "max_queries",
        "stages",
        "index_domain_count",
    }
    for payload in views.values():
        assert set(payload) == {"id", "space_id", "revision", "data"}
        assert set(payload["data"]) == allowed
        assert payload["data"]["source_ids"] == config["source_ids"]
        assert payload["data"]["index_domain_count"] == 1 and payload["data"][
            "stages"
        ] == ["invitation"]
        assert (
            payload["data"]["name"] == "工业软件运营"
            and payload["data"]["max_queries"] == 3
        )
        assert obj["links"][ids["editor"]]
        serialized = json.dumps(payload, ensure_ascii=False)
        assert all(
            value not in serialized
            for value in [
                "保密主题词",
                "内部技术别名",
                "内部区域条件",
                "内部客户排除",
                "未公开阶段条件",
                "private-index",
                "sensitive-request-key",
                ids["admin"],
                ids["editor"],
            ]
        )
    # A private source in a mixed-source definition removes the entire subscription for every member.
    restrict(req, second)
    assert snapshot() == []
    recovered = {
        **config,
        "source_ids": [first["id"]],
        "expected_revision": 2,
        "idempotency_key": "remove-source",
    }
    ok(req("admin", "PUT", root + "/tracks/" + tid, recovered))
    [(obj, views)] = snapshot()
    assert obj["revision"] == 3 and views[ids["editor"]]["data"]["source_ids"] == [
        first["id"]
    ]
    assert second["id"] not in str(views)
    # Inactive subscriptions may reference missing/out-of-space IDs, which cannot be exported.
    from uuid import uuid4

    missing = str(uuid4())
    ok(
        req(
            "admin",
            "PUT",
            root + "/tracks/" + tid,
            {
                **recovered,
                "enabled": False,
                "source_ids": [first["id"], missing],
                "expected_revision": 3,
                "idempotency_key": "inactive",
            },
        )
    )
    assert snapshot() == []
    latest = {
        **recovered,
        "source_ids": [],
        "expected_revision": 4,
        "idempotency_key": "index-only",
    }
    ok(req("admin", "PUT", root + "/tracks/" + tid, latest))
    [(obj, views)] = snapshot()
    assert obj["revision"] == 5 and views[ids["editor"]]["data"]["source_ids"] == []
    assert "private-index" not in str(views)
    renewed = {
        **recovered,
        "expected_revision": 5,
        "idempotency_key": "restore-authorized-source",
    }
    ok(req("admin", "PUT", root + "/tracks/" + tid, renewed))
    ok(
        req(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + first["id"],
            {
                **first["config"],
                "expected_revision": first["revision"],
                "access_revoked": True,
            },
        )
    )
    assert snapshot() == []
