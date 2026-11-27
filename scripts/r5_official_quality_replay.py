"""Re-read SHA-pinned, approved local public documents in an isolated team API.

Packets contain full official text. Questions and ranked candidates reach the retriever;
answer labels are used only afterwards. Nothing is fetched from the Internet.
"""

import argparse
import hashlib
import json
import re
import secrets
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pypdf import PdfReader
from r5_material_replay import (
    ROOT,
    auth,
    bootstrap_identity,
    get_db,
    intelligence,
    parse_site_page,
    upgrade,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

LABELS = ROOT / "backend/tests/fixtures/commercial_procurement"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())


def old_ranked(question, evidence):
    """Frozen previous deployed lexical-v2 protocol, for like-for-like replay."""

    def tokens(text):
        text = text.casefold()
        return set(re.findall(r"[a-z0-9]+", text)) | {
            word[i : i + 2]
            for word in re.findall(r"[\u4e00-\u9fff]+", text)
            for i in range(max(1, len(word) - 1))
        }

    query = tokens(question)
    candidates = []
    for span in evidence["spans"]:
        for m in re.finditer(r"[^\n。；;！？!?]+", span["text"]):
            text = m[0].strip()
            if not text:
                continue
            start = span["char_start"] + m.start() + len(m[0]) - len(m[0].lstrip())
            candidates.append(
                {"text": text, "start": start, "revision": span["revision_id"], "span_id": span["id"]}
            )
    history = re.compile(r"历史|原计划|已作废|已废止|旧版|原定")
    candidates = [r for r in candidates if history.search(question) or not history.search(r["text"])]
    ranked = sorted(candidates, key=lambda r: -len(query & tokens(r["text"])))
    sufficient = 2 if len(query) >= 4 else 1
    found = [r for r in ranked if len(query & tokens(r["text"])) >= sufficient][:2]
    return {
        "references": [
            {**r, "text": r["text"][:350], "end": r["start"] + len(r["text"][:350])} for r in found
        ]
    }


def source_location(body, fragment, pages, job):
    offsets = [i for i, c in enumerate(body) for _ in norm(c)]
    normalized = norm(body)
    matches = [
        (offsets[m.start()], offsets[m.end() - 1] + 1)
        for m in re.finditer(re.escape(norm(fragment)), normalized)
    ]
    if pages and "page" in job:
        start = sum(len(text) + 1 for number, text in pages if number < job["page"])
        end = sum(len(text) + 1 for number, text in pages if number <= job.get("end_page", job["page"]))
        matches = [(left, right) for left, right in matches if start <= left and right <= end]
    else:
        start, end = 0, len(body)
    assert matches, (job["id"], "Gold label outside pinned public text or page")
    anchor = job.get("anchor") or job.get("context")
    center = body.find(anchor, start, end) if anchor else -1
    first, last = min(matches, key=lambda m: abs(m[0] - center)) if center >= 0 else matches[0]
    line = body.count("\n", 0, first) + 1
    matched = []
    offset = 0
    for page, text in pages:
        if offset < last and first < offset + len(text):
            matched.append(page)
        offset += len(text) + 1
    return {"start": first, "end": last, "line": line, "pages": matched}


def documents(manifest, panel):
    mapping = json.loads(manifest.read_text())
    originals = {x["url"]: Path(x["html"]) for x in mapping if "html" in x}
    originals.update({f["url"]: Path(f["path"]) for x in mapping for f in x.get("files", [])})
    fields = {x["slug"]: x for x in json.loads((LABELS / "official-field-labels.json").read_text())}
    for spec in json.loads((LABELS / "official-role-questions.json").read_text()):
        if panel not in ("all", spec["pane"]):
            continue
        known = fields[spec.get("source_key", spec["slug"])]
        source = originals[known["url"]]
        assert sha(source.read_bytes()) == spec["sha256"], "Source bytes changed; relabel before comparing"
        pages = []
        if spec.get("pages"):
            pdf = PdfReader(source)
            pages = [(n, pdf.pages[n - 1].extract_text()) for n in spec["pages"]]
            body = "\n".join(x[1] for x in pages)
        else:
            body = parse_site_page(source.read_text(), known["url"], "ccgp", expected="detail")["document"][
                "body"
            ]
        yield spec, known, body, pages


def score(answer, job, expected, body, evidence, pages, gold):
    refs = answer["references"]
    spans = {s["id"]: s for s in evidence["spans"]}
    valid = all(
        r["span_id"] in spans
        and spans[r["span_id"]]["char_start"] <= r["start"]
        and r["end"] <= spans[r["span_id"]]["char_end"]
        and evidence["raw_text"][r["start"] : r["end"]] == r["text"]
        and r["revision"] == evidence["revision_id"]
        for r in refs
    )
    assert valid, "Candidate citation text or revision does not match its source"
    if job.get("absent"):
        assert all(norm(a) not in norm(body) for a in job["absent"]), "Negative control must be relabelled"
        outcome = "unsupported_answer" if refs else "correct_abstention"
    else:
        # Verify each manual label against the full source. Whitespace and PDF line wrapping vary.
        for a in expected:
            assert norm(a) in norm(body), (job["id"], "Expected label absent from source", a)
        joined = norm("".join(r["text"] for r in refs))
        wrong_version = False
        for r in refs:
            passage = norm(r["text"])
            for old in job.get("superseded", []):
                if norm(old) in passage:
                    before, sep, after = passage.partition("更正为")
                    explicit = sep and norm(old) in before and all(norm(e) in after for e in expected)
                    wrong_version = wrong_version or not explicit
        found = all(norm(e) in joined for e in expected)
        anchored = not job.get("context") or any(
            norm(job["context"]) in norm(r["text"]) and all(norm(e) in norm(r["text"]) for e in expected)
            for r in refs
        )
        if job.get("anchor") and job.get("page"):
            anchored = anchored and all(
                any(r["start"] <= g["start"] < r["end"] for r in refs)
                and any(r["start"] < g["end"] <= r["end"] for r in refs)
                for g in gold
            )
        if wrong_version:
            outcome = "superseded_or_ambiguous"
        elif found and anchored:
            outcome = "grounded_answer"
        elif not refs:
            outcome = "missed_answer"
        else:
            outcome = "incomplete_citation"
    locations = []
    for r in refs:
        page = None
        offset = 0
        for number, text in pages:
            if offset <= r["start"] < offset + len(text):
                page = number
                break
            offset += len(text) + 1
        locations.append(
            {"start": r["start"], "end": r["end"], "page": page, "text_sha256": sha(r["text"].encode())}
        )
    result = {"outcome": outcome, "references": locations}
    hint = answer.get("review_hint")
    if hint:
        result["review_hint"] = hint
    return result


def run(folder, manifest, panel):
    from app.services import commercial_quality as quality

    url = f"sqlite:///{folder / 'official.sqlite'}"
    upgrade(url, "20261118_0048")
    engine = create_engine(url)
    factory = sessionmaker(engine)
    password = secrets.token_urlsafe(24)
    with factory() as db:
        _, space = bootstrap_identity(
            db, username="reader", password=password, name="公开材料离线读回", space_name="隔离评测"
        )
        sid = str(space.id)
    app = FastAPI()
    app.include_router(auth)
    app.include_router(intelligence)

    def session():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = session
    rows = []
    corpus = []
    with TestClient(app) as client:

        def post(path, payload):
            res = client.post(path, json=payload)
            res.raise_for_status()
            return res.json()

        client.headers["Authorization"] = (
            "Bearer "
            + post("/api/commercial/auth/login", {"username": "reader", "password": password})["access_token"]
        )
        for spec, known, body, pages in documents(manifest, panel):
            address = known["url"]
            src = post(
                "/api/intelligence/sources",
                {
                    "space_id": sid,
                    "name": spec["slug"],
                    "kind": known["kind"],
                    "entry_url": address,
                    "approved_domains": [urlsplit(address).hostname],
                    "authorization_ref": "existing approved offline official archive",
                    "collection_method": "authorized_import",
                    "audience": "owner",
                    "status": "active",
                    "idempotency_key": spec["slug"],
                },
            )
            signal = post(
                "/api/intelligence/sources/" + src["id"] + "/imports",
                {
                    "url": address,
                    "title": spec["slug"],
                    "body": body,
                    "authorization_ref": "existing approved archive",
                    "idempotency_key": "one",
                },
            )["signals"][0]
            response = client.get("/api/intelligence/evidence/" + signal["revision_id"])
            response.raise_for_status()
            evidence = response.json()
            assert body == evidence["raw_text"]
            candidates = quality.candidates(evidence)
            corpus.append(
                {
                    "slug": spec["slug"],
                    "panel": spec["pane"],
                    "kind": known["kind"],
                    "url": address,
                    "source_sha256": spec["sha256"],
                    "body_sha256": sha(body.encode()),
                    "text_characters": len(body),
                    "pages": spec.get("pages", []),
                    "spans": len(evidence["spans"]),
                }
            )
            for job in spec["tasks"]:
                expected = [known["expected"][job["field"]]] if "field" in job else job.get("required", [])
                methods = {}
                gold = [source_location(body, v, pages, job) for v in expected]
                for key in ("source_order", "lexical_v2", "ranked"):
                    output = (
                        old_ranked(job["question"], evidence)
                        if key == "lexical_v2"
                        else quality.evaluate(job["question"], key, candidates, 2)[0]
                    )
                    methods[key] = score(output, job, expected, body, evidence, pages, gold)
                rows.append(
                    {
                        "id": job["id"],
                        "source": spec["slug"],
                        "panel": spec["pane"],
                        "role": job["role"],
                        "question": job["question"],
                        "answerable": not bool(job.get("absent")),
                        "label_source": "existing_field:" + job["field"]
                        if "field" in job
                        else "document_scope_negative"
                        if job.get("absent")
                        else "literal_clause_review",
                        "gold_locations": gold,
                        "negative_scope": job.get("scope"),
                        "methods": methods,
                    }
                )
    engine.dispose()
    totals = {}
    for part in ("all", "calibration", "independent", "confirmation"):
        subset = [r for r in rows if part == "all" or r["panel"] == part]
        if not subset:
            continue
        totals[part] = {
            method: dict(Counter(r["methods"][method]["outcome"] for r in subset))
            for method in ("source_order", "lexical_v2", "ranked")
        }
    return {
        "status": "evaluated",
        "mix": "real public text, protocol-authored questions; no live participants or model calls",
        "reference_limit": 2,
        "corpus": corpus,
        "summary": totals,
        "rows": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument(
        "--panel", choices=["calibration", "independent", "confirmation", "all"], default="all"
    )
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="af-official-quality-") as tmp:
        result = run(Path(tmp), args.manifest, args.panel)
    args.receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result["summary"], ensure_ascii=False))
