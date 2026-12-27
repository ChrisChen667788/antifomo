"""Trusted bearer identity and live space ACL. No client actor header is trusted."""
from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request
from sqlalchemy import and_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse

from app.core.config import get_settings
from app.db.session import get_db
from app.models.commercial_identity import CommercialCredential, CommercialSession
from app.models.decision_studio_entities import KnowledgeSpace, KnowledgeSpaceMembership
from app.models.entities import User
from app.services.decision_studio.spaces import ROLE_RANK

PERSONA_DEFAULT_ROLES = {"sales": "reviewer", "sa": "editor", "product": "editor", "delivery": "editor", "service": "reviewer"}
PASSWORD_ITERATIONS = 600_000


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: UUID
    session_id: UUID | None = None
    persona: str = "sales"


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def normalize_username(value: str) -> str:
    username = value.strip().casefold()
    if not re.fullmatch(r"[a-z0-9][a-z0-9@._+-]{0,159}", username):
        raise ValueError("Username must use 1-160 ASCII letters, digits, @ . _ + or -.")
    return username


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 1024:
        raise ValueError("Password must contain 12-1024 characters.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt, expected = encoded.split("$")
        if algorithm != "pbkdf2_sha256" or not 100_000 <= int(rounds) <= 2_000_000:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds)).hex()
        return hmac.compare_digest(expected, actual)
    except (TypeError, ValueError):
        return False


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _unauthorized() -> HTTPException:
    return HTTPException(401, "Invalid or expired credentials.", headers={"WWW-Authenticate": "Bearer"})


def authenticate(db: Session, username: str, password: str, *, now: datetime | None = None) -> tuple[str, CommercialSession]:
    current = now or datetime.now(UTC)
    try:
        normalized = normalize_username(username)
    except ValueError:
        normalized = ""
    credential = db.scalar(select(CommercialCredential).where(CommercialCredential.username == normalized).execution_options(populate_existing=True))
    # Unknown users still pay the same password-hash cost; failure messages never identify an account.
    stored = credential.password_hash if credential else f"pbkdf2_sha256${PASSWORD_ITERATIONS}${'00' * 16}${'00' * 32}"
    valid = verify_password(password, stored)
    if credential is None or not credential.is_active:
        raise _unauthorized()
    if credential.locked_until and utc(credential.locked_until) > current:
        raise _unauthorized()
    if not valid:
        credential.failed_attempts += 1
        if credential.failed_attempts >= 5:
            credential.locked_until = current + timedelta(minutes=5)
        db.commit()
        raise _unauthorized()
    credential.failed_attempts = 0
    credential.locked_until = None
    raw_token = secrets.token_urlsafe(32)
    session = CommercialSession(user_id=credential.user_id, token_hash=token_digest(raw_token), expires_at=current + timedelta(seconds=get_settings().commercial_session_ttl_seconds))
    db.add(session)
    db.commit()
    db.refresh(session)
    return raw_token, session


def principal_from_request(request: Request, db: Session) -> Principal:
    value = request.headers.get("authorization", "")
    scheme, _, raw_token = value.partition(" ")
    if scheme.lower() != "bearer" or not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw_token):
        raise _unauthorized()
    row = db.execute(
        select(CommercialSession.id, CommercialSession.user_id, CommercialSession.expires_at, CommercialSession.revoked_at, CommercialCredential.persona, CommercialCredential.is_active)
        .join(CommercialCredential, CommercialCredential.user_id == CommercialSession.user_id)
        .join(User, User.id == CommercialSession.user_id)
        .where(CommercialSession.token_hash == token_digest(raw_token))
    ).first()
    if row is None or not row.is_active or row.revoked_at is not None or utc(row.expires_at) <= datetime.now(UTC):
        raise _unauthorized()
    return Principal(user_id=row.user_id, session_id=row.id, persona=row.persona)


def current_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    """Always authenticate, including when commercial_team_mode is False."""
    db.info["skill_runtime"] = getattr(request.app.state, "commercial_memory_runtime", None)
    return principal_from_request(request, db)


def require_role(db: Session, space_id: UUID, principal: Principal, minimum_role: str = "viewer") -> KnowledgeSpace:
    if minimum_role not in ROLE_RANK:
        raise ValueError("Unknown minimum authorization role.")
    if principal.session_id is not None:
        live_session = db.execute(select(CommercialSession.expires_at, CommercialSession.revoked_at).where(CommercialSession.id == principal.session_id, CommercialSession.user_id == principal.user_id)).first()
        if live_session is None or live_session.revoked_at is not None or utc(live_session.expires_at) <= datetime.now(UTC):
            raise _unauthorized()
    # Read the live space, credential and this member's role in one database snapshot.
    acl = db.execute(
        select(KnowledgeSpace, KnowledgeSpaceMembership.role)
        .select_from(KnowledgeSpace)
        .join(CommercialCredential, CommercialCredential.user_id == principal.user_id)
        .outerjoin(KnowledgeSpaceMembership, and_(
            KnowledgeSpaceMembership.space_id == KnowledgeSpace.id,
            KnowledgeSpaceMembership.member_id == str(principal.user_id),
        ))
        .where(KnowledgeSpace.id == space_id, KnowledgeSpace.status == "active",
               CommercialCredential.is_active.is_(True))
        .execution_options(populate_existing=True)
    ).first()
    if acl is None:
        raise HTTPException(403, {"code": "commercial_space_access_denied", "message": "Space access denied."})
    space, member_role = acl
    role = "owner" if space.owner_user_id == principal.user_id else member_role
    if role not in ROLE_RANK:
        raise HTTPException(403, {"code": "commercial_space_access_denied", "message": "Space access denied."})
    if ROLE_RANK[role] < ROLE_RANK[minimum_role]:
        raise HTTPException(403, {"code": "commercial_space_role_insufficient", "message": "Space access denied."})
    return space


def revoke_session(db: Session, principal: Principal) -> None:
    if principal.session_id:
        db.execute(update(CommercialSession).where(CommercialSession.id == principal.session_id, CommercialSession.user_id == principal.user_id).values(revoked_at=datetime.now(UTC)))
        db.commit()


def bootstrap_identity(
    db: Session, *, username: str, password: str, name: str | None = None, persona: str = "sales",
    space_name: str | None = None, space_id: UUID | None = None, role: str | None = None,
    reset_password: bool = False, existing_user_id: UUID | None = None,
) -> tuple[User, KnowledgeSpace]:
    """Offline administrator operation on a migrated DB. A verified legacy ID can be enrolled once."""
    normalized = normalize_username(username)
    if existing_user_id is not None:
        if not isinstance(existing_user_id, UUID) or reset_password:
            raise ValueError("Provide a valid existing user ID separately from password reset.")
    elif name is None:
        raise ValueError("A name is required when initializing a new login without an existing user ID.")
    if persona not in PERSONA_DEFAULT_ROLES:
        raise ValueError("Unknown commercial team persona.")
    if bool(space_name) == bool(space_id):
        raise ValueError("Specify exactly one of space_name or space_id.")
    chosen_role = role or (PERSONA_DEFAULT_ROLES[persona] if space_id else "owner")
    if chosen_role not in ROLE_RANK or (space_id and chosen_role == "owner") or (space_name and chosen_role != "owner"):
        raise ValueError("New spaces require owner; existing spaces accept viewer/reviewer/editor only.")
    target_space = db.get(KnowledgeSpace, space_id) if space_id else None
    if space_id and (not target_space or target_space.status != "active"):
        raise ValueError("Existing active space required.")
    legacy = None
    if existing_user_id is not None:
        legacy = db.get(User, existing_user_id, with_for_update=True)
        if legacy is None:
            raise ValueError("Existing user ID was not found.")
        if db.get(CommercialCredential, existing_user_id) is not None:
            raise ValueError("This user ID is already linked to a commercial login.")
    credential = db.scalar(select(CommercialCredential).where(CommercialCredential.username == normalized))
    if credential is not None and not reset_password:
        raise ValueError("Account exists; use explicit password reset to rotate credentials and revoke sessions.")
    password_hash = hash_password(password)
    if credential:
        user = db.get(User, credential.user_id)
        credential.password_hash = password_hash
        credential.persona = persona
        credential.is_active = True
        credential.failed_attempts = 0
        credential.locked_until = None
        db.execute(update(CommercialSession).where(CommercialSession.user_id == user.id, CommercialSession.revoked_at.is_(None)).values(revoked_at=datetime.now(UTC)))
    else:
        if legacy is not None:
            user = legacy
        else:
            user = User(id=uuid4(), name=name[:100])
            db.add(user)
            db.flush()
        db.add(CommercialCredential(user_id=user.id, username=normalized, password_hash=password_hash, persona=persona))
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError("Username or user ID was already linked to a commercial login.") from exc
    if target_space is not None:
        space = target_space
        if space.owner_user_id == user.id:
            chosen_role = "owner"
    else:
        space = KnowledgeSpace(id=uuid4(), owner_user_id=user.id, name=str(space_name)[:120], visibility="private", status="active")
        db.add(space)
        db.flush()
    member = db.scalar(select(KnowledgeSpaceMembership).where(KnowledgeSpaceMembership.space_id == space.id, KnowledgeSpaceMembership.member_id == str(user.id)))
    if member is None:
        db.add(KnowledgeSpaceMembership(space_id=space.id, member_id=str(user.id), role=chosen_role))
    elif legacy is None:
        member.role = chosen_role
    db.commit()
    return user, space


# Full-match method/path rules, never a broad '/api/commercial' prefix. Integration adds reviewed routes.
DEFAULT_TEAM_ROUTES = (
    ("POST", r"/api/commercial/auth/login"),
    ("POST", r"/api/commercial/auth/logout"),
    ("GET", r"/api/me"),
    ("GET", r"/api/commercial/spaces"),
    ("GET", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/members"),
    ("PUT", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/members/[0-9a-fA-F-]{36}"),
    ("DELETE", r"/api/commercial/spaces/[0-9a-fA-F-]{36}/members/[0-9a-fA-F-]{36}"),
    ("POST", r"/api/task-envelopes"),
    ("GET", r"/api/task-envelopes/[0-9a-fA-F-]{36}"),
    ("POST", r"/api/task-envelopes/[0-9a-fA-F-]{36}/(?:approve|cancel|reconcile)"),
)


class CommercialTeamModeMiddleware:
    """Fail closed for non-migrated API/websocket routes while preserving legacy mode."""
    def __init__(self, app, *, allowed_routes: tuple[tuple[str, str], ...] = (), public_paths: tuple[str, ...] = ("/health",)):
        self.app = app
        self.allowed_routes = tuple((method.upper(), re.compile(pattern)) for method, pattern in (*DEFAULT_TEAM_ROUTES, *allowed_routes))
        self.public_paths = frozenset(public_paths)

    async def __call__(self, scope, receive, send):
        if scope["type"] in {"http", "websocket"} and get_settings().commercial_team_mode:
            path = scope.get("path", "")
            # API, docs and websocket surfaces are denied unless explicitly reviewed.
            protected = path.startswith("/api") or path in {"/docs", "/redoc", "/openapi.json"} or scope["type"] == "websocket"
            if protected:
                method = scope.get("method", "WEBSOCKET")
                # Let the inner CORS middleware validate origin/headers only for a migrated target.
                # OPTIONS itself never authorizes an API operation or bypasses its identity dependency.
                if method == "OPTIONS":
                    incoming = {key.lower(): value for key, value in scope.get("headers", [])}
                    method = incoming.get(b"access-control-request-method", b"").decode("ascii", "ignore").upper() if b"origin" in incoming else ""
                allowed = (method == "GET" and path in self.public_paths) or any(method == m and pattern.fullmatch(path) for m, pattern in self.allowed_routes)
                if not allowed:
                    if scope["type"] == "websocket":
                        await send({"type": "websocket.close", "code": 1008})
                    else:
                        await JSONResponse({"detail": {"code": "commercial_legacy_route_disabled", "message": "This endpoint has not been migrated to trusted team authorization."}}, status_code=403)(scope, receive, send)
                    return
        await self.app(scope, receive, send)


def reject_legacy_team_route() -> None:
    if get_settings().commercial_team_mode:
        raise HTTPException(403, "Legacy execution endpoint is disabled in team mode.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline commercial account bootstrap; migrate the selected DB first.")
    parser.add_argument("--username", required=True)
    parser.add_argument("--name", help="Name for a new user; enrollment retains the legacy user name.")
    parser.add_argument("--persona", choices=tuple(PERSONA_DEFAULT_ROLES), default="sales")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--space-name")
    target.add_argument("--space-id", type=UUID)
    parser.add_argument("--role", choices=tuple(ROLE_RANK))
    identity = parser.add_mutually_exclusive_group()
    identity.add_argument("--reset-password", action="store_true")
    identity.add_argument("--existing-user-id", type=UUID,
                          help="Enroll a verified legacy user ID with no commercial login. Preserves original ownership.")
    args = parser.parse_args()
    if args.existing_user_id is None and args.name is None:
        parser.error("--name is required when --existing-user-id is absent.")
    password = getpass.getpass("New password (minimum 12 characters): ")
    if not hmac.compare_digest(password, getpass.getpass("Confirm password: ")):
        parser.error("Passwords do not match.")
    from app.db.session import SessionLocal
    try:
        with SessionLocal() as db:
            user, space = bootstrap_identity(db, password=password, **vars(args))
            print(f"Account initialized. user_id={user.id} space_id={space.id}")
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
