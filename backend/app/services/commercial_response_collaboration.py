"""Joint editing of an existing formal response. Drafts never grant approval or external access."""

import re
from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import AwareDatetime, Field

from app.schemas.commercial_workspace import StrictModel
from app.services import commercial_bidroom as internal
from app.services import (
    commercial_business as business,
)
from app.services import commercial_r12_bid as book
from app.services import commercial_reference_control as control
from app.services import commercial_response_delivery as delivery
from app.services import commercial_v3_volumes as volumes
from app.services import (
    commercial_work_record as records,
)
from app.services.commercial_list_scope import project_list
from app.services.commercial_r7_sales import require_open_space
from app.services.commercial_runtime import digest

Hash = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
Text = Annotated[str, Field(min_length=1, max_length=2000)]
Label = Annotated[str, Field(min_length=1, max_length=160)]


class Command(StrictModel):
    expected_revision: int = Field(ge=0, strict=True)
    bid_revision: int = Field(ge=1, strict=True)
    idempotency_key: Label


class Transfer(Command):
    action: Literal["adopt", "merge", "keep"]
    plan: Hash
    slot: int = Field(ge=0, strict=True)
    ref: Hash
    criterion: UUID
    heading: Label
    wording: Text
    checked_for_disclosure: Literal[True]


class Undo(Command):
    action: Literal["undo_import"]
    ref: Hash


class Edit(Command):
    action: Literal["edit_section"]
    section: UUID
    version: Hash
    wording: Text


class Relay(Command):
    action: Literal["assign_chain"]
    section: UUID
    deadlines: list[AwareDatetime] = Field(min_length=4, max_length=4)


class Step(Command):
    action: Literal["contribute"]
    section: UUID
    note: Text


class Comment(Command):
    action: Literal["comment"]
    section: UUID
    version: Hash
    start: int = Field(ge=0, strict=True)
    end: int = Field(gt=0, strict=True)
    severity: Literal["block", "suggest", "answer"]
    reason: Text


class Decide(Command):
    action: Literal["resolve", "reopen"]
    comment: UUID
    reason: Text


class Rule(Command):
    action: Literal["disclosure"]
    blind: bool
    forbidden: list[Label] = Field(max_length=50)
    requirement: UUID


class Answers(Command):
    action: Literal["import_answers"]
    sheet: Hash
    answers: dict[UUID, Text]
    confirm: Literal[True]


class Dispatch(StrictModel):
    recipient: Label
    dispatch_revision: int = Field(ge=1, strict=True)


class Deliver(Command):
    dispatch_revision: int = Field(ge=0, strict=True)
    formats: list[Literal["bid_summary", "bid_technical", "bid_sources"]] = Field(
        default_factory=list, max_length=3
    )
    max_pages: int = Field(default=1000, ge=1, le=2000, strict=True)
    max_bytes: int = Field(default=50000000, ge=1, le=100000000, strict=True)
    action: Literal[
        "propose_release",
        "approve_release",
        "revoke_release",
        "register_receipt",
        "match_receipt",
        "handoff",
        "return_handoff",
    ]
    reason: Label
    recipient: Label
    expires: AwareDatetime | None = None
    files: list[Hash] = Field(default_factory=list, max_length=100)
    number: Label | None = None
    submitted: AwareDatetime | None = None
    criterion: UUID | None = None


Action = Annotated[
    Transfer | Undo | Edit | Relay | Step | Comment | Decide | Rule | Answers | Deliver,
    Field(discriminator="action"),
]

ROLES = ("sa", "delivery", "finance", "manager")
FILLERS = {
    "todo",
    "待填写",
    "待补",
    "待补充",
    "待定",
    "tbd",
    "n/a",
    "...",
    "…",
    "—",
    "-",
}


def check(condition, code="collaboration_changed", status=409):
    if not condition:
        raise HTTPException(status, {"code": code})


def section_version(item):
    return digest(
        [
            item["id"],
            item["heading"],
            item["wording"],
            item["versions"],
            item.get("redlines"),
            item.get("edit_counter", 0),
        ]
    )


def section(data, key):
    found = next((s for s in data["sections"] if s["id"] == str(key)), None)
    check(found is not None, "section_unavailable")
    return found


def matrix(view):
    result = []
    for criterion in view["criteria"]:
        if criterion["status"] == "retired":
            continue
        cid = criterion["id"]
        targets = [
            r for r in view["sections"] if cid in r["criteria"] and r["heading"].strip()
        ]
        result.append(
            {
                "id": cid,
                "check": criterion["check"],
                "sections": [r["id"] for r in targets],
                "draft": any(
                    r["wording"].strip().lower() not in FILLERS | {""} for r in targets
                ),
                "evidence": bool((criterion.get("assessment") or {}).get("proof")),
                "ready": criterion["ready"],
            }
        )
    return result


def commitment_review(sections):
    groups = {}
    for s in sections:
        for sentence in re.split(r"[。；;\\n]".replace("\\\\n", "\\n"), s["wording"]):
            for match in re.finditer(
                r"(?<![\d.])(\d+(?:\.\d+)?)\s*(毫秒|秒|ms\b|s\b|万元|元|天|日|月|%)",
                sentence,
                re.IGNORECASE,
            ):
                amount, unit = Decimal(match[1]), match[2].lower()
                if unit in ("秒", "s"):
                    amount *= 1000
                if unit == "万元":
                    amount *= 10000
                field = (
                    "latency"
                    if unit in ("秒", "毫秒", "ms", "s")
                    else "price"
                    if unit in ("万元", "元")
                    else "period"
                    if unit in ("日", "天")
                    else unit
                )
                scope = next(
                    (
                        x
                        for x in (
                            "p99",
                            "p95",
                            "平均",
                            "未税",
                            "不含税",
                            "含税",
                            "有效期",
                            "交期",
                        )
                        if x in sentence.lower()
                    ),
                    "unknown",
                )
                groups.setdefault((field, scope), []).append(
                    {
                        "section": s["id"],
                        "label": match[0],
                        "value": format(amount, "f"),
                    }
                )
    return [
        {
            "metric": m,
            "scope": scope,
            "observations": items,
            "status": "unknown"
            if scope == "unknown"
            else "different"
            if len({Decimal(x["value"]) for x in items}) > 1
            else "consistent",
        }
        for (m, scope), items in groups.items()
    ]


def risks(data):
    rules = data.get("collab", {}).get("rule", {})
    if not rules.get("blind"):
        return []
    terms = [x.casefold() for x in rules["forbidden"]]
    return [
        s["id"]
        for s in data["sections"]
        if any(
            term in (s["heading"] + "\n" + s["wording"]).casefold() for term in terms
        )
        or re.search(r"[\w.+-]+@[\w.-]+|(?<!\d)1[3-9]\d{9}(?!\d)", s["wording"])
    ]


def stops(data):
    extra = data.get("collab", {})
    reasons = []
    if any(
        c["severity"] != "suggest" and not c["closed"]
        for c in extra.get("comments", [])
    ):
        reasons.append("unresolved")
    versions = {s["id"]: section_version(s) for s in data["sections"]}
    if any(
        len(x["steps"]) != 4 or x["version"] != versions.get(k)
        for k, x in extra.get("chains", {}).items()
    ):
        reasons.append("chain")
    if risks(data):
        reasons.append("blind")
    if extra and any(
        m["status"] == "different" for m in commitment_review(data["sections"])
    ):
        reasons.append("terms")
    return reasons


def transfers(ctx, data, rev, slot):
    try:
        source = volumes.read(ctx.db, ctx.actor, ctx.opp.id)
    except HTTPException as exc:
        if exc.status_code in (403, 404):
            return [], None
        raise
    rows = []
    for v in source["volumes"]:
        if (
            v["lot"] != ctx.bid["package_key"]
            or not v["frozen"]
            or v.get("block")
            or not v["ready"]
            or not v["checksum"]
        ):
            continue
        for r in v["rows"]:
            if r["status"] != "approved":
                continue
            key = digest(
                [str(ctx.opp.id), str(ctx.bid_id), v["lot"], v["id"], r["ref"]]
            )
            imports = data.get("collab", {}).get("imports", {})
            predecessor = None
            if v.get("replaces"):
                # Only an explicitly reconciled one-to-one replacement can carry a draft.
                prior = [
                    m["before"][0]
                    for m in v.get("maps", [])
                    if len(m.get("before", [])) == 1
                    and m.get("after") == [r["ref"]]
                    and m["decision"] != "unmatched"
                ]
                if len(prior) == 1:
                    old_key = digest(
                        [
                            str(ctx.opp.id),
                            str(ctx.bid_id),
                            v["lot"],
                            v["replaces"],
                            prior[0],
                        ]
                    )
                    if old_key in imports and key not in imports:
                        predecessor = old_key
            old = imports.get(predecessor or key, {})
            draft = next(
                (s for s in data["sections"] if s["id"] == old.get("section")), None
            )
            rows.append(
                {
                    "key": key,
                    "predecessor": predecessor,
                    "source": v["checksum"],
                    "page": r["page"],
                    "text": r["text"],
                    "wording": r["response"]["note"],
                    "author": r["response"]["actor"],
                    "proof_count": len(r["response"].get("proofs") or []),
                    "previous": old.get("original"),
                    "draft": draft and draft["wording"],
                    "state": "new"
                    if not old
                    else "missing"
                    if not draft
                    else "conflict"
                    if section_version(draft) != old["version"]
                    else "existing",
                }
            )
    return rows, digest(
        [
            str(ctx.actor.user_id),
            str(ctx.bid_id),
            rev,
            ctx.bid_revision,
            slot,
            source["basis"],
            source["revision"],
            [digest(r) for r in rows],
        ]
    )


def live_sources(ctx, data):
    extra = data.get("collab", {})
    if extra.get("imports"):
        items, _ = transfers(ctx, data, 0, 0)
        allowed = {r["key"]: r["source"] for r in items}
        check(
            all(allowed.get(k) == v["source"] for k, v in extra["imports"].items()),
            "transfer_recheck_required",
        )
    if extra.get("chains"):
        with project_list(ctx.db, ctx.actor, ctx.opp.id) as window:
            auth, _, _ = internal.source(window)
            check(
                all(
                    internal.valid(auth, step)
                    for chain in extra["chains"].values()
                    for step in chain["steps"]
                ),
                "step_grant_changed",
            )


def questions(ctx, view):
    allowed = [
        {"id": c["id"], "answer": ""}
        for c in matrix(view)
        if c["ready"] and not c["draft"]
    ]
    return {
        "rows": allowed,
        "sheet": digest(
            [
                str(ctx.opp.id),
                str(ctx.bid_id),
                str(ctx.actor.user_id),
                view["revision"],
                ctx.bid_revision,
                allowed,
            ]
        ),
    }


def active(ctx, data):
    state = book.current_signed_state(ctx, data)
    return next(
        (r for r in data["receipts"] if book.valid_receipt(data, state, r)), None
    )


def read(db, actor, oid, bid_id):
    opp = business._opportunity(db, actor, oid, "editor")
    ctx = book.load_sources(db, actor, opp, bid_id)
    rev, data = book.stored(db, actor, opp, bid_id)
    view = book.present(ctx, rev, data)
    extra = data.get("collab", {})
    slot = int(datetime.now(UTC).timestamp() // 300)
    rows, plan = transfers(ctx, data, rev, slot)
    index, dispatch = delivery.load(ctx)
    output = {
        "dispatch_revision": index,
        "revision": rev,
        "bid_revision": ctx.bid_revision,
        "slot": slot,
        "plan": plan,
        "candidates": rows,
        "lot": ctx.bid["package_key"],
        "matrix": matrix(view),
        "orphans": [s["id"] for s in data["sections"] if not s["criteria"]],
        "sections": [
            {
                **{k: s[k] for k in ("id", "heading", "wording", "criteria")},
                "version": section_version(s),
            }
            for s in data["sections"]
        ],
        "comments": extra.get("comments", []),
        "chains": extra.get("chains", {}),
        "risk_sections": risks(data),
        "commitments": commitment_review(data["sections"]),
        "stops": stops(data),
        "rule": extra.get("rule"),
        "sheet": questions(ctx, view),
        "release": dispatch.get("release"),
        "receipt": next((r for r in view["receipts"] if r["valid"]), None),
    }
    if output["receipt"]:
        try:
            control.check_release(db, actor, opp, bid_id)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
            output["receipt"] = None
            output["stops"].append("source")
    if output["release"]:
        item = output["release"]
        output["release"] = {
            **item,
            "live": bool(
                output["receipt"]
                and output["receipt"]["id"] == item["receipt"]
                and not item.get("revoked")
                and datetime.fromisoformat(item["expires"]) > datetime.now(UTC)
            ),
        }
    return output


def change(ctx, data, cmd, who, rev, heading, wording, criteria, target=None):
    from types import SimpleNamespace

    check(
        bool(heading.strip()) and wording.strip().lower() not in FILLERS | {""},
        "empty_draft",
        422,
    )
    action = SimpleNamespace(
        action="paragraph",
        bid_revision=cmd.bid_revision,
        criteria=criteria,
        heading=heading,
        wording=wording,
        target=target,
    )
    result = book.apply(ctx, data, action, who)
    row = section(result, target) if target else result["sections"][-1]
    row["edit_counter"] = rev + 1
    return result, row


def author(ctx, who, roles):
    with project_list(ctx.db, ctx.actor, ctx.opp.id) as window:
        auth, _, _ = internal.source(window)
        return internal.ticket(auth, who, roles)


def deliver(ctx, data, cmd, who, now, extra):
    receipt = active(ctx, data)
    release = extra.get("release")
    action = cmd.action
    if action == "revoke_release":
        check(release and not release.get("revoked"))
        release["revoked"] = {"actor": who, "reason": cmd.reason}
        return
    check(receipt and not stops(data), "issuance_required")
    control.check_release(ctx.db, ctx.actor, ctx.opp, ctx.bid_id)
    if action == "propose_release":
        check(
            not release
            or release.get("revoked")
            or release["receipt"] != receipt["id"]
            or datetime.fromisoformat(release["expires"]) <= now
        )
        check(
            cmd.expires
            and cmd.expires > now
            and cmd.recipient.strip()
            and cmd.files == [receipt["sha256"]]
        )
        lines, _ = delivery.manifest(
            ctx,
            cmd.expected_revision,
            data,
            receipt,
            cmd.formats,
            cmd.max_pages,
            cmd.max_bytes,
        )
        extra["release"] = {
            "formats": cmd.formats,
            "manifest": lines,
            "pages": cmd.max_pages,
            "size": cmd.max_bytes,
            "receipt": receipt["id"],
            "recipient": cmd.recipient,
            "expires": cmd.expires.isoformat(),
            "files": [x["sha256"] for x in lines],
            "by": who,
            "reason": cmd.reason,
            "items": {},
        }
        return
    check(
        release
        and not release.get("revoked")
        and release["receipt"] == receipt["id"]
        and release["recipient"] == cmd.recipient
        and datetime.fromisoformat(release["expires"]) > now,
        "release_stale",
    )
    lines, _ = delivery.manifest(
        ctx,
        cmd.expected_revision,
        data,
        receipt,
        release["formats"],
        release["pages"],
        release["size"],
    )
    check(lines == release["manifest"], "files_changed")
    if action == "approve_release":
        check(
            who != release["by"]
            and not release.get("approved")
            and cmd.files == release["files"],
            "independent_approval",
        )
        release["approved"] = who
        return
    check(release.get("approved"), "approval_required")
    if action == "register_receipt":
        check(
            cmd.number
            and cmd.number.strip()
            and cmd.submitted
            and datetime.fromisoformat(receipt["at"]) <= cmd.submitted <= now
        )
        release["registration"] = {
            "actor": who,
            "number": cmd.number,
            "at": cmd.submitted.isoformat(),
            "files": cmd.files,
        }
        release["items"] = {}
        return
    entry = release.get("registration")
    check(entry and entry["files"] == release["files"], "missing_files")
    if action == "match_receipt":
        check(
            who != entry["actor"]
            and cmd.files == entry["files"]
            and cmd.number == entry["number"]
            and not entry.get("matched"),
            "independent_approval",
        )
        entry["matched"] = who
        return
    check(
        entry.get("matched")
        and cmd.criterion
        and str(cmd.criterion) in {c for s in data["sections"] for c in s["criteria"]},
        "receipt_unmatched",
    )
    ticket = author(ctx, who, ["delivery", "manager"])
    release["items"][str(cmd.criterion)] = {
        **ticket,
        "action": action,
        "reason": cmd.reason,
        "at": now.isoformat(),
    }


def mutate(ctx, data, cmd, rev, prepared):
    now = datetime.now(UTC)
    who = str(ctx.actor.user_id)
    action = cmd.action
    check(
        ctx.bid_revision == cmd.bid_revision
        and ctx.opp.stage not in ("won", "lost")
        and not ctx.bid["terminated"]
    )
    data["bid_id"] = str(ctx.bid_id)
    ext = data.setdefault("collab", {})
    check(not active(ctx, data), "recall_before_edit")
    if isinstance(cmd, Transfer):
        rows, plan = prepared
        check(
            plan and cmd.plan == plan and int(now.timestamp() // 300) == cmd.slot,
            "transfer_expired",
        )
        candidate = next((r for r in rows if r["key"] == cmd.ref), None)
        check(candidate, "transfer_unavailable")
        previous = ext.get("imports", {}).get(candidate["predecessor"] or cmd.ref)
        check((action == "adopt") == (previous is None))
        old = previous and section(data, previous["section"])
        if old:
            check(str(cmd.criterion) in old["criteria"])
        if action == "keep":
            check(old and old["wording"] == cmd.wording)
            row = old
        else:
            data, row = change(
                ctx,
                data,
                cmd,
                who,
                rev,
                cmd.heading,
                cmd.wording,
                [cmd.criterion],
                old and old["id"],
            )
        if candidate["predecessor"]:
            del data["collab"]["imports"][candidate["predecessor"]]
        data["collab"].setdefault("imports", {})[cmd.ref] = {
            "original": candidate["wording"],
            "author": candidate["author"],
            "source": candidate["source"],
            "version": section_version(row),
            "section": row["id"],
            "untouched": action == "adopt",
        }
    elif isinstance(cmd, Undo):
        saved = ext.get("imports", {}).get(cmd.ref)
        check(saved and saved["untouched"])
        item = section(data, saved["section"])
        check(
            section_version(item) == saved["version"]
            and not item.get("redlines")
            and item["id"] not in ext.get("chains", {})
        )
        check(not any(c["section"] == item["id"] for c in ext.get("comments", [])))
        data["sections"].remove(item)
        del ext["imports"][cmd.ref]
        data["order_by"] = who
    elif isinstance(cmd, Edit):
        row = section(data, cmd.section)
        check(section_version(row) == cmd.version, "section_conflict")
        data, _ = change(
            ctx,
            data,
            cmd,
            who,
            rev,
            row["heading"],
            cmd.wording,
            row["criteria"],
            row["id"],
        )
    elif isinstance(cmd, Relay):
        item = section(data, cmd.section)
        check(all(a < b for a, b in zip([now, *cmd.deadlines], cmd.deadlines)))
        author(ctx, who, ["manager"])
        ext.setdefault("chains", {})[item["id"]] = {
            "version": section_version(item),
            "steps": [],
            "due": [x.isoformat() for x in cmd.deadlines],
        }
    elif isinstance(cmd, Step):
        chain = ext.get("chains", {}).get(str(cmd.section))
        item = section(data, cmd.section)
        check(
            chain
            and len(chain["steps"]) < 4
            and chain["version"] == section_version(item)
        )
        n = len(chain["steps"])
        check(datetime.fromisoformat(chain["due"][n]) > now, "step_overdue")
        if n == 3:
            check(
                who not in {item["author"], *(s["actor"] for s in chain["steps"])},
                "independent_approval",
            )
        ticket = author(ctx, who, [ROLES[n]])
        chain["steps"].append({**ticket, "at": now.isoformat(), "note": cmd.note})
    elif isinstance(cmd, Comment):
        item = section(data, cmd.section)
        check(
            section_version(item) == cmd.version
            and cmd.start < cmd.end <= len(item["wording"])
        )
        ext.setdefault("comments", []).append(
            {
                "id": str(uuid4()),
                "section": item["id"],
                "version": cmd.version,
                "start": cmd.start,
                "end": cmd.end,
                "quote": item["wording"][cmd.start : cmd.end],
                "severity": cmd.severity,
                "reason": cmd.reason,
                "by": who,
                "closed": False,
            }
        )
    elif isinstance(cmd, Decide):
        c = next(
            (c for c in ext.get("comments", []) if c["id"] == str(cmd.comment)), None
        )
        check(c and c["closed"] == (action == "reopen"))
        if c["severity"] == "block" and action == "resolve":
            check(
                who not in (c["by"], section(data, c["section"])["author"]),
                "independent_approval",
                403,
            )
        c.update(closed=action == "resolve", resolution=cmd.reason, resolver=who)
    elif isinstance(cmd, Rule):
        check(any(c["id"] == str(cmd.requirement) for c in data["criteria"]))
        check(not cmd.blind or cmd.forbidden and all(x.strip() for x in cmd.forbidden))
        ext["rule"] = {
            "blind": cmd.blind,
            "forbidden": cmd.forbidden,
            "requirement": str(cmd.requirement),
            "actor": who,
        }
    elif isinstance(cmd, Answers):
        sheet = questions(ctx, book.present(ctx, rev, data))
        check(
            sheet["sheet"] == cmd.sheet
            and cmd.answers
            and set(map(str, cmd.answers)) <= {c["id"] for c in sheet["rows"]}
        )
        for key, answer in cmd.answers.items():
            check(not re.match(r"^[=+@-]", answer.lstrip()), "unsafe_cell", 422)
            data, _ = change(ctx, data, cmd, who, rev, "响应说明", answer, [key])
    data["active"] = None
    return data


def write(db, actor, oid, bid_id, cmd):
    role = (
        "owner"
        if cmd.action in ("approve_release", "revoke_release", "disclosure")
        else "editor"
    )
    opp = business._opportunity(db, actor, oid, role)
    require_open_space(db, opp.space_id)
    check(
        control.current(db, opp.space_id, oid)[1] != "frozen", "reference_writes_frozen"
    )
    ctx = book.load_sources(db, actor, opp, bid_id, lock=True)
    rev, current = book.stored(db, actor, opp, bid_id)
    if isinstance(cmd, Deliver):
        check(rev == cmd.expected_revision and ctx.bid_revision == cmd.bid_revision)

        def register(_, old):
            extra = deepcopy(old)
            deliver(ctx, current, cmd, str(actor.user_id), datetime.now(UTC), extra)
            return extra

        records.write(
            db,
            actor,
            space_id=opp.space_id,
            opportunity_id=oid,
            kind=delivery.KIND,
            object_key=str(bid_id),
            command=cmd,
            expected=cmd.dispatch_revision,
            role=role,
            create_data=register,
        )
        return read(db, actor, oid, bid_id)
    expected = cmd.expected_revision
    if isinstance(cmd, Edit):
        check(expected <= rev)
        expected = rev
    prepared = None
    if isinstance(cmd, Transfer):
        prepared = transfers(ctx, book.stored(db, actor, opp, bid_id)[1], rev, cmd.slot)
    records.write(
        db,
        actor,
        space_id=opp.space_id,
        opportunity_id=oid,
        kind=book.KIND,
        object_key=str(bid_id),
        command=cmd,
        expected=expected,
        role=role,
        create_data=lambda _, old: mutate(
            ctx, deepcopy(old or book.EMPTY), cmd, rev, prepared
        ),
    )
    return read(db, actor, oid, bid_id)
