"""Isolated, default-deny contract candidates. Never mounted by the main app."""

from pathlib import Path
from uuid import UUID

from app.api.commercial_bidroom import DB, Actor, BidRoute, private
from app.api.commercial_wave import lots, source
from app.api.commercial_wave_partner import Command, read_partner, update_partner
from app.services import commercial_wave_partner as partner
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import HTMLResponse

BASE = "/api/commercial/opportunities/{oid}"
VERSIONS = {3: "3.40.0-alpha.1", 4: "4.49.0-alpha.1", 5: "5.8.0-alpha.1"}


def moved(oid: UUID, actor: Actor):
    raise HTTPException(
        410,
        {
            "code": "af_ref_2_required",
            "endpoint": BASE.format(oid=oid) + "/review-lab/evidence",
            "conversion": {
                "action": "convert",
                "lot": "<lot>",
                "revision": "<revision>",
                "legacy": [{"document": "<document digest>"}],
            },
        },
    )


def create_app(major: int, *, audience: str | None = None) -> FastAPI:
    if type(major) is not int or major not in VERSIONS:
        raise ValueError("Unsupported candidate")
    if audience is None:
        audience = "internal" if major in (3, 4) else "partner"
    if (
        audience
        not in ({3: ("internal",), 4: ("internal",), 5: ("partner", "host")}[major])
    ):
        raise ValueError("Invalid audience")
    app = FastAPI(
        title=f"Anti-FOMO {audience} candidate",
        version=VERSIONS[major],
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(private)],
        redirect_slashes=False,
    )

    @app.middleware("http")
    async def isolated(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-AF-Contract"] = app.version
        response.headers["X-AF-Audience"] = audience
        return response

    @app.get("/console", response_class=HTMLResponse)
    def console():
        return HTMLResponse(
            Path(__file__)
            .with_name("candidate_console.html")
            .read_text(encoding="utf-8"),
            headers={
                "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; connect-src 'self'",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
            },
        )

    if major == 3:
        from escalate_team import router as escalation
        from issue_snapshot import router as snapshots
        from legacy_team import router as legacy
        from proof_inbox import router as inbox
        from review_delta import router as delta

        for surface in (inbox, escalation, snapshots, legacy, delta):
            app.include_router(surface)
    elif major == 4:
        from index_team import Catalog
        from index_team import router as indexes
        from method_feedback import router as feedback
        from retention_team import router as retention
        from runtime_check import router as runtime
        from scan_team import router as scans

        router = APIRouter(prefix=BASE, route_class=BidRoute)
        router.add_api_route("/review-lab/evidence", lots, methods=["GET"])
        router.add_api_route("/review-lab/evidence", source, methods=["POST"])
        for path in ("reference-preview", "reference-ledger"):
            for method in ("GET", "POST"):
                router.add_api_route(
                    "/" + path, moved, methods=[method], status_code=410
                )
        app.include_router(router)
        app.include_router(scans)
        app.include_router(runtime)
        app.include_router(feedback)
        app.include_router(retention)
        app.state.index_catalog = Catalog()
        app.include_router(indexes)
    else:
        from partner_files import router as files

        def require_domain(oid: UUID, db: DB, actor: Actor):
            view = partner.read(db, actor, oid)
            host = audience == "host"
            if (
                not view["items"]
                or ("migration" in view) != host
                or any(item["host"] != host for item in view["items"])
            ):
                raise HTTPException(403, {"code": "partner_domain_required"})

        # Domain checks run before interpreting action-specific parameters.
        allowed = {"open", "audit"}
        allowed.update(
            {"accept", "ack", "record"}
            if audience == "partner"
            else {
                "bind",
                "revoke",
                "attach",
                "withdraw",
                "request",
                "approve",
                "cancel",
            }
        )

        def scoped_update(oid: UUID, cmd: Command, db: DB, actor: Actor):
            if cmd.action not in allowed:
                raise HTTPException(403, {"code": "partner_action_forbidden"})
            return update_partner(oid, cmd, db, actor)

        scopes = APIRouter(prefix=BASE, route_class=BidRoute)
        scopes.add_api_route("/review-lab/partner", read_partner, methods=["GET"])
        scopes.add_api_route("/review-lab/partner", scoped_update, methods=["POST"])
        if audience == "host":
            from partner_departure import router as departures

            app.include_router(departures)
        for surface in (scopes, files):
            app.include_router(surface, dependencies=[Depends(require_domain)])
    return app


def evidence_app():
    return create_app(4)


def partner_app():
    return create_app(5)


def host_app():
    return create_app(5, audience="host")


def operations_app():
    return create_app(3)
