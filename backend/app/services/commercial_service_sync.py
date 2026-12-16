"""Opt-in case-status writeback. Real adapters must bind a space and an approved field."""

from hashlib import sha256
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.services import commercial_service_cases as cases
from app.services.commercial_identity import require_role, Principal
from app.services.commercial_pilot import lock_space, scheduling_stopped


def eligible(adapter, space_id, reader=None):
    try:
        if reader is not None:
            from app.services.commercial_crm_match import granted

            if (
                not granted(reader, space_id)
                or reader.system != adapter.system
                or reader.environment != adapter.environment
            ):
                return False
        return bool(
            adapter
            and adapter.environment in ("sandbox", "loopback")
            and isinstance(adapter.system, str)
            and 0 < len(adapter.system.strip()) <= 48
            and adapter.conditional_update is True
            and adapter.request_lookup is True
            and callable(adapter.write)
            and callable(adapter.lookup)
            and adapter.allows(str(space_id), "case_status") is True
        )
    except Exception:
        return False


def verified_lookup(crm):
    """Only a complete, independently checked original receipt can support a pilot decision."""
    intent = crm.get("intent") or {}
    receipt_id = intent.get("receipt_id") or ""
    return bool(
        crm.get("synced")
        and intent.get("protocol") == 2
        and intent.get("complete_lookup") is True
        and intent.get("field") == "case_status"
        and intent.get("external_id") == crm.get("external_id")
        and bool(crm.get("external_id"))
        and intent.get("external_revision") == crm.get("external_revision")
        and bool(crm.get("external_revision"))
        and intent.get("receipt_id_complete") is True
        and intent.get("status") == "applied"
        and intent.get("settled_via") == "lookup"
        and isinstance(receipt_id, str)
        and receipt_id
        and (intent.get("last_lookup") or {}).get("status") == "matched"
    )


def measure(intent, cmd):
    """Synthetic/manual effort. Never substitute zero for an unmeasured task."""
    values = dict(intent.get("costs") or {})
    if cmd.action == "propose":
        values["entry"] = cmd.entry_seconds
    if cmd.action == "reconcile":
        values["correction"] = (
            values.get("correction", 0) + cmd.correction_seconds
            if values.get("correction", 0) is not None and cmd.correction_seconds is not None
            else None
        )
    earlier = values.get(cmd.action, 0)
    values[cmd.action] = (
        earlier + cmd.effort_seconds if earlier is not None and cmd.effort_seconds is not None else None
    )
    values["net_seconds"] = None
    intent["costs"] = values


def sync(db, actor, oid, cid, cmd, adapter, reader=None):
    """Reserve a send before crossing the wire. An ambiguous or interrupted send can only reconcile."""
    before = cases.get(db, actor, oid, cid)
    sid = before["space_id"]
    if cmd.action != "cancel" and not eligible(adapter, sid, reader):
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
        if cmd.action not in ("propose", "cancel") and (
            intent.get("system") not in (None, adapter.system)
            or intent.get("environment") not in (None, adapter.environment)
        ):
            raise HTTPException(409, "CRM 绑定已改变，不能跨系统派发或核销")
        if cmd.action == "propose":
            cases.owner_or_manager(db, actor, opp, data)
            if (
                crm["conflict"]
                or state in ("proposed", "approved", "unknown")
                or state in ("rejected", "applied")
                and intent.get("external_revision") == crm["external_revision"]
            ):
                raise HTTPException(409, "An open intent or a field conflict needs review")
            intent = {
                "status": "proposed",
                "system": adapter.system,
                "protocol": 2,
                "environment": adapter.environment,
                "external_id": crm["external_id"],
                "local_revision": cmd.expected_revision,
                "old_value": crm["remote_status"],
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
                raise HTTPException(409, "A second person must approve a proposed intent")
            if (
                intent.get("protocol") != 2
                or cmd.expected_revision != intent.get("local_revision", -2) + 1
                or intent.get("value") != data["state"]
            ):
                raise HTTPException(409, "提议依据已变化，请重新提议")
            intent.update(status="approved", approver=user, approved_revision=cmd.expected_revision + 1)
        elif cmd.action == "cancel":
            require_role(db, opp.space_id, actor, "owner")
            if state not in ("proposed", "approved"):
                raise HTTPException(409, "An unknown result must be reconciled")
            intent["status"] = "cancelled"
        elif cmd.action == "send":
            require_role(db, opp.space_id, actor, "owner")
            if (
                state != "approved"
                or intent.get("protocol") != 2
                or intent.get("approved_revision") != cmd.expected_revision
                or intent.get("approver") == intent.get("proposer")
                or intent.get("external_id") != crm["external_id"]
                or intent.get("system") != adapter.system
                or intent.get("environment") != adapter.environment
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
            measure(intent, cmd)
            intent["complete_lookup"] = False
            intent["last_lookup"] = {"status": "unverified", "note": cmd.note, "at": cases.now()}
            data["crm"] = {**crm, "intent": intent}
            return
        measure(intent, cmd)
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
    if not eligible(adapter, sid, reader):
        return held
    if cmd.action == "send":
        # The reservation committed. Reacquire the exit barrier before contacting CRM.
        check_exit()
    # Recheck current scope after reservation, including revoked delivery evidence.
    current = cases.get(db, actor, oid, cid)
    if current["revision"] != held["revision"]:
        return current
    if not eligible(adapter, sid, reader) or intent.get("system") not in (None, adapter.system):
        return held
    if cmd.action == "send":
        require_role(db, UUID(sid), actor, "owner")
        require_role(db, UUID(sid), Principal(UUID(intent["proposer"])), "reviewer")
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
        or not isinstance(receipt.get("receipt_id"), str)
        or not receipt.get("receipt_id", "").strip()
        or len(str(receipt["receipt_id"])) > 1700
    ):
        return held
    # Historical short receipts remain readable, but cannot settle a new operation.
    # Every scope and value field must be explicitly echoed, including the prior revision.
    receipt_scope = {
        "space_id": sid,
        "external_id": crm["external_id"],
        "field": intent["field"],
        "value": intent["value"],
        "expected_revision": intent["external_revision"],
    }
    if any(receipt.get(key) != value for key, value in receipt_scope.items()):
        return held
    if receipt.get("status") not in ("applied", "rejected") or not eligible(adapter, sid, reader):
        return held
    if intent.get("system") not in (None, adapter.system):
        return held

    applied_before_lookup = cmd.action == "reconcile" and intent["status"] == "applied"
    if applied_before_lookup:
        previous_id = intent.get("receipt_id") or ""
        actual_id = str(receipt["receipt_id"])
        # Earlier versions irreversibly shortened receipt IDs to 240 characters.
        legacy_prefix = (
            not intent.get("receipt_id_complete")
            and len(previous_id) == 240
            and len(actual_id) > 240
            and actual_id.startswith(previous_id)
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
        if receipt["status"] == "rejected":
            values = {
                key: receipt[key]
                for key in ("current_revision", "current_status")
                if isinstance(receipt.get(key), str) and 0 < len(receipt[key]) <= 120
            }
            saved["remote_conflict"] = values
        if cmd.action == "reconcile":
            saved["last_lookup"] = {**saved["last_lookup"], "status": "matched"}
            saved["complete_lookup"] = (
                saved.get("protocol") == 2
                and saved.get("system") == adapter.system
                and saved.get("external_id") == crm["external_id"]
                and saved.get("environment") == adapter.environment
            )
            costs = dict(saved["costs"])
            tasks = ("propose", "approve", "send", "reconcile", "correction")
            if (
                saved["complete_lookup"]
                and saved["status"] == "applied"
                and all(costs.get(k) is not None for k in ("entry", *tasks))
            ):
                costs["net_seconds"] = costs["entry"] - sum(costs[k] for k in tasks)
            saved["costs"] = costs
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
