import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(autouse=True)
def isolate_request_limits(monkeypatch):
    """Build fresh middleware per test, keeping real rate limits within each test."""
    monkeypatch.setattr(app, "middleware_stack", None)


def get_client() -> TestClient:
    return TestClient(app)
