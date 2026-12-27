from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.decision_studio_entities import KnowledgeSpace, KnowledgeSpaceMembership
from app.schemas.commercial_auth import LoginRequest, MembershipRequest
from app.models.commercial_identity import CommercialCredential
from app.services.commercial_identity import Principal, authenticate, current_principal, require_role, revoke_session, utc

router = APIRouter(tags=["commercial-auth"])


@router.post("/api/commercial/auth/login")
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> dict:
    token, session = authenticate(db, payload.username, payload.password.get_secret_value())
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return {"access_token": token, "token_type": "bearer", "expires_at": utc(session.expires_at)}


@router.post("/api/commercial/auth/logout", status_code=204)
def logout(principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> Response:
    revoke_session(db, principal)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/api/me")
def me(response: Response, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    rows = db.execute(select(KnowledgeSpace.id, KnowledgeSpace.name, KnowledgeSpace.owner_user_id, KnowledgeSpaceMembership.role).outerjoin(KnowledgeSpaceMembership, (KnowledgeSpaceMembership.space_id == KnowledgeSpace.id) & (KnowledgeSpaceMembership.member_id == str(principal.user_id))).where(KnowledgeSpace.status == "active", (KnowledgeSpace.owner_user_id == principal.user_id) | KnowledgeSpaceMembership.role.is_not(None))).all()
    response.headers["Cache-Control"] = "no-store"
    spaces = []
    for row in rows:
        require_role(db, row.id, principal)
        spaces.append({"space_id": str(row.id), "name": row.name, "role": "owner" if row.owner_user_id == principal.user_id else row.role})
    return {"user_id": str(principal.user_id), "persona": principal.persona, "spaces": spaces}


@router.get("/api/commercial/spaces")
def spaces(response: Response, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    return {"spaces": me(response, principal, db)["spaces"]}


@router.get("/api/commercial/spaces/{space_id}/members")
def members(space_id: UUID, response: Response, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    space = require_role(db, space_id, principal, "owner")
    # Never expand display-name access beyond the existing assignee directory.
    from app.api.commercial_business import assignees

    response.headers["Cache-Control"] = "no-store"
    names = {entry["user_id"]: entry["name"] for entry in assignees(space.id, db, principal)}
    rows = db.execute(
        select(KnowledgeSpaceMembership.member_id, KnowledgeSpaceMembership.role)
        .where(KnowledgeSpaceMembership.space_id == space.id)
        .order_by(KnowledgeSpaceMembership.member_id)
    )
    return {
        "space_id": str(space.id),
        "members": [
            {"user_id": mid, "role": role, **({"name": names[mid]} if names.get(mid) else {})}
            for mid, role in rows
        ],
    }


@router.put("/api/commercial/spaces/{space_id}/members/{user_id}")
def set_member(space_id: UUID, user_id: UUID, payload: MembershipRequest, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> dict:
    space = require_role(db, space_id, principal, "owner")
    if user_id == space.owner_user_id:
        raise HTTPException(409, "Owner membership cannot be changed here.")
    credential = db.scalar(select(CommercialCredential.user_id).where(CommercialCredential.user_id == user_id, CommercialCredential.is_active.is_(True)))
    if credential is None:
        raise HTTPException(404, "Active commercial user not found.")
    member = db.scalar(select(KnowledgeSpaceMembership).where(KnowledgeSpaceMembership.space_id == space.id, KnowledgeSpaceMembership.member_id == str(user_id)))
    if member is None:
        member = KnowledgeSpaceMembership(space_id=space.id, member_id=str(user_id), role=payload.role)
        db.add(member)
    else:
        member.role = payload.role
    db.commit()
    return {"space_id": str(space.id), "user_id": str(user_id), "role": payload.role}


@router.delete("/api/commercial/spaces/{space_id}/members/{user_id}", status_code=204)
def delete_member(space_id: UUID, user_id: UUID, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)) -> Response:
    space = require_role(db, space_id, principal, "owner")
    if user_id == space.owner_user_id:
        raise HTTPException(409, "Owner membership cannot be removed here.")
    db.execute(delete(KnowledgeSpaceMembership).where(KnowledgeSpaceMembership.space_id == space.id, KnowledgeSpaceMembership.member_id == str(user_id)))
    db.commit()
    return Response(status_code=204)
