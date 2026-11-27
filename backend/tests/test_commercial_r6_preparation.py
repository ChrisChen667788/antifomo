"""Authenticated meeting preparation using vendor-authored distribution evidence and changing bid notices."""

import json
import os
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from importlib.metadata import distribution
from pathlib import Path

from app.services import commercial_knowledge
from test_r5_commercial_journey import sample_opportunity

pytest_plugins = ["test_r5_commercial_journey"]


def ok(response):
    assert response.is_success, response.text
    return response.json()


def test_approved_public_capability_and_partner_current_expired_revoked(team, monkeypatch):
    req, ids = team
    _, opportunity = sample_opportunity(team)
    oid = opportunity["id"]
    base = "/api/commercial/opportunities/" + oid
    root = "/api/commercial"
    tomorrow = datetime.now(UTC) + timedelta(days=1)
    provenance = []

    def review_claim(package, category, expiry):
        dist = distribution(package)
        metadata = dist.read_text("METADATA")
        value = dist.metadata["Summary"]
        # These are actual upstream distribution bytes already installed by this project.
        # The accounts, adoption and commercial roles are only the trial scenario.
        assert value in metadata
        url = "https://pypi.org/project/" + package + "/" + dist.version + "/"
        src = ok(
            req(
                "admin",
                "POST",
                "/api/intelligence/sources",
                {
                    "space_id": ids["space"],
                    "name": package,
                    "entry_url": "https://pypi.org/project/" + package + "/",
                    "approved_domains": ["pypi.org"],
                    "authorization_ref": "本地公开发行元数据",
                    "kind": "company",
                    "status": "active",
                    "idempotency_key": "source-" + package,
                },
            )
        )
        sig = ok(
            req(
                "editor",
                "POST",
                "/api/intelligence/sources/" + src["id"] + "/imports",
                {
                    "title": package + " " + dist.version + " · 发行元数据",
                    "url": url,
                    "body": metadata,
                    "authorization_ref": "本机已安装的公开发行包",
                    "idempotency_key": package,
                },
            )
        )["signals"][0]
        span = next(s for s in sig["spans"] if value in s["text"])
        pin = {
            "signal_id": sig["id"],
            "revision_id": sig["revision_id"],
            "span_id": span["id"],
            "quote": value,
        }
        title = "采用条目-" + package
        request = {
            "space_id": ids["space"],
            "opportunity_id": oid,
            "expected_revision": 0,
            "idempotency_key": package,
            "subject_type": category,
            "subject_name": package,
            "claim_type": "public_fact",
            "title": title,
            "body": value,
            "evidence_type": "source_statement",
            "scenario": "公开技术参照演练",
            "product_version": dist.version,
            "usage_scope": "project",
            "expires_at": expiry.isoformat(),
            "sources": [pin],
            "limitations": "只覆盖该发行版的作者陈述",
            "verification_step": "核对该项目当前发布页",
            "partner_responsibility": "拟由集成方负责文档解析验证" if category == "partner" else "",
        }
        item = ok(req("editor", "POST", root + "/capability-claims", request))
        decision = {
            "space_id": ids["space"],
            "opportunity_id": oid,
            "expected_revision": 1,
            "idempotency_key": "review-" + package,
            "decision": "approve",
            "reason": "逐字比对公开发行资料",
        }
        approve = root + "/knowledge-entries/" + item["id"] + "/review"
        assert req("editor", "POST", approve, decision).status_code == 403
        adoption = {
            "idempotency_key": "adopt-" + package,
            "field": category + "-comparison",
            "disposition": "adopted",
            "entry_id": item["id"],
            "entry_revision": 1,
            "reason": "本项目选用",
            "owner_id": ids["editor"],
        }
        assert req("editor", "POST", base + "/citations", adoption).status_code == 409
        accepted = ok(req("admin", "POST", approve, decision))
        ok(req("editor", "POST", base + "/citations", {**adoption, "entry_revision": accepted["revision"]}))
        provenance.append(
            {
                "category": category,
                "distribution": package,
                "version": dist.version,
                "metadata_sha256": sha256(metadata.encode()).hexdigest(),
                "source_url": url,
            }
        )
        return {
            "sig": sig,
            "pin": pin,
            "package": package,
            "src": src,
            "title": title,
            "value": value,
            "review": approve,
            "decision": decision,
        }

    rival = review_claim("langgraph", "competitor", tomorrow)
    partner = review_claim("pypdf", "partner", tomorrow + timedelta(days=30))

    def read(role="sales"):
        return ok(req("editor", "GET", base + "/meeting-guide?role=" + role))["preparation"]

    for role in ("sales", "sa"):
        verified = read(role)["verified"]
        assert {c["category"] for c in verified} == {"competitor", "partner"}
        for item in (rival, partner):
            chosen = next(x for x in verified if x["subject"] == item["package"])
            assert chosen["source_refs"][0] == {
                **item["pin"],
                "title": item["sig"]["title"],
                "url": item["sig"]["url"],
            }
            assert chosen["revision"] == 2 and chosen["claim_type"] == "public_fact" and chosen["limit"]
            assert item["value"] in chosen["evidence"]
        assert next(c for c in verified if c["category"] == "partner")["partner_responsibility"]

    class AfterExpiry(datetime):
        @classmethod
        def now(cls, tz=None):
            return (tomorrow + timedelta(hours=1)).astimezone(tz or UTC)

    with monkeypatch.context() as later:
        later.setattr(commercial_knowledge, "datetime", AfterExpiry)
        prep = read()
        assert [x["subject"] for x in prep["verified"]] == ["pypdf"]
        assert any(p.get("reason") == "资料已过期" for p in prep["pending"])
        assert rival["value"] not in json.dumps(prep, ensure_ascii=False)
    ok(
        req(
            "admin",
            "POST",
            rival["review"],
            {**rival["decision"], "expected_revision": 2, "idempotency_key": "revoke", "decision": "revoke"},
        )
    )
    visible = json.dumps(read(), ensure_ascii=False)
    assert (
        rival["value"] not in visible and rival["title"] not in visible and rival["sig"]["url"] not in visible
    )
    src = partner["src"]
    ok(
        req(
            "admin",
            "PATCH",
            "/api/intelligence/sources/" + src["id"],
            {**src["config"], "expected_revision": src["revision"], "access_revoked": True},
        )
    )
    for role in ("sales", "sa"):
        prep = read(role)
        assert not prep["verified"]
        hidden = json.dumps(prep, ensure_ascii=False)
        assert all(v not in hidden for v in (partner["value"], partner["title"], partner["sig"]["url"]))
    assert req("external", "GET", base + "/meeting-guide?role=sales").status_code == 403
    if os.environ.get("R6_PREP_RECEIPT"):
        Path(os.environ["R6_PREP_RECEIPT"]).write_text(
            json.dumps(
                {
                    "scope": "Authenticated synthetic commercial roles and adoption of two genuine, locally installed vendor distributions; no commercial partnership asserted.",
                    "sources": provenance,
                    "roles_read": ["sales", "sa"],
                    "self_review_denied": 2,
                    "draft_adoption_denied": 2,
                    "approved_and_adopted": 2,
                    "expired_to_pending": 1,
                    "withdrawn_claim_hidden": 1,
                    "source_revoked_hidden": 1,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )


def test_meeting_uses_the_authorized_lot_status_for_both_roles(team):
    req, ids = team
    sources = "/api/intelligence/sources"

    def source(key):
        return ok(
            req(
                "admin",
                "POST",
                sources,
                {
                    "space_id": ids["space"],
                    "name": key,
                    "entry_url": "https://meeting.example/" + key,
                    "approved_domains": ["meeting.example"],
                    "authorization_ref": "隔离更正链",
                    "kind": "procurement",
                    "status": "active",
                    "idempotency_key": key,
                },
            )
        )

    a, b = source("main"), source("supplement")
    identity = "采购人：演练工厂\n统一社会信用代码：91310000000000020X\n项目编号：PLAN-X\n包号：01\n"

    def notice(src, key, title, tail, pub):
        return ok(
            req(
                "admin",
                "POST",
                sources + "/" + src["id"] + "/imports",
                {
                    "title": title,
                    "url": "https://meeting.example/" + key,
                    "body": identity + tail,
                    "authorization_ref": "合成标包",
                    "idempotency_key": key,
                    "published_at": "2095-04-" + pub + "T08:00:00+08:00",
                },
            )
        )["signals"][0]

    original = notice(
        a, "primary", "原始招标公告", "资格要求：原证书\n投标截止时间：2095年05月22日 16:00", "01"
    )
    acc = ok(
        req(
            "admin",
            "POST",
            "/api/commercial/accounts",
            {
                "space_id": ids["space"],
                "name": "客户",
                "signal_ids": [original["id"]],
                "idempotency_key": "acc",
            },
        )
    )
    op = ok(
        req(
            "admin",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": ids["space"],
                "account_id": acc["id"],
                "signal_id": original["id"],
                "title": "标包核对",
                "owner_id": ids["admin"],
                "next_action": "5月22日前提交旧版应答",
                "reason": "首版",
                "idempotency_key": "op",
            },
        )
    )
    base = "/api/commercial/opportunities/" + op["id"]
    package = ok(
        req("admin", "POST", base + "/bids", {"package_key": "01", "title": "本标包", "idempotency_key": "p"})
    )
    old = next(s for s in original["spans"] if "投标截止时间" in s["text"])
    ok(
        req(
            "admin",
            "POST",
            base + "/bids/" + package["id"] + "/requirements",
            {
                "label": "旧版日期",
                "category": "document",
                "deadline_kind": "submission",
                "quote": old["text"],
                "evidence": {
                    "signal_id": original["id"],
                    "revision_id": original["revision_id"],
                    "span_id": old["id"],
                    "quote": old["text"],
                },
                "expected_revision": 1,
                "idempotency_key": "old-row",
            },
        )
    )
    stages = []

    def compare(stage, expected, visible, hidden=()):
        purchase = ok(req("editor", "GET", base + "/procurement"))
        assert purchase["deadline_status"] == expected
        for role in ("sales", "sa"):
            guide = ok(req("editor", "GET", base + "/meeting-guide?role=" + role))
            lot = guide["preparation"]["lot"]
            assert lot["status"] == expected and lot["review_required"] == purchase["lot_review_required"]
            assert {s["revision_id"] for s in lot["sources"]} == set(purchase["lot_revisions"])
            assert set(visible).issubset({s["title"] for s in lot["sources"]})
            output = json.dumps(guide, ensure_ascii=False)
            assert "2095年05月22日" not in output and "5月22日前提交旧版应答" not in output
            assert all(h not in output for h in hidden)
            if expected == "upcoming":
                assert (
                    "2095-05-27 15:30" in " ".join(guide["questions"])
                    and lot["submission_at"] == "2095-05-27T07:30:00+00:00"
                )
            else:
                assert lot["submission_at"] is None and "2095-05-27 15:30" not in " ".join(guide["questions"])
            stages.append(
                {
                    "stage": stage,
                    "role": role,
                    "status": expected,
                    "review_required": lot["review_required"],
                    "visible_source_count": len(lot["sources"]),
                    "submission_at": lot["submission_at"],
                    "qualification_changed": lot["qualification_changed"],
                    "superseded_date_hidden": True,
                }
            )

    current = notice(
        b, "amend1", "补充更正公告", "资格要求：必须提供新版证明\n投标截止时间：2095年05月27日 15:30", "04"
    )
    compare("later_notice", "upcoming", ["补充更正公告"])
    notice(b, "amend2", "同期更正公告", "投标截止时间：2095年06月03日 10:00", "04")
    compare("same_day_conflicting_notices", "unknown", ["补充更正公告", "同期更正公告"])
    notice(b, "closed", "本包终止公告", "本项目终止采购。", "09")
    compare("termination", "ended", ["本包终止公告"])
    ok(
        req(
            "admin",
            "PATCH",
            sources + "/" + b["id"],
            {**b["config"], "expected_revision": b["revision"], "access_revoked": True},
        )
    )
    compare(
        "supplemental_source_revoked", "unknown", [], ["本包终止公告", "补充更正公告", current["revision_id"]]
    )
    if os.environ.get("R6_PREP_LOT_RECEIPT"):
        Path(os.environ["R6_PREP_LOT_RECEIPT"]).write_text(
            json.dumps(
                {
                    "scope": "Authenticated HTTP, synthetic procurement notices and pre-existing bid package",
                    "stages": stages,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
