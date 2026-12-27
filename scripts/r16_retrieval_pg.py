"""Disposable two-project fixture. Use only within pg_rehearsal's private socket."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import UUID

from fastapi import HTTPException, Response
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

import r15_capacity_fixture as seed
from r15_inheritance import fixture
from app.api.commercial_intelligence import evidence
from app.models.commercial_business import CommercialAccount, CommercialOpportunity
from app.schemas.commercial_memory import MemoryScope
from app.services import commercial_intelligence as intel
from app.services.commercial_memory_access import approved_records
from app.services.commercial_memory_bridge import CommercialMemoryRuntime
from app.services.commercial_memory import _digest

PROJECT = seed.key(40, 1)
SCOPE = MemoryScope(space_id=seed.SPACE, project_id=PROJECT, actor_id=seed.OWNER.user_id)
RUNTIME = CommercialMemoryRuntime(source_guard=intel.source_guard, source_subject_allowed=intel.source_subject_allowed)
REQUEST = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(commercial_memory_runtime=RUNTIME)))
PARTITION = ({"local"}, {"project"})
SERVICE = RUNTIME.service(SCOPE)


def setup(url):
    if not url.query.get("unix_sock") or url.host:
        raise ValueError("private scratch PostgreSQL required")
    seed.upgrade(url, "head")
    engine = create_engine(url)
    seed.actors(engine)
    with engine.begin() as conn:
        seed.insert(conn, 1, 2)
    with Session(engine) as db:
        for i in (1, 2):
            name = f"合成项目{i}"
            meta = dict(space_id=seed.SPACE, owner_id=seed.OWNER.user_id, idempotency_key=name, request_digest="0"*64)
            account = CommercialAccount(id=seed.key(39, i), name=name, **meta)
            db.add(account)
            db.flush()
            db.add(CommercialOpportunity(id=seed.key(40, i), account_id=account.id, signal_id=seed.key(5, i),
                                         title=name, next_action="查验原件", **meta))
        db.commit()
        try:
            SERVICE._authorize(db, SCOPE.model_copy(update={"actor_id": seed.OTHER.user_id}), seed.OTHER)
        except HTTPException as error:
            if error.status_code not in (403, 404):
                raise
        else:
            raise AssertionError("another tenant gained access")
    return engine


def append(tables, card, i, *, project=1, source=1, revoked=False):
    # IDs 1 and 2 are the unrelated, space-level records created by seed.insert().
    uid, draft, review = [seed.key(kind, i) for kind in (6, 7, 8)]
    ref = dict(resource_type="evidence", resource_id=str(seed.key(4, source)), revision=1,
               content_digest=sha256(f"第{source}份合成核验依据".encode()).hexdigest())
    record = dict(id=uid, space_id=seed.SPACE, project_id=seed.key(40, project), owner_user_id=seed.OWNER.user_id,
                  idempotency_key=card["id"], audience="project", destination="local", kind="procedure",
                  content=card["content"], source_refs=[ref], revision=1, status="revoked" if revoked else "approved",
                  reviewer_user_id=seed.PEER.user_id, review_ref=str(review), approved_at=seed.STAMP, expires_at=None)
    record["content_digest"] = record["approved_digest"] = _digest(SimpleNamespace(**record))
    manifest = seed.review_manifest(SimpleNamespace(**record))
    proof = seed.digest(manifest)
    tables["commercial_memory_records"].append(record)
    tables["commercial_drafts"].append(dict(
        id=draft, space_id=seed.SPACE, owner_id=seed.OWNER.user_id, title=card["id"], kind="experience",
        revision=1, content=manifest, content_digest=proof, idempotency_key=card["id"], request_digest=proof))
    tables["decision_review_threads"].append(dict(
        id=review, space_id=seed.SPACE, target_type="commercial_draft", target_id=str(draft),
        status="closed", comments_payload=[], decision="approved", reviewer_id=str(seed.PEER.user_id)))
    tables["commercial_review_bindings"].append(dict(
        review_id=review, draft_id=draft, draft_revision=1, content_digest=proof, purpose="experience_promotion",
        decision_reason="synthetic", decided_at=seed.STAMP))
    return uid


def extend(engine, labels, n):
    cards = fixture(n)["cards"]
    existing = set(labels.values())
    incoming = [c for c in cards if c["id"] not in existing]
    with engine.begin() as conn:
        for offset in range(0, len(incoming), 300):
            tables = defaultdict(list)
            if not labels:
                for i, override in enumerate((dict(project=2, source=2), dict(source=2), dict(revoked=True)), 3):
                    append(tables, dict(cards[0], id=f"canary-{i}"), i, **override)
            for card in incoming[offset:offset + 300]:
                labels[append(tables, card, len(labels) + 6)] = card["id"]
            for name, rows in tables.items():
                # Names and columns are compile-time constants. Only the synthetic fixture is parameterized.
                fields = ",".join(rows[0])
                stmt = f"INSERT INTO {name} ({fields}) SELECT {fields} FROM json_populate_recordset(NULL::{name}, CAST(:data AS json))"
                conn.execute(text(stmt), dict(data=json.dumps(rows, default=str, ensure_ascii=False)))
        conn.exec_driver_sql("ANALYZE")
    return cards


def authorized(db, labels, cards):
    rows = list(approved_records(SERVICE, db, SCOPE, seed.OWNER, *PARTITION))
    if len(rows) != len(labels) or {r.id for r in rows} != set(labels):
        raise AssertionError("unexpected access set or missing approved records")
    by_key = {labels[r.id]: r for r in rows}
    if any(c["content"] != by_key[c["id"]].content for c in cards):
        raise AssertionError("the content being evaluated was not the content approved")
    return by_key


def verify(db, record):
    # Resolve through the actual evidence handler, not just the simulated ranker's label.
    ref = record.source_refs[0]
    result = evidence(UUID(ref["resource_id"]), REQUEST, Response(), record.id, None, db, seed.OWNER)
    if (record.project_id != PROJECT or result["content_digest"] != ref["content_digest"]
            or result["space_id"] != str(SCOPE.space_id)):
        raise AssertionError("invalid citation")
    return result["content_digest"]
