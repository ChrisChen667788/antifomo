"""Isolated V5 organization shadow ledger. Never delivers events or changes legacy ACLs."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from graphlib import CycleError, TopologicalSorter
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_work_record import WorkRecord
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_people as people
from app.services import commercial_v5_exchange as exchange
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

KIND = "v5_org_shadow"


def clock():
    return datetime.now(UTC)


def uid():
    return str(uuid4())


def dt(value):
    return datetime.fromisoformat(value)


def ensure(ok, code="invalid", status=422):
    if not ok:
        raise HTTPException(status, {"code": "org_" + code})


def authorize(ok):
    ensure(ok, "access", 403)


def current(value, at):
    return value and dt(value["until"]) > at and not value.get("revoked")


def resolve(local, zone, offset):
    try:
        naive = dt(local)
        tz = ZoneInfo(zone)
        ensure(naive.tzinfo is None, "local_time")
        candidates = {}
        for fold in (0, 1):
            zoned = naive.replace(tzinfo=tz, fold=fold)
            instant = zoned.astimezone(UTC)
            if instant.astimezone(tz).replace(tzinfo=None) == naive:
                candidates[int(zoned.utcoffset().total_seconds() // 60)] = instant
        ensure(candidates, "gap")
        if offset is None:
            ensure(len(candidates) == 1, "ambiguous")
            offset = next(iter(candidates))
        ensure(offset in candidates, "offset")
        return candidates[offset]
    except (ValueError, OverflowError, ZoneInfoNotFoundError):
        ensure(False, "local_time")


def split(command):
    first = resolve(command.starts, command.zone, command.start_offset)
    last = resolve(command.ends, command.zone, command.end_offset)
    ensure(first < last <= first + timedelta(days=7), "interval")
    tz = ZoneInfo(command.zone)
    pieces = []
    start = first
    while start < last:
        local = start.astimezone(tz)
        midnight = (local + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        end = min(midnight.astimezone(UTC), last)
        ensure(start < end, "interval")
        pieces.append(
            {
                "day": local.date().isoformat(),
                "starts": start.isoformat(),
                "ends": end.isoformat(),
                "offset": int(local.utcoffset().total_seconds() // 60),
            }
        )
        start = end
    return pieces


def overlap(a, b):
    return dt(a["starts"]) < dt(b["ends"]) and dt(b["starts"]) < dt(a["ends"])


def state(db, actor, sid):
    rows = records.documents(db, actor, sid, KIND, object_key=str(sid))
    return rows[0] if rows else {"revision": 0, "data": {}}


def historical(db, sid):
    return {
        str(r.id): r.revision
        for r in db.scalars(
            select(WorkRecord).where(
                WorkRecord.space_id == sid, WorkRecord.kind != KIND
            )
        )
    }


def live(m, users):
    return bool(
        m
        and m["enabled"]
        and m.get("pin") == users.get(m["account"], {}).get("pin")
        and m.get("pin")
    )


def member(org, users, actor):
    return next(
        (
            r
            for r in org["members"].values()
            if r["account"] == str(actor.user_id) and live(r, users)
        ),
        None,
    )


def unit(org, m, at):
    return next(
        (
            r["unit"]
            for r in reversed(org["moves"])
            if r["member"] == m["id"] and dt(r["starts"]) <= at < dt(r["ends"])
        ),
        m["unit"],
    )


def identity(org, m, users):
    entry = org["identities"].get(m["id"])
    if not entry or entry["epoch"] != m["epoch"] or not live(m, users):
        return None
    reviewer = org["members"].get(entry["reviewer"])
    if not live(reviewer, users) or reviewer["epoch"] != entry["review_epoch"]:
        return None
    return entry["natural"]


def stale(org, m, at):
    return any(
        dt(a["until"]) <= at and m["id"] in a["epochs"] and m["id"] not in a["reviewed"]
        for a in org["audits"].values()
    )


def project(db, actor, sid, oid):
    opp = business._opportunity(db, actor, UUID(oid), "reviewer")
    authorize(opp.space_id == sid and bool(people.project_roles(db, actor, opp)))
    sig = intel.get_signal(db, actor, opp.signal_id)
    return {
        "account": str(opp.account_id),
        "source": sig["revision_id"],
        "revision": opp.revision,
    }, sig


def init(name, org_id, owner, users):
    ident = uid()
    admin = {
        "id": ident,
        "subject": uid(),
        "epoch": 1,
        "external": "owner",
        "source": "local",
        "display": users[owner]["name"],
        "account": owner,
        "unit": "HQ",
        "role": "manager",
        "enabled": True,
        "pin": users[owner]["pin"],
    }
    return {
        "id": org_id,
        "name": name,
        "authority": 1,
        "members": {ident: admin},
        "watermarks": {},
        "proposals": {},
        "moves": [],
        "identities": {},
        "projects": {},
        "duties": {},
        "emergency": {},
        "audits": {},
        "shifts": {},
        "loans": {},
        "events": [],
        "agreements": {},
        "invitations": {},
        "awards": {},
        "groups": {},
        "requests": {},
        "legacy": {},
        "paused": False,
    }


def directory(org, row, users):
    source = row["source"]
    ensure(
        source != "local" and row["watermark"] > org["watermarks"].get(source, -1),
        "watermark",
        409,
    )
    accounts = {r["account"]: r for r in org["members"].values()}
    existing = {r["external"]: r for r in accounts.values() if r["source"] == source}
    seen = set()
    changes = []
    for item in row["members"]:
        account = item["account"]
        prev = existing.get(item["external"])
        ensure(
            item["external"] not in seen
            and account in users
            and accounts.get(account) == prev
            and (not prev or prev["account"] == account),
            "directory",
        )
        seen.add(item["external"])
        item.update(pin=users[account]["pin"], source=source)
        if prev and all(prev.get(k) == v for k, v in item.items()):
            continue
        next_entry = {
            **item,
            "subject": prev["subject"] if prev else uid(),
            "id": prev["id"] if prev else uid(),
            "epoch": 1,
        }
        if prev:
            next_entry["epoch"] = prev["epoch"] + int(
                any(prev[k] != v for k, v in item.items() if k != "display")
            )
        changes.append(next_entry)
        accounts[account] = next_entry
    if row["complete"]:
        changes.extend(
            {**p, "enabled": False, "epoch": p["epoch"] + 1}
            for key, p in existing.items()
            if key not in seen and p["enabled"]
        )
    return changes


def verify_access(org, inv, at, users):
    m = org["members"][inv["member"]]
    return bool(
        current(inv, at)
        and current(org["agreements"][inv["agreement"]], at)
        and inv["epoch"] == m["epoch"]
        and live(m, users)
        and identity(org, m, users) == inv["identity"]
        and not stale(org, m, at)
    )


def coverage(shift, loan):
    start = dt(loan["starts"])
    for slot in shift["segments"]:
        if not slot.get("leave") and dt(slot["starts"]) <= start < dt(slot["ends"]):
            start = dt(slot["ends"])
    return start >= dt(loan["ends"])


def available(org, l, at, users):
    shift = org["shifts"][l["shift"]]
    person = org["members"][shift["member"]]
    return bool(
        not org["paused"]
        and dt(l["starts"]) > at
        and live(person, users)
        and shift["epoch"] == person["epoch"]
        and coverage(shift, l)
        and not any(
            o.get("booked")
            and org["shifts"][o["shift"]]["member"] == person["id"]
            and overlap(l, o)
            for o in org["loans"].values()
        )
    )


def write(db, actor, sid, cmd):
    require_open_space(db, sid)
    who = str(actor.user_id)
    org_id = str(cmd.organization)
    change = cmd.change
    row = change.model_dump(mode="json")
    kind = change.kind

    def apply(_key, old):
        users = people.directory(db, actor, sid)
        data = deepcopy(old)
        orgs = data.setdefault("organizations", {})
        at = clock()
        now = at.isoformat()
        if kind == "init":
            require_role(db, sid, actor, "owner")
            ensure(org_id not in orgs and not cmd.authority_revision, "duplicate", 409)
            orgs[org_id] = init(change.name, org_id, who, users)
            return data
        org = orgs.get(org_id)
        authorize(org)
        me = member(org, users, actor)
        authorize(me)
        ensure(org["authority"] == cmd.authority_revision, "stale", 409)
        ensure(not org["paused"] or kind == "resume", "paused", 409)
        mid = me["id"]
        manager = me["role"] == "manager"
        reviewer = me["role"] in ("manager", "reviewer")
        if me["role"] == "partner":
            authorize(kind in ("supply", "claim", "report"))
        if kind in ("verify", "approve", "attest", "review", "sign", "authorise"):
            authorize(reviewer)
        elif kind not in ("use", "receive", "supply", "claim", "report", "accept"):
            authorize(manager)
        if kind in (
            "approve",
            "report",
            "accept",
            "sign",
            "deliver",
            "package",
            "rate",
            "dispatch",
            "authorise",
            "dispatch_event",
            "use",
            "review",
            "attest",
            "award",
            "invite",
            "emergency",
            "supply",
            "claim",
        ):
            authorize(not stale(org, me, at))

        def valid(key):
            m = org["members"].get(key)
            authorize(live(m, users))
            return m

        def independent(other):
            mine = identity(org, me, users)
            theirs = identity(org, other, users)
            authorize(mine and theirs and mine != theirs)

        event = {
            "id": uid(),
            "kind": kind,
            "at": now,
            "organization": org_id,
            "authority_revision": org["authority"],
            "membership": mid,
            "subject": me["subject"],
            "epoch": me["epoch"],
            "role": me["role"],
            "unit": unit(org, me, at),
            "delivery": "disabled",
            "decision": "allowed",
        }
        changed = False
        oid = row.get("project")
        if oid:
            ref, _ = project(db, actor, sid, oid)
            if kind == "project":
                ensure(
                    not any(
                        oid in o["projects"] for o in orgs.values() if o is not org
                    ),
                    "project",
                    409,
                )
                org["projects"][oid] = ref
            else:
                authorize(org["projects"].get(oid) == ref)
            event.update(project=oid, reference=ref)
        if kind == "backup":
            require_role(db, sid, actor, "owner")
            org["backup"] = historical(db, sid)
        elif kind == "backfill":
            require_role(db, sid, actor, "owner")
            ensure(org.get("backup") == historical(db, sid), "backup", 409)
            ensure(len(orgs) == 1, "ambiguous", 409)
            org["legacy"] = dict(org["backup"])
        elif kind == "rollback":
            require_role(db, sid, actor, "owner")
            org.update(paused=True, legacy={})
        elif kind == "resume":
            require_role(db, sid, actor, "owner")
            org["paused"] = False
        elif kind in ("directory", "move"):
            if kind == "directory":
                require_role(db, sid, actor, "owner")
                proposal = {
                    "source": row["source"],
                    "watermark": row["watermark"],
                    "changes": directory(org, row, users),
                }
            else:
                person = valid(row["member"])
                ensure(
                    change.starts < change.ends
                    and change.ends > at
                    and not any(
                        p["member"] == person["id"] and overlap(p, row)
                        for p in org["moves"]
                    ),
                    "interval",
                )
                proposal = {
                    "move": row,
                    "affected": [
                        k
                        for k, d in org["duties"].items()
                        if d["owner"] == person["id"]
                    ],
                }
            org["proposals"][event["id"]] = {
                **proposal,
                "kind": kind,
                "authority": org["authority"],
            }
        elif kind == "confirm":
            proposal = org["proposals"].get(row["proposal"])
            ensure(proposal and proposal["authority"] == org["authority"], "tree", 409)
            if proposal["kind"] == "directory":
                require_role(db, sid, actor, "owner")
                for p in proposal["changes"]:
                    ensure(not p["enabled"] or live(p, users), "directory", 409)
                    org["members"][p["id"]] = p
                org["watermarks"][proposal["source"]] = proposal["watermark"]
            else:
                move = proposal["move"]
                ensure(
                    dt(move["ends"]) > at
                    and proposal["affected"]
                    == [
                        k
                        for k, d in org["duties"].items()
                        if d["owner"] == move["member"]
                    ],
                    "tree",
                    409,
                )
                org["moves"].append(move)
                valid(move["member"])["epoch"] += 1
            changed = True
        elif kind == "verify":
            person = valid(row["member"])
            authorize(person != me)
            org["identities"][person["id"]] = {
                "natural": digest([str(sid), row["natural"]]),
                "reviewer": mid,
                "epoch": person["epoch"],
                "review_epoch": me["epoch"],
                "evidence": row["evidence"],
            }
            changed = True
        elif kind == "duty":
            authorize(valid(row["owner"])["role"] != "partner")
            org["duties"][event["id"]] = {**row, "epoch": 1}
        elif kind in ("handover", "receive"):
            duty = org["duties"].get(row["duty"])
            authorize(
                duty
                and org["projects"][duty["project"]]
                == project(db, actor, sid, duty["project"])[0]
            )
            event.update(
                project=duty["project"], reference=org["projects"][duty["project"]]
            )
            if kind == "handover":
                other = valid(row["candidate"])
                ensure(
                    other["role"] != "partner"
                    and other["id"] != duty["owner"]
                    and change.until > at
                )
                duty["pending"] = {**row, "epoch": other["epoch"]}
            else:
                offer = duty.get("pending")
                authorize(
                    current(offer, at)
                    and offer["candidate"] == mid
                    and offer["epoch"] == me["epoch"]
                )
                duty.update(owner=mid, epoch=duty["epoch"] + 1)
                duty.pop("pending")
        elif kind == "emergency":
            other = valid(row["grantee"])
            authorize(other["role"] != "partner" and identity(org, other, users))
            ensure(at < change.until <= at + timedelta(hours=24), "interval")
            org["emergency"][event["id"]] = {
                **row,
                "epoch": other["epoch"],
                "identity": identity(org, other, users),
                "approvals": {},
                "reference": ref,
            }
        elif kind in ("approve", "revoke", "use"):
            request = org["emergency"].get(row["request"])
            authorize(current(request, at) and not request.get("consumed"))
            other = valid(request["grantee"])
            if kind == "revoke":
                request["revoked"] = now
            else:
                authorize(
                    other["epoch"] == request["epoch"]
                    and identity(org, other, users) == request["identity"]
                )
                authorize(
                    project(db, actor, sid, request["project"])[0]
                    == request["reference"]
                )
                event.update(project=request["project"], reference=request["reference"])
                if kind == "approve":
                    independent(other)
                    request["approvals"][mid] = {
                        "epoch": me["epoch"],
                        "identity": identity(org, me, users),
                    }
                else:
                    authorize(
                        mid == other["id"]
                        and request["project"] == oid
                        and request["field"] == row["field"]
                    )
                    voters = {
                        a["identity"]
                        for i, a in request["approvals"].items()
                        if a["epoch"] == org["members"][i]["epoch"]
                        and identity(org, org["members"][i], users) == a["identity"]
                        and not stale(org, org["members"][i], at)
                    }
                    authorize(len(voters) >= 2)
                    request.update(consumed=now, note=row["note"])
        elif kind == "audit":
            ensure(change.until > at, "interval")
            org["audits"][event["id"]] = {
                "until": row["until"],
                "epochs": {
                    k: p["epoch"] for k, p in org["members"].items() if live(p, users)
                },
                "reviewed": {},
            }
        elif kind == "attest":
            audit = org["audits"].get(row["audit"])
            authorize(audit)
            for i in row["members"]:
                other = valid(i)
                independent(other)
                ensure(audit["epochs"].get(i) == other["epoch"], "snapshot", 409)
                audit["reviewed"][i] = mid
        elif kind == "shift":
            person = valid(row["member"])
            authorize(person["role"] != "partner")
            segments = split(change)
            ensure(
                not any(
                    r["member"] == person["id"]
                    and any(overlap(a, b) for a in r["segments"] for b in segments)
                    for r in org["shifts"].values()
                ),
                "overlap",
                409,
            )
            org["shifts"][event["id"]] = {
                **row,
                "segments": segments,
                "epoch": person["epoch"],
            }
        elif kind == "leave":
            shift = org["shifts"].get(row["shift"])
            ensure(
                shift and any(s["day"] == row["day"] for s in shift["segments"]), "day"
            )
            for s in shift["segments"]:
                if s["day"] == row["day"]:
                    ensure(
                        not any(
                            l.get("booked")
                            and l["shift"] == row["shift"]
                            and overlap(l, s)
                            for l in org["loans"].values()
                        ),
                        "reserved",
                        409,
                    )
                    s["leave"] = True
        elif kind == "loan":
            ensure(
                row["borrower"] in orgs
                and row["borrower"] != org_id
                and row["shift"] in org["shifts"],
                "borrower",
            )
            ensure(
                change.starts < change.ends and available(org, row, at, users),
                "unavailable",
                409,
            )
            org["loans"][event["id"]] = row
        elif kind == "book":
            lender = orgs.get(row["lender"])
            loan = lender and lender["loans"].get(row["loan"])
            authorize(loan and loan["borrower"] == org_id)
            ensure(available(lender, loan, at, users), "unavailable", 409)
            loan["booked"] = now
        elif kind in exchange.KINDS:

            def check_identity(key):
                candidate = org["members"].get(key)
                return (
                    identity(org, candidate, users)
                    if candidate and not stale(org, candidate, at)
                    else None
                )

            exchange.operate(
                db, actor, sid, org, me, change, row, event, at, check_identity, project
            )
        elif kind in PARTNER_EXTENSIONS:
            partner_controls(db, sid, org, actor, me, row, event, users, at)
            changed = kind in ("correct", "retire")
        elif kind != "project":
            partner(db, sid, org, actor, me, row, event, users, at)
            changed = kind in ("invite", "withdraw", "agreement")
        if changed:
            org["authority"] += 1
        org["events"].append(event)
        return data

    records.write(
        db,
        actor,
        space_id=sid,
        opportunity_id=None,
        kind=KIND,
        object_key=str(sid),
        command=cmd,
        expected=cmd.expected_revision,
        create_data=apply,
    )
    return read(db, actor, sid, org_id)


def partner(db, sid, org, actor, me, row, event, users, at):
    kind = row["kind"]
    if kind == "agreement":
        ensure(dt(row["until"]) > at, "expiry")
        org["agreements"][event["id"]] = {
            **row,
            "version": 1
            + sum(g["partner"] == row["partner"] for g in org["agreements"].values()),
        }
        return
    if kind == "invite":
        agreement = org["agreements"].get(row["agreement"])
        person = org["members"].get(row["member"])
        authorize(
            person and person["role"] == "partner" and identity(org, person, users)
        )
        ensure(
            current(agreement, at)
            and all(agreement[k] == row[k] for k in ("region", "product"))
            and at < dt(row["until"]) <= dt(agreement["until"])
            and "read" in row["actions"],
            "agreement",
        )
        ensure(
            not any(
                r["member"] == person["id"]
                and current(r, at)
                and r["partner"] != agreement["partner"]
                for r in org["invitations"].values()
            ),
            "partner",
            409,
        )
        row.update(
            epoch=person["epoch"],
            identity=identity(org, person, users),
            partner=agreement["partner"],
            reference=event["reference"],
            key=digest([event["reference"]["account"], row["process"], row["lot"]]),
        )
        org["invitations"][event["id"]] = row
        return
    request = org["requests"].get(row.get("request"))
    iid = row.get("invite") or (request and request["invite"])
    invitation = org["invitations"].get(iid)
    authorize(invitation)
    if kind == "withdraw":
        invitation["revoked"] = at.isoformat()
        return
    authorize(verify_access(org, invitation, at, users))
    ref, signal = project(db, actor, sid, invitation["project"])
    authorize(
        ref == invitation["reference"] == org["projects"].get(invitation["project"])
    )
    event.update(project=invitation["project"], reference=ref)
    key = invitation["key"]
    if kind in ("supply", "claim"):
        authorize(
            me["role"] == "partner"
            and invitation["member"] == me["id"]
            and kind in invitation["actions"]
        )
    if kind == "claim":
        ensure(not invitation.get("claimed"), "duplicate", 409)
        invitation["claimed"] = at.isoformat()
        org["awards"].pop(key, None)
        return
    if kind == "award":
        ensure(invitation.get("claimed"), "claim")
        org["awards"][key] = {**row, "by": me["id"], "at": at.isoformat()}
        return
    ensure(org["awards"].get(key, {}).get("invite") == iid, "unassigned", 409)
    group = org["groups"].get(iid)
    if kind == "consortium":
        parts = row["parties"]
        roles = [p["duty"] for p in parts]
        ensure(
            at < dt(row["through"])
            and roles.count("lead") == 1
            and all(k in roles for k in ("sign", "implement", "service")),
            "responsibility",
        )
        ids = {p["agreement"] for p in parts}
        ensure(invitation["agreement"] in ids, "agreement")
        edges = {i: set() for i in ids}
        for p in parts:
            agreement = org["agreements"].get(p["agreement"])
            ensure(
                agreement
                and all(agreement[k] == invitation[k] for k in ("region", "product"))
                and min(dt(agreement["until"]), dt(p["certificate_until"]))
                >= dt(row["through"]),
                "certificate",
            )
            if p["parent"]:
                ensure(p["parent"] in ids, "parent")
                edges[p["agreement"]].add(p["parent"])
        try:
            list(TopologicalSorter(edges).static_order())
        except CycleError:
            ensure(False, "cycle")
        org["groups"][iid] = {**row, "version": event["id"]}
        return
    ensure(group and dt(group["through"]) > at, "responsibility", 409)
    ensure(not invitation.get("cutoff") or at < dt(invitation["cutoff"]), "cutoff", 409)
    if kind == "request":
        ensure(
            "supply" in invitation["actions"]
            and row["source_revision"] == ref["source"]
            and any(
                str(s["id"]) == row["span"] and row["clause"] in s["text"]
                for s in signal["spans"]
            ),
            "clause",
        )
        org["requests"][event["id"]] = {
            **row,
            "group": group["version"],
            "status": "pending",
        }
        return
    authorize(
        request
        and request["group"] == group["version"]
        and request["source_revision"] == ref["source"]
    )
    if kind == "supply":
        ensure(request["status"] in ("pending", "returned"), "state", 409)
        request.update(text=row["text"], status="submitted", author=me["id"])
    else:
        ensure(kind == "review" and request["status"] == "submitted", "state", 409)
        partner_id = identity(org, org["members"][request["author"]], users)
        authorize(identity(org, me, users) and identity(org, me, users) != partner_id)
        request.update(
            status="checked" if row["approved"] else "returned",
            internal_note=row["internal_note"],
            reviewer=me["id"],
        )


def visible(db, actor, sid, org):
    allowed = {}
    for oid, ref in org["projects"].items():
        try:
            if project(db, actor, sid, oid)[0] == ref:
                allowed[oid] = ref
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409, 410, 422):
                raise
    return allowed


def read(db, actor, sid, org_id=None):
    users = people.directory(db, actor, sid)
    at = clock()
    record = state(db, actor, sid)
    orgs = record["data"].get("organizations", {})
    owner = str(require_role(db, sid, actor).owner_user_id) == str(actor.user_id)
    result = {
        "revision": record["revision"],
        "owner": owner,
        "organizations": [
            {"id": i, "name": o["name"]}
            for i, o in orgs.items()
            if member(o, users, actor)
        ],
        "external_delivery": False,
    }
    if not org_id:
        return result
    org = orgs.get(org_id)
    authorize(org)
    me = member(org, users, actor)
    authorize(me)
    manager = me["role"] == "manager"
    reviewer = me["role"] in ("manager", "reviewer")
    role = me["role"]
    mid = me["id"]
    projects = visible(db, actor, sid, org)
    result.update(
        organization=org_id,
        authority_revision=org["authority"],
        membership=mid,
        role=role,
        paused=org["paused"],
        stale=stale(org, me, at),
    )
    active = {
        k: inv
        for k, inv in org["invitations"].items()
        if inv["project"] in projects
        and inv["reference"] == projects[inv["project"]]
        and verify_access(org, inv, at, users)
        and not org["paused"]
    }
    requests = {
        i: r
        for i, r in org["requests"].items()
        if r["invite"] in active
        and org["groups"].get(r["invite"], {}).get("version") == r["group"]
        and org["awards"].get(active[r["invite"]]["key"], {}).get("invite")
        == r["invite"]
    }
    partner_views(result, org, active, projects, me, at)
    if role == "partner":
        personal = {
            k: {f: inv[f] for f in ("lot", "actions", "until")}
            for k, inv in active.items()
            if inv["member"] == mid
        }
        result.update(
            invitations=personal,
            requests={
                i: {k: r[k] for k in ("invite", "template", "clause", "status")}
                for i, r in requests.items()
                if r["invite"] in personal
            },
        )
        return result
    members = {
        i: {
            "display": m["display"],
            "unit": unit(org, m, at),
            "role": m["role"],
            "active": live(m, users),
            "verified": bool(identity(org, m, users)),
            "epoch": m["epoch"],
        }
        for i, m in org["members"].items()
        if reviewer or i == mid
    }
    duties = {
        i: {
            **r,
            "needs_owner": not live(org["members"][r["owner"]], users)
            or bool(r.get("pending") and not current(r["pending"], at)),
        }
        for i, r in org["duties"].items()
        if r["project"] in projects
        and (reviewer or mid in (r["owner"], r.get("pending", {}).get("candidate")))
    }
    result.update(
        members=members,
        duties=duties,
        emergency={
            i: {
                **{k: v for k, v in r.items() if k not in ("identity", "approvals")},
                "approvals": {k: True for k in r["approvals"]},
            }
            for i, r in org["emergency"].items()
            if r["project"] in projects and (reviewer or mid == r["grantee"])
        },
    )
    if reviewer:
        result.update(exchange.view(db, actor, org, projects))
        invitations = {}
        for i, inv in org["invitations"].items():
            if inv["project"] not in projects:
                continue
            conflicts = [
                k
                for k, r in active.items()
                if r["key"] == inv["key"] and r.get("claimed")
            ]
            award = org["awards"].get(inv["key"])
            invitations[i] = {
                **{k: v for k, v in inv.items() if k != "identity"},
                "active": i in active,
                "conflict": len(conflicts) > 1 and not award,
                "selected": bool(award and award["invite"] == i),
            }
        result.update(
            agreements=org["agreements"],
            invitations=invitations,
            requests=requests,
            projects=projects,
            audits=org["audits"],
        )
    if manager:
        proposals = {
            i: {
                "kind": r["kind"],
                "affected": r.get("affected", []),
                "changes": [
                    {
                        k: m[k]
                        for k in ("display", "enabled", "role", "unit", "external")
                    }
                    for m in r.get("changes", [])
                ],
            }
            for i, r in org["proposals"].items()
            if r["authority"] == org["authority"]
        }
        inbound = [
            {
                "lender": o["id"],
                "loan": i,
                "starts": l["starts"],
                "ends": l["ends"],
                "available": available(o, l, at, users),
            }
            for o in orgs.values()
            for i, l in o["loans"].items()
            if l["borrower"] == org_id
        ]
        result.update(
            proposals=proposals,
            shifts=org["shifts"],
            loans=org["loans"],
            inbound=inbound,
            watermarks=org["watermarks"],
            legacy_count=len(org["legacy"]) if len(orgs) == 1 else 0,
            backup_count=len(org.get("backup", {})),
            events=[
                e
                for e in org["events"]
                if not e.get("project") or projects.get(e["project"]) == e["reference"]
            ],
        )
        if owner:
            result["directory"] = {k: r["name"] for k, r in users.items()}
    return result


def replay(db, actor, sid, org_id, event_id):
    view = read(db, actor, sid, org_id)
    authorize(view["role"] == "manager")
    event = next((r for r in view["events"] if r["id"] == event_id), None)
    if not event:
        return {"decision": "unknown"}
    return {
        "decision": event["decision"],
        "at": event["at"],
        "organization": org_id,
        "authority_revision": event["authority_revision"],
        "membership": event["membership"],
        "epoch": event["epoch"],
        "role": event["role"],
        "project": event.get("project"),
        "source": event.get("reference", {}).get("source"),
    }


PARTNER_EXTENSIONS = {
    "correct",
    "rate",
    "dispatch",
    "report",
    "accept",
    "package",
    "sign",
    "deliver",
    "retire",
}


def partner_controls(db, sid, org, actor, me, row, event, users, at):
    rates = org.setdefault("rates", {})
    deliveries = org.setdefault("deliveries", {})
    packets = org.setdefault("packets", {})
    kind = row["kind"]
    if kind == "retire":
        agreement = org["agreements"].get(row["agreement"])
        authorize(agreement)
        agreement["revoked"] = event["at"]
        for iid, inv in org["invitations"].items():
            if inv["agreement"] != row["agreement"]:
                continue
            inv["revoked"] = event["at"]
            for packet in packets.values():
                if packet["invite"] == iid:
                    packet["status"] = (
                        "recall_pending" if packet.get("receipt") else "cancelled"
                    )
            for item in deliveries.values():
                if item["invite"] == iid and not item.get("accepted"):
                    item["needs_handoff"] = True
        return
    batch = deliveries.get(row.get("batch"))
    packet = packets.get(row.get("package"))
    iid = (
        row.get("invite")
        or (packet and packet["invite"])
        or (batch and batch["invite"])
    )
    inv = org["invitations"].get(iid)
    authorize(inv and verify_access(org, inv, at, users))
    ref, signal = project(db, actor, sid, inv["project"])
    event.update(project=inv["project"], reference=ref)
    if kind == "correct":
        authorize(
            inv["reference"]["account"] == ref["account"]
            and org["projects"][inv["project"]] == ref
        )
        ensure(at < dt(row["until"]) <= dt(inv["until"]), "expiry")
        try:
            zone = ZoneInfo(row["zone"])
        except (ZoneInfoNotFoundError, ValueError):
            ensure(False, "local_time")
        inv.update(
            reference=ref,
            cutoff=row["until"],
            local_cutoff=dt(row["until"]).astimezone(zone).isoformat(),
        )
        if row["cancelled"]:
            inv["revoked"] = event["at"]
        for task in org["requests"].values():
            if task["invite"] != iid:
                continue
            matches = [s for s in signal["spans"] if task["clause"] in s["text"]]
            if row["cancelled"]:
                task["status"] = "cancelled"
            elif len(matches) == 1:
                task.update(span=str(matches[0]["id"]), source_revision=ref["source"])
            else:
                task.update(status="needs_reconfirmation")
        return
    authorize(inv["reference"] == ref == org["projects"][inv["project"]])
    ensure(org["awards"].get(inv["key"], {}).get("invite") == iid, "unassigned", 409)
    group = org["groups"].get(iid)
    ensure(group and dt(group["through"]) > at, "responsibility", 409)
    if kind == "rate":
        ensure(
            "price" in inv["actions"]
            and row["floor"] <= row["low"] <= row["high"]
            and at < dt(row["until"]) <= dt(inv["until"]),
            "price",
        )
        rates[iid] = {**row, "id": event["id"]}
    elif kind == "dispatch":
        person = org["members"].get(row["recipient"])
        authorize(
            "report" in inv["actions"]
            and live(person, users)
            and person["role"] != "partner"
        )
        if row["prior"]:
            ensure(deliveries.get(row["prior"], {}).get("invite") == iid, "dependency")
        if row["replacement_for"]:
            old = deliveries.get(row["replacement_for"])
            ensure(
                old
                and old.get("needs_handoff")
                and old["project"] == inv["project"]
                and old["key"] == inv["key"]
                and not old.get("successor"),
                "handoff",
            )
            old["successor"] = event["id"]
        deliveries[event["id"]] = {
            **row,
            "project": inv["project"],
            "key": inv["key"],
            "epoch": person["epoch"],
            "group": group["version"],
        }
    elif kind in ("report", "accept"):
        authorize(batch and batch["group"] == group["version"])
        if kind == "report":
            authorize(
                me["role"] == "partner"
                and me["id"] == inv["member"]
                and not batch.get("reported")
            )
            ensure(
                not batch["prior"] or deliveries[batch["prior"]].get("accepted"),
                "dependency",
                409,
            )
            batch["reported"] = event["at"]
        else:
            authorize(
                batch["recipient"] == me["id"]
                and me["epoch"] == batch["epoch"]
                and batch.get("reported")
                and not batch.get("accepted")
            )
            batch["accepted"] = event["at"]
    else:
        rate = rates.get(iid)
        authorize(current(rate, at) and "price" in inv["actions"])
        if kind == "package":
            ensure(at < dt(row["until"]) <= dt(rate["until"]), "expiry")
            public = {**rate, "lot": inv["lot"]}
            packets[event["id"]] = {
                **row,
                "recipient": inv["member"],
                "version": digest([rate, inv, group]),
                "content": {c: public[c] for c in row["columns"]},
                "signatures": {},
                "status": "preview",
            }
        else:
            ensure(
                packet
                and packet["status"] in ("preview", "queued")
                and current(packet, at)
                and packet["version"] == digest([rate, inv, group]),
                "changed",
                409,
            )
            if kind == "sign":
                natural = identity(org, me, users)
                authorize(natural and natural != inv["identity"])
                packet["signatures"][me["id"]] = {
                    "identity": natural,
                    "epoch": me["epoch"],
                }
            valid = {
                s["identity"]
                for k, s in packet["signatures"].items()
                if identity(org, org["members"][k], users) == s["identity"]
                and not stale(org, org["members"][k], at)
                and org["members"][k]["epoch"] == s["epoch"]
            }
            if len(valid) >= 2:
                packet["status"] = "queued"
            if kind == "deliver":
                authorize(len(valid) >= 2)
                packet.update(status="local_received", receipt=event["id"])


def partner_views(result, org, active, projects, me, at):
    internal = me["role"] in ("manager", "reviewer")
    allowed = {
        i
        for i, v in active.items()
        if internal
        or v["member"] == me["id"]
        or (
            me["role"] == "staff"
            and any(
                d["invite"] == i
                and d["recipient"] == me["id"]
                and d["epoch"] == me["epoch"]
                for d in org.get("deliveries", {}).values()
            )
        )
    }
    result["rates"] = {
        i: {k: rate[k] for k in ("low", "high", "currency", "until")}
        for i, rate in org.get("rates", {}).items()
        if i in allowed
        and (internal or me["role"] == "partner")
        and current(rate, at)
        and "price" in active[i]["actions"]
        and org["awards"].get(active[i]["key"], {}).get("invite") == i
    }
    result["deliveries"] = {
        i: {
            k: item[k]
            for k in ("batch", "reported", "accepted", "needs_handoff", "invite")
            if k in item
        }
        for i, item in org.get("deliveries", {}).items()
        if (
            item["invite"] in allowed
            and (internal or me["role"] == "partner" or item["recipient"] == me["id"])
        )
        or (internal and item["project"] in projects)
    }
    result["packets"] = {}
    for i, item in org.get("packets", {}).items():
        iid = item["invite"]
        if internal and org["invitations"][iid]["project"] in projects:
            result["packets"][i] = {
                k: item[k]
                for k in ("status", "content", "receipt", "invite", "until")
                if k in item
            }
        elif (
            iid in allowed
            and me["id"] == item["recipient"]
            and item.get("receipt")
            and current(item, at)
        ):
            result["packets"][i] = {
                "content": item["content"],
                "receipt": item["receipt"],
            }
