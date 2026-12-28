"""Authenticated, disposable sales-project trial of keyword, static vectors and reviewed experience.

No inputs, external providers, production stores or credentials. Run with the repository's test environment.
"""

import json
import os
import sys
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import UUID, uuid4

if __name__ == "__main__":
    os.environ.update(
        DATABASE_URL="sqlite://",
        COMMERCIAL_TEAM_MODE="false",
        LLM_PROVIDER="mock",
        STRATEGY_LLM_PROVIDER="mock",
        WECHAT_AGENT_AUTO_START="false",
        WECHAT_URL_SEARCH_ENABLED="false",
        RESEARCH_JOB_WORKER_ENABLED="false",
        PENDING_ITEM_RECOVERY_ENABLED="false",
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false",
        AF_TEST_CLONE_SCHEMA="0",
    )
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(Path(__file__).resolve().parent),
    str(ROOT / "backend"),
    str(ROOT / "backend/tests"),
]

import model_package as packages
import pytest
from app.review import find
from app.services import commercial_business as business
from app.services import commercial_v4_methods as methods
from app.services import commercial_v4_retrieval as retrieval
from app.services import commercial_wave_coach as coach
from app.services import commercial_wave_evidence as evidence
from app.services.commercial_identity import principal_from_request
from fastapi import HTTPException
from sqlalchemy.orm import Session
from test_commercial_r7_radar import capture, ok
from test_commercial_v3_volumes import Reader
from test_r5_commercial_journey import migrated_team
from test_r21_lessons import observe, submit
from test_r21_promises import office

PAGES = (
    "Project finance approver signs the authorization matrix.",
    "Project sponsor owns the spending ceiling.",
    "Invoice dates follow project acceptance.",
    "Project renewal requires active support.",
    "The project delivery deadline falls in June.",
    "Project supplier qualifications need a certificate.",
    "Technical exceptions require evidence.",
    "Security controls apply to backups.",
    "Onsite training is mandatory.",
    "Pricing excludes changes to scope.",
    "The audit committee approves suspensions.",
    "Usage reports are due every month.",
)
# This miniature vocabulary is hand-authored, not an independently trained encoder.
VOCABULARY = (
    ("invoice", "发票", "billing"),
    ("acceptance", "验收"),
    ("renewal", "续约"),
    ("deadline", "schedule", "工期"),
    ("support", "maintenance"),
    ("certificate", "licence"),
    ("training", "coaching"),
    ("pricing", "cost"),
    ("evidence", "proof"),
    ("finance", "funding"),
    ("sponsor", "sponsorship"),
    ("security", "protection"),
)
# Labels are separate from the method, cue builder and vector vocabulary.
HOLDOUT = (
    ("authorization", (1,)),
    ("sponsor", (2,)),
    ("deadline", (5,)),
    ("usage", (12,)),
    ("发票", (3,)),
    ("验收", (3,)),
    ("续约", (4,)),
    ("coaching", (9,)),
    ("工期", (5,)),
    ("appropriation", (1, 2)),
    ("funding", (1, 2)),
    ("signatory", (1, 2)),
    ("budgeting", (1, 2)),
    ("scope", (10,)),
    ("backup", (8,)),
    ("renewal paperwork", (4,)),
    ("project", (1, 2, 3, 4, 5, 6)),
)
NEGATIVES = ("lunch", "parking", "seating", "restrictedannex")
LANES = (*find.CHANNELS, "fusion")


def ensure(test):
    if not test:
        raise ValueError("trial_invariant")


def vector_package(folder):
    vectors = {
        term: [int(i == j) for j in range(len(VOCABULARY))]
        for i, terms in enumerate(VOCABULARY)
        for term in terms
    }
    raw = json.dumps(
        {"dimension": len(VOCABULARY), "vectors": vectors}, ensure_ascii=False
    ).encode()
    path = folder / "fixture.json"
    path.write_bytes(raw)
    pin = sha256(raw).hexdigest()
    packages.health(raw, pin)
    return path, pin


@contextmanager
def sandbox(*, reviewer=False):
    """Reuse only native authenticated test fixtures, newly migrated per run."""
    ensure(__debug__)
    with (
        TemporaryDirectory(prefix="af-retrieval-") as directory,
        pytest.MonkeyPatch.context() as patch,
    ):
        root = Path(directory)
        path, pin = vector_package(root)
        patch.delenv("AF_DOCUMENT_BGE_DIR", raising=False)
        patch.setenv("AF_DOCUMENT_EMBEDDINGS", str(path))
        group = migrated_team("sqlite:///" + str(root / "r5.sqlite"), patch)
        team = next(group)
        project = office.__wrapped__(team, root)
        try:
            w = next(project)
            yield prepare(w, pin, reviewer=reviewer)
        finally:
            project.close()
            group.close()


def prepare(w, pin, *, reviewer=False):
    req = w["request"]
    ids = w["ids"]
    entry = submit(w, "admin", **observe(w))["entries"][0]["id"]
    submit(w, "manager", action="approve", expected_revision=1, entry=entry)

    def method(action, revision, actor, **body):
        return ok(
            req(
                actor,
                "POST",
                w["path"] + "/lessons/methods",
                {
                    "action": action,
                    "expected_revision": revision,
                    "entry": entry,
                    "idempotency_key": uuid4().hex,
                    **body,
                },
            )
        )

    method(
        "draft",
        0,
        "admin",
        condition="Before budgeting or appropriation",
        question="Confirm funding responsibility and the signatory",
        stop="Stop when authority remains unclear",
        handoff="Record sponsor and spending ceiling",
        verify="Identify finance approver and authorization matrix",
        stage="lead",
        region="CN",
        days=30,
        audience=[ids["admin"], ids["manager"]] if reviewer else [ids["admin"]],
    )
    notice = capture(
        w["req"],
        w["src"],
        "Evaluation notice",
        "second",
        "Training is required before launch.",
    )
    opp = ok(
        req(
            "editor",
            "POST",
            "/api/commercial/opportunities",
            {
                "space_id": ids["space"],
                "account_id": w["opp"]["account_id"],
                "signal_id": notice["id"],
                "title": "Independent synthetic target",
                "owner_id": ids["editor"],
                "next_action": "Assess scope",
                "reason": "Distinct invitation",
                "idempotency_key": "heldout-opp",
            },
        )
    )
    target = "/api/commercial/opportunities/" + opp["id"]
    reader = Reader(SimpleNamespace(req=req, url=target + "/bidroom", c={"ids": ids}))
    now = datetime.now(UTC)
    dates = {
        k: (now + timedelta(days=days)).isoformat()
        for k, days in (("deadline", 30), ("opening", 45), ("performance", 120))
    }
    reader.new(*PAGES, **dates)
    reader.new(
        "Restrictedannex describes funding", lot="B", title="Separate lot", **dates
    )
    return SimpleNamespace(
        req=req,
        w=w,
        target=target,
        oid=UUID(opp["id"]),
        origin=UUID(w["opp"]["id"]),
        pin=pin,
        reader=reader,
        publish=lambda: method("publish", 1, "manager", reason="reviewed"),
        withdraw=lambda: method("withdraw", 2, "admin", reason="outdated"),
    )


def readable(t, user="admin", region="CN"):
    """Intersect origin coach visibility with target role, publication, recipient and currency checks."""
    authenticated = t.req(user, "GET", t.target + "/review-lab/coach")
    if authenticated.status_code != 200:
        raise HTTPException(authenticated.status_code)
    with Session(t.w["engine"]) as db:
        actor = principal_from_request(authenticated.request, db)
        opp = business._opportunity(db, actor, t.oid, "reviewer")
        lots = evidence.snapshot(db, actor, t.oid)
        if "A" not in lots:
            raise HTTPException(403)
        revision, rows = lots["A"]
        eligible = {}
        try:
            source = business._opportunity(db, actor, t.origin, "reviewer")
            if source.space_id != opp.space_id:
                raise HTTPException(403)
            visible = methods.view(db, actor, t.oid, region, "")["suggestions"]
            for card in coach.pool(db, actor, source):
                if card["state"] != "published" or card["job"] != "sales":
                    continue
                match = coach.pool(db, actor, source, card["method"])
                if not match:
                    continue
                _, _, _, mid = match
                for row in visible:
                    if (row["id"], row["revision"], row["job"]) == (
                        mid,
                        card["revision"],
                        card["job"],
                    ):
                        eligible[card["method"]] = row["fields"]
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 410, 422):
                raise
            eligible = {}
        scope = {
            "space_id": str(opp.space_id),
            "project_id": str(opp.id),
            "lot": "A",
            "revision": revision,
        }
        return scope, rows, eligible


def build(t, state, semantic=True):
    scope, rows, eligible = state
    ensure(
        len(rows) == len(PAGES)
        and all(
            row["lot"] == "A" and row["text"] == PAGES[row["page"] - 1] for row in rows
        )
    )
    projects = [
        {
            "space_id": scope["space_id"],
            "project_id": scope["project_id"],
            "ledger": {
                "entries": rows,
                "can_rebuild": True,
                "index_verified": True,
                "snapshot": scope["revision"],
            },
        }
    ]
    engine = find.Engine(find.Corpus(projects=projects, scope=scope, role="sales"))
    ensure(not engine.state and len(engine.rows) == len(rows))
    model = retrieval._model() if semantic else None
    if semantic:
        ensure(model and model["id"] == t.pin and model["dimension"] == len(VOCABULARY))
    if model:
        for term in sorted(set(NEGATIVES) | {query for query, _ in HOLDOUT}):
            vec = retrieval.vector(term, model, query=True)
            if vec:
                engine.vectors[find.term(term)] = find.unit(vec)
    pages = {}
    links = {}
    for row in rows:
        ref = row["ref"]
        pages[ref] = row["page"]
        target = engine.rows[ref]
        if model:
            vec = retrieval.vector(row["text"], model)
            if vec:
                target["vector"] = find.unit(vec)
        for pin, fields in eligible.items():
            anchors = retrieval.tokens(fields["handoff"] + " " + fields["verify"])
            cues = retrieval.tokens(fields["condition"] + " " + fields["question"])
            common = retrieval.tokens(row["text"]) & anchors
            if len(common) >= 2:
                target["cues"].update(
                    {find.term(term) for term in cues if len(term) >= 4}
                )
                links[ref] = {"method": pin, "shared_terms": sorted(common)}
    return engine, pages, links


def score(engine, pages, links):
    by_page = {p: k for k, p in pages.items()}
    fixtures = [
        {"tree": q, "relevant": [by_page[p] for p in targets]} for q, targets in HOLDOUT
    ]
    native = find.score(engine, fixtures)
    totals = {
        lane: {"hits": 0, "reciprocal": 0.0, "correct": 0, "returned": 0, "relevant": 0}
        for lane in LANES
    }
    records = []
    for n, ((query, gold), case) in enumerate(
        zip(HOLDOUT, native["cases"], strict=True), 1
    ):
        lanes = {}
        for lane in LANES:
            result = engine.search(query, channel=None if lane == "fusion" else lane)[
                "hits"
            ][:5]
            ensure([item["address"]["ref"] for item in result] == case[lane]["refs"])
            top = []
            for hit in result:
                addr = hit["address"]
                ref = addr["ref"]
                ensure(addr == engine.rows[ref]["address"] and addr["lot"] == "A")
                item = {
                    "page": pages[ref],
                    "ref": ref,
                    "reasons": hit["reasons"],
                    "rrf": hit["rrf"],
                }
                if "experience" in hit["reasons"]:
                    item["method"] = links[ref]
                top.append(item)
            matches = [i for i, hit in enumerate(top, 1) if hit["page"] in gold]
            sums = totals[lane]
            sums["hits"] += int(bool(matches))
            sums["reciprocal"] += 1 / matches[0] if matches else 0
            sums["returned"] += len(top)
            sums["correct"] += len(matches)
            sums["relevant"] += len(gold)
            lanes[lane] = top
        records.append(
            {"number": n, "query": query, "expected_pages": gold, "lanes": lanes}
        )
    count = len(records)
    for lane, summary in totals.items():
        ensure(summary["hits"] / count == native["hit_at_5"][lane])
        summary.update(
            hit_at_5=summary["hits"] / count,
            mrr_at_5=summary.pop("reciprocal") / count,
            micro_recall_at_5=summary["correct"] / summary["relevant"],
            precision_returned=summary["correct"] / summary["returned"]
            if summary["returned"]
            else None,
        )
    negative = [
        {
            "query": q,
            "returned": {
                lane: len(
                    engine.search(q, channel=None if lane == "fusion" else lane)[
                        "hits"
                    ][:5]
                )
                for lane in LANES
            },
        }
        for q in NEGATIVES
    ]
    return {
        "n": count,
        "lanes": totals,
        "queries": records,
        "negative_controls": negative,
    }


def calibration(t, *, actor="admin", region="CN", semantic=True):
    first = readable(t, actor, region)
    engine, pages, links = build(t, first, semantic)
    report = score(engine, pages, links)
    # Start a fresh session and revalidate source, publication, audience, role
    # and lot immediately before returning. Never return the old cue set.
    latest = readable(t, actor, region)
    if find.digest(first) != find.digest(latest):
        raise HTTPException(409)
    if semantic:
        final = retrieval._model()
        if not final or final["id"] != t.pin:
            raise HTTPException(409)
    return {
        **report,
        "methods_used": len({x["method"] for x in links.values()}),
        "lot_revision": first[0]["revision"],
        "visible_pages": len(pages),
        "semantic_model": t.pin if semantic else None,
        "threshold": engine.threshold,
        "label_set": find.digest([HOLDOUT, NEGATIVES]),
        "synthetic": True,
    }


def summary(t, **options):
    report = calibration(t, **options)
    return {
        "methods": report["methods_used"],
        "hits": {lane: metrics["hits"] for lane, metrics in report["lanes"].items()},
    }


def supersede(t):
    notice = capture(
        t.w["req"],
        t.w["src"],
        "Validation service",
        "first",
        "Revision requires a different validation schedule.",
        "superseded",
    )
    ensure(
        notice["id"] == t.w["signal"]["id"]
        and notice["revision_id"] != t.w["signal"]["revision_id"]
    )


def run():
    with sandbox() as t:
        draft = summary(t)
        t.publish()
        report = calibration(t)
        checks = {
            "draft": draft,
            "other_region": summary(t, region="SG"),
            "other_actor": summary(t, actor="editor"),
            "keyword_and_experience": summary(t, semantic=False),
        }
        try:
            readable(t, "external")
        except HTTPException as exc:
            ensure(exc.status_code in (403, 404))
            checks["outside_project_status"] = exc.status_code
        else:
            raise ValueError("scope_not_enforced")
        t.w["grant"]("manager", "manager", "revoke")
        checks["mentor_revoked"] = summary(t)
        t.w["grant"]("manager", "manager")
        checks["mentor_regranted"] = summary(t)
    with sandbox() as t:
        t.publish()
        before = summary(t)
        ensure(before["methods"] == 1)
        supersede(t)
        checks["source_replaced"] = summary(t)
    ensure(report["methods_used"] == 1 and report["lanes"]["experience"]["hits"] > 0)
    for name in (
        "draft",
        "other_region",
        "other_actor",
        "mentor_revoked",
        "mentor_regranted",
        "source_replaced",
    ):
        ensure(checks[name]["methods"] == 0 and checks[name]["hits"]["experience"] == 0)
    ensure(checks["keyword_and_experience"]["hits"]["semantic"] == 0)
    return {
        "study": "synthetic-sales-holdout/1",
        "authorized_snapshot": report,
        "controls": checks,
    }


def deny_network(event, args):
    if event == "socket.connect":
        raise PermissionError("offline_trial")


if __name__ == "__main__":
    sys.addaudithook(deny_network)
    print(json.dumps(run(), ensure_ascii=False, indent=2, sort_keys=True))
