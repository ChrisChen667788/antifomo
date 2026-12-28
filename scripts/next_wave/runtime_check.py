"""Isolated V4 queue and human-confirmed actions. Never call a model from an HTTP request."""

import re
import time
from contextlib import closing
from typing import Annotated, Literal
from uuid import UUID, uuid4

import inference
import inference_pool as pool
from app.api.commercial_bidroom import DB, Actor, BidRoute, private
from app.services import commercial_business as business
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest
from fastapi import APIRouter, Depends, HTTPException
from forecast_io import ensure, identifier
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    route_class=BidRoute,
    dependencies=[Depends(private)],
    tags=["runtime-check"],
)
KIND = "wave_reviewed_action"


def init(path):
    info = pool.init(path)
    with closing(pool.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE pending(id TEXT PRIMARY KEY, lane TEXT NOT NULL, lease TEXT, until INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0, completed TEXT)"
        )
    return info


def submit(path, job, lane):
    """Only IDs for fixed test jobs are stored. No provider prompts or answers."""
    ensure(lane in {"interactive", "batch"})
    identifier(job)
    with closing(pool.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT OR IGNORE INTO pending (id,lane) VALUES (?,?)", (job, lane))
        scope, done = db.execute(
            "SELECT lane,completed FROM pending WHERE id=?", (job,)
        ).fetchone()
        ensure(scope == lane)
        return done or "pending"


def controlled(mode, candidate):
    native = inference.benchmark("baseline")
    if mode == "baseline" or candidate is None:
        return native
    try:
        report = candidate()
        m = report["model"]
        pin = report["readiness"]["pin"]
        ensure(
            report["verified"] is True
            and report["cases"] == native["cases"]
            and re.fullmatch("[a-f0-9]{64}", pin)
        )
        for key, required in {
            "samples": 8,
            "answered": 8,
            "exact": 8,
            "unavailable": 0,
            "critical_misses": 0,
        }.items():
            ensure(type(m[key]) is int and m[key] == required)
        ensure(
            type(m["elapsed_ms"]) is int
            and 0 <= m["elapsed_ms"] <= 120000
            and m.get("error") is None
        )
        native.update(model=m, verified=True, readiness={"pin": pin})
    except (KeyError, ValueError, TypeError, AttributeError, RuntimeError, OSError):
        pass
    return native


def serve(path, lane, candidate=None):
    """Drain one FIFO item in one reserved lane. The caller controls worker lifetime."""
    ensure(lane in {"interactive", "batch"})
    with closing(pool.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        if db.execute(
            "SELECT 1 FROM pending WHERE lane=? AND completed IS NULL AND until>?",
            (lane, now),
        ).fetchone():
            return {"state": "busy"}
        next_item = db.execute(
            "SELECT id FROM pending WHERE lane=? AND completed IS NULL ORDER BY rowid LIMIT 1",
            (lane,),
        ).fetchone()
        if not next_item:
            return {"state": "empty"}
        job = next_item[0]
        lease = uuid4().hex
        db.execute(
            "UPDATE pending SET lease=?,until=?,attempts=attempts+1 WHERE id=?",
            (lease, now + 155, job),
        )
    result = pool.run_job(path, job, lane, lambda mode: controlled(mode, candidate))
    if result["state"] not in ("done", "fallback", "replayed"):
        return result
    state = result["metrics"]["state"]
    with closing(pool.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if (
            db.execute(
                "UPDATE pending SET completed=?,lease=NULL,until=0 WHERE id=? AND lease=? AND until>?",
                (state, job, lease, int(time.time())),
            ).rowcount
            != 1
        ):
            return {"state": "lost_lease"}
    return {"job": job, **result}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Catalogue(Strict):
    action: Literal["sources"]
    offset: int = Field(default=0, ge=0)


class Source(Strict):
    sentence: int = Field(ge=1, le=100)
    revision: str = Field(pattern=r"^[a-f0-9-]{36}$")
    span: str = Field(pattern=r"^[a-f0-9-]{36}$")
    start: int = Field(ge=0)
    end: int = Field(gt=0)


class Answer(Strict):
    text: str = Field(min_length=1, max_length=12000)
    sources: list[Source] = Field(default_factory=list, max_length=100)


class Check(Answer):
    action: Literal["review"]
    next_action: str | None = Field(default=None, min_length=1, max_length=1000)


class Record(Answer):
    action: Literal["record"]
    next_action: str = Field(min_length=1, max_length=1000)
    expected_revision: int = Field(ge=1)
    stamp: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmed: bool
    idempotency_key: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")


Command = Annotated[Catalogue | Check | Record, Field(discriminator="action")]
END = re.compile(r"[。！？!?；;]+|[.]+(?=\s|$)|[\r\n]+")


def segments(text):
    start = 0
    for boundary in END.finditer(text):
        end = boundary.end()
        segment = text[start:end]
        if segment.strip():
            yield (
                start + len(segment) - len(segment.lstrip()),
                start + len(segment.rstrip()),
            )
        start = end
    if text[start:].strip():
        yield (
            start + len(text[start:]) - len(text[start:].lstrip()),
            len(text.rstrip()),
        )


def sentences(cmd, signal):
    """Exact whole sentences only. Missing, stale and partial matches are tentative."""
    parts = list(segments(cmd.text))
    if not 0 < len(parts) <= 100 or any(
        src.sentence > len(parts) for src in cmd.sources
    ):
        raise HTTPException(422, "runtime_sentence_count")
    spans = {str(s["id"]): s["text"] for s in signal["spans"]}
    results = []
    for n, (start, end) in enumerate(parts, 1):
        citations = [s for s in cmd.sources if s.sentence == n]
        exact = False
        if len(citations) == 1:
            s = citations[0]
            original = spans.get(s.span, "")
            exact = (
                s.revision == str(signal["revision_id"])
                and (s.start, s.end) in segments(original)
                and original[s.start : s.end] == cmd.text[start:end]
            )
        results.append(
            {
                "sentence": n,
                "start": start,
                "end": end,
                "state": "matched_excerpt" if exact else "needs_verification",
            }
        )
    return results


@router.post("/runtime-check")
def handle(oid: UUID, cmd: Command, db: DB, actor: Actor):
    writing = isinstance(cmd, Record)
    opp = (
        locked_opp(db, actor, oid)
        if writing
        else business._opportunity(db, actor, oid, "reviewer")
    )
    signal_id = opp.signal_id
    signal = business._signal(db, actor, signal_id, opp.space_id)
    if isinstance(cmd, Catalogue):
        # Use only the authorized project signal, never an arbitrary signal ID.
        current = signal["spans"][cmd.offset : cmd.offset + 10]
        following = cmd.offset + len(current)
        return {
            "signal_revision": str(signal["revision_id"]),
            "spans": [
                {
                    "span": str(r["id"]),
                    "text": r["text"],
                    "ranges": list(segments(r["text"])),
                }
                for r in current
            ],
            "next_offset": following if following < len(signal["spans"]) else None,
        }
    items = sentences(cmd, signal)
    revision = cmd.expected_revision if writing else opp.revision
    stamp = digest(
        [
            str(oid),
            str(opp.signal_id),
            str(actor.user_id),
            revision,
            str(signal["revision_id"]),
            cmd.model_dump(mode="json", include={"text", "sources", "next_action"}),
            items,
        ]
    )
    verified = all(r["state"] == "matched_excerpt" for r in items)
    if not writing:
        return {
            "items": items,
            "stamp": stamp,
            "revision": revision,
            "complete": verified,
            "approved": False,
        }
    if (
        not cmd.confirmed
        or not cmd.next_action.strip()
        or not verified
        or stamp != cmd.stamp
    ):
        raise HTTPException(409, "runtime_review_required")
    sid = opp.space_id
    require_open_space(db, sid)
    if actor.user_id != opp.owner_id:
        require_role(db, sid, actor, "editor")

    def apply(_id, old):
        if old or opp.stage in ("won", "lost"):
            raise HTTPException(409, "runtime_action_changed")
        # The native write commits its own session. Bind that session to a
        # savepoint inside the same outer transaction as the request receipt.
        payload = business.OpportunityUpdate(
            expected_revision=revision, next_action=cmd.next_action
        )
        with Session(
            bind=db.connection(), join_transaction_mode="create_savepoint"
        ) as child:
            result = business.update_opportunity(child, actor, oid, payload)
        # If the linked source has changed while the update ran, roll back
        # before releasing the receipt transaction.
        reread = business._signal(db, actor, signal_id, sid)
        if reread["revision_id"] != signal["revision_id"]:
            raise HTTPException(409, "runtime_review_required")
        current = next(item for item in result["actions"] if item["current"])
        return {
            "action_id": current["id"],
            "revision": result["revision"],
            "stamp": stamp,
        }

    receipt = records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=oid,
        kind=KIND,
        object_key=digest([str(oid), cmd.idempotency_key]),
        command=cmd,
        expected=0,
        create_data=apply,
    )
    db.expire_all()
    current = business._opportunity(db, actor, oid, "reviewer")
    if current.signal_id != signal_id or str(
        business._signal(db, actor, current.signal_id, sid)["revision_id"]
    ) != str(signal["revision_id"]):
        raise HTTPException(409, "runtime_review_required")
    return {
        **receipt["data"],
        "current": current.revision == receipt["data"]["revision"],
    }
