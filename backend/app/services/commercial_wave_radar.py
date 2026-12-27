"""Live-space radar facade. Never accept a client-supplied URL as an original."""

import re
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID
from xml.etree.ElementTree import ParseError
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from defusedxml.common import DefusedXmlException
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select

from app.models.commercial_intelligence import (
    IntelligenceSignal,
    IntelligenceSignalRevision,
)
from app.services import commercial_intelligence as intelligence
from app.services import commercial_rule_trial as trials
from app.services import commercial_source_parsers as parsers
from app.services import commercial_v3_radar_lease as lease
from app.services import commercial_wave_radar_notices_review as changes
from app.services import commercial_wave_radar_queue as queue
from app.services import commercial_work_record as records
from app.services.commercial_identity import require_role
from app.services.commercial_r7_radar import COVERAGE
from app.services.commercial_runtime import digest

PROVIDER = "wave-ccgp-recheck"
CCGP = re.compile(
    r"https://www\.ccgp\.gov\.cn/cggg/(?:zygg|dfgg)/gkzb/\d{6}/t\d{8}_\d+\.htm"
)
CST = ZoneInfo("Asia/Shanghai")


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Recheck(Command):
    signal_id: UUID
    revision_id: UUID
    candidate: str | None = Field(default=None, max_length=200)
    confirmed: StrictBool


class Costs(Command):
    trial_ids: list[UUID] = Field(min_length=1, max_length=6)
    hourly_fen: int = Field(strict=True, ge=0, le=100_000_000)
    per_item_fen: int = Field(strict=True, ge=0, le=100_000_000)


class Dossier(Command):
    files: list[str] = Field(min_length=1, max_length=40)
    plan: changes.Plan


def source(db, actor, sid, signal_id):
    signal = intelligence.get_signal(db, actor, signal_id)
    if signal["space_id"] != str(sid):
        raise HTTPException(404, {"code": "radar_not_found"})
    grant = intelligence.source_for(db, actor, UUID(signal["source_id"]), "editor")
    config = grant.config
    if (
        not CCGP.fullmatch(signal["url"])
        or grant.status != "active"
        or config["parser_key"] != "ccgp"
        or config["collection_method"] == "authorized_import"
        or intelligence.access_blocked(grant)
    ):
        raise HTTPException(409, {"code": "radar_source_unavailable"})
    return signal, grant


def sources(db, actor, sid):
    rev = IntelligenceSignalRevision
    query = (
        select(IntelligenceSignal.id)
        .join(
            rev,
            (rev.signal_id == IntelligenceSignal.id)
            & (rev.revision_id == IntelligenceSignal.current_revision_id),
        )
        .where(
            IntelligenceSignal.space_id == sid,
            rev.payload["url"].as_string().startswith("https://www.ccgp.gov.cn/cggg/"),
        )
        .order_by(rev.created_at.desc(), IntelligenceSignal.id)
        .limit(61)
    )
    rows = []
    ids = list(db.scalars(query))
    for signal_id in ids[:60]:
        try:
            signal, _ = source(db, actor, sid, signal_id)
        except HTTPException as exc:
            if exc.status_code not in (403, 404, 409):
                raise
            continue
        rows.append({k: signal[k] for k in ("id", "revision_id", "title", "url")})
    return {"sources": rows, "recent_only": True}


def recheck(db, actor, sid, cmd):
    if not cmd.confirmed:
        raise ValueError("confirm")
    doc, grant = source(db, actor, sid, cmd.signal_id)
    queue.ensure(doc["revision_id"] == str(cmd.revision_id))
    url = cmd.candidate or doc["url"]
    if (
        not CCGP.fullmatch(url)
        or cmd.candidate is not None
        and (not cmd.candidate or url == doc["url"])
    ):
        raise ValueError("column")
    config = grant.config
    intelligence.column_url(url, config)
    epoch = grant.revision
    limit = min(262144, config["max_bytes"])
    now = datetime.now(UTC)
    if grant.next_due_at and intelligence._utc(grant.next_due_at) > now:
        raise HTTPException(429, {"code": "radar_source_cooldown"})
    generation = lease.reserve(db, actor, digest(url), now, provider=PROVIDER)
    try:
        response = intelligence.http_read(url, config, limit, robots_cache={})
    finally:
        end = datetime.now(UTC)
        lease.release(
            db,
            generation,
            end,
            end + timedelta(seconds=max(60, 60 * config.get("interval_minutes", 1))),
            provider=PROVIDER,
        )
    current, current_grant = source(db, actor, sid, cmd.signal_id)
    queue.ensure(
        current_grant.revision == epoch
        and current["revision_id"] == str(cmd.revision_id),
        "radar_source_changed",
    )
    state = "unavailable"
    actual = None
    if "error" not in response:
        try:
            content = parsers.parse_site_page(
                response["body"], url, "ccgp", expected="detail"
            )["document"]["body"]
            if not content.strip():
                raise ValueError("empty")
        except (KeyError, ValueError, TypeError):
            state = "unreadable"
        else:
            actual = intelligence.sha(content)
            state = "same" if actual == doc["content_sha256"] else "changed"
    return {
        "state": state,
        "review": bool(cmd.candidate) or state != "same",
        "replacement_approved": False,
        "original": doc["url"],
        "checked_url": url,
        "expected": doc["content_sha256"],
        "observed": actual,
        "checked_at": end.isoformat(),
    }


def trial(db, actor, sid, row, recheck_sample):
    state = row["data"]
    if state.get("status") == "discarded":
        return None
    grants = state["sources"]
    tid = UUID(state["track_id"])
    _track, cfg, sources = trials.coverage.configuration(db, actor, sid, tid)
    if grants != {key: source.revision for key, source in sources.items()} or set(
        sources
    ) != set(cfg["source_ids"]):
        return None
    m, version = records.lookup(db, actor, sid, COVERAGE, UUID(state["manifest_id"]))
    manifest = version.data
    if (
        m.revision != state["manifest_revision"]
        or manifest["start"] != manifest["end"]
        or manifest["source_id"] not in sources
    ):
        return None
    channel = sources[manifest["source_id"]]
    totals = trials._summary(state)
    ready = bool(
        state["sample"]
        and len(state["reviewers"]) == 2
        and not totals.get("waiting")
        and not totals.get("dispute")
    )
    base = {
        "id": row["id"],
        "name": channel.name,
        "track": cfg["name"],
        "date": manifest["start"],
        "as_of": state["as_of"],
        "ready": ready,
        "sample_size": len(state["sample"]),
    }
    if not recheck_sample:
        return base
    queue.ensure(ready, "radar_blind_incomplete")
    snap = trials._sample(db, actor, sid, state)
    queue.ensure(
        snap["sample_hash"] == state["sample_hash"]
        and snap["available"] == state["available"]
        and snap["gaps"] == state["gaps"],
        "radar_sample_changed",
    )
    for item in state["sample"]:
        doc = intelligence.get_signal(db, actor, UUID(item["signal_id"]))
        when = datetime.fromisoformat(doc["fetched_at"]).astimezone(CST)
        queue.ensure(
            when.date().isoformat() == manifest["start"]
            and doc["revision_id"] == item["revision_id"]
            and doc["content_sha256"] == item["body_hash"],
            "radar_check_observation_day",
        )
    return {
        **base,
        "gaps": state["gaps"],
        "complete": state["complete"],
        "totals": totals,
    }


def costing(db, actor, sid, cmd):
    ids = cmd.trial_ids
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate")
    result = []
    for trial_id in ids:
        record, version = records.lookup(db, actor, sid, trials.KIND, trial_id)
        item = trial(db, actor, sid, records.output(record, version), True)
        queue.ensure(item, "radar_trial_stale")
        if result:
            queue.ensure(result[0]["date"] == item["date"], "radar_mixed_days")
        summary = item.pop("totals")
        for side in ("old", "new"):
            minutes = summary.get(side + "_minutes", 0)
            leads = summary.get(side + "_valid", 0)
            cost = (
                Decimal(minutes) * cmd.hourly_fen / 60
                + Decimal(item["sample_size"]) * cmd.per_item_fen
            )
            item[side] = {
                k: summary.get(side + "_" + k, 0)
                for k in (
                    "valid",
                    "false_positive",
                    "false_negative",
                    "minutes",
                    "precision",
                    "miss_rate",
                    "false_positive_rate",
                    "minutes_per_valid",
                )
            }
            item[side]["cny"] = money(cost)
            item[side]["cny_per_valid"] = money(cost / leads) if leads else None
        item["excluded"] = item["sample_size"] - summary.get("eligible", 0)
        result.append(item)
    return {
        "comparisons": result,
        "estimated": True,
        "combined": False,
        "currency": "CNY",
    }


def money(fen):
    return str((fen / 100).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def run(db, actor, sid, action, params):
    if action in queue.ACTIONS:
        return queue.execute(db, actor, sid, action, params)
    require_role(
        db, sid, actor, "editor" if action in {"sources", "recheck"} else "reviewer"
    )
    if action == "dossier":
        cmd = Dossier.model_validate(params)
        files = [xml.encode("utf-8") for xml in cmd.files]
        if sum(map(len, files)) > 900_000:
            raise ValueError("limit")
        return changes.review(cmd.plan, files, datetime.now(UTC))
    if action == "sources":
        Command.model_validate(params)
        return sources(db, actor, sid)
    if action == "recheck":
        return recheck(db, actor, sid, Recheck.model_validate(params))
    if action == "trials":
        Command.model_validate(params)
        payload = []
        for row in records.documents(db, actor, sid, trials.KIND)[:60]:
            try:
                view = trial(db, actor, sid, row, False)
            except HTTPException as exc:
                if exc.status_code not in (403, 404, 409):
                    raise
                continue
            if view:
                payload.append(view)
        return {"trials": payload, "recent_only": True}
    if action == "cost":
        return costing(db, actor, sid, Costs.model_validate(params))
    raise ValueError("unknown")


def execute(db, actor, sid, action, params):
    try:
        return run(db, actor, sid, action, params)
    except (
        ParseError,
        DefusedXmlException,
        ZoneInfoNotFoundError,
        ValueError,
        TypeError,
        OverflowError,
        RecursionError,
        KeyError,
        IndexError,
    ):
        raise HTTPException(422, {"code": "radar_invalid_request"}) from None
