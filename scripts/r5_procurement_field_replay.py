"""Score extracted facts and span provenance on authenticated persisted signal reads.

The default corpus is the versioned 8 procurement + 7 policy fixtures. Optional
--manifest is the local 2.13 file list, which enables the separate official set.
External pages and private files are never uploaded. Labels are not sent to the
server. The denominator includes all prelabelled answerable facts; all additional
supported claims on the selected fields are counted as wrong when not labelled.
"""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import secrets
import tempfile
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from r5_material_replay import ROOT, auth, get_db, intelligence, bootstrap_identity, upgrade, parse_site_page

GOLD = ROOT / "backend/tests/fixtures/commercial_intelligence/gold_cases.json"
LABELS = ROOT / "backend/tests/fixtures/commercial_procurement/official-field-labels.json"


def cases(manifest):
    for row in json.loads(GOLD.read_text()):
        if row["category"] not in ("procurement", "policy"):
            continue
        expect = dict(row["expected_facts"])
        avoid = {}
        if row["category"] == "procurement":
            ordinal = int(row["id"].rsplit("-", 1)[1]) - 1
            ids = [
                "91310000000000020X",
                "913100000000000211",
                "913100000000000224",
                "913100000000000237",
                "91310000000000024A",
                "91310000000000025D",
                "91310000000000026G",
                "91310000000000027K",
            ]
            expect["buyer_identifier"] = ids[ordinal]
            if row["expected_budget_status"] == "supported":
                expect["budget"] = "人民币100万元"
            else:
                avoid["budget"] = row["expected_budget_status"]
        elif row["expected_effective_status"] == "supported":
            expect["effective_date"] = "2026-12-01"
        else:
            avoid["effective_date"] = "unknown"
        yield (
            "synthetic",
            row["id"],
            row["kind"],
            row["body"],
            expect,
            avoid,
            "https://fixture.example/" + row["id"],
        )
    if not manifest:
        return
    manifest = json.loads(manifest.read_text())
    originals = {row["url"]: row["html"] for row in manifest if "html" in row}
    files = {f["url"]: f["path"] for row in manifest for f in row.get("files", [])}
    from pypdf import PdfReader

    for case in json.loads(LABELS.read_text()):
        url = case["url"]
        if "page" in case:
            body = PdfReader(files[url]).pages[case["page"] - 1].extract_text()
        else:
            body = parse_site_page(Path(originals[url]).read_text(), url, "ccgp", expected="detail")["document"][
                "body"
            ]
        yield "official", case["slug"], case["kind"], body, case["expected"], {}, url


def evaluate(folder, manifest):
    url = f"sqlite:///{folder / 'measure.sqlite'}"
    upgrade(url, "20261118_0047")
    engine = create_engine(url)
    factory = sessionmaker(engine)
    pwd = secrets.token_urlsafe(24)
    with factory() as db:
        _, space = bootstrap_identity(
            db, username="field-readback", password=pwd, name="验收账号", space_name="独立样本"
        )
        space_id = str(space.id)
    app = FastAPI()
    app.include_router(auth)
    app.include_router(intelligence)

    def session():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = session
    sources = {}
    stats = {}
    failures = []
    with TestClient(app) as client:

        def post(address, payload):
            resp = client.post(address, json=payload)
            resp.raise_for_status()
            return resp.json()

        client.headers["Authorization"] = (
            "Bearer "
            + post("/api/commercial/auth/login", {"username": "field-readback", "password": pwd})["access_token"]
        )
        for corpus, slug, kind, body, expected, absent, address in cases(manifest):
            bucket = stats.setdefault(f"{corpus}_{kind}", Counter())
            bucket["documents"] += 1
            bucket["answerable_fields"] += len(expected)
            host = urlsplit(address).hostname
            key = (host, kind)
            if key not in sources:
                src = post(
                    "/api/intelligence/sources",
                    {
                        "idempotency_key": "source-" + str(len(sources)),
                        "name": kind,
                        "kind": kind,
                        "entry_url": address,
                        "space_id": space_id,
                        "approved_domains": [host],
                        "status": "active",
                        "collection_method": "authorized_import",
                        "authorization_ref": "isolated authorized regression",
                    },
                )
                sources[key] = src["id"]
            signal = post(
                f"/api/intelligence/sources/{sources[key]}/imports",
                {
                    "idempotency_key": slug,
                    "url": address,
                    "title": slug,
                    "body": body,
                    "authorization_ref": "selected corpus",
                },
            )["signals"][0]
            res = client.get("/api/intelligence/signals/" + signal["id"])
            res.raise_for_status()
            row = res.json()
            spans = {s["id"]: s["text"] for s in row["spans"]}
            for field, fact in row["facts"].items():
                if fact["status"] != "supported":
                    if field in expected:
                        failures.append([slug, field, "missing"])
                    if field in absent:
                        bucket["negative_controls"] += 1
                        if fact["status"] != absent[field]:
                            failures.append([slug, field, "wrong absence state"])
                    continue
                value = fact["value"]
                gold = expected.get(field)
                matches = (
                    hashlib.sha256(value.encode()).hexdigest() == gold["sha256"]
                    if isinstance(gold, dict)
                    else value == gold
                )
                bound = bool(fact["span_ids"]) and all(ref in spans for ref in fact["span_ids"])
                bucket["certain_assertions"] += 1
                if matches and bound:
                    bucket["correct_grounded_fields"] += 1
                else:
                    bucket["wrong_certain_assertions"] += 1
                    failures.append([slug, field, "incorrect" if not matches else "no cited span"])
    engine.dispose()
    total = sum(stats.values(), Counter())
    for scores in [*stats.values(), total]:
        for key in ("wrong_certain_assertions", "negative_controls"):
            scores.setdefault(key, 0)
    return {
        "milestone": "2.17",
        "scope": "persisted HTTP signal facts, R3 frozen corpus plus separately labelled official document fields",
        "per_group": stats,
        "total": dict(total),
        "coverage_fraction": total["correct_grounded_fields"] / total["answerable_fields"],
        "passes_target": total["wrong_certain_assertions"] == 0
        and total["correct_grounded_fields"] / total["answerable_fields"] >= 0.95,
        "failures": failures,
        "labels": "official-field-labels.json and commercial_intelligence/gold_cases.json",
        "business_signoff": False,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--receipt", type=Path)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="af-fields-") as tmp:
        result = evaluate(Path(tmp), args.manifest)
    out = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.receipt:
        args.receipt.write_text(out)
    print(out, end="")
