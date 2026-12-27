"""Versioned local-only exchange simulator. No network or real CRM write methods."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException

from app.services import commercial_business as business
from app.services import commercial_service_cases as cases
from app.services import commercial_service_sync as case_sync
from app.services.commercial_runtime import digest

KINDS = {
    "instance",
    "map",
    "draft",
    "authorise",
    "dispatch_event",
    "retry",
    "receive_event",
    "resolve",
    "control",
    "switch",
}


def require(ok, code="scope", status=409):
    if not ok:
        raise HTTPException(status, {"code": "org_exchange_" + code})


def dt(s):
    return datetime.fromisoformat(s)


def normalize(instance, fields):
    require(bool(fields) and set(fields) <= set(instance["columns"]), "column", 422)
    require(
        all(v is not None or k == "deadline" for k, v in fields.items()), "null", 422
    )
    require(("amount" in fields) == ("currency" in fields), "currency", 422)
    result = dict(fields)
    if "amount" in fields:
        result["amount"] = format(Decimal(fields["amount"]), ".2f")
    if fields.get("deadline"):
        result["deadline"] = (
            dt(fields["deadline"]).astimezone(ZoneInfo(instance["zone"])).isoformat()
        )
    return result


def apply_inbox(mapping, row):
    incoming = mapping["incoming"]
    seq = str(row["sequence"])
    if seq in incoming:
        if incoming[seq] != row:
            mapping["quarantine"].append(row["external_event"])
        return
    incoming[seq] = row
    while str(mapping["watermark"] + 1) in incoming:
        mapping["watermark"] += 1
        msg = incoming[str(mapping["watermark"])]
        for key, value in msg["values"].items():
            base = mapping["baseline"].get(key)
            local = mapping["local"].get(key)
            mapping["remote"][key] = value
            if local == value or local == base:
                mapping["baseline"][key] = value
                mapping["local"][key] = value
                mapping["conflicts"].pop(key, None)
            elif value != base:
                mapping["conflicts"][key] = {
                    "base": base,
                    "local": local,
                    "remote": value,
                }
            else:
                mapping["conflicts"].pop(key, None)
        msg["state"] = "applied"
        msg["receipt"] = digest(
            [msg["mapping"], msg["sequence"], msg["external_event"]]
        )


def compare_key(mapping):
    return digest([mapping[k] for k in ("local", "remote", "watermark", "conflicts")])


def configure(org, command, row, event, at):
    instances = org["instances"]
    kind = row["kind"]
    if kind == "instance":
        try:
            ZoneInfo(row["zone"])
        except (ValueError, ZoneInfoNotFoundError):
            require(False, "zone", 422)
        columns = set(row["columns"])
        require(
            len(columns) == len(row["columns"])
            and (
                (columns == {"status"})
                if row["object_type"] == "ticket"
                else "status" not in columns
            ),
            "column",
            422,
        )
        if row["shadow_of"]:
            src = instances.get(row["shadow_of"])
            require(
                src
                and src["object_type"] == row["object_type"]
                and sorted(src["columns"]) == sorted(columns)
                and src["active"],
                "shadow",
            )
        instances[event["id"]] = {
            **row,
            "interval": 0,
            "maximum": 3,
            "active": not bool(row["shadow_of"]),
            "paused": False,
        }
        return
    instance = instances.get(row["instance"])
    require(instance)
    if kind == "control":
        instance.update(
            paused=row["paused"], interval=row["interval"], maximum=row["maximum"]
        )
    elif kind == "map":
        require(command.until > at, "expiry", 422)
        same = [
            m
            for m in org["mappings"].values()
            if m["instance"] == row["instance"] and dt(m["until"]) > at
        ]
        require(
            not any(
                m["project"] == row["project"] or m["external"] == row["external"]
                for m in same
            ),
            "duplicate",
        )
        org["mappings"][event["id"]] = {
            **row,
            "reference": event["reference"],
            "watermark": 0,
            "incoming": {},
            "baseline": {},
            "local": {},
            "remote": {},
            "conflicts": {},
            "quarantine": [],
        }
    elif kind == "switch":
        target = instances.get(row["target"])
        require(
            target
            and instance["active"]
            and instance["paused"]
            and not target["active"]
            and (
                target["shadow_of"] == row["instance"]
                or instance["shadow_of"] == row["target"]
            ),
            "switch",
        )

        def index(key):
            return {
                (m["project"], m["external"]): m
                for m in org["mappings"].values()
                if m["instance"] == key and dt(m["until"]) > at
            }

        src, dst = index(row["instance"]), index(row["target"])
        require(src and src.keys() == dst.keys(), "mapping")
        require(
            all(
                e.get("receipt") or e["status"] == "replaced"
                for e in org["outbox"].values()
                if e["instance"] in (row["instance"], row["target"])
            ),
            "pending",
        )
        for key, m in src.items():
            nxt = dst[key]
            require(
                nxt["reference"] == m["reference"]
                and not m["conflicts"]
                and not m["quarantine"]
                and len(m["incoming"]) == m["watermark"]
                and nxt["watermark"] <= m["watermark"],
                "pending",
            )
            for field in (
                "watermark",
                "incoming",
                "local",
                "remote",
                "baseline",
                "conflicts",
            ):
                nxt[field] = deepcopy(m[field])
        instance.update(active=False, last_watermark=event["id"])
        target.update(active=True, paused=False, activated=event["id"])


def operate(db, actor, sid, org, me, command, row, event, at, check_identity, project):
    for field in ("instances", "mappings", "outbox", "receipts"):
        org.setdefault(field, {})
    kind = row["kind"]
    if kind == "map" and row.get("case_id"):
        target = org["instances"].get(row["instance"])
        require(target and target["object_type"] == "ticket", "case", 422)
        require(
            ticket_status(db, actor, row) not in ("different", "unknown", "unlinked"),
            "case",
            422,
        )
    if kind in ("instance", "map", "switch", "control"):
        configure(org, command, row, event, at)
        return
    outbox = org["outbox"]
    outbound = outbox.get(row.get("event"))
    key = row.get("mapping") or (outbound and outbound["mapping"])
    mapping = org["mappings"].get(key)
    require(mapping and dt(mapping["until"]) > at, "mapping")
    instance = org["instances"][mapping["instance"]]
    require(instance["active"], "inactive")
    ref, _ = project(db, actor, sid, mapping["project"])
    require(
        mapping["reference"] == ref == org["projects"].get(mapping["project"]), "source"
    )
    event.update(project=mapping["project"], reference=ref)
    if mapping.get("case_id"):
        require(
            ticket_status(db, actor, mapping)
            not in ("different", "unknown", "unlinked"),
            "case",
            403,
        )
    if kind in ("draft", "receive_event"):
        fields = normalize(
            instance, command.values.model_dump(mode="json", exclude_unset=True)
        )
        if kind == "receive_event":
            row["values"] = fields
            seen = next(
                (
                    r
                    for m in org["mappings"].values()
                    if m["instance"] == mapping["instance"]
                    for r in m["incoming"].values()
                    if r["external_event"] == row["external_event"]
                ),
                None,
            )
            if seen:
                if any(seen.get(k) != v for k, v in row.items()):
                    mapping["quarantine"].append(row["external_event"])
                return
            apply_inbox(mapping, row)
            return
        if "stage" in fields:
            opp = business._opportunity(db, actor, UUID(mapping["project"]), "reviewer")
            require(opp.stage == fields["stage"], "stage", 422)
        require(
            not mapping["conflicts"]
            and not any(
                r["mapping"] == key
                and not r.get("receipt")
                and r["status"] != "replaced"
                for r in outbox.values()
            ),
            "pending",
        )
        require(check_identity(me["id"]), "identity", 403)
        mapping["local"].update(fields)
        outbox[event["id"]] = {
            "mapping": key,
            "instance": mapping["instance"],
            "version": compare_key(mapping),
            "values": fields,
            "reason": row["reason"],
            "project": mapping["project"],
            "reference": ref,
            "by": me["id"],
            "author": check_identity(me["id"]),
            "authority": org["authority"],
            "attempts": 0,
            "status": "review",
        }
    elif kind == "resolve":
        field = row["field"]
        require(
            row["basis"] == compare_key(mapping) and field in mapping["conflicts"],
            "basis",
        )
        if row["choice"] == "hold":
            return
        pick = mapping["conflicts"].pop(field)[row["choice"]]
        mapping["local"][field] = pick
        mapping["baseline"][field] = mapping["remote"][field]
        for r in outbox.values():
            if (
                r["mapping"] == key
                and not r.get("receipt")
                and r["status"] != "replaced"
            ):
                r["status"] = "replaced"
    else:
        require(outbound and outbound["status"] != "replaced", "event")
        if outbound.get("receipt"):
            return
        require(
            outbound["authority"] == org["authority"]
            and check_identity(outbound["by"]) == outbound["author"],
            "authority",
            403,
        )
        require(
            not mapping["conflicts"]
            and all(
                mapping["local"].get(k) == v for k, v in outbound["values"].items()
            ),
            "recheck",
        )
        if kind == "authorise":
            reviewer = check_identity(me["id"])
            require(reviewer and reviewer != outbound["author"], "independent", 403)
            outbound.update(
                status="queued",
                reviewer=me["id"],
                approval=reviewer,
                version=compare_key(mapping),
            )
            return
        require(
            outbound.get("reviewer")
            and check_identity(outbound["reviewer"]) == outbound["approval"]
            and outbound["version"] == compare_key(mapping),
            "approval",
            403,
        )
        require(
            not instance["paused"]
            and (not instance.get("next") or dt(instance["next"]) <= at)
            and outbound["attempts"] < instance["maximum"],
            "rate",
        )
        require(
            not any(
                o["instance"] == outbound["instance"]
                and o["status"] not in ("local_receipt", "replaced")
                for o in list(outbox.values())[: list(outbox).index(row["event"])]
            ),
            "order",
        )
        outbound["attempts"] += 1
        instance["next"] = (at + timedelta(seconds=instance["interval"])).isoformat()
        if row.get("simulate_timeout"):
            outbound["status"] = "timeout"
            return
        receipt = org["receipts"].setdefault(
            row["event"],
            {
                "id": event["id"],
                "instance": mapping["instance"],
                "external": mapping["external"],
                "values": outbound["values"],
                "version": 1
                + sum(
                    r["instance"] == mapping["instance"]
                    and r["external"] == mapping["external"]
                    for r in org["receipts"].values()
                ),
            },
        )
        mapping["remote"].update(receipt["values"])
        mapping["baseline"].update(receipt["values"])
        outbound.update(receipt=receipt["id"], status="local_receipt")


def ticket_status(db, actor, mapping):
    if not mapping.get("case_id"):
        return "unlinked"
    try:
        case = cases.get(db, actor, UUID(mapping["project"]), UUID(mapping["case_id"]))
    except HTTPException:
        return "unknown"
    crm = case["data"].get("crm") or {}
    if crm.get("external_id") != mapping["external"]:
        return "different"
    if case_sync.verified_lookup(crm):
        return "confirmed"
    return (
        "failed"
        if (crm.get("intent") or {}).get("status") == "rejected"
        else "unconfirmed"
    )


def view(db, actor, org, projects):
    now = datetime.now(UTC)
    mappings = {
        i: {**m, "basis": compare_key(m), "ticket": ticket_status(db, actor, m)}
        for i, m in org.get("mappings", {}).items()
        if projects.get(m["project"]) == m["reference"] and dt(m["until"]) > now
    }
    outbox = {
        i: {k: v for k, v in o.items() if k not in ("author", "approval")}
        for i, o in org.get("outbox", {}).items()
        if o["mapping"] in mappings
    }
    return {
        "instances": org.get("instances", {}),
        "mappings": mappings,
        "outbox": outbox,
        "receipts": {k: r for k, r in org.get("receipts", {}).items() if k in outbox},
    }
