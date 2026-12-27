"""Workspace jobs and project responsibilities overlay membership. They never grant source access."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import and_, select

from app.models.commercial_identity import CommercialCredential
from app.models.commercial_work_record import WorkRecord
from app.models.commercial_work_record import WorkRecordRevision as Revision
from app.models.decision_studio_entities import KnowledgeSpaceMembership as Member
from app.models.entities import User
from app.services import commercial_work_record as records
from app.services.commercial_business import _opportunity
from app.services.commercial_identity import require_role
from app.services.commercial_list_scope import project_list
from app.services.commercial_pilot import lock_space
from app.services.commercial_playbook import locked_opp
from app.services.commercial_r7_sales import require_open_space

ORG = "r21_organization"
STAFF = "r21_staffing"


def guard(ok, msg, status=422):
    if not ok:
        raise HTTPException(status, msg)


def clock():
    return datetime.now(UTC)


def directory(db, actor, sid):
    """Use membership IDs, not just user IDs. Removing and re-adding a member must not restore a grant."""
    space = require_role(db, sid, actor, "reviewer")
    eligible = {str(space.owner_user_id): "owner"}
    for mid, member_id in db.execute(
        select(Member.id, Member.member_id).where(
            Member.space_id == sid, Member.role.in_(("owner", "editor", "reviewer"))
        )
    ):
        try:
            eligible.setdefault(str(UUID(member_id)), str(mid))
        except ValueError:
            continue
    users = {}
    ids = [UUID(u) for u in eligible]
    for offset in range(0, len(ids), 250):
        for uid, name, persona in db.execute(
            select(User.id, User.name, CommercialCredential.persona)
            .join(CommercialCredential, CommercialCredential.user_id == User.id)
            .where(
                User.id.in_(ids[offset : offset + 250]),
                CommercialCredential.is_active.is_(True),
            )
        ):
            key = str(uid)
            users[key] = {
                "user_id": key,
                "name": name,
                "persona": persona,
                "pin": eligible[key],
            }
    return users


def load(db, sid, oid=None):
    # Selecting scalar columns ensures reads cannot use stale ORM objects.
    row = db.execute(
        select(WorkRecord.revision, Revision.data)
        .join(
            Revision,
            and_(
                Revision.record_id == WorkRecord.id,
                Revision.revision == WorkRecord.revision,
            ),
        )
        .where(
            WorkRecord.space_id == sid,
            WorkRecord.kind == (STAFF if oid else ORG),
            WorkRecord.object_key == str(oid or sid),
            WorkRecord.opportunity_id == oid,
        )
    ).first()
    return (row.revision, row.data) if row else (0, {})


def pin_ok(users, uid, item):
    return uid in users and item.get("pin") == users[uid]["pin"]


def effective(users, org, project, at):
    """Explicit denials at either scope win. A substitute cannot delegate inherited temporary authority."""
    project_only = set(project.get("members_only", []))
    jobs = {uid: {row["persona"]} - project_only for uid, row in users.items()}
    denied = {uid: set() for uid in users}
    backups = []
    for layer in (org, project):
        for uid, roles in layer.get("roles", {}).items():
            for job, entry in roles.items():
                if not pin_ok(users, uid, entry):
                    continue
                if entry["action"] == "deny":
                    denied[uid].add(job)
                elif layer is org and job in project_only:
                    continue
                elif entry["action"] == "grant":
                    jobs[uid].add(job)
                elif entry["action"] == "delegate":
                    backups.append((uid, job, entry))
    initial = {uid: roles - denied[uid] for uid, roles in jobs.items()}
    result = deepcopy(initial)
    for uid, job, entry in backups:
        donor = entry["from_id"]
        if (
            job in initial.get(donor, set())
            and entry["from_pin"] == users[donor]["pin"]
            and entry["from_epoch"]
            == assignment_epoch(org, project if entry["project"] else {}, donor, job)
            and job not in denied[uid]
            and datetime.fromisoformat(entry["start"])
            <= at
            < datetime.fromisoformat(entry["end"])
        ):
            result[uid].add(job)
    return result


def project_roles(db, actor, opp, user_id=None):
    """Callers must authorize this opportunity and its sources before requesting this role check."""
    users = directory(db, actor, opp.space_id)
    jobs = effective(
        users, load(db, opp.space_id)[1], load(db, opp.space_id, opp.id)[1], clock()
    )
    return jobs.get(str(user_id or actor.user_id), set())


def can_act(db, actor, opp, job):
    return job in project_roles(db, actor, opp)


def require_project_role(db, actor, opp, *roles):
    guard(
        project_roles(db, actor, opp).intersection(roles), "project_job_required", 403
    )


def scoped_personnel(db, actor, sid, oid=None):
    # All selected permissions stay local to this request. The inbox contains many opportunities.
    users = directory(db, actor, sid)
    org = load(db, sid)[1]
    q = (
        select(WorkRecord.opportunity_id, Revision.data)
        .join(
            Revision,
            and_(
                Revision.record_id == WorkRecord.id,
                Revision.revision == WorkRecord.revision,
            ),
        )
        .where(WorkRecord.space_id == sid, WorkRecord.kind == STAFF)
    )
    if oid:
        q = q.where(WorkRecord.opportunity_id == oid)
    return users, org, dict(db.execute(q).all())


def assigned(snapshot, oid, role="sa", at=None):
    users, org, by_project = snapshot
    roles = effective(users, org, by_project.get(oid, {}), at or clock())
    return {uid for uid, values in roles.items() if role in values}


def admin(db, actor, sid):
    try:
        require_role(db, sid, actor, "owner")
        return True
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        return False


def read(db, actor, sid, oid=None):
    from app.services.commercial_people_schedule import profile_of

    users = directory(db, actor, sid)
    is_owner = admin(db, actor, sid)
    rev, org = load(db, sid)
    if oid:
        rev, local = load(db, sid, oid)
    else:
        local = {}
    layer = local if oid else org
    now = clock()
    jobs = effective(users, org, local, now)
    members = []
    for uid, row in users.items():
        unit = org.get("placements", {}).get(uid, {})
        active = {}
        if is_owner or uid == str(actor.user_id):
            for job, grant in layer.get("roles", {}).get(uid, {}).items():
                if pin_ok(users, uid, grant):
                    active[job] = {
                        k: v
                        for k, v in grant.items()
                        if k not in {"pin", "from_pin", "from_epoch", "project"}
                    }
        shift = profile_of(users, org, uid)
        members.append(
            {
                "user_id": uid,
                "name": row["name"],
                "persona": row["persona"],
                "unit_id": unit.get("unit_id") if pin_ok(users, uid, unit) else None,
                "roles": sorted(jobs[uid]),
                "assignments": active,
                "shift": {k: v for k, v in shift.items() if k != "pin"}
                if shift and is_owner and not oid
                else None,
            }
        )
    require_role(db, sid, actor, "owner" if is_owner else "reviewer")
    return {
        "revision": rev,
        "members_only": local.get("members_only", []),
        "escalation": {k: v for k, v in org.get("escalation", {}).items() if k != "pin"}
        if is_owner and not oid
        else None,
        "as_of": now,
        "admin": is_owner,
        "units": org.get("units", {}),
        "members": sorted(members, key=lambda m: (m["name"], m["user_id"])),
        "my_roles": sorted(jobs.get(str(actor.user_id), set())),
        "history": layer.get("events", []) if is_owner else [],
    }


def project_read(db, actor, oid):
    with project_list(db, actor, oid) as scope:
        return read(db, actor, scope.opp.space_id, oid)


def change_unit(data, cmd, users):
    units = data.setdefault("units", {})
    key = str(cmd.unit_id) if cmd.unit_id else None
    guard(not key or key in units, "unknown_unit")
    if cmd.action == "delete_unit":
        guard(
            not any(u["parent_id"] == key for u in units.values())
            and not any(
                m["unit_id"] == key and pin_ok(users, uid, m)
                for uid, m in data.get("placements", {}).items()
            ),
            "unit_not_empty",
            409,
        )
        del units[key]
    elif cmd.action == "move":
        uid = str(cmd.user_id)
        guard(uid in users, "active_member_required")
        data.setdefault("placements", {})[uid] = {
            "unit_id": key,
            "pin": users[uid]["pin"],
        }
    else:
        parent = str(cmd.parent_id) if cmd.parent_id else None
        guard(not parent or parent in units, "unknown_parent")
        guard(
            not any(
                k != key
                and u["name"].casefold() == cmd.name.casefold()
                and u["parent_id"] == parent
                for k, u in units.items()
            ),
            "duplicate_unit",
            409,
        )
        cur = parent
        while cur:
            guard(cur != key, "cyclic_unit")
            cur = units[cur]["parent_id"]
        key = key or str(uuid4())
        units[key] = {"parent_id": parent, "name": cmd.name}
    return key


def assignment_epoch(org, project, uid, job):
    return [
        layer.get("job_updates", {}).get(uid, {}).get(job) for layer in (org, project)
    ] + [project.get("scope_updates", {}).get(job)]


def change_job(data, cmd, users, inherited, now, project=False):
    uid = str(cmd.user_id)
    job = cmd.role
    data.setdefault("job_updates", {}).setdefault(uid, {})[job] = str(uuid4())
    grants = data.setdefault("roles", {}).setdefault(uid, {})
    if cmd.action == "revoke":
        guard(job in grants, "no_local_assignment", 409)
        del grants[job]
        return
    guard(uid in users, "active_member_required")
    entry = {"action": cmd.action, "pin": users[uid]["pin"]}
    if cmd.action == "delegate":
        donor = str(cmd.from_id)
        guard(donor in users and donor != uid, "invalid_delegator")
        guard(
            cmd.start < cmd.end
            and cmd.end > now
            and cmd.end - cmd.start <= timedelta(days=90),
            "invalid_window",
        )
        for layer in (inherited, data):
            previous = layer.get("roles", {}).get(donor, {}).get(job, {})
            guard(
                not (
                    pin_ok(users, donor, previous)
                    and previous.get("action") == "delegate"
                ),
                "delegation_chain",
            )
        guard(
            job
            in effective(
                users, inherited if project else data, data if project else {}, now
            )[donor],
            "delegator_lacks_job",
        )
        entry.update(
            from_id=donor,
            from_pin=users[donor]["pin"],
            from_epoch=assignment_epoch(
                inherited if project else data, data if project else {}, donor, job
            ),
            project=project,
            start=cmd.start.astimezone(UTC).isoformat(),
            end=cmd.end.astimezone(UTC).isoformat(),
        )
    grants[job] = entry


def save(db, actor, cmd, *, sid=None, oid=None):
    if oid:
        sid = _opportunity(db, actor, oid, "owner").space_id
    require_role(db, sid, actor, "owner")
    if cmd.action in {"revoke", "deny"}:
        lock_space(db, sid)
    else:
        require_open_space(db, sid)
    if oid:
        locked_opp(db, actor, oid)

    def apply(_id, old):
        data = deepcopy(old)
        now = clock()
        users = directory(db, actor, sid)
        entry = {
            "actor_id": str(actor.user_id),
            "at": now.isoformat(),
            "action": cmd.action,
            "revision": cmd.expected_revision + 1,
        }
        if cmd.action in {"move", "unit", "delete_unit"}:
            entry["unit_id"] = change_unit(data, cmd, users)
        elif cmd.action in ("shift", "escalation"):
            from app.services.commercial_people_schedule import update as set_schedule

            set_schedule(data, cmd, users)
        elif cmd.action == "scope":
            members_only = set(data.get("members_only", []))
            if cmd.members_only != (cmd.role in members_only):
                data.setdefault("scope_updates", {})[cmd.role] = str(uuid4())
            if cmd.members_only:
                members_only.add(cmd.role)
            else:
                members_only.discard(cmd.role)
            data["members_only"] = sorted(members_only)
            entry["members_only"] = cmd.members_only
        else:
            inherited = load(db, sid)[1] if oid else {}
            change_job(data, cmd, users, inherited, now, project=bool(oid))
        for field in ("name", "user_id", "role", "from_id"):
            if getattr(cmd, field, None) is not None:
                entry[field] = str(getattr(cmd, field))
        data["events"] = (data.get("events", []) + [entry])[-40:]
        return data

    records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=oid,
        kind=STAFF if oid else ORG,
        object_key=str(oid or sid),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
        role="owner",
    )
    return project_read(db, actor, oid) if oid else read(db, actor, sid)
