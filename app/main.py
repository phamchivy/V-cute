"""Flask app factory (the only entrypoint).

    gunicorn -w 1 --threads 8 -b 0.0.0.0:8000 "app.main:create_app()"
"""
from __future__ import annotations

from flask import Flask, jsonify

from app.config import Settings, get_settings
from app.logging_setup import setup_logging


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or get_settings()
    setup_logging(settings.log_level)
    app = Flask(__name__)

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    return app
