"""A router-only test misses the team's outer allow list. Exercise one concrete path per handler."""

from uuid import uuid4
import re
from app.main import app
from app.services.commercial_identity import CommercialTeamModeMiddleware


def test_commercial_methods_have_reachable_team_routes():
    options = next(m.kwargs for m in app.user_middleware if m.cls is CommercialTeamModeMiddleware)
    policy = CommercialTeamModeMiddleware(app, **options)
    routes = [r for r in app.routes if r.path.startswith("/api/commercial/")]
    assert len(routes) > 300
    missing = []
    for route in routes:
        p = route.path
        params = dict(
            revision="1",
            version="1",
            kind="report" if "migrations" in p else "scope-change" if "delivery-control" in p else "bid",
            provider="memos",
            domain="agenda" if "team-work" in p else "scoring",
            field="subject",
            clause="1",
            key="a" * 64 if "/demands/" in p else "public-sample",
            ocid="ocds-h6vhtk-123456",
            purpose="issued",
            extension="pdf",
        )
        url = re.sub(r"{([^}]*)}", lambda match: params.get(match[1], str(uuid4())), p)
        for method in route.methods:
            if not any(m == method and pattern.fullmatch(url) for m, pattern in policy.allowed_routes):
                missing.append((method, p))
    assert not missing, missing


def test_reconciliation_listing_does_not_allow_unreviewed_writes():
    options = next(m.kwargs for m in app.user_middleware if m.cls is CommercialTeamModeMiddleware)
    policy = CommercialTeamModeMiddleware(app, **options)
    path = f"/api/commercial/spaces/{uuid4()}/memories/revoked-projections"
    assert {m for m, p in policy.allowed_routes if p.fullmatch(path)} == {"GET"}
    assert not any(p.fullmatch(path + "/delete") for m, p in policy.allowed_routes)


def test_public_history_requires_a_public_identifier_and_read_only_method():
    options = next(m.kwargs for m in app.user_middleware if m.cls is CommercialTeamModeMiddleware)
    policy = CommercialTeamModeMiddleware(app, **options)
    base = f"/api/commercial/opportunities/{uuid4()}/channels/uk/"
    def allowed(value):
        return {method for method, pattern in policy.allowed_routes if pattern.fullmatch(base + value)}

    assert allowed("ocds-h6vhtk-123456") == {"GET"}
    for invalid in [str(uuid4()), "ocds-h6vhtk-", "ocds-h6vhtk-123456/extra", "../"]:
        assert not allowed(invalid)
