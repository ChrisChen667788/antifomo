"""Evidence-bound tender amendment preview, never a write or authorization."""

import hashlib
import re
from collections import defaultdict
from datetime import date
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID

from clauses import Blocked, digest, index_volume
from clauses_lots import assess, review_scope
from forecast_io import identifier, instant
from notices_review import _coverage
from notices_source import Code, Digest, Invalid, Record, clock
from pydantic import Field, StrictBool
from quote_math import check as check_quote


class Owner(Record):
    actor: UUID
    role: Literal["sa", "sales", "finance", "delivery", "legal", "manager"]
    active: StrictBool
    expires: str


class Target(Record):
    ref: Digest
    sheet_digest: Digest | None = None
    text_sha256: Digest
    anchor: Code
    kind: Literal["quotation", "technical"]
    action: Literal["review", "replace", "withdraw"]


class Delay(Record):
    previous_deadline: str
    deadline: str
    opening: str | None = None
    performance: str | None = None


class Pin(Record):
    volume: UUID
    lot: Code
    id: UUID
    signal_id: UUID
    revision_id: UUID
    span_id: UUID
    answer_sha256: Digest
    targets: list[Target] = Field(max_length=300)
    delay: Delay | None = None


Identity = Annotated[
    str, Field(min_length=1, max_length=140, pattern=r"^[^\x00-\x1f]+$")
]


class ImpactPlan(Record):
    basis: Digest
    revision: int = Field(strict=True, ge=1)
    buyer: Identity
    buyer_identifier: Identity
    project_number: Identity
    owners: list[Owner] = Field(max_length=1000)
    answers: list[Pin] = Field(min_length=1, max_length=80)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def require(test, error):
    if not test:
        raise Invalid(error)


def stamp(value):
    at = clock(value)
    require(at is not None, "offset_required")
    return at


# The native response picker identifies formal replies by the same prefix.
REPLY = re.compile(
    r"^(?:[（(]?[一二三四五六七八九十0-9]+[）).、]\s*)?(?:采购人|采购单位|招标人|答疑)?(?:答复(?:意见|内容)?|答|回复|回应|澄清说明|澄清内容)\s*[：:]\s*\S"
)
LABELS = {"deadline": "递交截止", "opening": "开标时间", "performance": "履约时间"}
POINTS = tuple(LABELS)


def _sources(answers):
    require(
        set(answers) == {"items"}
        and isinstance(answers["items"], list)
        and 1 <= len(answers["items"]) <= 80,
        "answer_limit",
    )
    index = {}
    signals = set()
    for row in answers["items"]:
        key = identifier(row["id"])
        signal = identifier(row["signal_id"])
        require(key not in index and signal not in signals, "multiple_editions")
        identifier(row["revision_id"])
        require(row["status"] == "matched", "stale_or_unmatched_answer")
        require(
            isinstance(row["spans"], list) and 1 <= len(row["spans"]) <= 1000,
            "span_limit",
        )
        index[key] = row
        signals.add(signal)
    return index


def _reply(sources, plan, pin):
    item = sources.get(str(pin.id))
    require(
        item
        and item["signal_id"] == str(pin.signal_id)
        and item["revision_id"] == str(pin.revision_id),
        "answer_revision",
    )
    identity = item["identity"]
    require(
        all(
            identity.get(k) == getattr(plan, k)
            for k in ("buyer", "buyer_identifier", "project_number")
        )
        and identity.get("package_number") == pin.lot,
        "identity_or_package",
    )
    candidates = [
        s["text"]
        for s in item["spans"]
        if s["id"] == str(pin.span_id) and sha(s["text"]) == pin.answer_sha256
    ]
    require(len(candidates) == 1 and REPLY.match(candidates[0]), "answer_locator")
    text = candidates[0]
    require(
        len(text) <= 12000
        and not re.search(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", text),
        "answer_format",
    )
    # Only explicitly labelled, single-lot replies. No fuzzy name matching.
    labels = re.findall(r"(?:^|[，,；;。：:\s])标包\s*[：:]\s*([^，,；;。\s]+)", text)
    require(
        labels == [pin.lot]
        and text.count("标包") == 1
        and not re.search(
            r"全部(?:包|标段)|所有(?:包|标段)|各包|各标段|第[一二三四五六七八九十0-9A-Za-z]+包|另包|跨包|all lots",
            text,
            re.IGNORECASE,
        ),
        "explicit_lot_required",
    )
    if not pin.delay and any(label in text for label in LABELS.values()):
        raise Invalid("time_review_required")
    if pin.delay and re.search(
        r"不变|暂定|尚未|取消|撤回|另行|拟于|原定|并非|未确认|不延期|不得|否决", text
    ):
        raise Invalid("manual_date_review")
    return text


def _milestones(vol, delay, text):
    original = {k: stamp(vol[k]) for k in POINTS}
    require(
        original["deadline"] <= original["opening"] <= original["performance"],
        "original_order",
    )
    old = stamp(delay.previous_deadline)
    require(old == original["deadline"], "old_deadline_changed")
    current = dict(original)
    for key, label in LABELS.items():
        raw = getattr(delay, key)
        found = re.findall(
            r"(?:^|[；;，,\s])" + label + r"\s*[：:]\s*([^；;，,。\s]+)", text
        )
        require(
            found == ([raw] if raw else []) and text.count(label) == len(found),
            "date_anchor",
        )
        if raw:
            current[key] = stamp(raw)
    require(current["deadline"] > old, "not_extension")
    return original, current


def _owner(row, owners, now):
    actor = row.get("owner")
    if not actor:
        return {"owner_row": None, "role": None, "issue": "unassigned"}
    match = owners.get(identifier(actor))
    if not match:
        return {"owner_row": None, "role": None, "issue": "owner_not_in_roster"}
    i, person = match
    if not person.active or stamp(person.expires) <= now:
        return {"owner_row": None, "role": None, "issue": "reassign"}
    return {"owner_row": i, "role": person.role, "issue": None}


def _position(row):
    return {
        "page": row["page"],
        "part": row["part"],
        "line": row["line"],
        "ref": row["ref"],
    }


def _locate(target, text, index):
    row = index.get(target.ref)
    require(row and sha(row["text"]) == target.text_sha256, "row_drift")
    require(
        row.get("status") not in {"scope", "mapping", "shared", "exclude"},
        "row_out_of_scope",
    )
    # Force tokens to be explicit and standalone, so e.g. Q-1 cannot match Q-10.
    pattern = re.compile(
        r"(?<![A-Za-z0-9_./-])" + re.escape(target.anchor) + r"(?![A-Za-z0-9_./-])"
    )
    require(
        len(pattern.findall(row["text"])) == 1 and len(pattern.findall(text)) == 1,
        "anchor",
    )
    return row


def _periods(ids, docs, old, new, authority):
    intervals = []
    expiry = []
    chains = set()
    for pid in ids:
        doc = docs[pid]
        chains.add(identifier(doc["chain"]))
        start, end = (date.fromisoformat(doc[k]) for k in ("start", "end"))
        require(start <= end, "certificate_dates")
        intervals.append((pid, SimpleNamespace(start=start, end=end)))
        expiry.append(end.isoformat())
    require(len(chains) == 1, "unrelated_certificates")
    before = _coverage(intervals, {k: v.date() for k, v in old.items()})
    schedule_ok = new["deadline"] <= new["opening"] <= new["performance"]
    dates = (
        {k: v.date() for k, v in new.items()}
        if schedule_ok
        else {"deadline": new["deadline"].date()}
    )
    after = _coverage(intervals, dates)
    if not schedule_ok:
        after.append("reconfirm_opening_and_performance")
    return {
        "expires": sorted(expiry),
        "before": before,
        "after": after,
        "new_gaps": sorted(set(after) - set(before)),
        "ack_ends_by_deadline": authority <= new["deadline"],
    }


def _row_impact(vol, row, docs, grants, old, new, now):
    try:
        issues = sorted(set(assess(vol, row, docs, grants, now)))
    except Blocked as exc:
        issues = [str(exc)]
    periods = []
    if not issues:
        for ids in row["check"]["match"]:
            require(isinstance(ids, list) and 0 < len(ids) <= 128, "proof_limit")
            until = min(
                instant(grants[vol["id"], row["ref"], pid]["expires"]) for pid in ids
            )
            cycle = _periods(ids, docs, old, new, until)
            if cycle["before"]:
                issues.append("original_coverage")
            if cycle["after"]:
                issues.append("recheck_validity")
            if cycle["ack_ends_by_deadline"]:
                issues.append("renew_ack")
            periods.append(cycle)
    return {"issues": sorted(set(issues)), "periods": periods, **_position(row)}


def _sheets(books, volumes):
    require(
        set(books) == {"items"}
        and isinstance(books["items"], list)
        and len(books["items"]) <= 24,
        "sheet_count",
    )
    rows = {}
    for book in books["items"]:
        key = identifier(book["volume"])
        require(
            key in volumes and book["lot"] == volumes[key]["lot"] and key not in rows,
            "sheet_scope",
        )
        result = check_quote(book["sheet"])
        rows[key] = (
            digest(book["sheet"]),
            {r["id"]: (i, r["issues"]) for i, r in enumerate(result["rows"], 1)},
        )
    return rows


def evaluate(view, ledger, answers, plan, now, books=None):
    volumes, docs, grants = review_scope(view, ledger, now)
    require(
        view["basis"] == plan.basis and view["revision"] == plan.revision,
        "snapshot_changed",
    )
    sources = _sources(answers)
    require(set(sources) == {str(p.id) for p in plan.answers}, "unused_answers")
    require(
        len({(p.id, p.span_id, p.answer_sha256) for p in plan.answers})
        == len(plan.answers),
        "duplicate_answer",
    )
    owners = {str(person.actor): (i, person) for i, person in enumerate(plan.owners, 1)}
    require(len(owners) == len(plan.owners), "duplicate_owner")
    sheets = _sheets(books if books is not None else {"items": []}, volumes)
    seen = set()
    delayed = set()
    targets = []
    schedules = []
    positions = {}
    obligations = defaultdict(set)

    def assign(item, row, reason):
        person = _owner(row, owners, now)
        item.update(person)
        if person["owner_row"]:
            obligations[person["owner_row"]].add(
                (item["answer_row"], row["ref"], reason)
            )

    for i, pin in enumerate(plan.answers, 1):
        key = str(pin.volume)
        vol = volumes.get(key)
        require(vol and vol["lot"] == pin.lot, "package_mismatch")
        require(pin.targets or pin.delay, "empty_mapping")
        text = _reply(sources, plan, pin)
        if key not in positions:
            positions[key] = index_volume(vol)[0]
        index = positions[key]
        require(len(targets) + len(pin.targets) <= 4800, "target_limit")
        for target in pin.targets:
            require((key, target.ref) not in seen, "duplicate_target")
            seen.add((key, target.ref))
            row = _locate(target, text, index)
            item = {
                "answer_row": i,
                "lot": pin.lot,
                "kind": target.kind,
                "action": target.action,
                "anchor": target.anchor,
                **_position(row),
            }
            if target.kind == "quotation":
                require(
                    key in sheets and target.sheet_digest == sheets[key][0],
                    "quote_version",
                )
                match = sheets[key][1].get(target.anchor)
                require(match, "quote_row")
                item.update(quote_row=match[0], arithmetic_issues=match[1])
            else:
                require(not target.sheet_digest, "not_a_quotation")
            assign(item, row, target.kind)
            targets.append(item)
        if not pin.delay:
            continue
        require(key not in delayed, "conflicting_delays")
        delayed.add(key)
        old, new = _milestones(vol, pin.delay, text)
        require(new["deadline"] > now, "deadline_past")
        results = []
        for row in index.values():
            if row.get("status") in {"exclude", "shared"}:
                continue
            if (
                not row.get("needs_proof")
                and not row.get("check")
                and not (row.get("response") or {}).get("proofs")
            ):
                continue
            detail = _row_impact(vol, row, docs, grants, old, new, now)
            detail.update(answer_row=i)
            if detail["issues"]:
                assign(detail, row, "proof")
            results.append(detail)
        schedules.append(
            {
                "lot": pin.lot,
                "answer_row": i,
                "previous": old["deadline"].isoformat(),
                "proposed": new["deadline"].isoformat(),
                "time_order_review": not new["deadline"]
                <= new["opening"]
                <= new["performance"],
                "rows": results,
            }
        )
    return {
        "status": "manual_review",
        "targets": targets,
        "extensions": schedules,
        "pending_notifications": [
            {
                "owner_row": i,
                "role": plan.owners[i - 1].role,
                "items": [
                    {"answer_row": n, "ref": ref, "reason": reason}
                    for n, ref, reason in sorted(tasks)
                ],
            }
            for i, tasks in sorted(obligations.items())
        ],
        "sent": 0,
        "written": False,
        "authority_granted": False,
    }
