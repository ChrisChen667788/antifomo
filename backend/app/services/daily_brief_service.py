from __future__ import annotations

from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
import subprocess
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from sqlalchemy import desc, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.entities import Item
from app.models.research_entities import ResearchWatchlist, ResearchWatchlistChangeEvent
from app.models.workflow_entities import DailyBriefSnapshot
from app.services.content_extractor import normalize_text
from app.services.source_url_privacy import (
    canonicalize_persisted_url,
    redact_sensitive_url_values,
    redact_sensitive_urls,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
AUDIO_ROOT = PROJECT_ROOT / ".storage" / "daily_brief_audio"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _today_key() -> str:
    return _utc_now().strftime("%Y-%m-%d")


def _top_items(db: Session, *, user_id: UUID, limit: int = 5) -> list[dict[str, Any]]:
    items = list(
        db.scalars(
            select(Item)
            .where(Item.user_id == user_id)
            .where(Item.status == "ready")
            .options(selectinload(Item.tags))
            .order_by(desc(Item.created_at))
            .limit(limit)
        )
    )
    rows: list[dict[str, Any]] = []
    for item in items:
        source_url = canonicalize_persisted_url(item.source_url)
        rows.append(
            {
                "id": str(item.id),
                "title": normalize_text(item.title or "") or "未命名内容",
                "source_domain": item.source_domain or "unknown",
                "summary": normalize_text(item.short_summary or item.long_summary or source_url or ""),
                "action_suggestion": item.action_suggestion or "later",
                "score_value": float(item.score_value) if item.score_value is not None else None,
                "source_url": source_url,
            }
        )
    return rows


def _latest_watchlist_changes(db: Session, *, user_id: UUID, limit: int = 4) -> list[dict[str, Any]]:
    events = list(
        db.scalars(
            select(ResearchWatchlistChangeEvent)
            .join(ResearchWatchlist, ResearchWatchlist.id == ResearchWatchlistChangeEvent.watchlist_id)
            .where(ResearchWatchlist.user_id == user_id)
            .order_by(desc(ResearchWatchlistChangeEvent.created_at))
            .limit(limit)
        )
    )
    return [
        {
            "id": str(event.id),
            "change_type": event.change_type,
            "summary": event.summary,
            "severity": event.severity,
            "created_at": event.created_at.isoformat() if event.created_at else None,
        }
        for event in events
    ]


def _build_audio_script(payload: dict[str, Any]) -> str:
    lines = ["Anti-fomo 今日简报。"]
    headline = normalize_text(str(payload.get("headline") or ""))
    if headline:
        lines.append(headline)
    for item in list(payload.get("top_items") or [])[:3]:
        title = normalize_text(str(item.get("title") or ""))
        summary = normalize_text(str(item.get("summary") or ""))
        if title:
            lines.append(f"重点内容：{title}。")
        if summary:
            lines.append(summary[:110])
    for change in list(payload.get("watchlist_changes") or [])[:2]:
        summary = normalize_text(str(change.get("summary") or ""))
        if summary:
            lines.append(f"Watchlist 变化：{summary}。")
    return " ".join(lines)


def _generate_audio(snapshot: DailyBriefSnapshot, *, script: str) -> tuple[str, str | None]:
    # A refresh may supersede this render before say returns. Publish only
    # after checking the generation inside the final short transaction.
    AUDIO_ROOT.mkdir(parents=True, exist_ok=True)
    audio_path = AUDIO_ROOT / f"{snapshot.items_payload['_audio_generation']}.aiff"
    subprocess.run(["say", "-o", str(audio_path), script], check=True, capture_output=True, text=True, timeout=20)
    if not audio_path.stat().st_size:
        return "unavailable", None
    return "ready", f"/api/mobile/daily-brief/audio/{snapshot.id}"


def _build_brief_payload(db: Session, *, user_id: UUID) -> dict[str, Any]:
    top_items = _top_items(db, user_id=user_id, limit=5)
    watchlist_changes = _latest_watchlist_changes(db, user_id=user_id, limit=4)
    headline = normalize_text(top_items[0]["title"]) if top_items else "今天先处理 watchlist 变化和最新高价值内容。"
    summary = "；".join(
        [row["title"] for row in top_items[:3]]
        + [change["summary"] for change in watchlist_changes[:2]]
    )
    return {
        "headline": headline,
        "summary": summary or "今天暂无新的高价值内容，建议刷新专题或继续处理稍后读。",
        "top_items": top_items,
        "watchlist_changes": watchlist_changes,
        "generated_at": _utc_now().isoformat(),
    }


def build_daily_brief_snapshot(db: Session, *, user_id: UUID, force_refresh: bool = False) -> DailyBriefSnapshot:
    brief_date = _today_key()
    lookup = (
        select(DailyBriefSnapshot)
        .where(DailyBriefSnapshot.user_id == user_id, DailyBriefSnapshot.brief_date == brief_date)
        .order_by(desc(DailyBriefSnapshot.created_at), desc(DailyBriefSnapshot.id))
        .limit(1)
        .execution_options(populate_existing=True)
    )
    existing = db.scalar(lookup)
    if existing is not None and not force_refresh:
        return existing

    payload = _build_brief_payload(db, user_id=user_id)
    script = _build_audio_script(payload)
    generation = uuid4().hex
    # Older databases have a non-unique user/date index. Use the primary
    # key to arbitrate simultaneous first inserts across worker processes,
    # while retaining any existing snapshot ID and its public audio URL.
    snapshot_id = existing.id if existing else uuid5(
        NAMESPACE_URL, f"anti-fomo:daily-brief:{user_id}:{brief_date}"
    )
    pending = {**payload, "_audio_generation": generation}

    change = (
        update(DailyBriefSnapshot)
        .where(DailyBriefSnapshot.id == snapshot_id, DailyBriefSnapshot.user_id == user_id)
        .execution_options(synchronize_session=False)
    )

    def publish_text(*, create: bool) -> None:
        # An explicit SQLite read transaction cannot upgrade a stale WAL
        # snapshot to a writer. Release it before the short text write.
        if db.get_bind().dialect.name == "sqlite":
            db.commit()
        fields = dict(items_payload=pending, audio_script=script, audio_status="pending", audio_url=None)
        if create:
            db.add(DailyBriefSnapshot(id=snapshot_id, user_id=user_id, brief_date=brief_date, **fields))
        else:
            db.execute(change.values(**fields))
        db.commit()

    try:
        publish_text(create=existing is None)
    except IntegrityError:
        db.rollback()
        if existing is not None:
            raise
        winner = db.scalar(lookup)
        if winner is None or winner.id != snapshot_id:
            raise
        if not force_refresh:
            return winner
        publish_text(create=False)

    # Use a transient copy: reading expired ORM attributes after commit
    # would acquire another connection for the entire speech synthesis.
    render = DailyBriefSnapshot(id=snapshot_id, user_id=user_id, brief_date=brief_date, items_payload=pending)
    staged = AUDIO_ROOT / f"{generation}.aiff"
    try:
        try:
            audio_status, audio_url = _generate_audio(render, script=script)
        except Exception:
            # Audio is optional. The persisted text and script stay usable.
            audio_status, audio_url = "unavailable", None

        result = db.execute(
            change.where(DailyBriefSnapshot.items_payload["_audio_generation"].as_string() == generation)
            .values(items_payload=payload, audio_status=audio_status, audio_url=audio_url)
        )
        if result.rowcount == 1 and audio_status == "ready":
            try:
                if staged.exists():
                    staged.replace(AUDIO_ROOT / f"{snapshot_id}.aiff")
            except OSError:
                db.execute(change.values(audio_status="unavailable", audio_url=None))
        db.commit()
    finally:
        with suppress(OSError):
            staged.unlink(missing_ok=True)
    return db.scalars(lookup).one()


def serialize_daily_brief(snapshot: DailyBriefSnapshot) -> dict[str, Any]:
    payload = redact_sensitive_url_values(snapshot.items_payload or {})
    return {
        "snapshot_id": str(snapshot.id),
        "brief_date": snapshot.brief_date,
        "headline": payload.get("headline") or "",
        "summary": payload.get("summary") or "",
        "top_items": payload.get("top_items") or [],
        "watchlist_changes": payload.get("watchlist_changes") or [],
        "generated_at": payload.get("generated_at") or snapshot.created_at,
        "audio_status": snapshot.audio_status,
        "audio_url": snapshot.audio_url,
        "audio_script": (
            redact_sensitive_urls(snapshot.audio_script)
            if snapshot.audio_script is not None
            else None
        ),
    }
