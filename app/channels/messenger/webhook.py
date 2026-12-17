"""Messenger webhook: GET verify, POST signature check -> dedup -> submit -> 200 at once."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging

from flask import Blueprint, Response, request

from app.channels.messenger.events import parse_webhook
from app.config import Settings
from app.core.dispatcher import SenderDispatcher
from app.core.state_store import StateStore
from app.logging_setup import hash_sender

log = logging.getLogger(__name__)


def verify_signature(raw_body: bytes, header: str, app_secret: str) -> bool:
    """X-Hub-Signature-256 = 'sha256=' + HMAC-SHA256(app_secret, raw body)."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header[len("sha256="):], expected)


def create_blueprint(settings: Settings, store: StateStore, dispatcher: SenderDispatcher) -> Blueprint:
    bp = Blueprint("messenger", __name__)

    @bp.get("/webhook")
    def verify() -> Response:
        token = request.args.get("hub.verify_token", "")
        if (
            request.args.get("hub.mode") == "subscribe"
            and settings.fb_verify_token
            and hmac.compare_digest(token, settings.fb_verify_token)
        ):
            return Response(request.args.get("hub.challenge", ""), 200, mimetype="text/plain")
        log.warning("webhook verification failed")
        return Response("forbidden", 403)

    @bp.post("/webhook")
    def receive() -> Response:
        raw = request.get_data()
        if not verify_signature(raw, request.headers.get("X-Hub-Signature-256", ""), settings.fb_app_secret):
            log.warning("webhook signature rejected", extra={"has_header": "X-Hub-Signature-256" in request.headers})
            return Response("forbidden", 403)
        try:
            body = json.loads(raw)
        except ValueError:
            return Response("bad request", 400)
        for event in parse_webhook(body):
            if not store.mark_processed(event.dedup_key):
                log.info("duplicate event ignored", extra={"mid": event.mid, "sender": hash_sender(event.customer_id, settings.log_hash_salt)})
                continue
            dispatcher.submit(event.customer_id, event)
        return Response("EVENT_RECEIVED", 200, mimetype="text/plain")

    return bp
