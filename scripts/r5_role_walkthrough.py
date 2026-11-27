"""2.14 role-based HTTP walkthrough. Defaults to packaged synthetic cases. Pass a private 2.13 material manifest to replay approved originals.

Three roles use different bearer tokens. The real inputs are evidence to read;
their project assignments and meeting remarks are fictitious exercises. A fourth,
separate synthetic opportunity checks formally eligible six-card migration.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from time import perf_counter
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(
    DATABASE_URL="sqlite://",
    WECHAT_AGENT_AUTO_START="false",
    COMMERCIAL_TEAM_MODE="true",
    RESEARCH_JOB_WORKER_ENABLED="false",
    PENDING_ITEM_RECOVERY_ENABLED="false",
)
from app.db.session import get_db
from app.models.research_entities import ResearchReportVersion, ResearchTrackingTopic
from app.services.commercial_identity import bootstrap_identity
from app.services.commercial_signal_evidence import extract_page
from app.services.commercial_source_parsers import parse_site_page
from r5_migration_rehearsal import upgrade


def real_cases(manifest):
    cases = json.loads(manifest.read_text())
    ai = next(c for c in cases if c["kind"] == "procurement" and len(c.get("files", [])) > 1)
    policy = next(c for c in cases if c["kind"] == "policy" and c["files"][0].get("page"))
    procurement = next(c for c in cases if c.get("html") and c["kind"] == "procurement")
    for label, source in [("AI 项目售前", ai), ("常规数字化采购", procurement), ("资格待补", policy)]:
        if source.get("html"):
            entry = parse_site_page(
                Path(source["html"]).read_text(), source["url"], source["parser"], expected="detail"
            )["document"]
            body = entry["body"]
        else:
            file = source["files"][-1]
            path = Path(file["path"])
            body, page = extract_page(path.read_bytes(), path.name, file.get("page"))
        assert body.strip(), "Selected source has no readable text at the supplied locator"
        yield label, source["kind"], body[:5000], source["url"]


def packaged_cases():
    """Inputs for a new maintainer who has no access to the original material manifest."""
    for i, (title, kind, text) in enumerate([
        ("AI 项目售前", "procurement", "部署知识库需核实数据授权与检索准确率。"),
        ("常规数字化采购", "procurement", "采购资产盘点系统，需核对设备接口与工单编号。"),
        ("资格待补", "policy", "申报单位需提交资格附件，涉及范围请向项目经办人确认。"),
    ]):
        yield title, kind, text, f"https://handoff.example.invalid/sample/{i}"


def run(folder, manifest, r6=False):
    from app.main import app

    url = f"sqlite:///{folder / 'walkthrough.sqlite'}"
    upgrade(url, "20261118_0048")
    engine = create_engine(url)
    factory = sessionmaker(engine)
    password = secrets.token_urlsafe(24)
    with factory() as db:
        manager, space = bootstrap_identity(
            db,
            username="rehearsal-manager",
            password=password,
            name="演练主管",
            persona="product",
            space_name="隔离演练",
        )
        sales, _ = bootstrap_identity(
            db,
            username="rehearsal-sales",
            password=password,
            name="演练销售",
            persona="sales",
            space_id=space.id,
            role="reviewer",
        )
        sa, _ = bootstrap_identity(
            db,
            username="rehearsal-sa",
            password=password,
            name="演练售前",
            persona="sa",
            space_id=space.id,
            role="editor",
        )
        space_id = str(space.id)
        actors = {"manager": str(manager.id), "sales": str(sales.id), "sa": str(sa.id)}
        reports = {}
        topic = ResearchTrackingTopic(id=uuid4(), user_id=manager.id, name="冻结样本", keyword="合成")
        db.add(topic)
        db.flush()
        for typ in ["formal", "recovery"]:
            report = json.loads((ROOT / f"backend/tests/fixtures/commercial_legacy/{typ}-report.json").read_text())
            record = ResearchReportVersion(
                id=uuid4(), topic_id=topic.id, report_title=report["report_title"], report_payload=report
            )
            db.add(record)
            reports[typ] = str(record.id)
        db.commit()

    def session():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = session
    # No lifespan startup; this process never starts background desktop or network workers.
    client = TestClient(app)
    tokens = {}
    steps = Counter()

    def call(role, method, path, body=None, accepted=(200, 201)):
        res = client.request(method, path, headers={"Authorization": "Bearer " + tokens[role]}, json=body)
        if res.status_code not in accepted:
            raise RuntimeError(f"Unexpected HTTP {res.status_code} on {method} {path.split('?')[0]} in {role}")
        steps[role] += 1
        return res.json()

    for role in actors:
        res = client.post(
            "/api/commercial/auth/login", json={"username": "rehearsal-" + role, "password": password}
        )
        res.raise_for_status()
        tokens[role] = res.json()["access_token"]

    def opportunity(label, kind, body, index, site=None):
        site = site or f"https://case{index}.example.invalid/material"
        host = urlsplit(site).hostname
        source = call(
            "manager",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": space_id,
                "entry_url": site,
                "name": f"隔离样本{index}",
                "kind": kind,
                "approved_domains": [host],
                "authorization_ref": "local walkthrough only",
                "idempotency_key": f"source-{index}",
                "audience": "space",
                "status": "active",
                "collection_method": "authorized_import",
            },
        )
        signal = call(
            "manager",
            "POST",
            f"/api/intelligence/sources/{source['id']}/imports",
            {
                "url": site,
                "title": label,
                "body": body,
                "authorization_ref": "local walkthrough only",
                "idempotency_key": f"signal-{index}",
            },
        )["signals"][0]
        raw = call("sales", "GET", f"/api/intelligence/evidence/{signal['revision_id']}")
        assert raw["raw_text"] == body
        account = call(
            "sales",
            "POST",
            "/api/commercial/accounts",
            {
                "space_id": space_id,
                "name": f"演练客户{index}",
                "signal_ids": [signal["id"]],
                "idempotency_key": f"account-{index}",
            },
        )
        opp = call(
            "sales",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": space_id,
                "account_id": account["id"],
                "signal_id": signal["id"],
                "owner_id": actors["sales"],
                "title": label,
                "next_action": "核对实际发起角色",
                "reason": "演练客户登记",
                "idempotency_key": f"opportunity-{index}",
            },
        )
        return "/api/commercial/opportunities/" + opp["id"]

    results = []
    for i, (label, kind, body, origin) in enumerate(real_cases(manifest) if manifest else packaged_cases()):
        start = perf_counter()
        baseline = dict(steps)
        path = opportunity(label, kind, body, i, origin)
        guides = [call(role, "GET", path + "/meeting-guide?role=" + role) for role in ("sales", "sa")]
        assert (
            all(len(guide["questions"]) == 3 for guide in guides)
            and guides[0]["questions"] != guides[1]["questions"]
        )
        data = {
            "role": "sales",
            "customer_facts": "演练记录：尚需客户确认材料适用范围。",
            "unconfirmed": "实际业务发起人待确认",
            "next_contact": "待客户确认",
            "next_action": "核对接口、样本、验收人和技术边界。",
            "owner_id": actors["sa"],
            "idempotency_key": "visit-" + str(i),
        }
        record = call("sales", "POST", path + "/meetings", data)
        assert call("sales", "POST", path + "/meetings", data)["id"] == record["id"]
        call(
            "manager",
            "POST",
            path + "/meetings/" + record["id"] + "/comments",
            {
                "expected_revision": record["revision"],
                "field": "unconfirmed",
                "comment": "区分客户已确认的事实与待补资料。",
                "idempotency_key": "comment-" + str(i),
            },
        )
        fields = call("sa", "GET", path + "/meetings")["items"][0]["data"]
        assert fields["comments"][-1]["actor_id"] == actors["manager"] and fields["owner_id"] == actors["sa"]
        stale = {
            "expected_revision": record["revision"],
            "field": "next_action",
            "comment": "并发修改演练",
            "idempotency_key": "stale" + str(i),
        }
        call("manager", "POST", path + "/meetings/" + record["id"] + "/comments", stale, accepted=(409,))
        task_id = fields["assignment_id"]
        assignments = call("sa", "GET", path + "/assignments")["items"]
        task = next(t for t in assignments if t["id"] == task_id)
        endpoint = "/api/commercial/assignments/" + task_id
        edited = call(
            "sa",
            "PATCH",
            endpoint,
            {
                "action": "edit",
                "expected_revision": task["revision"],
                "idempotency_key": "mark-focus" + str(i),
                "in_focus": True,
            },
        )
        focused = call("sa", "GET", f"/api/commercial/focus?space_id={space_id}")["items"]
        assert any(it["id"] == task_id for it in focused)
        today = call("sa", "GET", f"/api/commercial/today?space_id={space_id}")
        assert any(it["id"] == task_id for it in today["assignments"])
        call(
            "sa",
            "PATCH",
            endpoint,
            {"action": "complete", "expected_revision": edited["revision"], "idempotency_key": "done-" + str(i)},
        )
        current = next(t for t in call("manager", "GET", path + "/assignments")["items"] if t["id"] == task_id)
        assert current["status"] in {"done", "completed"}
        decision = {
            "expected_revision": 0,
            "choice": "continue",
            "qualification": "unknown",
            "buyer_role": "待验证采购人",
            "gaps": "资格及授权文件",
            "reason": "演练待补",
            "idempotency_key": "bidbad-" + str(i),
        }
        call("manager", "POST", path + "/bid-decision", decision, accepted=(409, 422))
        call(
            "manager",
            "POST",
            path + "/bid-decision",
            {**decision, "choice": "defer", "idempotency_key": "bidok-" + str(i)},
        )
        if r6:
            assert all("preparation" in guide for guide in guides)
            board = call("sales", "GET", f"/api/commercial/today?space_id={space_id}")
            item = next(item for group in ("closed","actionable","evidence_needed") for item in board[group]
                        if path.endswith(item["id"]))
            assert "followup_priority" in item
            decision_state = call("manager", "GET", path + "/bid-decision")
            if decision_state["procurement"]["deadline_status"] != "ended":
                verify = {**decision, "choice":"verify", "expected_revision":1, "idempotency_key":f"verify-{i}"}
                task = call("manager", "POST", path + "/bid-decision", verify)["data"]["assignment_id"]
                assert call("manager", "POST", path + "/bid-decision", verify)["data"]["assignment_id"] == task
                todo = call("sales", "GET", path + "/assignments")["items"]
                assert sum(row["id"]==task and row["owner_id"]==actors["sales"] for row in todo)==1
                gap_status = "assigned_to_sales_owner"
            else:
                gap_status = "ended_not_reopened"
        cap = Counter(steps) - Counter(baseline)
        results.append(
            {
                "case": label,
                **({"qualification_gap":gap_status, "source_linked_preparation":True} if r6 else {}),
                "http_calls_by_role": dict(cap),
                "elapsed_seconds": round(perf_counter() - start, 3),
                "stale_update_blocked": True,
                "qualification_unknown_continuation_blocked": True,
                "manager_readback": True,
                "assignment_visible_to_assignee": True,
                "focus_and_today_same_id": True,
            }
        )
    path = opportunity(
        "合成正式六卡对照",
        "procurement",
        "港口设备巡检数字化演练采购公告；用于已冻结报告的会前六卡检查。",
        len(results),
    )
    refs = [{"source_kind": "report", "source_id": key} for key in reports.values()]
    for ref in refs:
        call("manager", "POST", "/api/commercial/migrations/grants", {"space_id": space_id, **ref})
    manifest_req = {"space_id": space_id, "items": refs}
    preview = call("manager", "POST", "/api/commercial/migrations/preview", manifest_req)
    imported = call(
        "manager",
        "POST",
        "/api/commercial/migrations/apply",
        {**manifest_req, "snapshot_digest": preview["snapshot_digest"], "idempotency_key": "reports"},
    )
    outcomes = {}
    for typ, rid in reports.items():
        item = next(it for it in imported["items"] if it["source_id"] == rid)
        request = {"migration_item_id": item["id"]}
        draft = call("sales", "POST", path + "/playbooks/preview", request)
        outcomes[typ] = {"mode": draft["mode"], "types": [c["action_type"] for c in draft["cards"]]}
        if typ == "formal":
            assert len(draft["cards"]) == 6
            request.update(expected_revision=0, idempotency_key="accepted-six")
            plan = call("sales", "POST", path + "/playbooks", request)
            assert call("sales", "POST", path + "/playbooks", request)["id"] == plan["id"]
            assert call("sa", "GET", path + "/playbooks")["items"][0]["id"] == plan["id"]
        else:
            assert draft["mode"] == "recovery" and len(draft["cards"]) == 1
    client.close()
    engine.dispose()
    return {
        "milestone": "2.24" if r6 else "2.14.x",
        "scope": "scripted multi-role HTTP readback using " + ("authorized local extracts" if manifest else "packaged synthetic source texts"),
        "participant_count": 0,
        "cases": results,
        "isolated_synthetic_report_controls": outcomes,
        "role_timing": "Automated request time on this machine; excludes human reading, preparation and deliberation.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", nargs="?", type=Path, help="Optional private material manifest. Omit for packaged synthetic cases.")
    p.add_argument("--receipt", type=Path)
    p.add_argument("--r6", action="store_true", help="Verify evidence-based preparation and assigned qualification gaps")
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="af-roles-") as tmp:
        output = run(Path(tmp), args.manifest, args.r6)
    result = json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    print(result, end="")
    if args.receipt:
        args.receipt.write_text(result)
