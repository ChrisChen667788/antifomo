"""Verify priority leads against the current visible package history independent of search terms."""

from collections import defaultdict
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select

from app.models.commercial_intelligence import (
    IntelligenceSignal,
    IntelligenceSignalRevision,
    SourceRegistration,
)
from app.services import commercial_intelligence as intel
from app.services.commercial_r10_packages import PackageIndex, key, lot_key
from app.services.commercial_track_candidates import _moment


def reconcile(db, actor, sid, candidates):
    priority = []
    for item in candidates:
        if item.get("initial_disposition", item["disposition"]) != "priority_review" or not item.get(
            "signal_id"
        ):
            continue
        item.setdefault("initial_disposition", item["disposition"])
        item.setdefault("initial_reason", item["reason"])
        item["reason"], item["disposition"] = item["initial_reason"], item["initial_disposition"]
        item.pop("related_changes", None)
        due = _moment(item.get("deadline"))
        if due:
            timestamp, timed = due
            now = datetime.now(UTC).astimezone(timestamp.tzinfo)
            if (timed and timestamp < now) or timestamp.date() < now.date():
                item.update(disposition="archived", reason="原文响应期限已过")
                continue
            if not timed and timestamp.date() == now.date():
                item.update(disposition="verify_deadline", reason="原文只列截止日期，今日具体截止时点待核")
                continue
        priority.append(item)
    if not priority:
        return

    # Read only identifiers from the space to compare NFKC-normalized project numbers
    # across SQLite and PostgreSQL. Hydrate current evidence for matching projects only.
    numbers = {key(item.get("project_id")) for item in priority} - {""}
    ids = {UUID(item["signal_id"]) for item in priority}
    overflow, groups = set(), defaultdict(int)
    revision, signal, source = IntelligenceSignalRevision, IntelligenceSignal, SourceRegistration
    query = (
        select(signal.id, revision.payload["project_snapshot"]["number"].as_string())
        .join(revision, revision.revision_id == signal.current_revision_id)
        .join(source, source.id == signal.source_id)
        .where(
            signal.space_id == sid,
            signal.kind == "procurement",
            source.access_revoked.is_(False),
            source.config["audience"].as_string() == "space",
        )
    )
    if numbers:
        for peer, value in db.execute(query):
            number = key(value)
            if number in numbers:
                groups[number] += 1
                if groups[number] <= 256:
                    ids.add(peer)
                else:
                    overflow.add(number)
    visible = []
    identifiers = list(ids)
    for offset in range(0, len(identifiers), 128):
        visible.extend(
            intel.list_signals(
                db,
                actor,
                sid,
                matching_ids=identifiers[offset : offset + 128],
                limit=None,
                group_duplicates=False,
            )
        )
    by_id = {signal["id"]: signal for signal in visible}
    packages = PackageIndex(visible)
    for item in priority:
        origin = by_id.get(item["signal_id"])
        if not origin or origin["revision_id"] != item["revision_id"]:
            item.update(disposition="review_change", reason="公告已有新修订，请核实最新原文")
            continue
        if key(item.get("project_id")) in overflow:
            item.update(disposition="manual_review", reason="同项目公告超出单次复核上限，请核实最新办理状态")
            continue
        lot = lot_key(item.get("package_id"))
        changes = [
            p
            for p in packages.related(origin)
            if (p["has_change"] or p["relation"] == "result") and (p["all_lots"] or not lot or lot in p["lots"])
        ]
        if changes:
            item.update(
                disposition="review_change",
                reason="同一采购人、项目及标包已有更正、终止或结果，请核对最新原文",
                related_changes=[
                    {"signal_id": p["signal_id"], "revision_id": p["evidence_id"], "stage": p["relation"]}
                    for p in changes
                ],
            )
