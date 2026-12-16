"""Popcorn backend API."""

import os

from dotenv import load_dotenv
from flask import Flask

load_dotenv()


def create_app(test_config: dict | None = None) -> Flask:
    """Application factory."""
    app = Flask(__name__)
    app.config.from_mapping(
        MONGO_URI=os.environ.get("MONGO_URI", "mongodb://localhost:27017"),
        MONGO_DBNAME=os.environ.get("MONGO_DBNAME", "popcorn"),
        TMDB_API_KEY=os.environ.get("TMDB_API_KEY", ""),
    )
    if test_config:
        app.config.update(test_config)

    from . import routes  # pylint: disable=import-outside-toplevel
    from .accounts import accounts  # pylint: disable=import-outside-toplevel
    from .movies.routes import bp as movies_bp  # pylint: disable=C0415
    from .profile.routes import bp as profile_bp  # pylint: disable=C0415
    from .sessions.routes import bp as rooms_bp  # pylint: disable=C0415
    from .sessions.single_routes import bp as single_bp  # pylint: disable=C0415

    app.register_blueprint(routes.bp)
    app.register_blueprint(accounts.bp)
    app.register_blueprint(movies_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(rooms_bp)
    app.register_blueprint(single_bp)
    return app
