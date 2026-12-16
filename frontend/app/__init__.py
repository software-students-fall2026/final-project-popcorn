"""Popcorn frontend web app."""

import os

from dotenv import load_dotenv
from flask import Flask

load_dotenv()


def create_app(test_config: dict | None = None) -> Flask:
    """Application factory."""
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev"),
        BACKEND_URL=os.environ.get("BACKEND_URL", "http://localhost:5001"),
    )
    if test_config:
        app.config.update(test_config)

    from . import routes  # pylint: disable=import-outside-toplevel
    from . import multiplayer  # pylint: disable=import-outside-toplevel
    from . import single  # pylint: disable=import-outside-toplevel
    from . import profile  # pylint: disable=import-outside-toplevel
    from .auth import auth  # pylint: disable=import-outside-toplevel

    app.register_blueprint(routes.bp)
    app.register_blueprint(multiplayer.bp)
    app.register_blueprint(single.bp)
    app.register_blueprint(profile.bp)
    app.register_blueprint(auth)
    return app
