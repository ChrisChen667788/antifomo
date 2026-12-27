"""Read the internal bid desk or record a single, attributed operation."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from app.api.commercial_channels import private
from app.db.session import get_db
from app.schemas.commercial_bidroom import Command, DocumentPreview
from app.schemas.commercial_v3_volumes import VolumeCommand
from app.schemas.commercial_v4_documents import InspectionCommand
from app.services.commercial_identity import Principal, current_principal


class BidRoute(APIRoute):
    """Bound JSON before decoding, including chunked requests. Never echo file bytes."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def guarded(request: Request):
            if request.method != "POST":
                return await handler(request)
            size = 0

            async def receive():
                nonlocal size
                event = await request.receive()
                size += len(event.get("body", b""))
                # Base64 for a 5 MiB bundle plus a bounded JSON envelope.
                if size > 7_200_000:
                    raise HTTPException(413, {"code": "bidroom_document_size"})
                return event

            try:
                return await handler(Request(request.scope, receive))
            except RequestValidationError:
                raise HTTPException(422, {"code": "bidroom_document_invalid"}) from None

        return guarded


router = APIRouter(
    route_class=BidRoute,
    prefix="/api/commercial/opportunities/{oid}/bidroom",
    tags=["commercial-bidroom"],
    dependencies=[Depends(private)],
)
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[Principal, Depends(current_principal)]


@router.get("")
def bidroom(oid: UUID, db: DB, actor: Actor):
    from app.services.commercial_bidroom import read

    return read(db, actor, oid)


@router.post("")
def record_bid(oid: UUID, cmd: Command, db: DB, actor: Actor):
    from app.services.commercial_bidroom import write

    return write(db, actor, oid, cmd)


@router.post("/documents/preview")
def preview_documents(oid: UUID, cmd: DocumentPreview, db: DB, actor: Actor):
    from app.services.commercial_bidroom import preview

    return preview(db, actor, oid, cmd)


@router.get("/volumes")
def long_volumes(oid: UUID, db: DB, actor: Actor):
    from app.services.commercial_v3_volumes import read

    return read(db, actor, oid)


@router.post("/volumes")
def record_volume(oid: UUID, cmd: VolumeCommand, db: DB, actor: Actor):
    from app.services.commercial_v3_volumes import write

    return write(db, actor, oid, cmd)


@router.get("/inspection")
def inspect_sources(oid: UUID, db: DB, actor: Actor):
    from app.services.commercial_v4_documents import read

    return read(db, actor, oid)


@router.post("/inspection")
def inspect_source(oid: UUID, cmd: InspectionCommand, db: DB, actor: Actor):
    from app.services.commercial_v4_documents import write

    return write(db, actor, oid, cmd)
