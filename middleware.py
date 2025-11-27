import os
import uuid
from flask import g, request, jsonify
from functools import wraps

# Configuration via environment variables (fallback defaults)
RATE_LIMIT = os.getenv("RATE_LIMIT", "30 per minute")  # e.g., "30 per minute"
# Flask-Limiter expects a string like "30/minute"

def generate_request_id():
    """Generate a UUID4 request identifier."""
    return str(uuid.uuid4())

def request_id_middleware(app):
    """Attach a unique request ID to each incoming request and add it to the response headers."""

    @app.before_request
    def attach_request_id():
        g.request_id = generate_request_id()

    @app.after_request
    def add_request_id_header(response):
        if hasattr(g, "request_id"):
            response.headers["X-Request-ID"] = g.request_id
        return response

def log_request(app, logger):
    """Log request details including the request ID."""

    @app.after_request
    def log_response(response):
        # Only log if we have a request ID; otherwise skip.
        request_id = getattr(g, "request_id", None)
        client_ip = request.remote_addr or "unknown"
        logger.info(
            f"Request processed",
            extra={
                "request_id": request_id,
                "client_ip": client_ip,
                "method": request.method,
                "path": request.path,
                "status_code": response.status_code,
            },
        )
        return response

def rate_limit_middleware(app, limiter):
    """Apply Flask-Limiter rate limiting to all routes."""

    # Apply the limiter globally
    limiter.init_app(app)

    # Optionally you could customize per‑endpoint limits here.
    # For now we use the default limit defined by RATE_LIMIT env var.
