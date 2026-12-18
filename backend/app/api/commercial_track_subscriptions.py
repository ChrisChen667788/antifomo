from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Query, Response
from sqlalchemy.orm import sessionmaker

from app.api.commercial_intelligence import wrap
from app.api.commercial_r8_radar import DB, Actor
from app.services import commercial_track_followup as followup
from app.services import commercial_track_screening as screening
from app.services import commercial_track_subscriptions as tracks

router = APIRouter(prefix="/api/commercial/spaces/{space_id}/tracks", tags=["track-subscriptions"])


@router.get("")
def subscriptions(
    space_id: UUID, db: DB, actor: Actor, response: Response,
    screen_track: list[UUID] | None = Query(None, max_length=6),
    confirm: str | None = Query(None, pattern="^[a-f0-9]{64}$"),
    missed: bool = False,
):
    if screen_track is not None or confirm or missed:
        response.headers["Cache-Control"] = "private, no-store"
        return screening.shortlist(db, actor, space_id, screen_track or [], confirm, missed=missed)
    return {"items": tracks.list_tracks(db, actor, space_id)}


@router.get("/followup")
def review(space_id: UUID, db: DB, actor: Actor, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return followup.review(db, actor, space_id)


@router.post("/followup/decision")
def decide(space_id: UUID, payload: followup.Decision, db: DB, actor: Actor):
    return followup.save(db, actor, space_id, payload)


@router.post("", status_code=201)
def create(space_id: UUID, payload: tracks.Definition, db: DB, actor: Actor):
    return tracks.save(db, actor, space_id, payload)


@router.put("/{track_id}")
def update(space_id: UUID, track_id: UUID, payload: tracks.Update, db: DB, actor: Actor):
    return tracks.save(db, actor, space_id, payload, track_id)


@router.get("/{track_id}/runs")
def runs(space_id: UUID, track_id: UUID, db: DB, actor: Actor, limit: int = Query(25, ge=1, le=100)):
    return tracks.history(db, actor, space_id, track_id, limit)


@router.post("/{track_id}/runs", status_code=202)
def launch(
    space_id: UUID, track_id: UUID, payload: tracks.Launch, db: DB, actor: Actor, tasks: BackgroundTasks
):
    job = wrap(lambda: tracks.enqueue(db, actor, space_id, track_id, payload.idempotency_key, resume=payload.resume))
    if job.status == "queued":
        tasks.add_task(tracks.execute, sessionmaker(bind=db.get_bind()), job.id)
    return tracks.run_view(db, actor, job)


@router.get("/{track_id}/health")
def health(space_id: UUID, track_id: UUID, db: DB, actor: Actor):
    return tracks.health(db, actor, space_id, track_id)
