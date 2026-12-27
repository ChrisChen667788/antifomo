"""Optional, project-source scoped allowlist. Existing job checks still apply."""

from datetime import datetime
from uuid import uuid4

from app.services.commercial_bidroom import ensure, ticket, valid

JOBS = ["sa", "sales", "delivery", "legal", "finance"]


def configure(state, cmd, stamp, auth, now):
    ensure(stamp["job"] == "manager", "job", 403)
    known = {v["lot"] for v in state.get("volumes", {}).values()}
    grants = {}
    for grant in cmd.grants:
        uid = str(grant.user_id)
        ensure(
            uid not in grants
            and "manager" not in auth.jobs.get(uid, ())
            and len(set(grant.lots)) == len(grant.lots)
            and known.issuperset(grant.lots)
            and grant.expires > now,
            "volume_grant",
            422,
        )
        grants[uid] = {
            "member": ticket(auth, uid, JOBS),
            "lots": grant.lots,
            "expires": grant.expires.isoformat(),
        }
    state["lot_access"] = {
        "id": str(uuid4()),
        "issuer": stamp,
        "reason": cmd.reason,
        "grants": grants,
    }


def allowed(state, auth, uid, now):
    """None denotes project access. An empty set means no lot access."""
    if "lot_access" not in state or "manager" in auth.jobs.get(uid, ()):
        return None
    policy = state["lot_access"]
    grant = policy["grants"].get(uid)
    if (
        grant
        and valid(auth, policy["issuer"])
        and valid(auth, grant["member"])
        and grant["member"]["actor"] == uid
        and datetime.fromisoformat(grant["expires"]) > now
    ):
        return frozenset(grant["lots"])
    return frozenset()


def summary(state, auth, now, uid):
    policy = state.get("lot_access")
    result = {"restricted": policy is not None}
    if policy and allowed(state, auth, uid, now):
        result["expires"] = policy["grants"][uid]["expires"]
    if "manager" in auth.roles:
        result["eligible"] = sorted(
            uid
            for uid, jobs in auth.jobs.items()
            if "manager" not in jobs and set(jobs).intersection(JOBS)
        )
        result["grants"] = [
            {
                "user_id": uid,
                "lots": grant["lots"],
                "expires": grant["expires"],
                "active": bool(allowed(state, auth, uid, now))
                and "manager" not in auth.jobs.get(uid, ()),
            }
            for uid, grant in (policy or {}).get("grants", {}).items()
        ]
    return result


def _proof_keys(state, lots):
    proofs = state.get("proofs", {})
    # A renewal must not expose a hidden predecessor or turn one chain into
    # several independent items that could incorrectly satisfy k-of-n.
    hidden = {
        p["chain"]
        for p in proofs.values()
        if not p["lots"] or not lots.issuperset(p["lots"])
    }
    return {key for key, p in proofs.items() if p["chain"] not in hidden}


def project(state, lots):
    """Prune before handing the source to OCR, evidence views and page readers."""
    if lots is None:
        return state
    permitted = _proof_keys(state, lots)
    proofs = {k: v for k, v in state.get("proofs", {}).items() if k in permitted}
    volumes = {}
    for key, vol in state.get("volumes", {}).items():
        if vol["lot"] not in lots:
            continue
        rows = []
        for row in vol["rows"]:
            if not permitted.issuperset(row.get("response", {}).get("proofs", ())):
                row = {k: v for k, v in row.items() if k not in ("response", "review")}
            rows.append(row)
        volumes[key] = {**vol, "rows": rows}
        if any(r1 is not r2 for r1, r2 in zip(rows, vol["rows"], strict=True)):
            volumes[key].pop("handoff", None)
    return {"volumes": volumes, "proofs": proofs}


def guard(state, auth, uid, cmd, now):
    lots = allowed(state, auth, uid, now)
    if cmd.action == "lot_access":
        ensure("manager" in auth.roles, "job", 403)
        return
    if "lot_access" not in state:
        return
    if cmd.action in {"register", "evidence", "revoke"}:
        if lots is None:
            return
        if cmd.action == "register":
            ensure(cmd.lot in lots, "volume_grant", 403)
        elif cmd.action == "evidence":
            ensure(
                lots.issuperset(cmd.lots)
                and (not cmd.replaces or str(cmd.replaces) in _proof_keys(state, lots)),
                "volume_grant",
                403,
            )
        else:
            ensure(False, "volume_grant", 403)
        return
    volume = state.get("volumes", {}).get(str(cmd.volume))
    ensure(lots is None or volume and volume["lot"] in lots, "volume_grant", 403)
    if cmd.action == "assign" and volume:
        recipients = allowed(state, auth, str(cmd.owner), now)
        ensure(recipients is None or volume["lot"] in recipients, "volume_grant", 403)
    if lots is not None and cmd.action in {"respond", "review"}:
        line = next((r for r in volume["rows"] if r["ref"] == cmd.ref), {})
        proofs = set(line.get("response", {}).get("proofs", ()))
        if cmd.action == "respond":
            proofs.update(str(p) for p in cmd.proofs)
        ensure(_proof_keys(state, lots).issuperset(proofs), "volume_grant", 403)
