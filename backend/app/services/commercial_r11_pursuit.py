"""Evidence-bound decisions made by the team working one commercial opportunity."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from statistics import median
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.models.commercial_work_record import WorkRecord, WorkRecordRevision
from app.services import commercial_business as business
from app.services import commercial_intelligence as intel
from app.services import commercial_work_record as records
from app.services.commercial_identity import Principal
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_r7_radar import readable_revision

KIND = "r11_pursuit"
CHECKS = ("eligibility", "capacity", "commercial")
STEPS = ("qualification", "review", "submission")
CLOSED = {"won", "lost"}
FOLLOW = {
    "verify": "hypothesis",
    "question": "hypothesis",
    "answer": "question",
    "review_rebuttal": "rebuttal",
    "resolve": "gap",
    "reassign_gap": "gap",
    "assess_exchange": "exchange",
}


def reject(message, status=422):
    raise HTTPException(status, message)


def events(db, actor, opp):
    query = (
        select(WorkRecordRevision)
        .join(WorkRecord, WorkRecord.id == WorkRecordRevision.record_id)
        .where(
            WorkRecord.space_id == opp.space_id,
            WorkRecord.opportunity_id == opp.id,
            WorkRecord.kind == KIND,
        )
        .order_by(WorkRecordRevision.revision)
    )
    rows = []
    checked = set()
    for rev in db.scalars(query):
        data = rev.data
        ref = data.get("evidence")
        pins = list(data.get("basis_refs", []))
        if ref:
            pins.append(ref)
        for pin in pins:
            if pin["revision_id"] not in checked:
                readable_revision(
                    db, actor, opp.space_id, pin["signal_id"], pin["revision_id"]
                )
                checked.add(pin["revision_id"])
        rows.append({**data, "revision": rev.revision, "actor_id": str(rev.actor_id)})
    return rows


def make_plan(rows, clock, now, signal_revision):
    latest = next((r for r in reversed(rows) if r["action"] == "schedule"), None)
    if not latest:
        return None
    deadline = datetime.fromisoformat(latest["deadline"])
    boundary = deadline
    plan = []
    completions = {
        r["step"]: r
        for r in rows
        if r["action"] == "finish_step" and r["revision"] > latest["revision"]
    }
    for step in reversed(STEPS):
        end = boundary
        boundary -= timedelta(hours=latest[step + "_hours"])
        done = completions.get(step)
        status = (
            "done"
            if done
            else "late"
            if now > end
            else "due"
            if now >= boundary
            else "planned"
        )
        plan.append(
            {
                "step": step,
                "owner_id": latest[step + "_owner"],
                "start": boundary,
                "end": end,
                "status": status,
                "completion": done,
            }
        )
    return {
        "steps": list(reversed(plan)),
        "current": clock == deadline
        and latest["evidence"]["revision_id"] == signal_revision,
    }


def closing_clock(procurement):
    if (
        procurement["deadline_status"] != "upcoming"
        or procurement["lot_review_required"]
    ):
        return None
    deadlines = [*procurement["deadlines"], *procurement["notice_deadlines"]]
    dates = {
        datetime.fromisoformat(d["at"])
        for d in deadlines
        if d["kind"] == "submission" and d["status"] == "upcoming"
    }
    return next(iter(dates)) if len(dates) == 1 else None


def project_view(rows, opp, notice, procurement, now):
    revision = notice["revision_id"]

    def current(row):
        return (row.get("evidence") or {}).get("revision_id", revision) == revision

    buckets = {}
    for row in rows:
        buckets.setdefault(row["action"], []).append(row)

    def each(key):
        return buckets.get(key, [])

    targets = {
        action: {r["target"]: r for r in each(action)}
        for action in FOLLOW
        if action != "question"
    }
    checks = {r["requirement"]: r for r in each("gate")}
    clock = closing_clock(procurement)
    gaps = []
    for r in each("gap"):
        solution = targets["resolve"].get(r["id"])
        if solution and current(solution):
            continue
        due = datetime.fromisoformat(r["due_at"])
        current_assignment = targets["reassign_gap"].get(r["id"], r)
        gaps.append(
            {**r, "owner_id": current_assignment["owner_id"], "overdue": due < now}
        )
    gaps.sort(
        key=lambda g: (
            not g["overdue"],
            -g["impact"],
            datetime.fromisoformat(g["due_at"]),
            g["id"],
        )
    )
    blockers = [
        k
        for k in CHECKS
        if k not in checks or not current(checks[k]) or checks[k]["result"] != "pass"
    ]
    if clock is None:
        blockers.append("submission")
    if procurement["qualification_updates"]:
        # Older gate reviews cannot cover a subsequently received amendment.
        reviewed_lots = sorted(procurement["qualification_updates"])
        if any(
            r.get("qualification_updates", []) != reviewed_lots for r in checks.values()
        ):
            blockers.append("amendment")
    decision = each("decide")[-1] if each("decide") else None
    gate_version = max((r["revision"] for r in checks.values()), default=0)
    decision_current = bool(
        decision
        and decision["gate_revision"] == gate_version
        and decision["basis_revision"] == revision
        and decision["lot_revisions"] == procurement["lot_revisions"]
        and (
            decision["result"] != "go"
            or (not blockers and clock.isoformat() == decision["deadline"])
        )
    )
    forecasts = each("forecast")
    estimates = [r["estimate"] for r in forecasts]
    calibration = None
    if opp.stage in CLOSED and forecasts:
        truth = 1 if opp.stage == "won" else 0
        losses = [(Decimal(r["estimate"]) / 100 - truth) ** 2 for r in forecasts]
        calibration = {
            "outcome": opp.stage,
            "count": len(losses),
            "mean_brier": float(sum(losses) / len(losses)),
        }
    return {
        "revision": rows[-1]["revision"] if rows else 0,
        "events": rows,
        "notice_revision": revision,
        "stage": opp.stage,
        "sources": [
            {
                "signal_id": notice["id"],
                "revision_id": revision,
                "span_id": s["id"],
                "quote": s["text"][:2000],
            }
            for s in notice["spans"]
            if s["text"].strip()
        ],
        "submission_at": clock,
        "blockers": blockers,
        "decision_current": decision_current,
        "plan": make_plan(rows, clock, now, revision),
        "gap_queue": gaps,
        "forecast_summary": {
            "count": len(estimates),
            "median": median(estimates) if estimates else None,
            "spread": max(estimates) - min(estimates) if estimates else None,
        },
        "calibration": calibration,
    }


def load(db, actor, opp):
    rows = events(db, actor, opp)
    notice = intel.get_signal(db, actor, opp.signal_id)
    tender = business.procurement(db, actor, opp.id)
    return rows, notice, tender


def check_gap_recipient(db, actor, opp, recipient_id):
    business._owner(db, actor, opp.space_id, recipient_id)
    recipient = Principal(recipient_id)
    business._opportunity(db, recipient, opp.id, "reviewer")
    # Every event inherits the original and historical source scope of this notebook.
    events(db, recipient, opp)


def read(db, actor, oid):
    opp = business._opportunity(db, actor, oid)
    rows, notice, tender = load(db, actor, opp)
    view = project_view(rows, opp, notice, tender, datetime.now(UTC))
    available = {}
    for gap in view["gap_queue"]:
        owner = gap["owner_id"]
        if owner not in available:
            try:
                check_gap_recipient(db, actor, opp, UUID(owner))
                available[owner] = True
            except HTTPException as exc:
                if exc.status_code not in (403, 404, 422):
                    raise
                available[owner] = False
        gap["owner_available"] = available[owner]
    if opp.stage not in CLOSED and not any(
        r["action"] == "forecast" and r["actor_id"] == str(actor.user_id) for r in rows
    ):
        view["events"] = [r for r in rows if r["action"] != "forecast"]
        view["forecast_summary"].update(median=None, spread=None)
    return view


def build_event(db, actor, opp, command, rows, notice, tender):
    kind = command.action
    data = command.model_dump(
        mode="json", exclude={"idempotency_key", "expected_revision"}
    )
    who = str(actor.user_id)
    if evidence := getattr(command, "evidence", None):
        if evidence.signal_id != opp.signal_id:
            reject("请选择本商机关联公告中的原文")
        business.validate_ref(db, actor, opp.space_id, evidence)
    by_id = {r["id"]: r for r in rows}

    def pin(identifier, expected, *, fresh=True):
        row = by_id.get(str(identifier))
        if not row or row["action"] != expected:
            reject("本项目未找到对应的办理记录", 404)
        if (
            fresh
            and row.get("evidence")
            and row["evidence"]["revision_id"] != notice["revision_id"]
        ):
            reject("原文已更新，请基于新修订重新办理", 409)
        return row

    def used(action, target):
        return any(r["action"] == action and r.get("target") == target for r in rows)

    view = project_view(rows, opp, notice, tender, datetime.now(UTC))
    if opp.stage in CLOSED and kind != "retrospect":
        reject("商机已结案，仅可登记复盘", 409)
    if kind in FOLLOW:
        parent = pin(
            command.target, FOLLOW[kind], fresh=kind not in {"resolve", "reassign_gap"}
        )
        if kind == "resolve" and any(
            r["action"] == kind
            and r["target"] == parent["id"]
            and r["evidence"]["revision_id"] == notice["revision_id"]
            for r in rows
        ):
            reject("本修订中的问题已核销", 409)
        if kind in ("answer", "review_rebuttal") and used(kind, parent["id"]):
            reject("这项记录已办理", 409)
        if kind == "answer":
            pin(parent["target"], "hypothesis")
        if kind == "review_rebuttal" and parent["actor_id"] == who:
            reject("回应稿必须由另一成员复核", 403)
        if kind == "assess_exchange":
            data["net_return"] = command.offered_return - parent["cost"]
            data["meets_floor"] = data["net_return"] >= parent["floor"]
    if kind == "alternative":
        if any(
            r["action"] == kind
            and r["criterion"].casefold() == command.criterion.casefold()
            and r["option"].casefold() == command.option.casefold()
            and r["evidence"]["revision_id"] == notice["revision_id"]
            for r in rows
        ):
            reject("该维度已有同一购买选项", 409)
    if kind == "tradeoff":
        a, b = pin(command.preferred, "alternative"), pin(command.other, "alternative")
        if a["id"] == b["id"] or a["criterion"].casefold() != b["criterion"].casefold():
            reject("请选择同一评价维度下两个不同的购买选项")
        data.update(criterion=a["criterion"], margin=a["rating"] - b["rating"])
    if kind in {"gate", "decide", "schedule", "finish_step"}:
        sources = [
            *tender["lot_sources"],
            *[d["evidence"] for d in tender["deadlines"] if d["status"] == "upcoming"],
        ]
        data["basis_refs"] = [
            {"revision_id": r, "signal_id": s}
            for s, r in sorted({(x["signal_id"], x["revision_id"]) for x in sources})
        ]
    if kind == "gate":
        data["qualification_updates"] = sorted(tender["qualification_updates"])
    if kind == "decide":
        keys = {r["requirement"]: r for r in rows if r["action"] == "gate"}
        if not keys:
            reject("请先登记投标门槛")
        if any(r["actor_id"] == who for r in keys.values()):
            reject("决定须由经办门槛评估之外的成员签署", 403)
        if command.result == "go" and view["blockers"]:
            reject("仍有未通过的门槛、待核更正或无有效提交截止")
        data.update(
            gate_revision=max(r["revision"] for r in keys.values()),
            basis_revision=notice["revision_id"],
            lot_revisions=tender["lot_revisions"],
            deadline=view["submission_at"].isoformat()
            if view["submission_at"]
            else None,
        )
    if kind == "schedule":
        # The effective clock is computed by the procurement ledger. Store the exact published clock
        # and its trace in addition to the member's selected project quote.
        clocks = [*tender["deadlines"], *tender["notice_deadlines"]]
        data["clock_quotes"] = [
            x["raw_text"]
            for x in clocks
            if x["kind"] == "submission" and x["status"] == "upcoming"
        ]
        for step in STEPS:
            business._owner(db, actor, opp.space_id, getattr(command, step + "_owner"))
        if view["submission_at"] != command.deadline:
            reject("请选择项目中已核实、仍有效的响应截止时点")
    if kind == "finish_step":
        plan = view["plan"]
        if not plan or not plan["current"]:
            reject("请先按有效截止时点重新排期", 409)
        next_step = next((s for s in plan["steps"] if s["status"] != "done"), None)
        if not next_step or next_step["step"] != command.step:
            reject("请按资格、复核、递交的顺序回填", 409)
        if next_step["owner_id"] != who:
            reject("请由本步骤的负责人回填", 403)
    if kind in {"gap", "reassign_gap"}:
        try:
            check_gap_recipient(db, actor, opp, command.owner_id)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 422):
                raise
            reject("接手人须为可办理此商机且可读相关原文的有效成员")
    if kind in {"resolve", "reassign_gap"}:
        gap = next(
            (g for g in view["gap_queue"] if g["id"] == str(command.target)), None
        )
        if not gap:
            reject("该问题已核销", 409)
        if kind == "resolve" and gap["owner_id"] != who:
            reject("请由该澄清问题的当前负责人销项", 403)
        if kind == "reassign_gap":
            if gap["owner_id"] == str(command.owner_id):
                reject("请选择其他可办理成员")
            data["previous_owner_id"] = gap["owner_id"]
    if kind == "forecast" and any(
        r["action"] == "forecast" and r["actor_id"] == who for r in rows
    ):
        reject("本人的预测已冻结", 409)
    if kind == "retrospect":
        if not view["calibration"]:
            reject("需要结案前冻结的预测和商机已记录的赢输结果")
        if any(r["action"] == "retrospect" for r in rows):
            reject("本项目已提交复盘", 409)
        data.update(view["calibration"])
    data.update(id=str(uuid4()), at=datetime.now(UTC).isoformat())
    return data


def act(db, actor, oid, command):
    role = (
        "editor"
        if command.action in ("decide", "review_rebuttal", "retrospect")
        else "reviewer"
    )
    if command.action == "reassign_gap":
        role = "owner"
    initial = business._opportunity(db, actor, oid, role)
    require_open_space(db, initial.space_id)
    # Lock the CRM row as well, so forecasts cannot appear after the recorded outcome.
    db.refresh(initial, with_for_update=True)
    opp = business._opportunity(db, actor, oid, role)
    rows, notice, tender = load(db, actor, opp)
    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=KIND,
        object_key=str(oid),
        command=command,
        expected=command.expected_revision,
        role=role,
        create_data=lambda _, old: build_event(
            db, actor, opp, command, rows, notice, tender
        ),
    )
    return read(db, actor, oid)


def archive_item(db, actor, sid, row, item):
    if row.kind != KIND or sid != row.space_id:
        return None
    opp = business._opportunity(db, actor, row.opportunity_id)
    if opp.space_id != sid:
        return None
    history = events(db, actor, opp)
    if item["data"]["action"] == "forecast" and opp.stage not in CLOSED:
        if not any(
            e["action"] == "forecast" and e["actor_id"] == str(actor.user_id)
            for e in history
        ):
            # Keep the rest of the shared notebook exportable if this is its most recent event.
            return {**item, "data": {"action": "forecast", "sealed": True}}
    return item
