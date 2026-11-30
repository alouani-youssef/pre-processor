import pytest
from fastapi.testclient import TestClient

from app.server import create_app

pytestmark = pytest.mark.integration


def test_ready_against_compose_services() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/ready")
    assert response.status_code == 200, response.json()
