"""Opt-in issue-and-freeze. Only native, explicitly confirmed local actions."""

from typing import Literal
from uuid import UUID

from app.api.commercial_bidroom import DB, Actor, BidRoute, private
from app.api.commercial_r12_bid import Sign
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_business as business
from app.services import commercial_r12_bid as books
from app.services import commercial_response_collaboration as joint
from app.services import commercial_response_delivery as delivery
from app.services import commercial_wave_bid as wave
from app.services import commercial_wave_bid_files as storage
from app.services import commercial_work_record as records
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest
from app.services.commercial_wave_bid_quote import Strict
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    route_class=BidRoute,
    dependencies=[Depends(private)],
    tags=["issue-snapshot"],
)
KIND = "wave_issue_snapshot_v1"


class ListBooks(Strict):
    action: Literal["list"] = "list"


class Selection(Strict):
    bid_id: str = Field(min_length=36, max_length=36)
    lot: wave.Lot


class Prepare(Selection):
    action: Literal["prepare"]


class Confirm(Selection):
    expected_revision: int = Field(ge=1)
    bid_revision: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=120, pattern=r"^\S+$")
    confirmed: bool


class Issue(Confirm):
    action: Literal["sign"]
    expected_sha256: storage.Hash
    terms: storage.Terms


class Approve(Confirm):
    action: Literal["approve_release"]
    dispatch_revision: int = Field(ge=1)
    snapshot: storage.Hash
    files: list[storage.Hash] = Field(min_length=7, max_length=7)
    recipient: joint.Label
    reason: joint.Label


def mapped(view, terms):
    rows = {s["id"]: s for s in view["sections"]}
    groups = terms.model_dump()
    selected = [i for group in groups.values() for i in group]
    if not (
        len(rows) == len(view["sections"]) == len(selected) == len(set(selected))
        and set(selected) == rows.keys()
        and all(r["wording"].strip() for r in rows.values())
    ):
        raise ValueError("complete_partition_required")
    return {
        group: [
            {"section": i, "wording_digest": digest(rows[i]["wording"])} for i in ids
        ]
        for group, ids in groups.items()
    }


def key(oid, cmd, phase, revision):
    # A snapshot has one immutable record, never a mutable latest classification.
    return digest([str(oid), cmd.bid_id, cmd.lot, phase, revision])


def binding(opp, cmd, view):
    receipt = view["receipt"]
    return {
        "space_id": str(opp.space_id),
        "opportunity_id": str(opp.id),
        "bid_id": cmd.bid_id,
        "lot": cmd.lot,
        "revision": view["revision"],
        "bid_revision": view["bid_revision"],
        "receipt_id": receipt["id"],
        "sha256": receipt["sha256"],
        "section_versions": digest(view["sections"]),
        "commitments": digest(view["commitments"]),
    }


def approval_revision(db, opp, cmd, view):
    """Registration and handoff append native revisions without a new approval."""
    release = view["release"]
    if not release.get("registration"):
        return view["dispatch_revision"]
    # Only consider approvals of this live receipt. A fresh proposal replaces
    # registration, so an identical proposal on a later date cannot borrow ours.
    item = WorkRecordRevision.data["release"]
    query = (
        select(WorkRecordRevision.revision)
        .join(WorkRecord, WorkRecord.id == WorkRecordRevision.record_id)
        .where(
            WorkRecord.space_id == opp.space_id,
            WorkRecord.opportunity_id == opp.id,
            WorkRecord.object_key == cmd.bid_id,
            WorkRecord.kind == delivery.KIND,
            WorkRecordRevision.revision <= view["dispatch_revision"],
            item["receipt"].as_string() == release["receipt"],
            item["approved"].as_string() == release["approved"],
            item["registration"]["number"].as_string().is_(None),
            item["revoked"]["actor"].as_string().is_(None),
        )
        .order_by(WorkRecordRevision.revision.desc())
        .limit(1)
    )
    result = db.scalar(query)
    storage.current(result is not None)
    return result


def load_snapshot(db, actor, opp, cmd, view, phase):
    if not view.get("receipt"):
        return None
    if phase == "approve_release" and not storage.authorised_release(view):
        return None
    rev = view["revision"] if phase == "sign" else approval_revision(db, opp, cmd, view)
    rows = records.documents(
        db, actor, opp.space_id, KIND, opp.id, object_key=key(opp.id, cmd, phase, rev)
    )
    if not rows:
        return None
    row = rows[0]
    data = row["data"]
    item = data["frozen"]
    person = view["receipt"]["by"] if phase == "sign" else view["release"]["approved"]
    storage.current(
        row["revision"] == 1
        and item["actor_id"] == row["actor_id"] == person
        and data["snapshot"] == digest(item)
        and item["phase"] == phase
        and item["source"] == binding(opp, cmd, view)
    )
    if phase == "approve_release":
        storage.current(
            item["manifest"] == digest(view["release"]["manifest"])
            and item["dispatch_revision"] == rev
        )
    return data


def store_snapshot(db, actor, opp, cmd, view, details):
    frozen = {
        "phase": cmd.action,
        "actor_id": str(actor.user_id),
        "source": binding(opp, cmd, view),
        **details,
    }
    revision = view["revision"] if isinstance(cmd, Issue) else view["dispatch_revision"]
    data = {
        "snapshot": digest(frozen),
        "frozen": frozen,
        "request": digest(cmd.model_dump(mode="json")),
    }
    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind=KIND,
        object_key=key(opp.id, cmd, cmd.action, revision),
        command=cmd,
        expected=0,
        role="editor" if isinstance(cmd, Issue) else "owner",
        create_data=lambda *_: data,
    )
    storage.current(load_snapshot(db, actor, opp, cmd, view, cmd.action) == data)
    return data


def public(data):
    return {k: data[k] for k in ("snapshot", "frozen")} if data else None


def run(db, actor, oid, cmd):
    role = "owner" if isinstance(cmd, Approve) else "editor"
    opp = business._opportunity(db, actor, oid, role)
    visible = wave.source(db, actor, oid)[3]
    if isinstance(cmd, ListBooks):
        return {
            "books": [
                {"bid_id": k, "lot": lot, "bid_revision": rev}
                for k, (lot, rev) in visible.items()
            ]
        }
    if cmd.bid_id not in visible or visible[cmd.bid_id][0] != cmd.lot:
        raise HTTPException(404)
    bid_id = UUID(cmd.bid_id)
    _, view, _ = wave.authorised_book(db, actor, oid, cmd)
    storage.current(view["bid_revision"] == visible[cmd.bid_id][1])
    signed = load_snapshot(db, actor, opp, cmd, view, "sign")
    approved = load_snapshot(db, actor, opp, cmd, view, "approve_release")
    if isinstance(cmd, Prepare):
        text = books.read(db, actor, oid, bid_id)
        storage.current(text["revision"] == view["revision"])
        return {
            "expected_revision": view["revision"],
            "bid_revision": view["bid_revision"],
            "expected_sha256": text["sha256"],
            "sections": view["sections"],
            "dispatch_revision": view["dispatch_revision"],
            "signed": public(signed),
            "approved": public(approved),
            "has_receipt": bool(view["receipt"]),
            "blocked": bool(
                text["blockers"]
                or view["stops"]
                or any(c["status"] == "different" for c in view["commitments"])
            ),
        }

    require_open_space(db, opp.space_id)
    if not cmd.confirmed:
        raise ValueError("confirmation_required")
    existing = signed if isinstance(cmd, Issue) else approved
    if existing:
        if isinstance(cmd, Approve):
            storage.current(view["dispatch_revision"] == cmd.dispatch_revision + 1)
        storage.current(
            existing["frozen"]["actor_id"] == str(actor.user_id)
            and existing["request"] == digest(cmd.model_dump(mode="json"))
        )
        return {**public(existing), "replayed": True}

    storage.current(
        view["revision"] == cmd.expected_revision
        and view["bid_revision"] == cmd.bid_revision
        and not view["stops"]
        and not any(c["status"] == "different" for c in view["commitments"])
    )
    if isinstance(cmd, Issue):
        storage.current(not view["receipt"])
        groups = mapped(view, cmd.terms)
        native = Sign.model_validate(cmd.model_dump(include=set(Sign.model_fields)))
        books.act(db, actor, oid, bid_id, native)
        after = wave.authorised_book(db, actor, oid, cmd)[1]
        storage.current(
            after["revision"] == cmd.expected_revision + 1
            and after["bid_revision"] == cmd.bid_revision
            and after["receipt"]
            and after["receipt"]["by"] == str(actor.user_id)
            and after["receipt"]["sha256"] == cmd.expected_sha256
            and after["sections"] == view["sections"]
        )
        details = {"terms": groups}
    else:
        storage.current(
            signed
            and signed["snapshot"] == cmd.snapshot
            and view["dispatch_revision"] == cmd.dispatch_revision
            and view["release"]
            and view["release"]["live"]
            and not view["release"].get("approved")
        )
        if not cmd.reason.strip():
            raise ValueError("reason")
        terms = storage.Terms.model_validate(
            {
                name: [row["section"] for row in rows]
                for name, rows in signed["frozen"]["terms"].items()
            }
        )
        native = joint.Deliver.model_validate(
            cmd.model_dump(include=set(joint.Deliver.model_fields))
        )
        joint.write(db, actor, oid, bid_id, native)
        after = wave.authorised_book(db, actor, oid, cmd)[1]
        storage.current(
            after["dispatch_revision"] == cmd.dispatch_revision + 1
            and after["release"]["approved"] == str(actor.user_id)
            and binding(opp, cmd, after) == signed["frozen"]["source"]
        )
        package = storage.checked_package(db, actor, oid, bid_id, after)
        frozen = storage.freeze(after, bid_id, terms)
        storage.current(frozen["terms"] == signed["frozen"]["terms"])
        archive = storage.reconstruct(package, after, frozen, frozen["snapshot"])
        details = {
            "signed_snapshot": cmd.snapshot,
            "dispatch_revision": after["dispatch_revision"],
            "archive": archive["archive"],
            "manifest": frozen["manifest"],
            "release_snapshot": frozen["snapshot"],
            "terms": frozen["terms"],
        }
    stored = store_snapshot(db, actor, opp, cmd, after, details)
    return {**public(stored), "replayed": False}


@router.post("/issue-snapshot")
def endpoint(
    oid: UUID, cmd: ListBooks | Prepare | Issue | Approve, db: DB, actor: Actor
):
    try:
        if isinstance(cmd, Confirm):
            # Native writes commit internally. A project UPDATE starts a real outer
            # SQLite transaction before SAVEPOINTs; neither inner commit is final.
            locked_opp(db, actor, oid)
            try:
                with Session(
                    bind=db.connection(), join_transaction_mode="create_savepoint"
                ) as tx:
                    result = run(tx, actor, oid, cmd)
                db.commit()
            except Exception:
                db.rollback()
                raise
        else:
            result = run(db, actor, oid, cmd)
        return {**result, "sent": False}
    except HTTPException as exc:
        raise HTTPException(
            exc.status_code, {"code": "issue_snapshot_unavailable"}
        ) from None
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
        raise HTTPException(422, {"code": "issue_snapshot_input"}) from None
