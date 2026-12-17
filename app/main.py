"""Flask app factory (the only entrypoint).

    gunicorn -c gunicorn.conf.py "app.main:create_app()"
"""
from __future__ import annotations

from flask import Flask, jsonify

from app.channels.messenger.webhook import create_blueprint
from app.config import Settings, get_settings
from app.logging_setup import setup_logging
from app.services import Services, build_services


def create_app(settings: Settings | None = None, services: Services | None = None, *, warmup: bool = True) -> Flask:
    settings = settings or get_settings()
    setup_logging(settings.log_level)
    services = services or build_services(settings)
    if warmup:
        services.start_warmup()  # background: gunicorn must not wait ~20 s for bge-m3

    app = Flask(__name__)
    app.extensions["vcute"] = services
    app.register_blueprint(create_blueprint(settings, services.store, services.dispatcher))

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    return app
