"""Opt-in case-status writeback. Real adapters must bind a space and an approved field."""

from hashlib import sha256
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.services import commercial_service_cases as cases
from app.services.commercial_identity import require_role
from app.services.commercial_pilot import lock_space, scheduling_stopped


def eligible(adapter, space_id):
    return adapter is not None and adapter.allows(str(space_id), "case_status")


def verified_lookup(crm):
    """Only a complete, independently checked original receipt can support a pilot decision."""
    intent = crm.get("intent") or {}
    receipt_id = intent.get("receipt_id") or ""
    return bool(
        crm.get("synced")
        and intent.get("status") == "applied"
        and intent.get("settled_via") == "lookup"
        and isinstance(receipt_id, str) and receipt_id
        and (len(receipt_id) != 240 or intent.get("receipt_id_complete"))
        and (intent.get("last_lookup") or {}).get("status") != "unverified"
    )


def sync(db, actor, oid, cid, cmd, adapter):
    """Reserve a send before crossing the wire. An ambiguous or interrupted send can only reconcile."""
    before = cases.get(db, actor, oid, cid)
    sid = before["space_id"]
    if cmd.action != "cancel" and not eligible(adapter, sid):
        raise HTTPException(409, "No authorized field-specific CRM writer is enabled")

    def check_exit():
        lock_space(db, UUID(sid))
        if scheduling_stopped(db, UUID(sid)):
            raise HTTPException(409, "workspace_scheduling_stopped")

    if cmd.action in ("propose", "approve", "send"):
        check_exit()
    user = str(actor.user_id)

    def change(db, actor, opp, cid, data, command):
        crm = dict(data["crm"])
        if not crm:
            raise HTTPException(409, "Import a read-only CRM revision first")
        intent = dict(crm.get("intent") or {})
        state = intent.get("status")
        if cmd.action == "propose":
            cases.owner_or_manager(db, actor, opp, data)
            if crm["conflict"] or state in ("proposed", "approved", "unknown"):
                raise HTTPException(
                    409, "An open intent or a field conflict needs review"
                )
            intent = {
                "status": "proposed",
                "proposer": user,
                "request_id": sha256(
                    f"{cid}:{cmd.expected_revision}:{cmd.idempotency_key}".encode()
                ).hexdigest(),
                "field": "case_status",
                "value": data["state"],
                "external_revision": crm["external_revision"],
            }
        elif cmd.action == "approve":
            require_role(db, opp.space_id, actor, "owner")
            if state != "proposed" or intent["proposer"] == user:
                raise HTTPException(
                    409, "A second person must approve a proposed intent"
                )
            intent.update(status="approved", approver=user)
        elif cmd.action == "cancel":
            require_role(db, opp.space_id, actor, "owner")
            if state not in ("proposed", "approved"):
                raise HTTPException(409, "An unknown result must be reconciled")
            intent["status"] = "cancelled"
        elif cmd.action == "send":
            require_role(db, opp.space_id, actor, "owner")
            if (
                state != "approved"
                or intent["value"] != data["state"]
                or crm["conflict"]
                or intent["external_revision"] != crm["external_revision"]
            ):
                raise HTTPException(409, "Intent is stale or not approved")
            intent["status"] = "unknown"
        else:
            require_role(db, opp.space_id, actor, "owner")
            if state not in ("unknown", "applied"):
                raise HTTPException(409, "Only an unresolved or applied send can be reconciled")
            # A failed independent lookup must preserve the write and its original receipt.
            intent["last_lookup"] = {"status": "unverified", "note": cmd.note, "at": cases.now()}
            data["crm"] = {**crm, "intent": intent}
            return
        intent.update(note=cmd.note, at=cases.now())
        data["crm"] = {**crm, "intent": intent, "synced": False}

    if cmd.action not in ("send", "reconcile"):
        return cases.write(db, actor, oid, cid, cmd, change)
    # The CAS write is not replayed into an external send. The original caller is
    # selected by an unguessable dispatch token stored in the committed revision.
    dispatch = str(uuid4())

    def reserve(db, actor, opp, cid, data, command):
        change(db, actor, opp, cid, data, command)
        data["crm"]["intent"]["dispatch"] = dispatch

    held = cases.write(db, actor, oid, cid, cmd, reserve)
    crm = held["data"]["crm"]
    intent = crm["intent"]
    if intent["dispatch"] != dispatch:
        return cases.get(db, actor, oid, cid)
    if not eligible(adapter, sid):
        return held
    if cmd.action == "send":
        # The reservation committed. Reacquire the exit barrier before contacting CRM.
        check_exit()
    # Recheck current scope after reservation, including revoked delivery evidence.
    current = cases.get(db, actor, oid, cid)
    if current["revision"] != held["revision"]:
        return current
    try:
        vs = {
            "space_id": sid,
            "external_id": crm["external_id"],
            "request_id": intent["request_id"],
        }
        receipt = (
            adapter.write(
                **vs,
                field=intent["field"],
                value=intent["value"],
                expected_revision=intent["external_revision"],
            )
            if cmd.action == "send"
            else adapter.lookup(**vs)
        )
    except (TimeoutError, ConnectionError, OSError):
        return held
    if (
        not isinstance(receipt, dict)
        or receipt.get("request_id") != intent["request_id"]
        or not receipt.get("receipt_id")
        or len(str(receipt["receipt_id"])) > 1700
    ):
        return held
    # Older connectors return only the original request, status and receipt ID.
    # When the connector echoes scope or command data, it must describe this write.
    receipt_scope = {
        "space_id": sid,
        "external_id": crm["external_id"],
        "field": intent["field"],
        "value": intent["value"],
        "expected_revision": intent["external_revision"],
    }
    if any(key in receipt and receipt[key] != value for key, value in receipt_scope.items()):
        return held
    if receipt.get("status") not in ("applied", "rejected"):
        return held

    applied_before_lookup = cmd.action == "reconcile" and intent["status"] == "applied"
    if applied_before_lookup:
        previous_id = intent.get("receipt_id") or ""
        actual_id = str(receipt["receipt_id"])
        # Earlier versions irreversibly shortened receipt IDs to 240 characters.
        legacy_prefix = (
            not intent.get("receipt_id_complete") and len(previous_id) == 240
            and len(actual_id) > 240 and actual_id.startswith(previous_id)
        )
        if receipt["status"] != "applied" or (previous_id != actual_id and not legacy_prefix):
            return held

    def settle(db, actor, opp, cid, data, command):
        state = dict(data["crm"])
        saved = dict(state["intent"])
        if saved["dispatch"] != dispatch:
            raise HTTPException(409, "Intent changed during writeback")
        saved.update(
            status=receipt["status"],
            receipt_id=str(receipt["receipt_id"]),
            receipt_id_complete=True,
            settled_via="lookup" if cmd.action == "reconcile" else "write",
        )
        if cmd.action == "reconcile":
            saved["last_lookup"] = {**saved["last_lookup"], "status": "matched"}
        # Verifying a historical write does not make a later imported snapshot current.
        synced = state.get("synced", False) if applied_before_lookup else receipt["status"] == "applied"
        state.update(intent=saved, synced=synced)
        data["crm"] = state

    finish = cmd.model_copy(
        update={
            "expected_revision": held["revision"],
            "idempotency_key": "crm-result-" + dispatch,
        }
    )
    return cases.write(db, actor, oid, cid, finish, settle)
