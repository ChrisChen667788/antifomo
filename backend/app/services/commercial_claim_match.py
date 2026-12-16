"""Pre-claim identity review. A saved decision never merges CRM entities."""
from difflib import SequenceMatcher
import re
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_business import CommercialAccount, CommercialOpportunity
from app.models.entities import User
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_r10_packages import key, lot_key, package_rows
from app.services.commercial_r7_radar import writable
from app.services.commercial_runtime import digest

KIND = "radar_claim_match"


def normalized(value):
    return re.sub(r"[\W_]+", "", key(value))


def compare_name(name, candidate):
    a, b = normalized(name), normalized(candidate)
    if not a or not b:
        return False
    return a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.72


def _account(row, signal, buyer, identifier):
    name = row.name
    same_code = bool(identifier and row.identifier_value == identifier and row.identifier_scheme == "cn_uscc")
    direct = signal["id"] in row.signal_ids
    aliases = [a for a in row.aliases if normalized(a.get("value")) == normalized(buyer) and buyer]
    verified = any(a.get("status") in {"verified", "confirmed"} for a in aliases)
    if not (same_code or direct or aliases or compare_name(buyer, name)):
        return None
    conflict = []
    if identifier and row.identifier_value and not same_code:
        conflict.append("identifier")
    if bool("分公司" in buyer) != bool("分公司" in name) and not same_code:
        conflict.append("branch")
    if aliases and not verified and not same_code and not direct:
        conflict.append("legacy_alias")
    if not (same_code or direct or verified or normalized(name) == normalized(buyer)):
        conflict.append("similar_name")
    reason = "strong" if same_code else "source" if direct else "verified_alias" if verified else (
        "legacy_alias" if aliases else "exact_name" if normalized(name) == normalized(buyer) else "similar_name"
    )
    return {
        "account_id": str(row.id), "account_revision": row.revision, "name": name,
        "normalized": normalized(name), "identifier": row.identifier_value,
        "owner_id": str(row.owner_id), "match_reasons": [reason], "conflicts": conflict,
        "projects": [],
    }


def _lots(signal):
    return [p["lot"] for p in package_rows(signal) if p["lot"]] or [None]


def snapshot(db, actor, sid, signal, related):
    buyer = (signal.get("buyer") or {}).get("name") or ""
    code = (signal.get("buyer") or {}).get("identifier_value")
    number = (signal.get("project") or {}).get("number")
    lots = _lots(signal)
    account_rows = db.scalars(select(CommercialAccount).where(
        CommercialAccount.space_id == sid, CommercialAccount.merged_into_id.is_(None)
    ))
    visible = {}
    for account in account_rows:
        item = _account(account, signal, buyer, code)
        if not item:
            continue
        try:
            business._account_out(db, actor, account)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                continue
            raise
        visible[account.id] = item
    for opp in db.scalars(select(CommercialOpportunity).where(
        CommercialOpportunity.space_id == sid, CommercialOpportunity.account_id.in_(visible)
    )):
        try:
            original = intel.get_signal(db, actor, opp.signal_id)
        except HTTPException as exc:
            if exc.status_code in {403, 404}:
                continue
            raise
        pno = (original.get("project") or {}).get("number")
        same_project = bool(opp.signal_id == UUID(signal["id"]) or (number and key(number) == key(pno)))
        project_code = (original.get("buyer") or {}).get("identifier_value")
        if code and project_code and project_code != code:
            same_project = False
        owner = db.get(User, opp.owner_id)
        package = []
        for lot in _lots(original):
            same_lot = any(lot_key(selected) == lot_key(lot) for selected in lots if selected and lot)
            applicable = same_project and (same_lot or (opp.signal_id == UUID(signal["id"]) and lot is None))
            affected = applicable and any(
                other["has_change"] and (other["all_lots"] or lot_key(lot) in other["lots"])
                for other in related
            )
            package.append({"lot_id": lot, "eligible": applicable, "changed": affected})
        visible[opp.account_id]["projects"].append({
            "opportunity_id": str(opp.id), "opportunity_revision": opp.revision,
            "signal_id": str(opp.signal_id), "evidence_revision": original["revision_id"],
            "owner_id": str(opp.owner_id), "owner_name": owner.name if owner else None,
            "project_number": pno, "same_project": same_project, "title": opp.title, "lots": package,
        })
    for item in visible.values():
        item["projects"].sort(key=lambda p: p["opportunity_id"])
    rank = ["strong", "source", "verified_alias", "exact_name", "legacy_alias", "similar_name"]
    choices = sorted(visible.values(), key=lambda v: (rank.index(v["match_reasons"][0]), v["account_id"]))
    decisions = {
        row["data"]["lot_id"]: row for row in records.documents(db, actor, sid, KIND)
        if row["data"]["signal_id"] == signal["id"]
    }
    scope = []
    for lot in lots:
        changes = sorted(other["evidence_id"] for other in related if other["has_change"] and (
            other["all_lots"] or lot_key(lot) in other["lots"]
        ))
        previous = decisions.get(lot, {})
        selected = previous.get("data", {})
        basis = digest([str(sid), signal["id"], signal["revision_id"], lot, changes])
        token = digest([basis, choices])
        saved_account = next((c for c in choices if c["account_id"] == selected.get("account_id")), None)
        fresh = bool(saved_account and saved_account["account_revision"] == selected.get("account_revision")
                     and selected.get("basis") == basis and
                     (not saved_account["conflicts"] or selected.get("action") == "verify"))
        if fresh and selected.get("opportunity_id"):
            fresh = any(
                opp["opportunity_id"] == selected["opportunity_id"]
                and opp["opportunity_revision"] == selected["opportunity_revision"]
                and opp["evidence_revision"] == selected.get("main_revision")
                for opp in saved_account["projects"]
            )
        scope.append({
            "lot_id": lot, "changed": bool(changes), "token": token, "basis": basis,
            "revision": previous.get("revision", 0),
            "selection": selected if fresh else None,
        })
    return {"buyer": buyer, "identifier": code, "normalized": normalized(buyer), "project_number": number,
            "evidence_revision": signal["revision_id"], "match_candidates": choices, "lots": scope}


def verify(db, actor, sid, signal_id, cmd):
    from app.services.commercial_r10_work import BoardData
    require_role(db, sid, actor, "reviewer")
    writable(db, sid)
    board = BoardData(db, actor, sid, signal_id)
    signal = board.signals[str(signal_id)]
    current = snapshot(db, actor, sid, signal, board.packages.related(signal))
    lot = next((p for p in current["lots"] if p["lot_id"] == cmd.lot_id), None)
    if not lot or lot["token"] != cmd.token:
        raise HTTPException(409, "比对时的主体、项目或标包依据已变更，请刷新")
    candidate = next((c for c in current["match_candidates"] if c["account_id"] == str(cmd.account_id)), None)
    if not candidate:
        raise HTTPException(409, "客户当前不可沿用")
    if cmd.action != "verify" and candidate["conflicts"]:
        raise HTTPException(409, "主体存在冲突，应先核实主体")
    opp = None
    if cmd.action == "link":
        opp = next((p for p in candidate["projects"] if p["opportunity_id"] == str(cmd.opportunity_id)), None)
        if not opp or not any(p["lot_id"] == cmd.lot_id and p["eligible"] for p in opp["lots"]):
            raise HTTPException(409, "项目编号或标包不一致")
    elif cmd.opportunity_id:
        raise HTTPException(422, "仅关联项目时选择商机")

    def create(_id, _old):
        return {
            "action": cmd.action, "account_id": str(cmd.account_id), "account_revision": candidate["account_revision"],
            "opportunity_id": opp["opportunity_id"] if opp else None,
            "opportunity_revision": opp["opportunity_revision"] if opp else None,
            "main_signal_id": opp["signal_id"] if opp else str(signal_id),
            "main_revision": opp["evidence_revision"] if opp else signal["revision_id"],
            "signal_id": str(signal_id), "evidence_revision": signal["revision_id"],
            "lot_id": cmd.lot_id, "project_number": current["project_number"],
            "basis": lot["basis"], "token": cmd.token, "actor_id": str(actor.user_id),
        }

    return records.write(
        db, actor, space_id=sid, kind=KIND, opportunity_id=None,
        object_key=digest([str(signal_id), cmd.lot_id]), expected=cmd.expected_revision,
        command=cmd, create_data=create,
    )
