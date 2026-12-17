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
        """Liveness: the process answers HTTP."""
        return jsonify(status="ok")

    @app.get("/ready")
    def ready():
        """Readiness: 503 until index + embedding model are loaded and the LLM is reachable."""
        checks = services.readiness()
        ok = all(checks.values())
        return jsonify(status="ready" if ok else "not_ready", checks=checks), 200 if ok else 503

    return app


def shutdown_app(app: Flask, timeout: float = 25.0) -> None:
    """Drain queued events (called from gunicorn's worker_exit on SIGTERM)."""
    services = app.extensions.get("vcute")
    if services is not None:
        services.shutdown(timeout=timeout)
