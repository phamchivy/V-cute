"""Flask app factory (the only entrypoint).

    gunicorn -w 1 --threads 8 -b 0.0.0.0:8000 "app.main:create_app()"
"""
from __future__ import annotations

from flask import Flask, jsonify

from app.channels.messenger.webhook import create_blueprint
from app.config import Settings, get_settings
from app.logging_setup import setup_logging
from app.services import Services, build_services


def create_app(settings: Settings | None = None, services: Services | None = None) -> Flask:
    settings = settings or get_settings()
    setup_logging(settings.log_level)
    services = services or build_services(settings)

    app = Flask(__name__)
    app.extensions["vcute"] = services
    app.register_blueprint(create_blueprint(settings, services.store, services.dispatcher))

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    return app
