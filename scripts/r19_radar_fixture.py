"""Fresh isolated team for browser checks. No external HTTP and no durable login artifacts."""

import json
import sys
from pathlib import Path

from r5_provision_team_browser import BACKEND, provision


def main(directory):
    provision(directory)
    sys.path.insert(0, str(BACKEND / "tests"))
    from app.db.session import SessionLocal, get_db
    from app.main import app
    from fastapi.testclient import TestClient
    from pytest import MonkeyPatch

    def session():
        with SessionLocal() as db:
            yield db

    auth = json.loads((directory / "synthetic-access.json").read_text())
    accounts = auth["accounts"]
    ids = {
        "space": auth["space_id"],
        "admin": accounts["owner"]["user_id"],
        "editor": accounts["sa"]["user_id"],
    }
    with MonkeyPatch.context() as patch, TestClient(app) as client:
        patch.setitem(app.dependency_overrides, get_db, session)
        headers = {}
        for key, role in [("admin", "owner"), ("editor", "sa")]:
            record = accounts[role]
            response = client.post(
                "/api/commercial/auth/login",
                json={k: record[k] for k in ("username", "password")},
            )
            assert response.is_success
            headers[key] = {
                "Authorization": "Bearer " + response.json()["access_token"]
            }

        def req(actor, method, path, body=None):
            return client.request(method, path, headers=headers[actor], json=body)

        team = req, ids

        from test_r19_radar import seed, seed_attachment

        seed(team)
        seed_attachment(team, patch)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
