"""Exercise the v2.27–2.29 workflow against migrated SQLite and distinct HTTP sessions."""

from datetime import datetime, timedelta, timezone
from io import BytesIO
from zipfile import ZipFile
import json

from test_r5_commercial_journey import sample_opportunity, team

SOURCES = "/api/intelligence/sources"


def today():
    return datetime.now(timezone(timedelta(hours=8))).date()


def ok(res):
    assert res.is_success, res.text
    return res.json()


def source(t, kind):
    req, ids = t
    host = kind + ".example"
    return ok(
        req(
            "admin",
            "POST",
            SOURCES,
            {
                "space_id": ids["space"],
                "name": kind,
                "entry_url": f"https://{host}/",
                "approved_domains": [host],
                "kind": kind,
                "status": "active",
                "authorization_ref": "isolated fixture",
                "idempotency_key": kind,
            },
        )
    )


def capture(req, src, title, slug, body, key=None):
    return ok(
        req(
            "admin",
            "POST",
            f"{SOURCES}/{src['id']}/imports",
            {
                "title": title,
                "url": src["config"]["entry_url"] + slug,
                "body": body,
                "authorization_ref": "isolated fixture",
                "idempotency_key": key or slug,
            },
        )
    )["signals"][0]


def restrict(req, src):
    ok(
        req(
            "admin",
            "PATCH",
            f"{SOURCES}/{src['id']}",
            {
                **src["config"],
                "expected_revision": src["revision"],
                "audience": "owner",
            },
        )
    )


def exit_space(t):
    req, ids = t
    ok(
        req(
            "admin",
            "POST",
            f"/api/commercial/spaces/{ids['space']}/pilot/exit",
            {
                "reason": "隔离测试结束",
                "reconciliation_owner_id": ids["editor"],
                "idempotency_key": "exit",
            },
        )
    )


def archived_views(t, kind):
    req, ids = t
    response = req(
        "admin", "GET", f"/api/commercial/spaces/{ids['space']}/pilot/archive"
    )
    assert response.is_success, response.text
    with ZipFile(BytesIO(response.content)) as archive:
        entries = json.loads(archive.read("manifest.json"))["objects"]
        return [row["views"] for row in entries if row["kind"] == kind]


def project(t, notice):
    req, ids = t
    account = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/accounts",
            {
                "space_id": ids["space"],
                "name": "采购人",
                "signal_ids": [notice["id"]],
                "idempotency_key": "acc",
            },
        )
    )
    return ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": ids["space"],
                "account_id": account["id"],
                "signal_id": notice["id"],
                "title": "隔离项目",
                "owner_id": ids["editor"],
                "next_action": "核实资格",
                "reason": "采购公告",
                "idempotency_key": "opp",
            },
        )
    )


def ref(signal, text):
    span = next(s for s in signal["spans"] if text in s["text"])
    return {
        "signal_id": signal["id"],
        "revision_id": signal["revision_id"],
        "span_id": span["id"],
        "quote": span["text"],
    }


def test_227_manifest_first_capture_backfill_replay_revocation_exit(team):
    req, ids = team
    src = source(team, "procurement")
    path = f"/api/commercial/spaces/{ids['space']}/coverage-periods"
    base = src["config"]["entry_url"]
    command = {
        "source_id": src["id"],
        "start": today().isoformat(),
        "end": today().isoformat(),
        "manifest_ref": "本日公告目录（两条）",
        "expected_urls": [base + "a", base + "b"],
        "expected_revision": 0,
        "idempotency_key": "week",
    }
    capture(req, src, "招标公告", "a", "采购人：合成甲")
    saved = ok(req("editor", "POST", path, command))
    assert (saved["expected"], saved["covered_on_time"], saved["missing"]) == (2, 1, 1)
    assert ok(req("editor", "POST", path, command))["revision"] == 1
    assert (
        req("editor", "POST", path, {**command, "manifest_ref": "更换输入"}).status_code
        == 409
    )
    assert (
        req(
            "editor",
            "POST",
            path,
            {**command, "expected_urls": [base + "a", base + "a#section"]},
        ).status_code
        == 422
    )
    assert req("external", "GET", path).status_code == 403
    capture(req, src, "招标公告", "b", "采购人：合成乙")
    capture(req, src, "招标公告", "a", "采购人：合成甲\n修订正文", "a2")
    result = ok(req("editor", "GET", path))["items"][0]
    assert result["missing"] == 0 and result["coverage_ratio"] == 1
    assert result["rows"][0]["revision_id"] == saved["rows"][0]["revision_id"]
    previous = (today() - timedelta(days=1)).isoformat()
    old = ok(
        req(
            "editor",
            "POST",
            path,
            {**command, "start": previous, "end": previous, "idempotency_key": "old"},
        )
    )
    assert old["late"] == 2 and old["period_closed"]
    assert any(
        ids["editor"] in views for views in archived_views(team, "r7_source_coverage")
    )
    restrict(req, src)
    archived = archived_views(team, "r7_source_coverage")
    assert archived and all(ids["editor"] not in views for views in archived)
    assert ok(req("editor", "GET", path))["items"] == []
    exit_space(team)
    assert (
        req(
            "admin",
            "POST",
            path,
            {**command, "expected_revision": 1, "idempotency_key": "post-exit"},
        ).status_code
        == 409
    )


def test_228_policy_dimensions_unknowns_source_change_revocation_exit(team):
    req, ids = team
    _, opp = sample_opportunity(team)
    base = "/api/commercial/opportunities/" + opp["id"]
    path = base + "/policy-opportunity-actions"
    src = source(team, "policy")
    start, end = [(today() + timedelta(days=d)).isoformat() for d in (-4, 4)]
    conditions = {
        "region": "本市",
        "subject": "企业法人",
        "industry": "数字化转型",
        "window": f"{start} 至 {end}",
        "materials": "营业执照",
    }
    body = "\n".join(conditions.values())
    policy = capture(req, src, "软件扶持申报指南", "policy", body)
    criteria = [
        {
            "dimension": k,
            "state": "met",
            "reason": "已核对",
            **{p: ref(policy, v)[p] for p in ("quote", "span_id")},
        }
        for k, v in conditions.items()
    ]
    packet = {
        "signal_id": policy["id"],
        "revision_id": policy["revision_id"],
        "subject": "合成申请企业",
        "region": "本市",
        "industry": "软件",
        "as_of": today().isoformat(),
        "window_start": start,
        "window_end": end,
        "criteria": criteria,
        "idempotency_key": "check",
    }
    # Bound eligibility now requires the actual applicant and current customer evidence.
    proof = capture(req, source(team, "company"), "客户申报资质", "qualifications",
                    "申报主体：合成工厂\n本市企业法人，数字化转型，营业执照齐全。")
    bound = {**packet, "subject": "合成工厂", "applicant_id": opp["account_id"],
             "applicant_revision": 1, "window_tz": "Asia/Shanghai",
             "criteria": [{**c, "proof_refs": [ref(proof, "本市")]} if c["dimension"] != "window" else c
                          for c in criteria]}
    checked = ok(req("editor", "POST", base + "/policy-checks", bound))
    unknown = ok(
        req(
            "editor",
            "POST",
            base + "/policy-checks",
            {
                **packet,
                "criteria": [
                    *criteria[:-1],
                    {
                        "dimension": "materials",
                        "state": "unknown",
                        "reason": "需补材料",
                    },
                ],
                "idempotency_key": "check2",
            },
        )
    )
    action = {
        "check_id": checked["id"],
        "owner_id": ids["editor"],
        "disposition": "pursue",
        "next_step": "核对申报清单",
        "expected_revision": 0,
        "idempotency_key": "pursue",
    }
    assert (
        req("editor", "POST", path, {**action, "check_id": unknown["id"]}).status_code
        == 409
    )
    pending = ok(
        req(
            "editor",
            "POST",
            path,
            {**action, "check_id": unknown["id"], "disposition": "investigate"},
        )
    )["items"]
    assert (
        next(c for c in pending if c["check_id"] == unknown["id"])["status"]
        == "investigate"
    )
    ready = ok(req("editor", "POST", path, action))["items"]
    decision = next(c for c in ready if c["check_id"] == checked["id"])
    assert decision["status"] == "eligible" and decision["action_current"]
    assert decision["decision"]["data"]["source_revision"] == policy["revision_id"]
    capture(req, src, "软件扶持申报指南", "policy", body + "\n后续条件有变", "revision")
    stale = next(
        c
        for c in ok(req("editor", "GET", path))["items"]
        if c["check_id"] == checked["id"]
    )
    assert stale["status"] == "recheck" and not stale["action_current"]
    assert (
        req(
            "editor",
            "POST",
            path,
            {**action, "expected_revision": 1, "idempotency_key": "again"},
        ).status_code
        == 409
    )
    assert any(
        ids["editor"] in views
        for views in archived_views(team, "r7_policy_opportunity")
    )
    restrict(req, src)
    archived = archived_views(team, "r7_policy_opportunity")
    assert archived and all(ids["editor"] not in views for views in archived)
    assert ok(req("editor", "GET", path))["items"] == []
    exit_space(team)
    assert (
        req(
            "admin",
            "POST",
            path,
            {**action, "disposition": "investigate", "expected_revision": 1},
        ).status_code
        == 409
    )


def test_229_bid_gate_fresh_proof_independent_review_and_revision(team):
    req, ids = team
    src = source(team, "procurement")
    proof_src = source(team, "company")
    end = (today() + timedelta(days=9)).strftime("%Y年%m月%d日")
    notice = capture(
        req,
        src,
        "招标公告",
        "notice",
        f"采购人：合成采购人\n项目编号：DEMO-01\n包号：A\n资格要求：有效资质\n投标截止时间：{end}09时30分（北京时间）",
    )
    proof = capture(req, proof_src, "企业资质", "proof", "合成企业有效资质文件")
    opp = project(team, notice)
    base = "/api/commercial/opportunities/" + opp["id"]
    bids = base + "/bids"
    decision = base + "/bid-qualification-decisions"
    bid = ok(
        req(
            "admin",
            "POST",
            bids,
            {"package_key": "A", "title": "包 A", "idempotency_key": "A"},
        )
    )
    command = {
        "bid_id": bid["id"],
        "bid_revision": 1,
        "expected_revision": 0,
        "outcome": "recommend",
        "reason": "资格与时钟已复核",
        "owner_id": ids["editor"],
        "idempotency_key": "review",
    }
    assert req("editor", "POST", decision, command).status_code == 409
    rows = bids + "/" + bid["id"] + "/requirements"
    clause = {
        "label": "资质要求",
        "category": "hard_gate",
        "quote": "有效资质",
        "evidence": ref(notice, "资格要求"),
        "owner_id": ids["editor"],
        "reviewer_id": ids["admin"],
        "expected_revision": 1,
        "idempotency_key": "row",
    }
    active = ok(req("admin", "POST", rows, clause))
    row = active["data"]["rows"][0]["id"]
    hold = ok(
        req(
            "editor",
            "POST",
            decision,
            {**command, "bid_revision": 2, "failed_row_ids": [row], "outcome": "hold"},
        )
    )["items"][0]
    assert hold["rows"][0]["state"] == "failed"
    ok(
        req(
            "editor",
            "POST",
            rows + "/" + row,
            {
                "action": "submit",
                "expected_revision": 2,
                "response": "资质已附",
                "proof_evidence": ref(proof, "有效资质"),
                "idempotency_key": "submit",
            },
        )
    )
    ok(
        req(
            "admin",
            "POST",
            rows + "/" + row,
            {"action": "approve", "expected_revision": 3, "idempotency_key": "approve"},
        )
    )
    assert (
        req("editor", "POST", decision, {**command, "expected_revision": 1}).status_code
        == 409
    )
    allow = {
        **command,
        "bid_revision": 4,
        "expected_revision": 1,
        "idempotency_key": "approve-bid",
    }
    assert (
        req("editor", "POST", decision, {**allow, "failed_row_ids": [row]}).status_code
        == 409
    )
    entry = ok(req("editor", "POST", decision, allow))["items"][0]
    assert (
        entry["recommendation_current"]
        and entry["rows"][0]["proof_quote"] == "合成企业有效资质文件"
    )
    assert req("external", "GET", decision).status_code in {403, 404}
    capture(req, proof_src, "企业资质", "proof", "合成企业资质材料正在更新", "v2")
    updated = ok(req("editor", "GET", decision))["items"][0]
    assert (
        not updated["recommendation_current"] and updated["rows"][0]["state"] == "gap"
    )
    assert any(
        ids["editor"] in views for views in archived_views(team, "r7_bid_decision")
    )
    restrict(req, proof_src)
    archived = archived_views(team, "r7_bid_decision")
    assert archived and all(ids["editor"] not in views for views in archived)
    assert ok(req("editor", "GET", decision))["items"] == []
    exit_space(team)
    assert (
        req(
            "admin",
            "POST",
            decision,
            {**allow, "outcome": "hold", "expected_revision": 2},
        ).status_code
        == 409
    )


def test_229_sibling_lots_use_separate_submission_clocks_and_termination(team):
    req, ids = team
    src = source(team, "procurement")
    proof = capture(
        req, source(team, "company"), "资质证明", "issuer", "隔离合成资质有效"
    )
    buyer = (
        "采购人：合成采购人\n统一社会信用代码：91310000000000020X\n项目编号：M-123\n"
    )
    future = (today() + timedelta(days=5)).strftime("%Y年%m月%d日")
    past = (today() - timedelta(days=2)).strftime("%Y年%m月%d日")
    original = capture(
        req,
        src,
        "招标公告 A",
        "a",
        buyer + f"包号：A\n投标截止时间：{past}12时00分（北京时间）",
    )
    other = capture(
        req,
        src,
        "招标公告 B",
        "b",
        buyer
        + f"包号：B\n资格要求：有效资质\n投标截止时间：{future}12时00分（北京时间）",
    )
    event = project(team, original)
    base = "/api/commercial/opportunities/" + event["id"]
    bids = base + "/bids"
    package = ok(
        req(
            "admin",
            "POST",
            bids,
            {"package_key": "B", "title": "包 B", "idempotency_key": "B"},
        )
    )
    rows = bids + "/" + package["id"] + "/requirements"
    matrix = ok(
        req(
            "admin",
            "POST",
            rows,
            {
                "label": "资格",
                "category": "hard_gate",
                "quote": "有效资质",
                "evidence": ref(other, "资格要求"),
                "reviewer_id": ids["admin"],
                "owner_id": ids["editor"],
                "expected_revision": 1,
                "idempotency_key": "row",
            },
        )
    )
    route = rows + "/" + matrix["data"]["rows"][0]["id"]
    ok(
        req(
            "editor",
            "POST",
            route,
            {
                "action": "submit",
                "response": "合成资质在有效期",
                "proof_evidence": ref(proof, "资质有效"),
                "expected_revision": 2,
                "idempotency_key": "submit",
            },
        )
    )
    ok(
        req(
            "admin",
            "POST",
            route,
            {"action": "approve", "expected_revision": 3, "idempotency_key": "approve"},
        )
    )
    decisions = base + "/bid-qualification-decisions"
    command = {
        "bid_id": package["id"],
        "bid_revision": 4,
        "expected_revision": 0,
        "owner_id": ids["editor"],
        "outcome": "recommend",
        "reason": "B 包窗口开放",
        "idempotency_key": "recommend",
    }
    rec = ok(req("editor", "POST", decisions, command))["items"][0]
    assert rec["recommendation_current"] and rec["clock_title"] == "招标公告 B"
    assert rec["terminated"] is False
    assert rec["rows"][0]["requirement_ref"] == ref(other, "资格要求")
    assert rec["rows"][0]["proof_ref"] == ref(proof, "资质有效")
    assert rec["rows"][0]["requirement_source"]["version"] == other["version"]
    assert rec["rows"][0]["requirement_source"]["paragraph"] == next(
        i for i, span in enumerate(other["spans"], 1) if "资格要求" in span["text"]
    )
    coaching = base + "/coaching"
    row_id = matrix["data"]["rows"][0]["id"]
    pin = {"bid_id": package["id"], "row_id": row_id}
    path = coaching + "?role=sa&scenario=first_meeting&bid_id=" + package["id"] + "&row_id=" + row_id
    guide = ok(req("editor", "GET", path))
    assert guide["bid_context_ref"] == {"id": package["id"], "row_id": row_id, "revision": 4}
    assert "准入条件" in guide["targets"][0]["question"]
    assert "接口" not in str(guide["targets"])
    practice = {**pin, "bid_revision": 4, "role":"sa", "scenario":"first_meeting", "answers": {}, "idempotency_key":"focused-practice"}
    session = ok(req("editor", "POST", coaching, practice))
    assert session["data"]["bid_context_ref"] == guide["bid_context_ref"]
    assert ok(req("editor", "POST", coaching, practice))["id"] == session["id"]
    assert req("editor", "POST", coaching, {**practice, "bid_revision": 3, "idempotency_key": "changed"}).status_code == 409
    assert req("editor", "GET", path.replace(row_id, package["id"])).status_code == 404
    capture(req, src, "终止公告 A", "stop-a", buyer + "包号：A\n采购终止")
    only_a_stopped = ok(req("editor", "GET", decisions))["items"][0]
    assert only_a_stopped["recommendation_current"] and not only_a_stopped["terminated"]
    stopped_b = capture(req, src, "终止公告 B", "stop-b", buyer + "包号：B\n本包采购终止")
    blocked = ok(req("editor", "GET", decisions))["items"][0]
    assert not blocked["recommendation_current"] and not blocked["deadline"]
    assert blocked["terminated"] and blocked["deadline_status"] == "ended"
    assert blocked["termination_source"]["revision_id"] == stopped_b["revision_id"]
    assert blocked["termination_source"]["title"] == "终止公告 B"
    assert blocked["termination_source"]["quote"] == "本包采购终止"
    assert (
        req(
            "editor",
            "POST",
            decisions,
            {**command, "expected_revision": 1, "idempotency_key": "retry"},
        ).status_code
        == 409
    )


def test_227_narrowed_column_does_not_reveal_or_overwrite_an_old_manifest(team):
    req, ids = team
    src = source(team, "policy")
    path = f"/api/commercial/spaces/{ids['space']}/coverage-periods"
    root = src["config"]["entry_url"]
    command = {
        "source_id": src["id"],
        "start": today().isoformat(),
        "end": today().isoformat(),
        "manifest_ref": "曾授权完整目录",
        "expected_urls": [root + "old/1", root + "new/2"],
        "expected_revision": 0,
        "idempotency_key": "period",
    }
    ok(req("editor", "POST", path, command))
    ok(
        req(
            "admin",
            "PATCH",
            f"{SOURCES}/{src['id']}",
            {
                **src["config"],
                "entry_url": root + "new",
                "path_prefixes": ["/new"],
                "expected_revision": src["revision"],
            },
        )
    )
    assert ok(req("editor", "GET", path))["items"] == []
    assert archived_views(team, "r7_source_coverage") == []
    change = {
        **command,
        "expected_revision": 1,
        "expected_urls": [root + "new/2"],
        "idempotency_key": "update",
    }
    assert req("editor", "POST", path, change).status_code == 422

def test_2361_manufacturer_document_guides_share_the_pinned_buyer_requirement(team):
    req, ids = team
    notice = capture(req, source(team, "procurement"), "采购公告", "vendor",
                     "包号：02\n资格要求：本项目须提交制造商授权书，注明对应产品型号")
    opp = project(team, notice)
    base = "/api/commercial/opportunities/" + opp["id"]
    package = ok(req("admin", "POST", base + "/bids", {
        "package_key": "02", "title": "检索平台", "idempotency_key": "vendor-package"}))
    matrix = ok(req("admin", "POST", base + "/bids/" + package["id"] + "/requirements", {
        "label": "投标材料", "category": "hard_gate", "quote": "本项目须提交",
        "evidence": ref(notice, "资格要求"), "owner_id": ids["editor"], "reviewer_id": ids["admin"],
        "expected_revision": 1, "idempotency_key": "vendor-row"}))
    row = matrix["data"]["rows"][0]["id"]
    pin = "&bid_id=" + package["id"] + "&row_id=" + row
    texts = {}
    for role in ("sales","sa"):
        for scenario in ("first_meeting","objection"):
            guide = ok(req("editor", "GET", base + f"/coaching?role={role}&scenario={scenario}" + pin))
            assert guide["bid_context_ref"] == {"id":package["id"],"revision":matrix["revision"],"row_id":row}
            assert guide["source_refs"][0] == ref(notice, "资格要求")
            words = " ".join(q["question"] for q in guide["targets"])
            assert all(w in words for w in ("签章", "有效期", "留存"))
            assert "数据" not in words and "接口" not in words
            texts[role,scenario] = words
    assert "采购方认可谁出具" in texts["sales","first_meeting"]
    assert all(w in texts["sa","first_meeting"] for w in ("签发主体", "被授权主体", "授权范围", "拟投产品型号", "核验记录"))
    assert "采购方质疑" in texts["sa","objection"]
    assert texts["sales","first_meeting"] != texts["sa","first_meeting"]
