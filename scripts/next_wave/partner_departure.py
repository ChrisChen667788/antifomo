"""Synthetic partner-only local session retirement. Deliberately in-memory only."""

import json
import secrets
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from app.api.commercial_bidroom import DB, Actor, BidRoute, private
from app.models.commercial_identity import (
    CommercialCredential as Credential,
)
from app.models.commercial_identity import (
    CommercialSession as Login,
)
from app.models.commercial_work_record import WorkRecord
from app.models.commercial_work_record import WorkRecordRevision as Revision
from app.models.decision_studio_entities import KnowledgeSpaceMembership as Member
from app.services import commercial_people as people
from app.services import commercial_v5_org as org
from app.services import commercial_work_record as records
from app.services.commercial_identity import bootstrap_identity, require_role
from app.services.commercial_pilot import lock_space
from app.services.commercial_runtime import digest
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import column, func, inspect, select, table, update
from sqlalchemy.pool import StaticPool

router = APIRouter(
    prefix="/api/commercial/spaces/{space_id}/review-lab",
    route_class=BidRoute,
    dependencies=[Depends(private)],
    tags=["partner-departure"],
)
KIND = "wave_partner_local_exit"


def check(ok, status=409):
    if not ok:
        raise HTTPException(status, {"code": "partner_departure_rejected"})


def memory_only(db):
    engine = db.get_bind()
    check(
        engine.dialect.name == "sqlite"
        and engine.url.database in (None, "", ":memory:")
        and isinstance(engine.pool, StaticPool),
        403,
    )
    check(
        all(
            not file
            for _, _, file in db.connection().exec_driver_sql("PRAGMA database_list")
        ),
        403,
    )
    return engine


class LocalLab:
    """Fixture-only enrollment. Existing credentials cannot be nominated via HTTP."""

    def __init__(self, db):
        self.engine = memory_only(db)
        self.accounts = {}

    def provision(self, db, sid: UUID, organization: UUID):
        check(memory_only(db) is self.engine, 403)
        username = "lab.partner." + uuid4().hex
        password = secrets.token_urlsafe(24)
        user, _ = bootstrap_identity(
            db,
            username=username,
            password=password,
            name="Synthetic partner",
            space_id=sid,
            role="reviewer",
        )
        membership = db.scalar(
            select(Member.id).where(
                Member.space_id == sid, Member.member_id == str(user.id)
            )
        )
        self.accounts[user.id] = (sid, organization, username, membership)
        return user.id, {"username": username, "password": password}


class Subject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    organization: UUID
    member: UUID


class Preview(Subject):
    action: Literal["preview"]


class Retire(Subject):
    action: Literal["revoke"]
    confirmed: StrictBool
    stamp: str = Field(pattern="^[a-f0-9]{64}$")
    idempotency_key: str = Field(pattern="^[A-Za-z0-9_-]{1,64}$")


Command = Annotated[Preview | Retire, Field(discriminator="action")]


def previous_partner(db, row, enterprise, m, users):
    # A proposal or a never-enabled entry cannot count as a verified departure.
    previous = db.scalars(
        select(Revision.data)
        .where(
            Revision.record_id == UUID(row["id"]), Revision.revision < row["revision"]
        )
        .order_by(Revision.revision.desc())
    )
    mid = m["id"]
    for state in previous:
        before = (
            state["organizations"].get(enterprise["id"], {}).get("members", {}).get(mid)
        )
        if before != m:
            break
    else:
        before = None
    check(
        before
        and before["enabled"]
        and before["role"] == "partner"
        and {**before, "enabled": False, "epoch": before["epoch"] + 1} == m
    )
    subject = org.identity(enterprise, before, users)
    check(subject and not org.stale(enterprise, before, org.clock()))
    invitations = [r for r in enterprise["invitations"].values() if r["member"] == mid]
    check(
        len({i["partner"] for i in invitations}) == 1
        and all(
            i["identity"] == subject and i["epoch"] == before["epoch"]
            for i in invitations
        )
    )
    for other in row["data"]["organizations"].values():
        for ident, entry in other["members"].items():
            if (other["id"], ident) == (enterprise["id"], mid):
                continue
            check(
                entry["account"] != m["account"]
                and other["identities"].get(ident, {}).get("natural") != subject
            )
    for field in ("duties", "emergency", "shifts", "loans", "moves", "groups"):
        check(mid not in json.dumps(enterprise.get(field)))
    return subject


def partner_only(db, sid, uid, users, workspace, projects):
    key = str(uid)
    # The legacy account has an implicit persona. Require explicit denial of
    # internal duties, including workspace defaults and delegated future jobs.
    for layer in [workspace, *projects.values()]:
        jobs = people.effective(
            users, workspace, layer if layer is not workspace else {}, people.clock()
        )
        check(jobs.get(key, set()) <= {"partner"})
        roles = layer.get("roles", {})
        for name, grant in roles.get(key, {}).items():
            check(
                grant["action"] == "deny"
                or (name == "partner" and grant["action"] == "grant")
            )
        check(
            not any(
                g.get("from_id") == key
                for entries in roles.values()
                for g in entries.values()
            )
        )
        check(
            all(
                key not in layer.get(k, {})
                for k in ("placements", "shifts", "profiles")
            )
        )
    # Conservative in this disposable schema: even another direct ownership
    # reference or a third party's current assignment blocks retirement.
    skip = {Credential.__tablename__, Login.__tablename__, Revision.__tablename__}
    schema = inspect(db.connection())
    for name in schema.get_table_names():
        if name in skip:
            continue
        for fk in schema.get_foreign_keys(name):
            if fk["referred_table"] == "users":
                for field in fk["constrained_columns"]:
                    ref = table(name, column(field)).c[field]
                    check(
                        db.scalar(
                            select(ref)
                            .where(func.lower(func.replace(ref, "-", "")) == uid.hex)
                            .limit(1)
                        )
                        is None
                    )
    for kind, space, data in db.execute(
        select(WorkRecord.kind, WorkRecord.space_id, Revision.data).join(
            Revision,
            (Revision.record_id == WorkRecord.id)
            & (Revision.revision == WorkRecord.revision),
        )
    ):
        if space == sid and kind in {org.KIND, people.ORG, people.STAFF}:
            continue
        check(key not in json.dumps(data))


@router.post("/partner-departure")
def depart(space_id: UUID, cmd: Command, request: Request, db: DB, actor: Actor):
    lab = getattr(request.app.state, "partner_departure_lab", None)
    check(isinstance(lab, LocalLab) and memory_only(db) is lab.engine, 403)
    space = require_role(db, space_id, actor, "owner")
    check(space.owner_user_id == actor.user_id and actor.session_id, 403)
    lock_space(db, space_id)
    row = org.state(db, actor, space_id)
    enterprise = row["data"].get("organizations", {}).get(str(cmd.organization))
    check(enterprise and not enterprise["paused"], 403)
    m = enterprise["members"].get(str(cmd.member))
    check(m and m["role"] == "partner" and m["enabled"] is False)
    uid = UUID(m["account"])
    check(uid != actor.user_id and uid in lab.accounts, 403)
    enrollment = lab.accounts[uid]
    credential = db.get(Credential, uid, populate_existing=True)
    check(credential and credential.is_active and credential.persona == "sales")
    memberships = db.scalars(
        select(Member).where(
            func.lower(func.replace(Member.member_id, "-", "")) == uid.hex
        )
    ).all()
    check(
        len(memberships) == 1
        and memberships[0].role == "reviewer"
        and memberships[0].space_id == space_id
    )
    check(
        enrollment
        == (space_id, cmd.organization, credential.username, memberships[0].id)
        and m["pin"] == str(memberships[0].id)
    )
    users, workspace, projects = people.scoped_personnel(db, actor, space_id)
    check(org.member(enterprise, users, actor) and str(uid) in users, 403)
    subject = previous_partner(db, row, enterprise, m, users)
    partner_only(db, space_id, uid, users, workspace, projects)
    active = (Login.user_id == uid) & Login.revoked_at.is_(None)
    sessions = sorted(str(i) for i in db.scalars(select(Login.id).where(active)))
    stamp = digest(
        [
            str(actor.session_id),
            str(space_id),
            str(cmd.organization),
            m,
            subject,
            row["revision"],
            sessions,
        ]
    )
    if isinstance(cmd, Preview):
        return {"stamp": stamp, "sessions": len(sessions), "local_only": True}
    check(cmd.confirmed and secrets.compare_digest(cmd.stamp, stamp))

    def revoke(_id, old):
        check(not old)
        now = datetime.now(UTC)
        check(
            db.execute(
                update(Credential)
                .where(Credential.user_id == uid, Credential.is_active.is_(True))
                .values(is_active=False)
            ).rowcount
            == 1
        )
        check(
            db.execute(update(Login).where(active).values(revoked_at=now)).rowcount
            == len(sessions)
        )
        return {
            "at": now.isoformat(),
            "organization": str(cmd.organization),
            "member": str(cmd.member),
            "epoch": m["epoch"],
            "revoked_sessions": len(sessions),
        }

    result = records.write(
        db,
        actor,
        space_id=space_id,
        opportunity_id=None,
        kind=KIND,
        object_key=digest([str(uid), m["pin"]]),
        expected=0,
        role="owner",
        command=cmd,
        create_data=revoke,
    )
    check(not db.get(Credential, uid, populate_existing=True).is_active)
    return {
        "local_only": True,
        "disabled": True,
        "revoked_sessions": result["data"]["revoked_sessions"],
    }
