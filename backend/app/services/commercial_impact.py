"""Cost estimates require matched evidence, explicit assumptions and independent review."""

from datetime import datetime, UTC
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from uuid import UUID

from fastapi import HTTPException

from app.schemas.commercial_r12_success import Intervention
from app.services import commercial_work_record as records
from app.services.commercial_runtime import digest
from app.services.commercial_list_scope import project_list
from app.services.commercial_identity import require_role

AUTHOR = ("service", "delivery")
REVIEW = ("sa", "sales")


def require(ok, reason, code=409):
    if not ok:
        raise HTTPException(code, reason)


def figures(sample):
    rows = sample.pairs
    # Failed outcomes can generate losses. They never get positive time credit.
    saved = [p.before - p.after - p.rework for p in rows]
    credits = [n if p.quality == "met" else min(n, 0) for n, p in zip(saved, rows)]
    total = sum(credits)
    n = len(rows)
    scenarios = []
    for share in (25, 50, 100):
        # Scale benefits, but do not discount the observed downside.
        scaled = sum(min(v, 0) * 100 + max(v, 0) * share for v in credits)
        numerator = scaled * sample.hourly_fen
        denominator = 60 * 100 * n
        gross = int(
            (Decimal(numerator * sample.volume) / denominator).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        )
        threshold = (
            ((sample.cost_fen * denominator + numerator - 1) // numerator) if numerator > 0 else None
        )
        scenarios.append(
            {
                "share": share,
                "gross_fen": gross,
                "net_fen": gross - sample.cost_fen,
                "break_even": threshold,
            }
        )
    return {
        "size": n,
        "before": sum(p.before for p in rows),
        "after": sum(p.after + p.rework for p in rows),
        "rework": sum(p.rework for p in rows),
        "failed": sum(p.quality == "failed" for p in rows),
        "slower": sum(v < 0 for v in saved),
        "credit": total,
        "median": median(credits),
        "worst": min(credits),
        "best": max(credits),
        "without_best": total - max(credits),
        "scenarios": scenarios,
    }


def basis(data, current):
    return digest(
        [
            data["ticket"],
            current["revision"],
            data["commitments"],
            data.get("targets"),
            data["observations"],
            data.get("calendar"),
            next(
                (
                    h["revision"]
                    for h in reversed(data.get("history", []))
                    if h["action"] in {"observe", "calendar", "check", "targets"}
                ),
                0,
            ),
        ]
    )


def preview(data, current, sample, revision):
    observations = data["observations"]
    require(data["stage"] == "active" and len(observations) >= 2, "请在办理中的计划先记录两期观察")
    start = next((o for o in observations if o["observed_on"] == sample.baseline.isoformat()), None)
    end = observations[-1]
    require(
        start and end["observed_on"] == sample.observed.isoformat(),
        "观察期已变化，请选择历史基准与最新一期",
    )
    require(
        len(sample.pairs) <= min(start["requests"], end["requests"]), "配对数量超过所选观察期的请求量", 422
    )
    stats = figures(sample)
    require(
        stats["size"] - stats["failed"] <= end["successful"]
        and stats["failed"] <= end["requests"] - end["successful"],
        "当前配对的通过或未过数量超出观察记录，请核对成功口径",
        422,
    )
    risks = []
    if start["eligible"] != end["eligible"]:
        risks.append("可用人数变化，请复核样本范围")
    if start["requests"] != end["requests"]:
        risks.append("请求分母不同，不能直接外推到总体")
    if stats["failed"]:
        risks.append("存在质量未达标样本，不能确认收益")
    if stats["without_best"] <= 0:
        risks.append("去掉最佳单项后没有正节省")
    if stats["scenarios"][0]["net_fen"] <= 0:
        risks.append("保守情景未覆盖投入")
    return {
        "stats": stats,
        "risks": risks,
        "fingerprint": digest([revision, basis(data, current), sample.model_dump(mode="json")]),
    }


def state(data, current):
    latest = (data.get("impact_trials") or [None])[-1]
    if not latest:
        return None
    if latest["basis"] != basis(data, current):
        return "stale"
    return latest["status"]


def expose(data, current):
    trials = data.get("impact_trials") or []
    if not trials:
        return None
    last = trials[-1]
    return {
        "state": state(data, current),
        "latest": {k: v for k, v in last.items() if k not in ("basis", "fingerprint")},
        "history": [{k: t[k] for k in ("revision", "status", "at", "author")} for t in trials],
    }


def examine(db, actor, oid, rid, expected, cmd=None):
    from app.services import commercial_r12_success as plans

    with project_list(db, actor, oid) as window:
        opp = window.opp
        require_role(db, opp.space_id, actor, "reviewer")
        record, v = records.lookup(db, actor, opp.space_id, plans.KIND, rid, oid)
        require(expected == record.revision, "计划已更新，请重新载入")
        window.watch(rid, expected)
        current, _ = plans.permitted(db, actor, opp, v.data)
        window.watch(UUID(current["id"]), current["revision"])
        if cmd is not None:
            require(actor.persona in AUTHOR, "仅交付或服务可提交样本", 403)
            return preview(v.data, current, cmd.sample, expected)
        require(state(v.data, current) == "confirmed", "仅可汇总当前已独立复核的样本")
        trial = v.data["impact_trials"][-1]
        # Deliberately omit narrative, project names, sample identifiers, fees and identities.
        return {
            "revision": expected,
            "trial_revision": trial["revision"],
            "baseline": trial["sample"]["baseline"],
            "observed": trial["sample"]["observed"],
            **{
                k: trial["stats"][k]
                for k in (
                    "size",
                    "before",
                    "after",
                    "rework",
                    "credit",
                    "median",
                    "failed",
                    "slower",
                    "without_best",
                )
            },
        }


def apply(db, actor, opp, data, cmd):
    from app.services import commercial_r12_success as plans

    require(data["stage"] == "active", "当前阶段不能更改抽样复盘")
    current, _ = plans.permitted(db, actor, opp, data)
    status = state(data, current)
    who = str(actor.user_id)
    at = datetime.now(UTC).isoformat()
    if cmd.action == "impact_submit":
        require(status != "pending", "先处理已提交的抽样")
        result = preview(data, current, cmd.sample, cmd.expected_revision)
        require(result["fingerprint"] == cmd.fingerprint, "样本、计划或工单已变化，请重新试算")
        data.setdefault("impact_trials", []).append(
            {
                **result,
                "author": who,
                "persona": actor.persona,
                "at": at,
                "revision": cmd.expected_revision + 1,
                "basis": basis(data, current),
                "status": "pending",
                "sample": cmd.sample.model_dump(mode="json"),
            }
        )
        return "提交配对抽样"
    trial = (data.get("impact_trials") or [None])[-1]
    require(
        trial and trial["revision"] == cmd.trial_revision and status != "stale",
        "请核对最新抽样、观察和工单",
    )
    if cmd.action == "impact_improve":
        require(
            status in ("returned", "confirmed") and not trial.get("intervention_id"),
            "待复核或已建立改进措施",
        )
        require(cmd.due_on >= plans.business_date(), "请选择今天或之后的日期", 422)
        action = Intervention(
            action="intervention",
            expected_revision=cmd.expected_revision,
            idempotency_key=cmd.idempotency_key,
            issue=f"抽样复盘第 {trial['revision']} 版 · {trial['sample']['process']}",
            owner_id=cmd.owner_id,
            due_on=cmd.due_on,
            measure=cmd.measure,
        )
        plans.work(db, actor, opp, data, action)
        trial["intervention_id"] = data["interventions"][-1]["id"]
        return "已关联干预措施，按原流程提交和跨岗验真"
    require(status == "pending", "当前样本已经办理")
    if cmd.action == "impact_withdraw":
        require(trial["author"] == who, "仅原提交人能撤回", 403)
        trial["status"] = "withdrawn"
    else:
        require(who != trial["author"] and actor.persona != trial["persona"], "不能自行复核", 403)
        if cmd.action == "impact_confirm":
            require(not trial["stats"]["failed"], "未达标样本应退回补测")
            trial["status"] = "confirmed"
        else:
            trial["status"] = "returned"
    trial["review"] = {"by": who, "reason": cmd.reason, "at": at}
    return "配对抽样复核意见已记录"
