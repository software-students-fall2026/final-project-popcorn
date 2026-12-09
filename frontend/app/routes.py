"""Page routes for the frontend."""

from flask import Blueprint, jsonify

bp = Blueprint("pages", __name__)


@bp.get("/health")
def health():
    """Liveness check used by Docker and deployment."""
    return jsonify(status="ok")
