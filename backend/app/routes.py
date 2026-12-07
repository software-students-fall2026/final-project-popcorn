"""HTTP routes for the backend API."""

from flask import Blueprint, jsonify

bp = Blueprint("api", __name__)


@bp.get("/health")
def health():
    """Liveness check used by Docker and deployment."""
    return jsonify(status="ok")
