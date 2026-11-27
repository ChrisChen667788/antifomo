"""Replay the frozen CCGP original and correction against a disposable bid matrix via the real HTTP routers."""
import argparse
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import secrets
import tempfile
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from r5_material_replay import ROOT, auth, bootstrap_identity, get_db, intelligence, parse_site_page, upgrade
from app.api.commercial_bid import router as bids
from app.api.commercial_business import router as business
from app.services.commercial_notice_fields import notice_deadlines


def run(manifest, db_url):
    frozen = json.loads((ROOT / "docs/r5/2.20-official-text-results.json").read_text())["corpus"]
    labels = {case["slug"]: case for case in frozen}
    files = {row["url"]: row["html"] for row in json.loads(manifest.read_text()) if "html" in row}
    upgrade(db_url, "20261118_0048")
    engine = create_engine(db_url)
    password = secrets.token_urlsafe(24)
    with Session(engine) as db:
        reviewer, space = bootstrap_identity(db, username="reviewer", password=password, name="演练复核", space_name="隔离项目")
        writer, _ = bootstrap_identity(db, username="writer", password=password, name="演练撰写", role="editor", space_id=space.id)
        space_id, reviewer_id, writer_id = str(space.id), str(reviewer.id), str(writer.id)

    def session():
        with Session(engine) as db:
            yield db

    app = FastAPI()
    for router in (auth, intelligence, business, bids):
        app.include_router(router)
    app.dependency_overrides[get_db] = session
    with TestClient(app) as client:
        def post(path, values):
            response = client.post(path, json=values)
            response.raise_for_status()
            return response.json()

        token = post("/api/commercial/auth/login", {"username": "reviewer", "password": password})["access_token"]
        client.headers["Authorization"] = "Bearer " + token
        src_path = "/api/intelligence/sources"
        source = post(src_path, {"space_id": space_id, "entry_url": labels["archive-original"]["url"],
            "name": "隔离采购更正", "kind": "procurement", "status": "active", "approved_domains": ["www.ccgp.gov.cn"],
            "collection_method": "authorized_import", "authorization_ref": "local frozen public copy", "idempotency_key": "source"})
        notices = []
        for slug in ("archive-original", "archive-correction"):
            record = labels[slug]
            raw = Path(files[record["url"]]).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == record["source_sha256"]
            doc = parse_site_page(raw.decode(), record["url"], "ccgp", expected="detail")["document"]
            signal = post(f"{src_path}/{source['id']}/imports", {"title": doc["title"], "url": record["url"],
                "body": doc["body"], "authorization_ref": "local frozen public copy", "idempotency_key": slug})["signals"][0]
            notices.append(signal)
        original, correction = notices
        for key in ("project_number", "buyer"):
            assert original["facts"][key]["value"] == correction["facts"][key]["value"]
        assert original["facts"]["package_number"]["value"] == "01"
        assert any("共计1个包" in row["text"] for row in original["spans"])
        account = post("/api/commercial/accounts", {"space_id": space_id, "name": "隔离账户",
            "signal_ids": [original["id"]], "idempotency_key": "account"})
        opportunity = post("/api/commercial/opportunities", {"space_id": space_id, "account_id": account["id"],
            "signal_id": original["id"], "title": "原件更正复核演练", "owner_id": writer_id, "next_action": "复核更正",
            "reason": "冻结原件回放", "idempotency_key": "opportunity"})
        base = "/api/commercial/opportunities/" + opportunity["id"] + "/bids"
        matrix = post(base, {"package_key": "01", "title": "01 包", "idempotency_key": "single-package"})
        path = base + "/" + matrix["id"]

        def cite(signal, quote):
            span = next(row for row in signal["spans"] if quote in row["text"])
            return {"signal_id": signal["id"], "revision_id": signal["revision_id"], "span_id": span["id"], "quote": quote}

        rows = {}
        for kind, key, quote in (
            ("submission", "submission", "提交投标文件截止时间："), ("opening", "opening", "开标时间："),
            ("none", "technical", "简要技术要求：详见第五章货物需求一览表及技术规格。"),
            ("none", "delivery", "交货期：在2026年12月31日前完成软硬件产品到货安装部署工作。"),
        ):
            matrix = post(path + "/requirements", {"label": key, "category": "document", "quote": quote,
                "evidence": cite(original, quote), "deadline_kind": kind, "owner_id": writer_id,
                "reviewer_id": reviewer_id, "idempotency_key": key, "expected_revision": matrix["revision"]})
            rows[key] = next(row["id"] for row in matrix["data"]["rows"] if row["label"] == key)
        replacement = "2026-11-13T09:30:00+08:00"
        for kind, key, quote in (
            ("submission", "submission", "投标截止时间：2026年11月13日09时30分（北京时间）"),
            ("opening", "opening", "开标时间：2026年11月13日09时30分（北京时间）"),
            ("requirements", "technical", "国家认可的第三方检测机构的测试报告复印件"),
        ):
            command = {"kind": kind, "affected_row_ids": [rows[key]], "raw_text": quote, "evidence": cite(correction, quote),
                "reason": "按原公告唯一标包逐条核查", "idempotency_key": "apply-" + key, "expected_revision": matrix["revision"]}
            if kind != "requirements":
                command["at"] = replacement
            matrix = post(path + "/corrections", command)
            retry = post(path + "/corrections", command)
            assert retry["revision"] == matrix["revision"]
        assertions = {row["label"]: row["status"] for row in matrix["data"]["rows"]}
        assert assertions == {"submission": "needs_review", "opening": "needs_review", "technical": "needs_review", "delivery": "open"}
        original_dates = notice_deadlines(original)
        baseline = {kind: original_dates[kind]["at"].astimezone(ZoneInfo("Asia/Shanghai")).isoformat()
                    for kind in ("submission", "opening")}
        assert set(baseline.values()) == {"2026-11-06T09:30:00+08:00"}
        response = client.get(base + "/calendar")
        response.raise_for_status()
        calendar = response.json()["packages"][0]
        updated = {kind: calendar["deadlines"][kind]["at"] for kind in baseline}
        assert set(updated.values()) == {replacement}
        assert len(calendar["reminders"]) == 3 and len(matrix["data"]["reminders"]) == 6
    engine.dispose()
    return {"checked_at": datetime.now(UTC).isoformat(), "scope": "Two frozen official notices, disposable SQLite and authenticated HTTP",
            "original": labels["archive-original"]["url"], "correction": labels["archive-correction"]["url"],
            "sha256_verified": 2, "project_number": original["facts"]["project_number"]["value"], "package": "01",
            "package_basis": "Single package stated in the original; operator selected it in the exercise",
            "first_notice_date": correction["facts"]["first_notice_date"]["value"], "correction_date": correction["facts"]["correction_date"]["value"],
            "before_beijing_time": baseline, "after_beijing_time": updated, "requirement_status": assertions,
            "unique_corrections": len(matrix["data"]["corrections"]), "in_app_role_reminders": len(matrix["data"]["reminders"]),
            "reviewer_calendar_reminders": len(calendar["reminders"]), "production_notifications": 0,
            "retry_preserved_revisions": True, "human_signoff": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="af-bid-correction-") as folder:
        result = run(args.manifest, f"sqlite:///{Path(folder) / 'bids.sqlite'}")
    output = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    print(output, end="")
    if args.receipt:
        args.receipt.write_text(output, encoding="utf-8")
