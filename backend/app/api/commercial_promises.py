from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.commercial_promises import Action, ClauseCheck
from app.services.commercial_identity import Principal, current_principal
from app.services.commercial_v4_runner import Action as RunnerAction

router = APIRouter(prefix="/api/commercial/opportunities/{oid}", tags=["commercial-promises"])
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("/promises")
def current(oid: UUID, db: DB, actor: Actor, response: Response):
    from app.services.commercial_promises import read

    response.headers["Cache-Control"] = "private, no-store"
    return read(db, actor, oid)


@router.post("/promises")
def apply(oid: UUID, cmd: Action, db: DB, actor: Actor, response: Response):
    from app.services.commercial_promises import save

    response.headers["Cache-Control"] = "private, no-store"
    return save(db, actor, oid, cmd)


@router.post("/promises/clause-check")
def check_clause(oid: UUID, cmd: ClauseCheck, db: DB, actor: Actor, response: Response):
    from app.services.commercial_clause_check import check

    response.headers["Cache-Control"] = "private, no-store"
    return check(db, actor, oid, cmd)


@router.get("/promises/local-runner")
def local_status(oid: UUID, db: DB, actor: Actor, response: Response):
    from app.services.commercial_v4_runner import overview

    response.headers["Cache-Control"] = "private, no-store"
    return overview(db, actor, oid)


@router.post("/promises/local-runner")
def local_action(
    oid: UUID, cmd: RunnerAction, db: DB, actor: Actor, response: Response
):
    from app.services.commercial_v4_runner import act

    response.headers["Cache-Control"] = "private, no-store"
    return act(db, actor, oid, cmd)
