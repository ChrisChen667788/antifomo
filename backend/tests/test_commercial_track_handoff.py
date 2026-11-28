"""HTTP handoff of a synthetic notice or captured public detail to an isolated commercial team."""

import json
import os
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from test_r5_commercial_journey import (
    team as team,  # noqa: PLC0414 -- shared pytest fixture
)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from r10_team_handoff import import_payload

SYNTHETIC = {
    "url": "https://public-tender.example/notices/203080",
    "title": "工业人工智能知识服务平台采购意向",
    "source_text": "采购人：测试中心\n项目编号：AF-57\n采购标的：工业人工智能知识服务平台\n采购预算：30万元。",
    "verified_detail": True,
}


def ok(response):
    assert response.is_success, response.text[:500]
    return response.json()


def register(team, hit):
    req, ids = team
    parsed = urlsplit(hit["url"])
    host = parsed.hostname
    # Synthetic registration authorizes only the sample's host in this fresh, disposable database.
    return ok(
        req(
            "admin",
            "POST",
            "/api/intelligence/sources",
            {
                "space_id": ids["space"],
                "name": "公开来源详情回放",
                "kind": "procurement",
                "entry_url": f"{parsed.scheme}://{host}/",
                "approved_domains": [host],
                "authorization_ref": "isolated acceptance replay of recorded detail",
                "collection_method": "authorized_import",
                "status": "active",
                "idempotency_key": "sample-source",
            },
        )
    )


def post(req, source, hit):
    return req(
        "editor",
        "POST",
        f"/api/intelligence/sources/{source['id']}/imports",
        import_payload(hit, source),
    )


def test_verified_team_handoff(team):
    req, ids = team
    sample_path = os.getenv("R10_REPLAY_SAMPLE")
    hit = SYNTHETIC
    if sample_path:
        sample = json.loads(Path(sample_path).read_text())
        accepted = [
            r
            for r in sample["hits"]
            if r.get("verified_detail") is True
            and isinstance(r.get("source_text"), str)
            and r["source_text"].strip()
            and (
                not os.getenv("R10_REPLAY_URL")
                or r["url"] == os.environ["R10_REPLAY_URL"]
            )
        ]
        assert accepted, "No verified original detail available for replay"
        hit = accepted[0]
    source = register(team, hit)
    space = ids["space"]
    inbox = f"/api/commercial/signal-inbox?space_id={space}"
    opportunities = f"/api/commercial/opportunities?space_id={space}"
    assert ok(req("editor", "GET", inbox))["items"] == []
    assert ok(req("editor", "GET", opportunities)) == []
    first = post(req, source, hit)
    a = ok(first)
    second = post(req, source, hit)
    b = ok(second)
    s = a["signals"][0]
    assert a["captured"] == 1 and b["captured"] == 0
    assert all(
        s[k] == b["signals"][0][k]
        for k in ("id", "revision_id", "source_id", "version")
    )
    assert s["url"] == hit["url"] and s["title"] == hit["title"] and s["spans"]
    assert s["source_id"] == source["id"]
    read = req("editor", "GET", inbox)
    rows = ok(read)["items"]
    assert (
        len(rows) == 1
        and rows[0]["signal_id"] == s["id"]
        and rows[0]["revision_id"] == s["revision_id"]
    )
    assert rows[0]["status"] == "new" and rows[0]["opportunity_id"] is None
    outsider = req("external", "GET", inbox)
    evidence_denied = req(
        "external", "GET", "/api/intelligence/evidence/" + s["revision_id"]
    )
    assert outsider.status_code == 403 and evidence_denied.status_code == 403
    assert ok(req("editor", "GET", opportunities)) == []
    receipt = {
        "environment": "disposable team-mode HTTP test with real bearer logins and migrated SQLite",
        "input": "recorded public source detail"
        if sample_path
        else "synthetic fixture",
        "verified_at": datetime.now(UTC).isoformat(),
        "source_url": s["url"],
        "title": s["title"],
        "captured_text_sha256": sha256(hit["source_text"].encode()).hexdigest(),
        "signal_id": s["id"],
        "revision_id": s["revision_id"],
        "registered_source_id": source["id"],
        "first_import": {"http": first.status_code, "captured": a["captured"]},
        "same_input_replay": {
            "http": second.status_code,
            "captured": b["captured"],
            "same_signal_and_revision": True,
        },
        "team_inbox": {
            "http": read.status_code,
            "items": len(rows),
            "status": rows[0]["status"],
        },
        "other_space_inbox_http": outsider.status_code,
        "other_space_evidence_http": evidence_denied.status_code,
        "formal_opportunities_before": 0,
        "formal_opportunities_after": 0,
    }
    filename = os.getenv("R10_REPLAY_RECEIPT")
    if filename:
        path = Path(filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")


def test_changed_source_text_creates_new_evidence_revision_unchanged_replay_is_stable(
    team,
):
    req, ids = team
    source = register(team, SYNTHETIC)
    original = ok(post(req, source, SYNTHETIC))["signals"][0]
    change = {
        **SYNTHETIC,
        "source_text": SYNTHETIC["source_text"].replace("30万元", "50万元"),
    }
    corrected = ok(post(req, source, change))["signals"][0]
    assert (
        corrected["id"] == original["id"]
        and corrected["version"] == original["version"] + 1
    )
    assert corrected["revision_id"] != original["revision_id"]
    older_replay = ok(post(req, source, SYNTHETIC))
    assert (
        older_replay["signals"][0]["revision_id"] == original["revision_id"]
        and older_replay["captured"] == 0
    )
    inbox = ok(
        req("admin", "GET", "/api/commercial/signal-inbox?space_id=" + ids["space"])
    )["items"]
    assert [r["revision_id"] for r in inbox] == [corrected["revision_id"]]


@pytest.mark.parametrize(
    "patch",
    [
        {"verified_detail": False},
        {"verified_detail": 1},
        {"source_text": ""},
        {"source_text": None},
        {"url": "https://other.example/bid/1"},
    ],
)
def test_rejects_search_snippet_or_unregistered_domain(patch):
    source = {
        "status": "active",
        "config": {
            "approved_domains": ["public-tender.example"],
            "collection_method": "authorized_import",
            "authorization_ref": "fixture",
        },
    }
    with pytest.raises(ValueError):
        import_payload({**SYNTHETIC, **patch, "snippet": "搜索结果中的简介"}, source)
