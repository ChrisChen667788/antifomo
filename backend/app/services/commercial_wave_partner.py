"""Native invitation binding alongside the existing project and source ACL."""

from copy import deepcopy

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_work_record import WorkRecord
from app.services import commercial_bidroom as bids
from app.services import commercial_business as business
from app.services import commercial_people as people
from app.services import commercial_v5_org as org
from app.services import commercial_wave_partner_policy as policy
from app.services import commercial_work_record as records
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_wave_partner_policy import allow, expect

KIND = "wave_partner_2"


def contexts(db, actor, opp, lock=False):
    sid = opp.space_id
    oid = str(opp.id)
    if lock:
        db.scalar(
            select(WorkRecord.revision)
            .where(
                WorkRecord.space_id == sid,
                WorkRecord.kind == org.KIND,
                WorkRecord.object_key == str(sid),
            )
            .with_for_update()
        )
    ref, _ = org.project(db, actor, sid, oid)
    users = people.directory(db, actor, sid)
    organizations = org.state(db, actor, sid)["data"].get("organizations", {})
    now = org.clock()
    result = {}
    for organization in organizations.values():
        if organization.get("paused") or organization["projects"].get(oid) != ref:
            continue
        me = org.member(organization, users, actor)
        if (
            not me
            or not (subject := org.identity(organization, me, users))
            or org.stale(organization, me, now)
        ):
            continue
        active = {
            iid: i
            for iid, i in organization["invitations"].items()
            if i["project"] == oid
            and i["reference"] == ref
            and org.verify_access(organization, i, now, users)
        }
        for iid, inv in active.items():
            if me["role"] == "partner":
                if me["id"] != inv["member"] or subject != inv["identity"]:
                    continue
            elif (
                me["role"] not in ("manager", "reviewer") or subject == inv["identity"]
            ):
                continue
            agreement = organization["agreements"][inv["agreement"]]
            cutoff = min(
                org.dt(inv["until"]),
                org.dt(agreement["until"]),
                org.dt(inv.get("cutoff") or inv["until"]),
            )
            award = organization["awards"].get(inv["key"])
            contested = (
                sum(
                    1
                    for i in active.values()
                    if i["key"] == inv["key"] and i.get("claimed")
                )
                > 1
            )
            if (
                now >= cutoff
                or (award and award["invite"] != iid)
                or (contested and not award)
            ):
                continue
            if (
                not inv["lot"].strip()
                or "read" not in inv["actions"]
                or any(agreement[k] != inv[k] for k in ("region", "product", "partner"))
            ):
                continue
            result[iid] = policy.Access(
                organization, users, me, iid, inv, now, bool(award), cutoff
            )
    return result


def audit(c, scope):
    keys = ["at", "side", "kind", "version", "right"]
    if c.host:
        keys.extend(["id", "member"])
    return {
        "audience": "host" if c.host else "partner",
        "lot": c.item["lot"],
        "events": [{k: e[k] for k in keys if k in e} for e in scope["events"]],
    }


def project(c, scope):
    status = c.status(scope)
    if not c.host and status not in ("active", "pending"):
        return None
    view = {
        "invite": c.invite,
        "lot": c.item["lot"],
        "issuer": c.organization["name"],
        "enterprise": c.agreement["name"],
        "host": c.host,
        "until": c.cutoff.isoformat(),
        "status": status,
        "can_bind": c.me["role"] == "manager" and status == "unbound",
    }
    if c.host:
        view.update(
            recipient=c.organization["members"][c.item["member"]]["display"],
            native=sorted(c.native),
            process=c.item["process"],
        )
    if not scope:
        return view
    view.update(
        template=scope["template"],
        host_registration=scope["registry"][c.organization["id"]],
    )
    if c.host:
        view["partner_registration"] = scope["registry"][c.item["partner"]]
    if c.host or status == "active":
        view["audit"] = audit(c, scope)
    if status == "active":
        grants, temporary = c.grants(scope)
        view.update(actions=sorted(grants), temporary=temporary)
        file = scope.get("file")
        if file and not file.get("withdrawn"):
            view["file"] = {k: file[k] for k in ("link", "version", "acknowledged")}
    return view


def exposure(db, actor, oid, ctx):
    inventory = []
    legacy = set()
    for c in ctx.values():
        if not c.host:
            continue
        legacy.add(c.item["lot"])
        for identifier, row in c.organization["requests"].items():
            if row["invite"] == c.invite:
                inventory.append(
                    {"lot": c.item["lot"], "type": "request", "reference": identifier}
                )
    books_available = True
    try:
        books = bids.read(db, actor, oid)["books"]
    except HTTPException as exc:
        if exc.status_code not in (403, 404, 409, 410):
            raise
        books_available = False
    else:
        inventory.extend(
            {"lot": item["lot"], "type": "bid", "reference": item["id"]}
            for item in books
        )
    return {
        "legacy_lots": sorted(legacy | {x["lot"] for x in inventory}),
        "not_inherited": inventory,
        "books_checked": books_available,
    }


def read(db, actor, oid):
    opp = business._opportunity(db, actor, oid, "reviewer")
    ctx = contexts(db, actor, opp)
    rows = records.documents(db, actor, opp.space_id, KIND, oid, object_key=str(oid))
    scopes = rows[0]["data"]["scopes"] if rows else {}
    items = [v for key, c in ctx.items() if (v := project(c, scopes.get(key)))]
    result = {
        "protocol": policy.SCHEMA,
        "as_of": org.clock().isoformat(),
        "revision": rows[0]["revision"] if rows and items else 0,
        "items": items,
        "external_delivery": False,
    }
    if any(c.host for c in ctx.values()):
        result["migration"] = exposure(db, actor, oid, ctx)
    return result


def update(db, actor, oid, cmd):
    try:
        params = policy.INPUTS[cmd.action].model_validate(cmd.params)
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422, {"code": "partner_invalid_request"}) from None
    opp = business._opportunity(db, actor, oid, "reviewer")
    sid = opp.space_id
    require_open_space(db, sid)
    key = str(params.invite)
    c = contexts(db, actor, opp, lock=True).get(key)
    allow(c)
    if cmd.action in ("open", "audit"):
        rows = records.documents(db, actor, sid, KIND, oid, object_key=str(oid))
        scope = rows[0]["data"]["scopes"].get(key) if rows else None
        allow(
            scope and (c.status(scope) == "active" or cmd.action == "audit" and c.host)
        )
        expect(rows[0]["revision"] == cmd.revision)
        if cmd.action == "audit":
            return audit(c, scope)
        file = policy.valid_file(scope, params)
        return {name: file[name] for name in ("body", "version", "checksum")}

    def change(_id, old):
        data = deepcopy(old)
        scopes = data.setdefault("scopes", {})
        policy.apply(scopes, c, cmd.action, params)
        return data

    try:
        records.write(
            db,
            actor,
            space_id=sid,
            opportunity_id=oid,
            kind=KIND,
            object_key=str(oid),
            expected=cmd.revision,
            command=cmd,
            create_data=change,
        )
    except (TypeError, ValueError, UnicodeError):
        raise HTTPException(422, {"code": "partner_invalid_request"}) from None
    # Always rebuild a fresh projection instead of returning a stored replay.
    return read(db, actor, oid)
