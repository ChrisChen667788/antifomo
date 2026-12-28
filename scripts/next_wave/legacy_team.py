"""List unconverted live references without publishing a mapping."""

from uuid import UUID

from app.api.commercial_bidroom import DB, Actor, BidRoute
from app.services import commercial_reference_preview as preview
from app.services.commercial_reference_ledger import live_candidates
from fastapi import APIRouter, HTTPException, Response

router = APIRouter(
    prefix="/api/commercial/opportunities/{oid}/review-lab", route_class=BidRoute
)


@router.get("/legacy.json")
def report(oid: UUID, db: DB, actor: Actor, response: Response):
    if not preview.get_settings().commercial_reference_rehearsal:
        raise HTTPException(404, "preview_disabled")
    sid = preview._scope(db, actor, oid)
    baseline = preview.preview(db, actor, oid)
    board = preview.bids.read(db, actor, oid)
    candidates = sorted(
        live_candidates(db, actor, sid, oid, board),
        key=lambda c: (c["book_id"], c["line"], c["legacy_key"]),
    )
    db.expire_all()
    if (
        baseline != preview.preview(db, actor, oid)
        or baseline["basis"] != board["basis"]
        or len(candidates) != len(baseline["entries"])
    ):
        raise HTTPException(409, "refresh_required")
    pending = []
    for row, link in zip(candidates, baseline["entries"], strict=True):
        if any(link[k] != row[k] for k in ("book_id", "lot", "line")):
            raise HTTPException(409, "refresh_required")
        if not link["reference_id"] and not link["reason"]:
            pending.append(
                {
                    "lot": row["lot"],
                    "document": row["document_digest"],
                    "line": row["line"],
                    "legacy_key": row["legacy_key"],
                    "expected_text": row["text_digest"],
                }
            )
    response.headers["Content-Disposition"] = (
        'attachment; filename="pending-references.json"'
    )
    return {
        "space_id": str(sid),
        "project_id": str(oid),
        "revision": board["revision"],
        "basis": board["basis"],
        "blocked": baseline["blocked"],
        "mapped": baseline["mapped"],
        "pending": pending,
        "applied": False,
    }
