"""Trace the public archive tender's delivery terms to a service handover in a disposable team API.

The supplied 2.13 manifest identifies frozen originals. Only the delivery clause and
the relevant correction excerpts enter the temporary database. No customer, award,
field test, signature or support contract is asserted by this exercise.
"""
import argparse
from datetime import UTC, datetime, timedelta
import hashlib
from io import BytesIO
import json
from pathlib import Path
import secrets
import tempfile
from urllib.parse import urlsplit
from uuid import UUID
from xml.etree.ElementTree import fromstring
from zipfile import ZipFile

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from r5_material_replay import ROOT, auth, bootstrap_identity, get_db, intelligence, parse_site_page, upgrade
from app.api.commercial_business import router as business
from app.api.commercial_delivery import router as delivery
from app.api.commercial_knowledge import router as knowledge
from app.api.commercial_service_pack import router as service_pack
from app.models.commercial_business import CommercialOpportunity


def delivery_clauses(manifest):
    cases = json.loads((ROOT / "docs/r5/2.20-official-text-results.json").read_text())["corpus"]
    paths = {row["url"]: row["html"] for row in json.loads(manifest.read_text()) if "html" in row}
    for slug, prefixes in (("archive-original", ("交货期：",)), ("archive-correction", ("第五章 货物需求", "更正为：提供符合GB/T"))):
        case = next(row for row in cases if row["slug"] == slug)
        raw = Path(paths[case["url"]]).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == case["source_sha256"]
        doc = parse_site_page(raw.decode(), case["url"], "ccgp", expected="detail")["document"]
        lines = doc["body"].splitlines()
        selected = []
        for prefix in prefixes:
            matches = [line for line in lines if line.startswith(prefix)]
            assert len(matches) == 1, "The frozen source locator does not identify a unique line"
            selected.extend(matches)
        yield case, doc["title"], selected


def run(manifest, folder):
    sources = list(delivery_clauses(manifest))
    url = f"sqlite:///{folder / 'delivery.sqlite'}"
    upgrade(url, "20261118_0048")
    engine = create_engine(url)
    password = secrets.token_urlsafe(24)
    with Session(engine) as db:
        admin, space = bootstrap_identity(db, username="delivery", password=password, name="演练交付", space_name="隔离")
        editor, _ = bootstrap_identity(db, username="sales", password=password, name="演练销售", role="editor", space_id=space.id)
        team_id, lead, seller = str(space.id), str(admin.id), str(editor.id)

    def session():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    for router in (auth, intelligence, business, knowledge, delivery, service_pack):
        app.include_router(router)
    app.dependency_overrides[get_db] = session
    with TestClient(app) as client:
        headers = {}
        for actor in ("sales", "delivery"):
            response = client.post("/api/commercial/auth/login", json={"username": actor, "password": password})
            response.raise_for_status()
            headers[actor] = {"Authorization": "Bearer " + response.json()["access_token"]}

        def post(actor, path, payload):
            response = client.post(path, json=payload, headers=headers[actor])
            response.raise_for_status()
            return response.json()

        source_api = "/api/intelligence/sources"
        address = sources[0][0]["url"]
        source = post("delivery", source_api, {"space_id": team_id, "entry_url": address, "name": "冻结公告摘录",
            "approved_domains": [urlsplit(address).hostname], "kind": "procurement", "status": "active",
            "collection_method": "authorized_import", "authorization_ref": "public notice excerpt, isolated use", "idempotency_key": "src"})
        refs, notices = [], []
        for case, title, lines in sources:
            saved = post("delivery", source_api + "/" + source["id"] + "/imports", {"url": case["url"], "title": title,
                "body": "\n".join(lines), "authorization_ref": "public notice excerpt, isolated use", "idempotency_key": case["slug"]})["signals"][0]
            notices.append(saved["id"])
            for line in lines:
                span = next(row for row in saved["spans"] if line in row["text"])
                refs.append({"signal_id": saved["id"], "revision_id": saved["revision_id"], "span_id": span["id"], "quote": line})
        account = post("sales", "/api/commercial/accounts", {"space_id": team_id, "name": "隔离示例账户",
            "signal_ids": notices, "idempotency_key": "account"})
        opp = post("sales", "/api/commercial/opportunities", {"space_id": team_id, "account_id": account["id"],
            "signal_id": notices[0], "owner_id": seller, "title": "条款追溯练习", "next_action": "核对原文", "reason": "隔离演练", "idempotency_key": "opp"})
        # Deliberately seed the handoff precondition without producing fictitious award or customer records.
        with Session(engine) as db:
            db.get(CommercialOpportunity, UUID(opp["id"])).stage = "won"
            db.commit()
        path = "/api/commercial/opportunities/" + opp["id"]
        kb = "/api/commercial/knowledge-entries"
        clause = refs[0]["quote"]
        assert "2026年12月31日前" in clause
        assert "第27项" in refs[1]["quote"] and "第28项" in refs[1]["quote"] and "25000.51-2016" in refs[2]["quote"]
        entry = post("sales", kb, {"space_id": team_id, "opportunity_id": opp["id"], "title": "原件交货与技术证明要求",
            "body": "\n".join(ref["quote"] for ref in refs), "scenario": "隔离交付", "product_version": "2.25",
            "usage_scope": "project", "expires_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
            "sources": refs, "expected_revision": 0, "idempotency_key": "terms"})
        reviewed = post("delivery", kb + "/" + entry["id"] + "/review", {"space_id": team_id,
            "opportunity_id": opp["id"], "expected_revision": entry["revision"], "decision": "approve",
            "reason": "逐段核对公开原件，保留现场验收缺口", "idempotency_key": "checked"})
        projects = path + "/delivery-projects"
        project = post("delivery", projects, {"title": "隔离交付交接", "delivery_owner_id": lead, "idempotency_key": "project"})
        dp = projects + "/" + project["id"]
        item = post("sales", dp + "/handoffs", {"title": "软硬件到货安装部署", "deliverable": clause,
            "owner_id": lead, "source": {"entry_id": entry["id"], "entry_revision": reviewed["revision"]}, "source_quote": clause,
            "milestone": "2026年12月31日前", "audience": "internal", "prerequisites": "第27、28项的第三方检测报告复印件待提供",
            "acceptance_criteria": "待客户提供合同验收办法、现场到货安装记录及独立验收凭证",
            "expected_revision": project["revision"], "idempotency_key": "handoff"})
        iid = item["data"]["items"][0]["id"]
        accepted = post("delivery", dp + f"/handoffs/{iid}/review", {"decision": "accept",
            "reason": "隔离角色接收原文条款及待补材料", "expected_revision": item["revision"], "idempotency_key": "receive"})
        assert accepted["data"]["items"][0]["status"] == "accepted"
        frozen = post("delivery", dp + "/freeze", {"purpose": "service", "reason": "冻结当前交接与未决材料",
            "expected_revision": accepted["revision"], "idempotency_key": "freeze"})
        snapshot = client.get(dp + "/snapshots/" + str(frozen["revision"]) + "?purpose=service", headers=headers["sales"])
        snapshot.raise_for_status()
        frozen_item = snapshot.json()["items"][0]
        assert frozen_item["source_quote"] == clause and frozen_item["due_at"] is None
        pending = snapshot.json()["acceptance"][iid]
        assert not pending["tests"] and not pending["receipts"] and not pending["active_confirmation"]
        packs = path + "/service-packs"
        pack = post("delivery", packs, {"purpose": "service", "delivery_id": project["id"], "delivery_revision": frozen["revision"],
            "rollback": "演练操作：退回原件复核", "open_issues": [{"title": "独立检测、合同和现场记录待补", "source_item_id": iid, "owner_id": lead}],
            "idempotency_key": "pack"})
        digests = set()
        for fmt in ("markdown", "docx"):
            export_url = packs + "/" + pack["id"] + f"/export?revision=1&document=acceptance&format={fmt}"
            res = client.get(export_url, headers=headers["delivery"])
            res.raise_for_status()
            if fmt == "docx":
                payload = fromstring(ZipFile(BytesIO(res.content)).read("word/document.xml"))
                rendered = "".join(payload.itertext())
            else:
                rendered = res.text
            assert clause in rendered and "客户签认待确认" in rendered and "未登记测试结果" in rendered
            digests.add(res.headers["X-Content-Digest"])
        assert len(digests) == 1
    engine.dispose()
    return {"checked_at": datetime.now(UTC).isoformat(), "scope": "disposable SQLite; authenticated team HTTP APIs; no field work",
            "source_documents": [{"url": case["url"], "sha256": case["source_sha256"], "selected_paragraphs": len(lines)}
                                 for case, _, lines in sources],
            "delivery_requirement": clause, "source_contains_deadline_hour": False, "due_at_instant": None,
            "tender_proof": "Technical items 27 and 28, third-party test report for GB/T 25000.51-2016",
            "source_revisions_pinned": len(notices), "source_spans_pinned": len(refs), "scoped_handoff_received": True,
            "service_snapshot_revision": frozen["revision"], "matching_acceptance_exports": ["markdown", "docx"],
            "field_tests_recorded": len(pending["tests"]), "customer_receipts": len(pending["receipts"]),
            "customer_confirmation": False, "contract_sla": None, "contract_calendar": None, "renewal_outcome": None,
            "synthetic_parts": ["isolated actors/account", "won precondition only", "knowledge review validity window",
                                "internal handoff and pending verification wording", "pack rollback instruction"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="af-official-delivery-") as folder:
        output = json.dumps(run(args.manifest, Path(folder)), ensure_ascii=False, indent=2) + "\n"
    if args.receipt:
        args.receipt.write_text(output, encoding="utf-8")
    print(output, end="")
