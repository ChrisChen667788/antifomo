"""Version contract for the running service, independent of old release evidence."""

from fastapi.testclient import TestClient

from app import __version__
from app.main import app


def test_running_product_version():
    assert app.version == __version__
    response = TestClient(app).get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["version"] == app.version
