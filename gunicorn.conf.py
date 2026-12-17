"""Gunicorn settings: ONE worker process (in-process executor, per-sender queues, SQLite), threads for HTTP.

    gunicorn -c gunicorn.conf.py "app.main:create_app()"
"""
import os

bind = os.getenv("GUNICORN_BIND", "0.0.0.0:8000")
workers = 1  # do not raise: state and queues live in this one process
threads = int(os.getenv("GUNICORN_THREADS", "8"))
worker_class = "gthread"
timeout = 60
graceful_timeout = int(os.getenv("GUNICORN_GRACEFUL_TIMEOUT", "30"))
keepalive = 5
accesslog = None  # the app logs one JSON line per event; webhook access lines add nothing

logconfig_dict = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "app.logging_setup.JsonFormatter"}},
    # handler is named "console" because gunicorn merges this dict into its defaults, whose root uses "console"
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json", "stream": "ext://sys.stdout"}},
    "root": {"level": "INFO", "handlers": ["console"]},
    "loggers": {
        "gunicorn.error": {"level": "INFO", "handlers": ["console"], "propagate": False},
        "gunicorn.access": {"level": "WARNING", "handlers": ["console"], "propagate": False},
    },
}


def worker_exit(server, worker):
    """SIGTERM: gunicorn stops taking requests, then we drain the event queue before the worker exits."""
    from app.main import shutdown_app

    app = getattr(worker, "wsgi", None)
    if app is not None and hasattr(app, "extensions"):
        shutdown_app(app, timeout=max(graceful_timeout - 5, 1))
