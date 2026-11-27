"""Replay an operator-selected local manifest into a temporary 2.13 team database.

Supply a private JSON array on disk, each entry with kind, logical URL and a label,
optional public HTML input (html, parser), plus files [{path, url, page}]. Repeated
files with one URL exercise replacements. The HTTP API receives the real file
bytes. HTTP clients remain in-process; no inference, network or desktop calls.
Only counts, generic format, versions and successful assertions enter the receipt.
"""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.update(DATABASE_URL="sqlite://", WECHAT_AGENT_AUTO_START="false", RESEARCH_JOB_WORKER_ENABLED="false")
from app.api.commercial_auth import router as auth
from app.api.commercial_intelligence import router as intelligence
from app.db.session import get_db
from app.services.commercial_identity import bootstrap_identity
from app.services.commercial_source_parsers import parse_site_page
from r5_migration_rehearsal import upgrade


def exercise(folder, cases):
    url = f"sqlite:///{folder / 'materials.sqlite'}"
    upgrade(url, "20261118_0047")
    engine = create_engine(url)
    factory = sessionmaker(engine)
    password = secrets.token_urlsafe(24)
    with Session(engine) as db:
        _, space = bootstrap_identity(
            db, username="material-replay", password=password, name="材料验收", space_name="临时材料验收"
        )
        space_id = str(space.id)
    app = FastAPI()
    app.include_router(auth)
    app.include_router(intelligence)

    def session():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = session
    results = []
    with TestClient(app) as client:

        def post(path, body):
            response = client.post(path, json=body)
            if response.is_error:
                raise RuntimeError(f"Replay endpoint failed {path.split('/')[-1]}: HTTP {response.status_code}")
            return response.json()

        creds = post("/api/commercial/auth/login", {"username": "material-replay", "password": password})
        client.headers["Authorization"] = "Bearer " + creds["access_token"]
        for index, case in enumerate(cases):
            files = case.get("files", [])
            host = urlsplit(case["url"]).hostname
            domains = sorted({host, *(urlsplit(f["url"]).hostname for f in files)})
            source = post(
                "/api/intelligence/sources",
                {
                    "space_id": space_id,
                    "name": f"Selected source {index + 1}",
                    "kind": case["kind"],
                    "entry_url": case["url"],
                    "approved_domains": domains,
                    "idempotency_key": "source-" + str(index),
                    "readable_scope": "body_and_attachments",
                    "authorization_ref": "local operator permission, this rehearsal",
                    "collection_method": "authorized_import",
                    "audience": "owner",
                    "status": "active",
                },
            )
            title = "本机授权材料"
            body = "附件为本次本机授权导入的原始资料。正文和版本差异以附件修订和逐段回查为准。"
            html = case.get("html")
            if html:
                document = parse_site_page(Path(html).read_text(), case["url"], case["parser"], expected="detail")[
                    "document"
                ]
                title, body = document["title"], document["body"]
                assert all(marker in body for marker in case["expected_markers"])
            signal = post(
                f"/api/intelligence/sources/{source['id']}/imports",
                {
                    "url": case["url"],
                    "title": title,
                    "body": body,
                    "authorization_ref": "isolated local read",
                    "idempotency_key": "document-" + str(index),
                },
            )["signals"][0]
            summary = {
                "kind": case["kind"],
                "origin": "public_html" if html else "local_file",
                "body_roundtrip": False,
                "files": [],
            }
            if html:
                evidence = client.get(f"/api/intelligence/evidence/{signal['revision_id']}")
                evidence.raise_for_status()
                assert evidence.json()["raw_text"] == body
                summary["body_roundtrip"] = True
            ledger = []
            previous = {}
            for spec in files:
                file = Path(spec["path"])
                raw = file.read_bytes()
                address = spec["url"]
                prev = previous.get(address)
                keys = {
                    "revision_id": signal["revision_id"],
                    "url": address,
                    "filename": "material" + file.suffix,
                    "content_base64": base64.b64encode(raw).decode(),
                    "expected_version": prev["version"] if prev else 0,
                }
                if spec.get("page") is not None:
                    keys["page_no"] = spec["page"]
                route = f"/api/intelligence/signals/{signal['id']}/attachments"
                result = post(route, keys)
                assert result["sha256"] == hashlib.sha256(raw).hexdigest()
                assert result["parse_status"] == "parsed" and result["text"].strip()
                if prev:
                    assert result["previous_id"] == prev["id"] and result["sha256"] != prev["sha256"]
                assert post(route, keys)["id"] == result["id"]
                ledger.append((result["id"], raw))
                previous[address] = result
                summary["files"].append(
                    {
                        "format": file.suffix,
                        "version": result["version"],
                        "locator": result["locator"],
                        "parsed": True,
                        "bytes_verified_after_reload": True,
                    }
                )
            for item_id, original in ledger:
                stored = client.get(f"/api/intelligence/attachments/{item_id}")
                stored.raise_for_status()
                assert base64.b64decode(stored.json()["content_base64"], validate=True) == original
            results.append(summary)
    engine.dispose()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    cases = json.loads(args.manifest.read_text())
    with tempfile.TemporaryDirectory(prefix="af-materials-") as temp:
        result = exercise(Path(temp), cases)
    receipt = {
        "milestone": "2.13",
        "scope": "ephemeral local HTTP API with a synthetic bearer identity and operator-selected real documents",
        "records": result,
        "published_source_urls": [r["url"] for r in cases if r.get("html")],
        "source_mode": "authorized file/manual notice imports only; live scheduled crawls not exercised",
        "participant_signoff": False,
    }
    print(len(result), "source records verified,", sum(len(s["files"]) for s in result), "attachment versions")
    if args.receipt:
        args.receipt.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
