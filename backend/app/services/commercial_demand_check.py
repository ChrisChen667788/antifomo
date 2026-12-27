"""A decision freezes per-project callbacks. Recipients never receive the group memo."""

from uuid import UUID

from fastapi import HTTPException
from pydantic import Field
from app.schemas.commercial_workspace import StrictModel
from app.schemas.commercial_memory import (
    MemoryCandidateCreate,
    MemoryScope,
    MemorySourceRef,
)
from app.services import (
    commercial_work_record as records,
    commercial_demand_events as events,
)
from app.services.commercial_memory_bridge import submit_memory_review
from app.services.commercial_memory import MemoryBoundaryError
from app.services.commercial_identity import Principal, require_role
from app.services.commercial_business import _opportunity, get_account
from app.services.commercial_runtime import digest
from app.models.commercial_identity import CommercialCredential

KIND = "r15_demand_check"
DECISION = "portfolio_demand_decision"


class Check(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    decision_id: UUID
    decision_revision: int = Field(ge=1)
    citation_revision: int = Field(ge=1)
    solved: bool
    observation: events.Text


class Method(StrictModel):
    idempotency_key: str = Field(min_length=1, max_length=120, pattern=r"\S")
    citation_id: UUID
    expected_revision: int = Field(ge=1)
    basis: str = Field(pattern="^[a-f0-9]{64}$")
    role: events.Text
    applies: events.Text
    steps: events.Text
    stop: events.Text
    handoff: events.Text
    counterexample: events.Text


def require(ok):
    if not ok:
        raise HTTPException(409, "成员、依据或取舍已变化，请刷新后重新评审")


def callback_key(row, cid, recipient):
    return digest([row["id"], row["revision"], cid, recipient])


def result(db, actor, sid, row, cid, recipient, oid):
    found = records.documents(
        db, actor, sid, KIND, UUID(oid), object_key=callback_key(row, cid, recipient)
    )
    if found:
        r = found[0]
        return {
            "id": r["id"],
            "status": "verified" if r["data"]["solved"] else "reopen",
            "observation": r["data"]["observation"],
        }
    return {"status": "pending"}


def account(db, actor, aid):
    seen = {}
    while str(aid) not in seen:
        row = get_account(db, actor, aid)
        seen[row["id"]] = row["revision"]
        if not row.get("merged_into_id"):
            return {
                "account_id": row["id"],
                "account_basis": digest(list(seen.items())),
                "account_name": row["name"],
                "identity_status": "restricted"
                if row.get("relation_visibility") == "restricted"
                else row["identity_status"],
            }
        aid = UUID(row["merged_into_id"])
    raise HTTPException(409, "请先核对客户合并关系")


def recipients(db, sid, members):
    for cid, m in members.items():
        reporter = Principal(UUID(m["recipient"]))
        oid = UUID(m["oid"])
        opp = _opportunity(db, reporter, oid, "reviewer")
        _, rev = records.lookup(db, reporter, sid, "project_citation", UUID(cid), oid)
        events.visible(db, reporter, opp, rev.data)


def projection(db, actor, opp, cid, ver, row):
    d = row["data"]
    uid = str(actor.user_id)
    ref = d.get("members", {}).get(cid)
    if (
        not ref
        or ref["oid"] != str(opp.id)
        or ref["recipient"] != uid
        or d["pins"].get(cid) != ver
    ):
        return None
    if not live(db, opp.space_id, row):
        return None
    return {
        "decision_id": row["id"],
        "decision_revision": row["revision"],
        "citation_revision": ver,
        "choice": d["choice"],
        "review_on": d["review_on"],
        "alternative": d["alternative"],
        "verify": d["verify"],
        "result": result(db, actor, opp.space_id, row, cid, uid, str(opp.id)),
    }


def live(db, sid, row):
    """Validate against the original authorised decision scope; return only a boolean."""
    from app.api.commercial_citations import gaps

    uid = UUID(row["actor_id"])
    user = db.get(CommercialCredential, uid)
    if not user or not user.is_active:
        return False
    owner = Principal(uid)
    try:
        require_role(db, sid, owner, "owner")
        d = row["data"]
        group = next(
            (
                g
                for g in gaps(sid, db, owner)["items"]
                if g.get("event_group") == d["key"]
            ),
            None,
        )
        if not group:
            return False
        pins = {i["citation_id"]: i["revision"] for i in group["items"]}
        if pins != d["pins"]:
            return False
        for m in d["members"].values():
            project = _opportunity(db, owner, UUID(m["oid"]))
            identity = account(db, owner, project.account_id)
            if any(identity[k] != m[k] for k in ("account_id", "account_basis")):
                return False
        recipients(db, sid, d["members"])
        return True
    except HTTPException as exc:
        if exc.status_code in (403, 404, 409, 410, 422):
            return False
        raise


def callbacks(db, actor, opp, items):
    selected = {
        events.grouping(i["data"]): []
        for i in items
        if i["data"].get("reporter_id") == str(actor.user_id)
    }
    if not selected:
        return
    for item in items:
        if "source_kind" in item["data"] and item["data"]["reporter_id"] == str(
            actor.user_id
        ):
            selected[events.grouping(item["data"])].append(item)
    for row in records.documents(db, actor, opp.space_id, DECISION):
        for item in selected.get(row["data"]["key"], []):
            item["callback"] = projection(
                db, actor, opp, item["id"], item["revision"], row
            )


def verify(db, actor, opp, cid, cmd):
    sid = opp.space_id
    doc, latest = records.lookup(db, actor, sid, "project_citation", cid, opp.id)
    if latest.data.get("reporter_id") != str(actor.user_id):
        raise HTTPException(403, "仅原提报人可以复验")
    events.visible(db, actor, opp, latest.data)
    row = records.output(*records.lookup(db, actor, sid, DECISION, cmd.decision_id))
    require(
        row["revision"] == cmd.decision_revision
        and doc.revision == cmd.citation_revision
    )
    require(projection(db, actor, opp, str(cid), doc.revision, row))
    key = callback_key(row, str(cid), str(actor.user_id))
    return records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=opp.id,
        kind=KIND,
        object_key=key,
        command=cmd,
        expected=0,
        create_data=lambda *_: {
            **cmd.model_dump(mode="json", exclude={"idempotency_key"}),
            "citation_id": str(cid),
        },
    )


def qualified(db, actor, sid, oid, check_id):
    opp = _opportunity(db, actor, oid)
    require(opp.space_id == sid)
    check = records.output(*records.lookup(db, actor, sid, KIND, check_id, oid))
    d = check["data"]
    require(d["solved"])
    row = records.output(
        *records.lookup(db, actor, sid, DECISION, UUID(d["decision_id"]))
    )
    require(row["revision"] == d["decision_revision"] and live(db, sid, row))
    doc, current = records.lookup(
        db, actor, sid, "project_citation", UUID(d["citation_id"]), oid
    )
    require(
        current.data["reporter_id"] == check["actor_id"]
        and doc.revision == d["citation_revision"]
    )
    events.visible(db, actor, opp, current.data)
    return MemorySourceRef(
        resource_type="review",
        resource_id="demand:" + str(check_id),
        revision=check["revision"],
        content_digest=digest([d, row["data"]["basis"]]),
    )


def eligible_ref(db, actor, sid, oid, ref):
    try:
        return ref == qualified(db, actor, sid, oid, UUID(ref.resource_id[7:]))
    except (ValueError, TypeError, AttributeError):
        return False
    except HTTPException as exc:
        if exc.status_code in (403, 404, 409, 410, 422):
            return False
        raise


def draft(db, actor, sid, row, cmd, runtime):
    require(
        row
        and row["revision"] == cmd.expected_revision
        and row["basis"] == cmd.basis
        and row["decision"]
        and row["decision"]["current"]
    )
    source = next(
        (s for s in row["sources"] if s["citation_id"] == str(cmd.citation_id)), None
    )
    require(source and source.get("verification", {}).get("status") == "verified")
    oid = UUID(source["opportunity_id"])
    ref = qualified(db, actor, sid, oid, UUID(source["verification"]["id"]))
    content = "\n".join(
        [
            f"适用岗位：{cmd.role}",
            f"适用情形：{cmd.applies}",
            f"停止或转人工的条件：{cmd.stop}",
            f"办理步骤：{cmd.steps}",
            f"交给下一岗的产物：{cmd.handoff}",
            f"不适用反例：{cmd.counterexample}",
        ]
    )
    scope = MemoryScope(space_id=sid, project_id=oid, actor_id=actor.user_id)
    service = runtime.service(scope)
    request = MemoryCandidateCreate(
        audience="project",
        destination="local",
        kind="procedure",
        content=content,
        idempotency_key=digest([ref.resource_id, cmd.idempotency_key]),
        source_refs=(ref,),
    )
    try:
        candidate = service.propose(db, scope=scope, principal=actor, request=request)
        review = submit_memory_review(db, service, scope, actor, candidate.id)
    except MemoryBoundaryError as exc:
        raise HTTPException(409, "方法或依据变更，请重新核对后送审") from exc
    return {
        "id": str(candidate.id),
        "review_id": review["id"],
        "status": candidate.status,
        "content_digest": candidate.content_digest,
        "review_revision": review["draft_revision"],
        "review_digest": review["content_digest"],
    }
