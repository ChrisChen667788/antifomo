"""Read-only anchors for applying a method. No quotes, evidence, service timers or approvals are copied."""

from fastapi import HTTPException

from app.services.commercial_runtime import digest


def _target(kind, anchor, **view):
    return {"kind": kind, "pin": digest([kind, anchor]), **view}


def gaps(book):
    for volume in book["volumes"]:
        if volume["block"]:
            continue
        for row in volume["rows"]:
            fields = row.get("required") or []
            check = row.get("check") or {}
            if (
                not row["needs_proof"]
                or check.get("usable")
                or row["status"]
                in {"approved", "exclude", "shared", "mapping", "scope"}
                or not volume["parts"][row["part"] - 1]["readable"]
            ):
                continue
            yield _target(
                "proof",
                [
                    book["basis"],
                    book["revision"],
                    volume["id"],
                    row["ref"],
                    row["status"],
                    fields,
                ],
                lot=volume["lot"],
                page=row["page"],
                line=row["line"],
                required=fields,
                task=row.get("task") or "check_proof",
            )


def handoff(board):
    entry = board["handoff"]
    if not entry or board["state"] == "stale":
        return []
    return [
        _target(
            "handoff",
            [board["revision"], board["signal"]["revision_id"], entry],
            state=entry["status"],
            field=entry.get("field"),
            release=entry["release_revision"],
        )
    ]


def shift(board, uid, is_manager):
    ticket = board["ticket"]
    if (
        not ticket
        or ticket["state"] == "closed"
        or board["state"] == "stale"
        or ticket["current_revision"] != ticket["contract"]["revision"]
    ):
        return []
    if not is_manager and uid not in {ticket["owner_id"], ticket["pending"]}:
        return []
    return [
        _target(
            "shift",
            [
                board["revision"],
                ticket["id"],
                ticket["contract"],
                ticket["owner_id"],
                ticket["pending"],
                ticket["state"],
                len(ticket["events"]),
            ],
            state=ticket["state"],
            transfer=bool(ticket["pending"]),
            sla_minutes=ticket["sla_minutes"],
        )
    ]


def targets(db, actor, ctx, job):
    opp, board, auth = ctx
    if job == "sa":
        from app.services import commercial_v3_volumes

        try:
            return list(gaps(commercial_v3_volumes.read(db, actor, opp.id)))[:100]
        except HTTPException as exc:
            if exc.status_code not in {403, 404, 409, 410, 422}:
                raise
            return []
    if job == "delivery":
        return handoff(board)
    if job == "service":
        return shift(board, str(actor.user_id), "manager" in auth.roles)
    return []


def bind(anchors, job, pin):
    if job == "sales" and pin is None:
        return None
    target = next((t for t in anchors if t["pin"] == pin), None)
    if not target:
        raise HTTPException(409, "The evidence gap, handoff or shift changed")
    return {"pin": target["pin"], "kind": target["kind"]}
