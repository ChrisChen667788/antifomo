"""Explicit publication of manually generalized lessons. Never copy a quotation or a project into a recommendation."""

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from unicodedata import normalize
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field, StringConstraints
from sqlalchemy import and_, select, update

from app.models.commercial_business import CommercialAccount
from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import (
    commercial_lessons as lessons,
)
from app.services import commercial_v4_method_links as links
from app.services import (
    commercial_work_record as records,
)
from app.services.commercial_identity import require_role
from app.services.commercial_runtime import digest
from app.services.commercial_v4_memory_trial import Rehearsal

KIND = "v4_role_method"
USE = "v4_method_use"
PILOT = "v4_method_sandbox"
Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=220)
]
PURPOSE = {
    "sales": "discovery",
    "sa": "qualification",
    "delivery": "recheck",
    "service": "shift",
}
WORDS = re.compile(
    r"https?://|www\.|[\w.+-]+@[\w.-]+|\d{6,}|[A-Z]{1,12}[-_/]\d{2,}|(?:客户|联系人|合同编号|项目编号|电话|地址|协议号|姓名|金额)\s*[:：]|公司|有限公司|股份|\b(?:INC|LTD|LLC)\b",
    re.IGNORECASE,
)


class Candidate(lessons.Base):
    action: Literal["draft", "rewrite"]
    entry: UUID
    condition: Text
    question: Text
    stop: Text
    handoff: Text
    verify: Text
    stage: Literal["lead", "discovery", "qualified", "solution", "proposal", "won"]
    region: Literal["CN", "SG", "GB", "US", "EU"]
    days: int = Field(ge=1, le=365)
    audience: list[UUID] = Field(min_length=1, max_length=50)


class Review(lessons.Base):
    action: Literal["publish", "withdraw", "suspend"]
    entry: UUID
    reason: Literal["reviewed", "outdated", "rework", "privacy"]
    coexist: bool = False
    resolution: Literal["coexist", "merge", "replace"] = "coexist"
    predecessor: UUID | None = None
    predecessor_revision: int | None = Field(default=None, ge=1)
    keep: list[Literal["condition", "question", "stop", "handoff", "verify"]] = Field(
        default_factory=list, max_length=4
    )
    rationale: Literal["scope", "clearer", "counterexample", "independent"] | None = (
        None
    )


class Apply(lessons.Base):
    action: Literal["select", "verify", "review"]
    method_id: UUID
    version: int = Field(ge=1)
    region: Literal["CN", "SG", "GB", "US", "EU"]
    target: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    outcome: Literal["unknown", "useful", "no_change", "rework"] = "unknown"


class Pilot(lessons.Base):
    action: Literal["simulate", "stop"]
    method_id: UUID
    version: int = Field(ge=1)
    consent: bool = False


Command = Annotated[Candidate | Review | Apply | Pilot, Field(discriminator="action")]
FIELDS = ("condition", "question", "stop", "handoff", "verify")


def _norm(text):
    return re.sub(r"[\s\W_]+", "", normalize("NFKC", text).casefold())


def flags(fields, terms):
    result = []
    for field, text in fields.items():
        raw = normalize("NFKC", text)
        if WORDS.search(raw) or any(
            len(_norm(word)) >= 2 and _norm(word) in _norm(raw)
            for word in terms
            if word
        ):
            result.append(field)
    return result


def _scope(db, actor, oid):
    opp = lessons.business._opportunity(db, actor, oid, "reviewer")
    board = lessons.promises.read(db, actor, oid)
    auth = lessons.promises.Authority(db, actor, opp)
    return opp, board, auth


def _roster(auth, uid):
    if uid not in auth.users:
        return None
    placed = auth.org.get("placements", {}).get(uid, {})
    return digest([auth.users[uid]["pin"], auth.users[uid]["persona"], placed])


def _source(db, actor, ctx, entry):
    opp, summary, auth = ctx
    version, rows = lessons.entries(db, actor, opp)
    row = next((r for r in rows if r["id"] == str(entry)), None)
    lessons.check(
        row
        and row["status"] == "approved"
        and row["job"] in PURPOSE
        and lessons.current(db, actor, opp, row, summary, auth),
        "inactive_method",
    )
    return version, row


def _current(db, actor, ctx, data):
    if data["status"] != "published" or datetime.fromisoformat(
        data["expires"]
    ) <= datetime.now(UTC):
        return False
    _, row = _source(db, actor, ctx, data["entry"])
    # Merged fields keep their original evidence dependency. Replacing a method carries no prior content.
    for dep in data.get("dependencies", []):
        origin = _scope(db, actor, UUID(dep["oid"]))
        if origin[0].space_id != ctx[0].space_id:
            return False
        _, observation = _source(db, actor, origin, dep["entry"])
        if (
            digest(observation) != dep["source"]
            or origin[2].pin(dep["reviewer"], "manager") != dep["review_pin"]
        ):
            return False
        prior, version = records.lookup(
            db, actor, ctx[0].space_id, KIND, UUID(dep["id"]), origin[0].id
        )
        if prior.revision != dep["retired"] or version.data["status"] != "superseded":
            return False
    auth = ctx[2]
    return (
        data["source"] == digest(row)
        and data["editor_pin"] == auth.pin(data["editor"], data["editor_role"])
        and data["review_pin"] == auth.pin(data["reviewer"], "manager")
    )


def _terms(db, opp, board, auth):
    account = db.get(CommercialAccount, opp.account_id)
    proposal = board["proposal"] or {}
    return [
        opp.title,
        board["signal"]["title"],
        account.name,
        account.identifier_value,
        proposal.get("quote_ref"),
        *(v["name"] for v in auth.users.values()),
        *(s["text"] for s in board["signal"]["spans"] if len(s["text"]) >= 6),
    ]


def _similar(db, actor, ctx, old):
    opp, _, _ = ctx
    for record, rev in _rows(db, opp.space_id, KIND):
        data = rev.data
        if data["status"] != "published" or any(
            data[k] != old[k] for k in ("stage", "job", "region")
        ):
            continue
        try:
            source = _scope(db, actor, record.opportunity_id)
            if "manager" not in source[2].roles or not _current(
                db, actor, source, data
            ):
                continue
        except HTTPException as exc:
            if exc.status_code not in {403, 404, 409, 410, 422}:
                raise
            continue
        yield record, rev


def _resolve(db, actor, ctx, old, cmd, new_id):
    similar = list(_similar(db, actor, ctx, old))
    if cmd.resolution == "coexist":
        lessons.check(
            not cmd.keep
            and not cmd.predecessor
            and (not similar or (cmd.coexist and cmd.rationale)),
            "compare_methods",
        )
        return {"resolution": "coexist", "rationale": cmd.rationale}
    match = next(
        (
            (record, version)
            for record, version in similar
            if record.id == cmd.predecessor
            and version.revision == cmd.predecessor_revision
        ),
        None,
    )
    lessons.check(
        match and cmd.rationale and (len(similar) == 1 or cmd.coexist), "source_changed"
    )
    record, version = match
    prior = version.data
    fields = dict(old["fields"])
    dependencies = []
    expires = old["expires"]
    if cmd.resolution == "merge":
        lessons.check(
            bool(cmd.keep)
            and all(
                prior["audience"].get(uid) == pin
                for uid, pin in old["audience"].items()
            ),
            "merge_audience",
        )
        fields.update({k: prior["fields"][k] for k in cmd.keep})
        lessons.check(
            not flags(fields, _terms(db, ctx[0], ctx[1], ctx[2])), "redact", 422
        )
        expires = min(expires, prior["expires"])
        dependencies = prior.get("dependencies", []) + [
            {
                "oid": str(record.opportunity_id),
                "id": str(record.id),
                "retired": version.revision + 1,
                **{k: prior[k] for k in ("source", "entry", "reviewer", "review_pin")},
            }
        ]
        lessons.check(len(dependencies) <= 8, "merge_depth")
    else:
        lessons.check(not cmd.keep, "unexpected_keep")
    # Retire the exact predecessor in the successor publication transaction.
    changed = db.execute(
        update(WorkRecord)
        .where(WorkRecord.id == record.id, WorkRecord.revision == version.revision)
        .values(revision=version.revision + 1)
    )
    lessons.check(changed.rowcount == 1, "source_changed")
    db.add(
        WorkRecordRevision(
            record_id=record.id,
            revision=version.revision + 1,
            actor_id=actor.user_id,
            request_key=digest([str(new_id), cmd.idempotency_key]),
            request_digest=digest(cmd.model_dump(mode="json")),
            data={
                **prior,
                "status": "superseded",
                "successor": str(new_id),
                "rationale": cmd.rationale,
            },
        )
    )
    return {
        "fields": fields,
        "expires": expires,
        "resolution": cmd.resolution,
        "rationale": cmd.rationale,
        "keep": cmd.keep,
        "parent": str(record.id),
        "parent_revision": version.revision,
        "dependencies": dependencies,
    }


def _review(db, actor, ctx, cmd):
    opp, board, auth = ctx
    who = str(actor.user_id)

    def apply(_id, old):
        if isinstance(cmd, Review) and cmd.action != "publish":
            lessons.check(
                old and ("manager" in auth.roles or who == old["editor"]),
                "authority",
                403,
            )
            lessons.check(
                old["status"] not in {"withdrawn", "superseded"}, "already_withdrawn"
            )
            return {
                **old,
                "status": "withdrawn" if cmd.action == "withdraw" else "suspended",
                "reason": cmd.reason,
            }
        version, entry = _source(db, actor, ctx, cmd.entry)
        if isinstance(cmd, Candidate):
            role = entry["job"] if who == entry["author"] else "manager"
            lessons.check(role in auth.roles, "authority", 403)
            lessons.check(
                (cmd.action == "draft" and not old)
                or (
                    cmd.action == "rewrite"
                    and old
                    and old["status"] not in {"withdrawn", "superseded"}
                ),
                "draft_state",
            )
            fields = {k: getattr(cmd, k) for k in FIELDS}
            risk = flags(fields, _terms(db, opp, board, auth))
            audience = {str(uid): _roster(auth, str(uid)) for uid in cmd.audience}
            lessons.check(all(audience.values()), "unknown_recipient", 422)
            return {
                "editor": who,
                "editor_pin": auth.pin(who, role),
                "editor_role": role,
                "fields": fields,
                "risk": risk,
                "status": "draft",
                "entry": str(cmd.entry),
                "source": digest(entry),
                "observed_version": version,
                "job": entry["job"],
                "stage": cmd.stage,
                "region": cmd.region,
                "audience": audience,
                "expires": (datetime.now(UTC) + timedelta(days=cmd.days)).isoformat(),
            }
        lessons.check(
            old
            and old["status"] == "draft"
            and old["source"] == digest(entry)
            and cmd.reason == "reviewed",
            "draft_state",
        )
        lessons.check(
            "manager" in auth.roles and who != old["editor"] and who != entry["author"],
            "separation",
            403,
        )
        lessons.check(
            not flags(old["fields"], _terms(db, opp, board, auth)) and not old["risk"],
            "redact",
            422,
        )
        lessons.check(
            old["editor_pin"] == auth.pin(old["editor"], old["editor_role"])
            and all(_roster(auth, uid) == pin for uid, pin in old["audience"].items())
            and datetime.fromisoformat(old["expires"]) > datetime.now(UTC),
            "stale",
        )
        resolved = _resolve(db, actor, ctx, old, cmd, _id)
        return {
            **old,
            **resolved,
            "status": "published",
            "reason": cmd.reason,
            "coexist": cmd.coexist,
            "reviewer": who,
            "review_pin": auth.pin(who, "manager"),
        }

    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind=KIND,
        object_key=digest([str(opp.id), str(cmd.entry)]),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )


def _rows(db, sid, kind):
    return db.execute(
        select(WorkRecord, WorkRecordRevision)
        .join(
            WorkRecordRevision,
            and_(
                WorkRecord.id == WorkRecordRevision.record_id,
                WorkRecord.revision == WorkRecordRevision.revision,
            ),
        )
        .where(WorkRecord.space_id == sid, WorkRecord.kind == kind)
        .order_by(WorkRecordRevision.created_at.desc())
        .execution_options(populate_existing=True)
    )


def _counts(db, sid):
    counts = {}
    for _, rev in _rows(db, sid, USE):
        r = rev.data
        if r["status"] != "reviewed":
            continue
        bucket = counts.setdefault(
            (r["method"], r["version"]), {"sample": 0, "rework": 0}
        )
        bucket["sample"] += 1
        bucket["rework"] += int(r["outcome"] == "rework")
    return counts


def _eligible(db, actor, ctx, record, method, region, alerts):
    opp, board, auth = ctx
    uid = str(actor.user_id)
    if (
        record.space_id != opp.space_id
        or record.opportunity_id == opp.id
        or method["status"] != "published"
        or method["stage"] != opp.stage
        or not ({method["job"], "manager"} & auth.roles)
        or method["region"] != region
        or uid not in method["audience"]
        or method["audience"][uid] != _roster(auth, uid)
        or alerts.get((str(record.id), record.revision), {}).get("rework", 0) >= 3
    ):
        return False
    if method["job"] == "sales" and opp.stage not in ("lead", "discovery", "qualified"):
        return False
    if method["job"] == "delivery" and not board["handoff"]:
        return False
    if method["job"] == "service" and not board["ticket"]:
        return False
    try:
        return _current(db, actor, _scope(db, actor, record.opportunity_id), method)
    except HTTPException as exc:
        if exc.status_code not in {403, 404, 409, 410, 422}:
            raise
        return False


def _use(db, actor, ctx, cmd):
    opp, board, auth = ctx
    record, revision = records.lookup(
        db,
        actor,
        opp.space_id,
        KIND,
        cmd.method_id,
        db.scalar(
            select(WorkRecord.opportunity_id).where(
                WorkRecord.id == cmd.method_id, WorkRecord.space_id == opp.space_id
            )
        ),
    )
    if record.revision != cmd.version or not _eligible(
        db, actor, ctx, record, revision.data, cmd.region, _counts(db, opp.space_id)
    ):
        raise HTTPException(404, "Method unavailable")
    uid = str(actor.user_id)
    anchors = links.targets(db, actor, ctx, revision.data["job"])
    target = links.bind(anchors, revision.data["job"], cmd.target)
    basis = digest(
        [
            board["revision"],
            board["signal"]["revision_id"],
            opp.revision,
            lessons.results(board),
        ]
    )

    def apply(_id, old):
        if cmd.action == "select":
            lessons.check(revision.data["job"] in auth.roles, "wrong_role", 403)
            lessons.check(not old and cmd.outcome == "unknown", "already_used")
            return {
                "id": str(_id),
                "method": str(record.id),
                "target": target,
                "version": cmd.version,
                "user": uid,
                "job": revision.data["job"],
                "status": "selected",
                "outcome": "unknown",
                "basis": basis,
                "pin": auth.pin(uid, revision.data["job"]),
                "at": datetime.now(UTC).isoformat(),
            }
        lessons.check(
            old
            and old["pin"] == auth.pin(old["user"], old["job"])
            and old["basis"] == basis,
            "stale",
        )
        if cmd.action == "verify":
            lessons.check(
                old["user"] == uid
                and old["status"] == "selected"
                and cmd.outcome != "unknown",
                "verify",
            )
            return {**old, "status": "verified", "outcome": cmd.outcome}
        lessons.check("manager" in auth.roles and uid != old["user"], "separation", 403)
        lessons.check(
            old["status"] == "verified" and cmd.outcome == old["outcome"], "feedback"
        )
        return {
            **old,
            "status": "reviewed",
            "reviewed_by": uid,
            "reviewer_pin": auth.pin(uid, "manager"),
        }

    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind=USE,
        object_key=digest(
            [str(opp.id), str(cmd.method_id), cmd.version, basis, target]
        ),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )


def _pilot(db, actor, ctx, cmd):
    opp, _, _ = ctx
    require_role(db, opp.space_id, actor, "owner")
    record, version = records.lookup(
        db, actor, opp.space_id, KIND, cmd.method_id, opp.id
    )
    method = version.data

    def apply(_id, old):
        if cmd.action == "stop":
            return {
                "method": str(record.id),
                "state": "stopped",
                "external": "not_connected",
                "operation": old.get("operation"),
            }
        lessons.check(
            cmd.consent
            and record.revision == cmd.version
            and _current(db, actor, ctx, method),
            "current_consent",
        )
        envelope = {
            "fields": method["fields"],
            "job": method["job"],
            "region": method["region"],
            "stage": method["stage"],
            "purpose": PURPOSE[method["job"]],
            "expires": method["expires"],
            "scope": digest([str(opp.space_id), method["audience"]]),
            "version": cmd.version,
        }
        sandbox = Rehearsal()
        token = sandbox.accept(envelope, enabled=True, consent=cmd.consent)
        pending = sandbox.status(token, envelope["scope"], digest(method["fields"]))
        sandbox.index(
            token, envelope["scope"], current=_current(db, actor, ctx, method)
        )
        readback = sandbox.status(token, envelope["scope"], digest(method["fields"]))
        sandbox.stop(token)
        return {
            "method": str(record.id),
            "state": "local_replay",
            "external": "not_connected",
            "operation": digest([str(record.id), envelope]),
            "accepted": pending,
            "readback": readback,
            "scope": envelope["scope"],
            "revision": cmd.version,
            "payload_digest": digest(envelope),
        }

    return records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=opp.id,
        kind=PILOT,
        object_key=str(record.id),
        command=cmd,
        role="owner",
        expected=cmd.expected_revision,
        create_data=apply,
    )


def change(db, actor, oid, cmd):
    ctx = _scope(db, actor, oid)
    lessons.sales.require_open_space(db, ctx[0].space_id)
    if isinstance(cmd, Apply):
        result = _use(db, actor, ctx, cmd)
    elif isinstance(cmd, Pilot):
        result = _pilot(db, actor, ctx, cmd)
    else:
        result = _review(db, actor, ctx, cmd)
    return {
        "revision": result["revision"],
        "id": result["id"],
        "status": result["data"].get("status") or result["data"].get("state"),
    }


def view(db, actor, oid, region, query):
    ctx = _scope(db, actor, oid)
    opp, board, auth = ctx
    who = str(actor.user_id)
    owner = (
        require_role(db, opp.space_id, actor, "reviewer").owner_user_id == actor.user_id
    )
    manager = "manager" in auth.roles
    _, source = lessons.entries(db, actor, opp)
    candidates = [
        {"id": r["id"], "job": r["job"]}
        for r in source
        if (manager or r["author"] == who)
        and r["status"] == "approved"
        and r["job"] in PURPOSE
        and lessons.current(db, actor, opp, r, board, auth)
    ]
    alerts = _counts(db, opp.space_id)
    own = []
    suggestions = []
    anchors = {}
    previous = records.documents(db, actor, opp.space_id, USE, oid)
    pilots = records.documents(db, actor, opp.space_id, PILOT, oid) if owner else []
    for rec, rev in _rows(db, opp.space_id, KIND):
        row = rev.data
        if rec.opportunity_id == oid:
            if who != row["editor"] and not manager:
                continue
            try:
                valid = _current(db, actor, ctx, row)
            except HTTPException:
                valid = False
            pilot = next(
                (
                    {"status": r["data"]["state"], "revision": r["revision"]}
                    for r in pilots
                    if r["data"]["method"] == str(rec.id)
                ),
                None,
            )
            own.append(
                {
                    "id": str(rec.id),
                    "revision": rev.revision,
                    **{
                        k: row[k]
                        for k in (
                            "entry",
                            "status",
                            "job",
                            "stage",
                            "region",
                            "fields",
                            "risk",
                            "expires",
                        )
                    },
                    "resolution": row.get("resolution"),
                    "comparisons": [
                        {
                            "id": str(other.id),
                            "revision": prior.revision,
                            "fields": prior.data["fields"],
                            "differences": [
                                k
                                for k in FIELDS
                                if prior.data["fields"][k] != row["fields"][k]
                            ],
                        }
                        for other, prior in _similar(db, actor, ctx, row)
                    ]
                    if manager and row["status"] == "draft"
                    else [],
                    "may_publish": manager
                    and who != row["editor"]
                    and row["status"] == "draft"
                    and not row["risk"],
                    "current": valid,
                    "pilot": pilot,
                    "alert": alerts.get((str(rec.id), rec.revision), {}).get(
                        "rework", 0
                    )
                    >= 3,
                }
            )
        elif (
            row["job"] in auth.roles
            or (manager and any(v["data"]["method"] == str(rec.id) for v in previous))
        ) and _eligible(db, actor, ctx, rec, row, region, alerts):
            if row["job"] not in anchors:
                anchors[row["job"]] = links.targets(db, actor, ctx, row["job"])
            if row["job"] != "sales" and not anchors[row["job"]]:
                continue
            suggestions.append(
                {
                    "id": str(rec.id),
                    "revision": rev.revision,
                    "fields": row["fields"],
                    "job": row["job"],
                    "expires": row["expires"],
                    "purpose": PURPOSE[row["job"]],
                    "targets": anchors[row["job"]],
                }
            )
    basis = digest(
        [
            board["revision"],
            board["signal"]["revision_id"],
            opp.revision,
            lessons.results(board),
        ]
    )
    indexes = {(r["id"], r["revision"]) for r in suggestions}
    suggestions = [
        s
        for s in suggestions
        if not query or _norm(query) in _norm(" ".join(s["fields"].values()))
    ]
    uses = [
        {
            "revision": r["revision"],
            "method_id": r["data"]["method"],
            "version": r["data"]["version"],
            "mine": r["data"]["user"] == who,
            "target": (r["data"].get("target") or {}).get("pin"),
            "status": r["data"]["status"]
            if r["data"]["basis"] == basis
            and (
                not r["data"].get("target")
                or r["data"]["target"]["pin"]
                in {a["pin"] for a in anchors.get(r["data"]["job"], [])}
            )
            and r["data"]["pin"] == auth.pin(r["data"]["user"], r["data"]["job"])
            and (r["data"]["method"], r["data"]["version"]) in indexes
            else "recheck",
            "outcome": r["data"]["outcome"],
        }
        for r in previous
        if r["data"]["user"] == who or manager
    ]
    return {
        "owner": owner,
        "manager": manager,
        "stage": opp.stage,
        "entries": candidates,
        "own": own,
        "suggestions": suggestions,
        "uses": uses,
        "recipients": [
            {"id": uid, "name": row["name"]} for uid, row in auth.users.items()
        ]
        if candidates
        else [],
        "memory": "local",
        "external_calls": 0,
    }
