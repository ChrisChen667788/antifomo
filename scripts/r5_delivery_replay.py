"""Replay 30 distinct architecture scenarios through authenticated team HTTP routes.

Each starts with a synthetic customer, primary source, opportunity and separate
sales, delivery and service identities. The first opportunity advances through the ordinary stage and review APIs
to exercise the automatic handover. No real customer signature or observed POC
number is supplied. Office and Markdown are exported and rendered in a temporary
directory. Use backend/.venv311/bin/python with soffice and pdftotext on PATH.
"""

import argparse
from datetime import UTC, datetime, timedelta
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from time import perf_counter_ns
from math import ceil
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(
    DATABASE_URL="sqlite://",
    COMMERCIAL_TEAM_MODE="true",
    WECHAT_AGENT_AUTO_START="false",
    PENDING_ITEM_RECOVERY_ENABLED="false",
    RESEARCH_JOB_WORKER_ENABLED="false",
)
from app.db.session import get_db
from app.services.commercial_identity import bootstrap_identity
from r5_migration_rehearsal import upgrade

CASES = ROOT / "backend/tests/fixtures/commercial_delivery/architecture-scenarios.json"


def run(folder, *, browser_fixture: Path | None = None):
    from app.main import app

    specs = json.loads(CASES.read_text())
    url = f"sqlite:///{folder / 'delivery.sqlite'}"
    upgrade(url, "20261118_0048")
    engine = create_engine(url)
    factory = sessionmaker(engine)
    pwd = secrets.token_urlsafe(24)
    with factory() as db:
        sales, space = bootstrap_identity(
            db, username="seller", password=pwd, persona="sales", name="演练销售", space_name="交接验证"
        )
        lead, _ = bootstrap_identity(
            db, username="delivery", password=pwd, persona="delivery", role="editor", space_id=space.id, name="演练交付"
        )
        support, _ = bootstrap_identity(
            db,
            username="service",
            password=pwd,
            persona="service",
            role="reviewer",
            space_id=space.id,
            name="演练服务",
        )
        architect, _ = bootstrap_identity(db, username="sa", password=pwd, persona="sa", role="editor",
                                          space_id=space.id, name="演练售前")
        if browser_fixture is not None:
            _, other_space = bootstrap_identity(db, username="separate-team", password=pwd,
                name="外部隔离空间负责人", space_name="独立团队验收空间")
            other_space_id = str(other_space.id)
        space_id = str(space.id)
        owner, lead_id, service_id, sa_id = map(str, (sales.id, lead.id, support.id, architect.id))

    def session():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = session
    client = TestClient(app)
    tokens = {}

    def call(role, method, path, payload=None, ok=(200, 201)):
        r = client.request(method, path, json=payload, headers={"Authorization": "Bearer " + tokens[role]})
        if r.status_code not in ok:
            raise RuntimeError(f"{method} {path}: {r.status_code} {r.text[:320]}")
        return r.json()

    for role in ("seller", "delivery", "service"):
        response = client.post("/api/commercial/auth/login", json={"username": role, "password": pwd})
        response.raise_for_status()
        tokens[role] = response.json()["access_token"]
    source = call(
        "seller",
        "POST",
        "/api/intelligence/sources",
        {
            "space_id": space_id,
            "entry_url": "https://fixture.example/start",
            "name": "隔离验收资料",
            "approved_domains": ["fixture.example"],
            "status": "active",
            "idempotency_key": "source",
            "kind": "procurement",
            "authorization_ref": "synthetic scenario archive",
            "collection_method": "authorized_import",
        },
    )
    case_opportunities = []
    records = []
    selected = {}
    first = None
    for case in specs:
        key = case["id"]
        title = case["title"]
        reason = case["selection_reason"]
        fields = {
            "process": "进一步核实办理顺序及审批责任。",
            "data": "先核查编码、接口或字段缺失。",
            "ai": "先收集样本与反例，评估引入模型后的复核工时。",
        }
        notice = call(
            "seller",
            "POST",
            "/api/intelligence/sources/" + source["id"] + "/imports",
            {
                "url": f"https://fixture.example/{key}",
                "title": title,
                "body": f"场景：{title}\n技术判断：{reason}\n回退：{case['rollback']}",
                "authorization_ref": "synthetic approved material",
                "idempotency_key": "notice" + key,
            },
        )["signals"][0]
        acct = call(
            "seller",
            "POST",
            "/api/commercial/accounts",
            {
                "space_id": space_id,
                "name": "演练客户" + key,
                "signal_ids": [notice["id"]],
                "idempotency_key": "acct" + key,
            },
        )
        opp = call(
            "seller",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": space_id,
                "account_id": acct["id"],
                "signal_id": notice["id"],
                "owner_id": owner,
                "title": title,
                "next_action": "比较三条路线",
                "reason": "演练",
                "idempotency_key": "opp" + key,
            },
        )
        case_opportunities.append({"id": opp["id"], "title": title, "route": case["route"]})
        path = "/api/commercial/opportunities/" + opp["id"]
        proposal = {
            "idempotency_key": "poc" + key,
            "title": title,
            "sample": "同一来源与样本范围 " + key,
            "environment": case["environment"],
            "data_scale": "试验目标由资料方确认，实测前不填吞吐量",
            "interfaces": "只读回放输入，输出待复核结果",
            "compute": "在隔离测试机核对容量条件",
            "network": "本地隔离，禁止外部调用",
            "acceptance": case["metric"],
            "rollback": case["rollback"],
            "owner_id": lead_id,
            "scope": "internal",
            "measurements": [{"metric": case["metric"], "threshold": case["target"], "unit": case["unit"]}],
            "routes": [
                {
                    "route": r,
                    "decision": "selected" if r == case["route"] else "deferred",
                    "reason": reason if r == case["route"] else why,
                }
                for r, why in fields.items()
            ],
        }
        poc = call("seller", "POST", path + "/pocs", proposal)
        got = call("delivery", "GET", path + "/pocs")["items"][0]
        assert got["id"] == poc["id"] and got["data"]["measurements"][0]["observed"] is None
        assert next(r for r in got["data"]["routes"] if r["decision"] == "selected")["route"] == case["route"]
        assert got["data"]["measurements"][0]["unit"] == case["unit"]
        reviewed = call(
            "delivery",
            "POST",
            path + "/pocs/" + poc["id"] + "/review",
            {
                "idempotency_key": "review",
                "expected_revision": 1,
                "reason": "复核场景相同及指标单位，确认为待实施计划",
            },
        )
        assert reviewed["data"]["status"] == "approved" and reviewed["data"]["reviewer_id"] == lead_id
        records.append(key)
        selected[case["route"]] = selected.get(case["route"], 0) + 1
        if first is None:
            measure = {**proposal["measurements"][0], "observed": 1}
            call(
                "seller",
                "POST",
                path + "/pocs",
                {**proposal, "idempotency_key": "invalid", "measurements": [measure]},
                ok=(422,),
            )
            first = (case, opp, path, reviewed, notice)
    case, opp, path, poc, notice = first
    project_payload = {"title": "港区运维交接演练", "delivery_owner_id": lead_id, "idempotency_key": "handover"}
    call("seller", "POST", path + "/delivery-projects", project_payload, ok=(409,))
    # Drive the same stage gates as the sales workbench, including independent supply review.
    event = call("seller", "POST", "/api/intelligence/sources/" + source["id"] + "/imports", {
        "url": "https://fixture.example/trial/confirmed-stages", "title": "隔离场景阶段核实记录",
        "body": "演练客户已核对工单返工、负责人、采购时间及隔离数据使用范围。\n独立能力核查确认可逐项比对资产清单。\n演练采购负责人确认订单。",
        "authorization_ref": "synthetic approved stage evidence", "idempotency_key": "confirmed-stages",
    })["signals"][0]
    stage_refs = [{"signal_id": event["id"], "revision_id": event["revision_id"],
                   "span_id": sp["id"], "quote": sp["text"]} for sp in event["spans"]]
    assert len(stage_refs) >= 3, "The commercial and technical evidence must use different spans"
    draft = call("delivery", "POST", "/api/commercial/drafts", {"space_id": space_id,
        "title": "演练能力清单", "kind": "capability", "content": {"scope": "资产清单核验", "evidence": [stage_refs[1]]},
        "idempotency_key": "frozen-capability"})
    review = call("delivery", "POST", "/api/reviews", {"draft_id": draft["id"], "expected_revision": draft["revision"]})
    call("seller", "POST", "/api/reviews/" + review["id"] + "/decision", {
        "expected_revision": review["draft_revision"], "expected_digest": review["content_digest"],
        "decision": "approved", "reason": "已对照演练样本核实能力"})
    call("seller", "POST", path + "/assessments", {"expected_revision": opp["revision"],
        "idempotency_key": "confirmed-fit", "problem": "逐项核对资产与工单", "problem_type": "process",
        "capability_review_id": review["id"], "facts": {k: {"value": "yes",
          "evidence": [stage_refs[1 if k == "capability_fit" else 0]]}
          for k in ["pain_value", "stakeholder_path", "timing", "data_authorized", "capability_fit"]}})
    opp = call("seller", "GET", path)
    for stage in ["discovery", "qualified", "solution", "proposal", "won"]:
        cmd = {"expected_revision": opp["revision"], "stage": stage, "reason": "演练阶段核实",
               "idempotency_key": "stage-" + stage, "exit_evidence": [stage_refs[2 if stage == "won" else 0]]}
        opp = call("seller", "POST", path + "/stage", cmd)
    assert call("seller", "POST", path + "/stage", cmd)["stage"] == "won"
    pending = call("delivery", "GET", path + "/delivery-projects")["items"]
    assert len(pending) == 1 and pending[0]["data"]["status"] == "pending"
    handover = call("seller", "POST", path + "/delivery-projects", project_payload)
    assert call("seller", "POST", path + "/delivery-projects", project_payload)["id"] == handover["id"]
    did = handover["id"]
    dpath = f"{path}/delivery-projects/{did}"
    fragment = notice["spans"][0]
    ref = {
        "signal_id": notice["id"],
        "revision_id": notice["revision_id"],
        "span_id": fragment["id"],
        "quote": fragment["text"],
    }
    commitment = "逐项核验设备清单及责任人"
    entry = call(
        "seller",
        "POST",
        "/api/commercial/knowledge-entries",
        {
            "space_id": space_id,
            "expected_revision": 0,
            "idempotency_key": "promise",
            "title": "售前已审承诺",
            "body": commitment,
            "scenario": "交接演练",
            "product_version": "2.18",
            "usage_scope": "project",
            "opportunity_id": opp["id"],
            "expires_at": (datetime.now(UTC) + timedelta(days=90)).isoformat(),
            "sources": [ref],
        },
    )
    entry = call(
        "delivery",
        "POST",
        f"/api/commercial/knowledge-entries/{entry['id']}/review",
        {
            "space_id": space_id,
            "opportunity_id": opp["id"],
            "expected_revision": 1,
            "idempotency_key": "approve",
            "decision": "approve",
            "reason": "逐项核实引文",
        },
    )
    req = {
        "title": "资产清单交接",
        "deliverable": commitment,
        "owner_id": lead_id,
        "prerequisites": "设备资产编号待补",
        "exclusions": "不含现场设备改造",
        "acceptance_criteria": "逐条核对设备与责任人",
        "source": {"entry_id": entry["id"], "entry_revision": entry["revision"]},
        "source_quote": commitment,
        "audience": "internal",
        "idempotency_key": "handoff1",
        "expected_revision": handover["revision"],
    }
    state = call("seller", "POST", dpath + "/handoffs", req)
    item_id = state["data"]["items"][0]["id"]
    action = f"/handoffs/{item_id}"
    state = call(
        "delivery",
        "POST",
        dpath + action + "/review",
        {
            "decision": "return",
            "reason": "补回资产号提供人",
            "idempotency_key": "return",
            "expected_revision": state["revision"],
        },
    )
    state = call(
        "seller",
        "POST",
        dpath + action + "/resubmit",
        {
            **req,
            "prerequisites": "客户资产负责人待复核，补件后安排核验",
            "idempotency_key": "resubmit",
            "expected_revision": state["revision"],
        },
    )
    state = call(
        "delivery",
        "POST",
        dpath + action + "/review",
        {
            "decision": "accept",
            "reason": "接收本次待验证范围",
            "idempotency_key": "accept",
            "expected_revision": state["revision"],
        },
    )
    state = call(
        "seller",
        "POST",
        dpath + "/changes",
        {
            "item_id": item_id,
            "field": "milestone",
            "new_value": "清单复核",
            "impact": "补记内部里程碑",
            "expected_revision": state["revision"],
            "idempotency_key": "change",
        },
    )
    cid = state["data"]["changes"][0]["id"]
    state = call(
        "delivery",
        "POST",
        dpath + f"/changes/{cid}/review",
        {
            "decision": "approve",
            "reason": "内部排程调整",
            "expected_revision": state["revision"],
            "idempotency_key": "review-change",
        },
    )
    assert not state["data"]["acceptance"][item_id]["active_confirmation"]
    state = call(
        "delivery",
        "POST",
        dpath + "/freeze",
        {
            "purpose": "internal",
            "reason": "向服务移交风险与未决项",
            "expected_revision": state["revision"],
            "idempotency_key": "freeze",
        },
    )
    pack_data = {
        "idempotency_key": "pack",
        "delivery_id": did,
        "delivery_revision": state["revision"],
        "purpose": "internal",
        "poc_id": poc["id"],
        "poc_revision": poc["revision"],
        "rollback": case["rollback"],
        "open_issues": [{"title": "客户验收人仍待确认", "owner_id": service_id}],
        "attachments": [],
    }
    call(
        "delivery",
        "POST",
        path + "/service-packs",
        {**pack_data, "purpose": "customer", "idempotency_key": "forbidden"},
        ok=(422,),
    )
    pack = call("delivery", "POST", path + "/service-packs", pack_data)
    claim_path = path + "/service-packs/" + pack["id"] + "/claim"
    cmd = {"issue_index": 0, "expected_revision": pack["revision"], "idempotency_key": "claim"}
    call("seller", "POST", claim_path, cmd, ok=(403,))
    pack = call("service", "POST", claim_path, cmd)
    export_path = path + "/service-packs/" + pack["id"] + "/export"

    def export(fmt, document="full", revision=None):
        res = client.get(
            export_path,
            params={"revision": revision or pack["revision"], "format": fmt, "document": document},
            headers={"Authorization": "Bearer " + tokens["service"]},
        )
        res.raise_for_status()
        return res.content, res.headers["X-Content-Digest"]

    docx, checksum = export("docx")
    md, md_checksum = export("markdown")
    assert (docx, checksum) == export("docx") and checksum == md_checksum
    with ZipFile(BytesIO(docx)) as archive:
        doc = ET.fromstring(archive.read("word/document.xml"))
        text = "\n".join(
            t.text or "" for t in doc.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")
        )
    markdown = md.decode()
    for marker in [case["rollback"], case["unit"], "客户验收人仍待确认", checksum, commitment]:
        assert marker in text and marker in markdown, "Missing content from rendered package: " + marker
    wordfile = folder / "service.docx"
    wordfile.write_bytes(docx)
    document_checks = {
        "solution": ["技术路线与取舍", "算力", commitment],
        "poc": ["验证设计与指标实测", case["unit"], "未实测"],
        "acceptance": ["验收测试与签认", "客户签认待确认", commitment],
        "operations": ["运维范围与负责人", case["environment"], commitment],
    }
    digests = set()
    preview_checks = {}
    wordfiles = [wordfile]
    for kind, markers in document_checks.items():
        profile_md, doc_digest = export("markdown", kind)
        profile_word, word_digest = export("docx", kind)
        if os.environ.get("COMMERCIAL_VERIFY_PDF_PREVIEW") == "1":
            from app.services.commercial_pdf_preview import verify_pdf
            preview, preview_digest = export("pdf", kind)
            assert preview_digest == word_digest
            preview_file = folder / (kind + "-preview.pdf")
            preview_file.write_bytes(preview)
            preview_checks[kind] = verify_pdf(preview_file, folder)
        assert doc_digest == word_digest and doc_digest != checksum
        assert export("docx", kind) == (profile_word, word_digest)
        doc = ET.fromstring(ZipFile(BytesIO(profile_word)).read("word/document.xml"))
        body = " ".join(doc.itertext())
        for marker in [*markers, "附件清单", case["rollback"], checksum, doc_digest]:
            assert marker in profile_md.decode() and marker in body, (kind, marker)
        old, old_digest = export("markdown", kind, revision=1)
        assert "待认领" in old.decode() and "已认领" in profile_md.decode() and old_digest != doc_digest
        wordfile = folder / f"{kind}.docx"
        wordfile.write_bytes(profile_word)
        wordfiles.append(wordfile)
        digests.add(doc_digest)
    assert len(digests) == len(document_checks)
    profile = (folder / "office-profile").as_uri()
    subprocess.run(
        [
            "soffice",
            "-env:UserInstallation=" + profile,
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(folder),
            *map(str, wordfiles),
        ],
        check=True,
        capture_output=True,
        timeout=90,
    )
    pdf = folder / "service.pdf"
    rendered = subprocess.run(
        ["pdftotext", "-layout", str(pdf), "-"], check=True, capture_output=True, text=True
    ).stdout
    assert "设备" in rendered and "验收" in rendered and "交接" in rendered
    from pypdf import PdfReader

    profile_pages = {}
    for kind, markers in document_checks.items():
        rendered_pdf = folder / f"{kind}.pdf"
        pdf_text = subprocess.run(
            ["pdftotext", "-layout", str(rendered_pdf), "-"], check=True, capture_output=True, text=True
        ).stdout
        assert markers[0] in "".join(pdf_text.split()) and "附件清单" in "".join(pdf_text.split()), kind
        profile_pages[kind] = len(PdfReader(rendered_pdf).pages)
        assert profile_pages[kind] > 0
    # Measure a real API read in the isolated test process and pin its record to a separate POC.
    # The 30 frozen architecture plans above keep their original, unmeasured objectives.
    durations = []
    for _ in range(20):
        start = perf_counter_ns()
        assert call("delivery", "GET", path)["id"] == opp["id"]
        durations.append((perf_counter_ns() - start) / 1_000_000)
    p95 = round(sorted(durations)[ceil(0.95 * len(durations)) - 1], 3)
    title = "隔离环境商机接口时延"
    metric = "单进程商机读取 P95"
    measured = call("seller", "POST", "/api/intelligence/sources/" + source["id"] + "/imports", {
        "url": "https://fixture.example/trial/api-latency", "title": "本机 POC 原始测量",
        "body": f"对同一商机发起 20 次已认证读取，最近秩 P95 实测 {p95} ms。环境为 FastAPI TestClient 和临时 SQLite。",
        "authorization_ref": "local benchmark from this execution", "idempotency_key": "measured-local-api"})
    signal = measured["signals"][0]
    span = next(x for x in signal["spans"] if str(p95) in x["text"])
    target = call("seller", "POST", path + "/pocs", {
        **proposal, "title": title, "environment": "本机 FastAPI TestClient、临时 SQLite，单进程顺序读取",
        "sample": "相同隔离商机的20次已认证读取", "idempotency_key": "local-latency-plan",
        "measurements": [{"metric": metric, "threshold": 250, "unit": "ms"}]})
    measured_path = path + "/pocs/" + target["id"]
    if browser_fixture is None:
        measurement = {"expected_revision": target["revision"], "metric_index": 0, "observed": p95,
            "idempotency_key": "measured-local-api", "evidence": {"signal_id": signal["id"],
            "revision_id": signal["revision_id"], "span_id": span["id"], "quote": span["text"]}}
        saved = call("delivery", "POST", measured_path + "/measurements", measurement)
        assert call("delivery", "POST", measured_path + "/measurements", measurement)["revision"] == saved["revision"]
        decision = {"expected_revision": saved["revision"], "idempotency_key": "local-review", "reason": "核对20次记录的环境、单位、原文和复核人"}
        call("delivery", "POST", measured_path + "/review", decision, ok=(403,))
        verified = call("seller", "POST", measured_path + "/review", decision)
        assert verified["data"]["status"] == "approved" and verified["data"]["measurements"][0]["observed"] == p95
    pages = len(PdfReader(pdf).pages)
    assert pages > 0
    if browser_fixture is not None and os.environ.get("ANTIFOMO_R8_FIXTURE") == "1":
        from uuid import UUID
        from app.models.research_entities import ResearchReportVersion, ResearchTrackingTopic

        with factory() as db:
            topic = ResearchTrackingTopic(user_id=UUID(owner), name="隔离拜访议程", keyword="采购")
            db.add(topic)
            db.flush()
            report = ResearchReportVersion(topic_id=topic.id, report_title="隔离正式调研样本",
                report_payload=json.loads((ROOT / "backend/tests/fixtures/commercial_legacy/formal-report.json").read_text()))
            db.add(report)
            db.commit()
            imported = {"source_kind": "report", "source_id": str(report.id)}
        migration = "/api/commercial/migrations"
        selection = {"space_id": space_id, "items": [imported]}
        call("seller", "POST", migration + "/grants", {"space_id": space_id, **imported})
        preview = call("seller", "POST", migration + "/preview", selection)
        applied = call("seller", "POST", migration + "/apply", {**selection,
            "snapshot_digest": preview["snapshot_digest"], "idempotency_key": "r8-agenda-import"})
        call("seller", "POST", "/api/commercial/opportunities/" + opp["id"] + "/playbooks", {
            "migration_item_id": applied["items"][0]["id"], "expected_revision": 0, "idempotency_key": "r8-agenda-cards"})
    client.close()
    engine.dispose()
    if browser_fixture is not None:
        # Only the caller's private temporary directory should contain this one-run login.
        if browser_fixture.parent.resolve() != folder.resolve():
            raise ValueError("Keep the synthetic browser account next to its temporary test database")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        with os.fdopen(os.open(browser_fixture, flags, 0o600), "w") as fixture:
            json.dump({
                "synthetic": True,
                "username": "delivery", "space_id": space_id, "other_space_id": other_space_id,
                "participants": {"sales": owner, "sa": sa_id, "delivery": lead_id, "service": service_id},
                "case_opportunities": case_opportunities,
                "password": pwd,
                "opportunity_id": opp["id"],
                "opportunity_title": opp["title"],
                "pack_id": pack["id"],
                "revision": pack["revision"],
                "local_poc": {"id": target["id"], "title": title, "p95_ms": p95, "span_id": span["id"]},
            }, fixture)
    return {
        "milestone": "2.18",
        "architecture_scenarios": len(records),
        "local_poc": {"operation": "authenticated opportunity read via TestClient", "n": 20,
                      "percentile": "nearest rank", "unit": "ms", "p95": p95, "environment": "local isolated SQLite",
                      "independent_review_via_http": browser_fixture is None},
        "selected_routes": selected,
        "measurements_without_observations": len(records),
        "unsupported_measurement_http": 422,
        "three_role_handoff": "passed",
        "initial_stage": "lead to won via five authenticated stage transitions with approved capability evidence",
        "automatic_pending_handover_count": len(pending),
        "handover_checks": [
            "return and resubmit one item",
            "accept handoff",
            "approve scope change",
            "freeze internal baseline",
            "reject customer export of internal data",
            "only designated service owner can accept open issue",
        ],
        "export": {
            "formats": ["Markdown", "DOCX"],
            "same_snapshot_digest": True,
            "deterministic_docx": True,
            "shared_content": ["rollback", "metric unit", "open issue", "commitment", "digest"],
            "render_tool": "headless LibreOffice",
            **({"verified_api_pdf": preview_checks} if preview_checks else {}),
            "pdf_text_readback": True,
            "pdf_pages": pages,
            "document_profile_pdf_pages": profile_pages,
            "document_profile_digests_distinct": True,
            "historical_revision_export_verified": True,
            "service_pack_revision": pack["revision"],
        },
        "human_signatories": 0,
        "measured_customer_pocs": 0,
        "customer_acceptance": "pending",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--receipt", type=Path)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="af-delivery-") as tmp:
        result = run(Path(tmp))
    out = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(out, end="")
    if args.receipt:
        args.receipt.write_text(out)
