"""Candidate-only, read-only review of authenticated native business revisions."""

import re
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Literal
from uuid import UUID

from app.api.commercial_bidroom import DB, Actor, BidRoute, private
from app.models.commercial_business import CommercialStageEvent
from app.services import commercial_business as biz
from app.services import commercial_dealroom as room
from app.services import commercial_r12_bid as book
from app.services import commercial_v3_deals as decisions
from app.services import commercial_wave_bid as wave
from app.services import commercial_wave_sales as sales
from app.services import commercial_work_record as records
from app.services.commercial_runtime import digest
from app.services.commercial_wave_bid_quote import Strict
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab",
    route_class=BidRoute,
    dependencies=[Depends(private)],
    tags=["review-delta"],
)


class Meeting(Strict):
    action: Literal["meeting"]
    role: decisions.Job
    before: int | None = Field(default=None, ge=1)
    expected: int | None = Field(default=None, ge=1)


class Losses(Strict):
    action: Literal["losses"]
    additional_projects: list[str] = Field(default_factory=list, max_length=49)


class Clarifications(Strict):
    action: Literal["clarifications"]
    bid_id: str = Field(min_length=36, max_length=36)
    lot: wave.Lot
    expected: int | None = Field(default=None, ge=1)


def ensure(value):
    if not value:
        raise HTTPException(409)


PROMPT = {
    "sales": "请客户确认预算归口、授权人和下一步决策时间。",
    "sa": "请客户确认技术边界、验收指标和验证材料。",
    "manager": "哪些范围或资源需要升级确认，谁有最终决定权？",
}


def edits(a, b):
    if a == b:
        return []
    return [
        {
            "change": code,
            "old": a[i:j],
            "new": b[x:y],
            "before_offset": i,
            "after_offset": x,
        }
        for code, i, j, x, y in SequenceMatcher(
            None, a, b, autojunk=False
        ).get_opcodes()
        if code != "equal"
    ]


def projection(view, auth, spans, retracted):
    matters = {x["id"]: x for x in view["matters"] if x["active"]}
    rows = {}
    for task in view["tasks"]:
        if task.get("legacy"):
            continue
        topic = matters.get(task["matter"])
        active = task["supported"] and topic and decisions.signed(task, auth)
        # Do not re-expose quotes from a now-revoked authority.
        if not active:
            rows[task["id"]] = {
                "role": task["role"],
                "state": "recheck",
                "scope": None,
                "answer": None,
            }
            continue
        matches = [
            x
            for x in view["receipts"]
            if x["item"] == task["id"] and not x.get("historical")
        ]
        answer = None
        if len(matches) == 1:
            r = matches[0]
            pos = r.get("offset")
            if (
                not r["withdrawn"]
                and r["id"] not in retracted
                and decisions.signed(r, auth)
                and task["person"] == r["person"]
                and task["matter"] == r["matter"]
                and {"yes": "done", "no": "block", "unknown": "pending"}[r["opinion"]]
                == task["state"]
                and isinstance(pos, int)
                and pos >= 0
                and spans.get(str(r["span_id"]), "").startswith(r["quote"], pos)
            ):
                answer = {
                    key: r[key]
                    for key in (
                        "id",
                        "opinion",
                        "quote",
                        "offset",
                        "span_id",
                        "source_revision",
                    )
                }
        rows[task["id"]] = {
            "role": task["role"],
            "state": task["state"],
            "owner": auth.users.get(task["assignee"], {}).get("name"),
            "scope": {
                "org": topic["org"],
                "lot": topic["lot"],
                "topic": topic["topic"],
                **{
                    k: task[k]
                    for k in (
                        "customer_task",
                        "due",
                        "person",
                        "authority",
                        "assignee",
                        "depends",
                        "gate",
                    )
                },
            },
            "answer": answer,
        }
    return rows


def meeting(db, actor, opp, cmd):
    oid = opp.id
    live = room.read(db, actor, oid)
    ensure(live["decision"] and not live["changed"] and not live["closed"])
    if cmd.role not in live["roles"] and "manager" not in live["roles"]:
        raise HTTPException(403)
    rev = live["revision"]
    ensure(cmd.expected is None or cmd.expected == rev)
    current = room.load(db, actor, opp)
    ensure(rev and current["revision"] == rev)
    auth = room.promises.Authority(db, actor, opp)
    summary = room.promises.read(db, actor, oid)
    at = room.now()
    spans = {str(x["id"]): x["text"] for x in live["spans"]}
    retracted = {x["id"] for x in live["decision"]["receipts"] if x["withdrawn"]}

    def project(raw):
        ensure(raw["binding"] == current["data"]["binding"])
        _, states, _ = room.confidence(raw, auth, summary, at, opp.stage)
        computed = decisions.project(raw, auth, at, states, str(actor.user_id))
        return projection(computed, auth, spans, retracted)

    after = project(current["data"])
    agenda = []
    for task, row in after.items():
        if row["role"] != cmd.role or (row["state"] == "done" and row["answer"]):
            continue
        scope = row["scope"]
        agenda.append(
            {
                "task": task,
                "question": (scope["customer_task"] + " · " + PROMPT[cmd.role])
                if scope
                else "请先核对当前授权及负责人。",
                **row,
            }
        )
    agenda.sort(
        key=lambda x: decisions.dt(x["scope"]["due"]).timestamp() if x["scope"] else 0
    )
    changes = []
    if cmd.before:
        ensure(cmd.before <= rev)
        _, event = records.lookup(
            db, actor, opp.space_id, room.KIND, UUID(current["id"]), oid, cmd.before
        )
        before = project(event.data)
        for key in sorted(set(before) | set(after)):
            a, b = before.get(key, {}), after.get(key, {})
            if cmd.role not in (a.get("role"), b.get("role")) or a == b:
                continue
            x, y = a.get("scope") or {}, b.get("scope") or {}
            old, new = a.get("answer"), b.get("answer")
            changes.append(
                {
                    "task": key,
                    "before": a or None,
                    "after": b or None,
                    "scope_changed": [
                        k for k in sorted(set(x) | set(y)) if x.get(k) != y.get(k)
                    ],
                    "wording": edits(old["quote"], new["quote"])
                    if old and new
                    else None,
                    "formal_commitment": False,
                }
            )
    db.expire_all()
    reread = room.read(db, actor, oid)
    ensure(
        reread["decision"]
        and all(
            reread[k] == live[k]
            for k in (
                "revision",
                "source_revision",
                "roles",
                "decision",
                "opportunity_revision",
                "promise_revision",
            )
        )
    )
    return {
        "revision": rev,
        "role": cmd.role,
        "agenda": agenda,
        "changes": changes,
        "before": cmd.before,
    }


def losses(db, actor, opp, cmd):
    ids = [opp.id, *(UUID(x) for x in cmd.additional_projects)]
    if len(set(ids)) != len(ids):
        raise ValueError
    groups = {}
    uncounted = []
    for oid in ids:
        project = biz._opportunity(db, actor, oid, "owner")
        if project.space_id != opp.space_id:
            raise HTTPException(403)
        source = biz.get_opportunity(db, actor, oid)
        history = records.documents(
            db, actor, opp.space_id, sales.KIND, oid, object_key=str(oid)
        )
        values = history[0]["data"] if history else {}
        a = values.get("forecast")
        b = values.get("outcome")
        events = [r for r in source["stage_events"] if r["to_stage"] == "lost"]
        if not (
            a
            and b
            and project.stage == b["stage"] == "lost"
            and events
            and events[-1]["evidence"]
            and a["revision"] < b["revision"] <= project.revision
            and b["cents"] == 0
            and b["variance_cents"] == -a["cents"]
        ):
            uncounted.append(str(oid))
            continue
        event = events[-1]
        stage = db.get(CommercialStageEvent, UUID(event["id"]))
        ensure(
            stage
            and stage.opportunity_id == oid
            and a["revision"] < stage.revision <= b["revision"]
        )
        for ref in event["evidence"]:
            biz.validate_ref(
                db, actor, opp.space_id, biz.EvidenceRef.model_validate(ref)
            )
        # Group only identical normalized closure reasons. Do not infer cause from notes.
        reason = " ".join(event["reason"].split()).casefold()
        ensure(reason)
        currency = a["currency"]
        summary = groups.setdefault(
            (currency, reason),
            {
                "currency": currency,
                "reason": reason,
                "variance_cents": 0,
                "sources": [],
            },
        )
        summary["variance_cents"] += b["variance_cents"]
        summary["sources"].append(
            {
                "project": str(oid),
                "event": event["id"],
                "forecast_at": a["at"],
                "forecast_revision": a["revision"],
                "variance_cents": b["variance_cents"],
            }
        )
    return {
        "groups": [groups[k] for k in sorted(groups)],
        "uncounted": uncounted,
        "selected": len(ids),
    }


# An amount must carry an explicit unit. No exchange rate or implicit scale.
MONEY = re.compile(
    r"(?<![A-Za-z0-9.,])(?:(CNY|EUR|USD|GBP|人民币|￥|¥)\s*(\d{1,14}(?:\.\d{1,2})?)(?![\d.,万亿])|(\d{1,14}(?:\.\d{1,2})?)\s*(万元|元))",
    re.IGNORECASE,
)


def amount(text):
    # Mixed measurements, signed adjustments and ranges require human comparison.
    if len(re.findall(r"[0-9]+(?:[.][0-9]+)?", text)) != 1 or re.search(
        r"[负+－−-]\s*(?:(?:USD|EUR|CNY|GBP|人民币|￥|¥)\s*)?[0-9]", text, re.IGNORECASE
    ):
        return None
    found = MONEY.search(text)
    if not found:
        return None
    symbol, prefix, suffix, unit = found.groups()
    currency = symbol.upper() if symbol and symbol.isascii() else "CNY"
    if symbol and currency != "CNY" and re.match(r"\s*(万|元|亿)", text[found.end() :]):
        return None
    if not symbol and re.search(
        r"(USD|EUR|GBP|[$€£])\s*$", text[: found.start()], re.IGNORECASE
    ):
        return None
    if re.match(r"\s*(万|亿|%)", text[found.end() :]):
        return None
    value = Decimal(prefix or suffix) * (1000000 if unit == "万元" else 100)
    return {"currency": currency, "cents": int(value)}


def compare_clause(a, b):
    old, new = amount(a), amount(b)
    change = None
    if old and new and old["currency"] == new["currency"]:
        change = new["cents"] - old["cents"]
    return {
        "wording": edits(a, b),
        "old_amount": old,
        "new_amount": new,
        "delta_cents": change,
        "manual_review": True,
    }


def clarify(db, actor, opp, cmd):
    oid = opp.id
    stamp, _, _, visible = wave.source(db, actor, oid)
    if cmd.bid_id not in visible or visible[cmd.bid_id][0] != cmd.lot:
        raise HTTPException(403)
    version, view, _ = wave.authorised_book(db, actor, oid, cmd)
    ensure(cmd.expected is None or cmd.expected == view["revision"])
    bid_id = UUID(cmd.bid_id)
    state = book.read(db, actor, oid, bid_id)
    ensure(
        state["revision"] == view["revision"]
        and state["bid_revision"] == visible[cmd.bid_id][1]
    )
    ctx = book.load_sources(db, actor, opp, bid_id)
    rows = {c["id"]: c for c in state["criteria"]}
    result = []
    for q in state["questions"]:
        c = rows.get(q["target"])
        reply = q.get("reply")
        row = {
            "question_id": q["id"],
            "criterion": q["target"],
            "status": "needs_review",
        }
        if (
            c
            and c["status"] not in {"changed", "retired"}
            and not q.get("superseded")
            and reply
            and ctx.check_history(reply)
            and ctx.check_history(c["pin"])
        ):
            a, b = c["pin"], reply
            row.update(
                status="compared",
                row_id=c["row_id"],
                before={k: a.get(k) for k in ("revision_id", "span_id", "quote")},
                after={k: b.get(k) for k in ("revision_id", "span_id", "quote")},
                **compare_clause(a["quote"], b["quote"]),
            )
        result.append(row)
    db.expire_all()
    ensure(
        wave.source(db, actor, oid)[0] == stamp
        and wave.authorised_book(db, actor, oid, cmd)[0] == version
    )
    return {"revision": view["revision"], "lot": cmd.lot, "items": result}


@router.post("/delta")
def review_delta(
    oid: UUID, cmd: Meeting | Losses | Clarifications, db: DB, actor: Actor
):
    try:
        opp = biz._opportunity(
            db, actor, oid, "owner" if isinstance(cmd, Losses) else "reviewer"
        )
        if isinstance(cmd, Meeting):
            data = meeting(db, actor, opp, cmd)
        elif isinstance(cmd, Losses):
            data = losses(db, actor, opp, cmd)
            db.expire_all()
            ensure(data == losses(db, actor, opp, cmd))
        else:
            data = clarify(db, actor, opp, cmd)
        return {
            **data,
            "action": cmd.action,
            "digest": digest(data),
            "write_allowed": False,
            "external_delivery": False,
        }
    except HTTPException as exc:
        raise HTTPException(
            exc.status_code, {"code": "review_delta_unavailable"}
        ) from None
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
        raise HTTPException(422, {"code": "review_delta_input"}) from None
