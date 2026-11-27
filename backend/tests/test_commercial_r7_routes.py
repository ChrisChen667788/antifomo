"""All R7 contracts must be reachable through team mode and bound to the registered method."""

import re
from uuid import uuid4

from app.api import commercial_r7_outcomes, commercial_r7_radar, commercial_r7_sales, commercial_r7_service
from test_r5_commercial_journey import team


def test_registered_routes_reach_the_team_handler_and_reject_unknown_methods(team):
    request, _ = team
    for router in (commercial_r7_outcomes.router, commercial_r7_radar.router,
                   commercial_r7_sales.router, commercial_r7_service.router):
        for route in router.routes:
            path = re.sub(r"\{[^}]+\}", lambda _: str(uuid4()), route.path)
            for method in route.methods:
                reply = request("admin", method, path, {} if method == "POST" else None)
                assert reply.status_code in (403, 404, 422), (method, path, reply.status_code)
                assert "commercial_legacy_route_disabled" not in reply.text, (method, path)
                assert reply.json().get("detail") != "Not Found", (method, path)
            denied = request("admin", "DELETE", path)
            assert denied.status_code == 403 and "commercial_legacy_route_disabled" in denied.text
