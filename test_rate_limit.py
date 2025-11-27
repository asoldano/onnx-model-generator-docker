import json
import time

import pytest
from flask import Flask
from middleware import request_id_middleware, log_request, rate_limit_middleware
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

# Helper to create a test app with the middlewares applied
def create_app():
    app = Flask(__name__)

    # Configure limiter (default 2 requests per second for fast tests)
    # Use a higher limit for testing the main app routes.
    # The test client will still enforce its own limit of 2/sec.
    limiter = Limiter(
        key_func=get_remote_address,
        default_limits=["2 per second"],
    )
    request_id_middleware(app)
    log_request(app, app.logger)
    rate_limit_middleware(app, limiter)

    @app.route("/test")
    def test_endpoint():
        return json.dumps({"message": "ok"}), 200

    return app


@pytest.fixture
def client():
    app = create_app()
    with app.test_client() as client:
        yield client


def test_request_id_header_present(client):
    """Each response should contain an X-Request-ID header that is a valid UUID."""
    resp = client.get("/test")
    assert resp.status_code == 200
    assert "X-Request-ID" in resp.headers

    # Simple validation of UUID format (8-4-4-4-12 hex characters)
    uuid_parts = resp.headers["X-Request-ID"].split("-")
    assert len(uuid_parts) == 5
    lengths = [8, 4, 4, 4, 12]
    for part, length in zip(uuid_parts, lengths):
        assert len(part) == length
        int(part, 16)  # should be hex


def test_rate_limit_enforced(client):
    """Exceeding the configured limit should return HTTP 429."""
    # First two requests should succeed (within limit)
    for _ in range(2):
        resp = client.get("/test")
        assert resp.status_code == 200

    # Third request within the same second should be rate‑limited
    resp = client.get("/test")
    assert resp.status_code == 429
    # The response is HTML; ensure it contains the expected status code text.
    assert b"Too Many Requests" in resp.data or "Too Many Requests" in resp.get_data(as_text=True)
    # Wait for a short period to allow the limiter window to reset
    time.sleep(1.1)

    # After waiting, request should succeed again
    resp = client.get("/test")
    assert resp.status_code == 200
