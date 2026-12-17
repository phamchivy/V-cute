import json
import threading
import time

import pytest
import responses

from app.channels.messenger.events import ATTACHMENT, ECHO, POSTBACK, TEXT, parse_webhook
from app.main import create_app
from app.services import build_services
from tests.conftest import CUSTOMER, PAGE, SEND_URL, load_payload, post_event


@pytest.fixture
def wired(settings):
    """App whose handler records events and answers user events through the real Send API client."""
    services = build_services(settings)
    seen = []

    def handler(ev):
        seen.append(ev)
        if ev.kind in (TEXT, POSTBACK, ATTACHMENT):
            services.client.send_text(ev.customer_id, f"echo:{ev.kind}:{ev.payload or ev.text}")

    services.handler = handler
    app = create_app(settings, services, warmup=False)
    yield app.test_client(), services, seen
    services.shutdown()


def test_verify_ok_and_bad(wired):
    client, _, _ = wired
    ok = client.get("/webhook", query_string={"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "12345"})
    assert ok.status_code == 200 and ok.data == b"12345"
    bad = client.get("/webhook", query_string={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "1"})
    assert bad.status_code == 403


@responses.activate
def test_text_event_answered_once(wired):
    responses.post(SEND_URL, json={"message_id": "x"})
    client, services, seen = wired
    r = post_event(client, load_payload("text.json"))
    assert r.status_code == 200 and r.data == b"EVENT_RECEIVED"
    assert services.dispatcher.wait_idle(5)
    assert [e.kind for e in seen] == [TEXT]
    assert seen[0].customer_id == CUSTOMER and seen[0].mid == "m_text_001"
    (call,) = responses.calls
    assert json.loads(call.request.body)["recipient"]["id"] == CUSTOMER


@responses.activate
def test_postback_and_attachment(wired):
    responses.post(SEND_URL, json={"message_id": "x"})
    client, services, seen = wired
    post_event(client, load_payload("postback.json"))
    post_event(client, load_payload("attachment.json"))
    assert services.dispatcher.wait_idle(5)
    assert [(e.kind, e.payload) for e in seen] == [(POSTBACK, "BALO_LAPTOP"), (ATTACHMENT, "")]
    texts = [json.loads(c.request.body)["message"]["text"] for c in responses.calls]
    assert texts == ["echo:postback:BALO_LAPTOP", "echo:attachment:"]


@responses.activate
def test_duplicate_mid_produces_exactly_one_send(wired):
    responses.post(SEND_URL, json={"message_id": "x"})
    client, services, seen = wired
    body = load_payload("duplicate_mid.json")  # same mid twice in one delivery
    assert post_event(client, body).status_code == 200
    assert post_event(client, body).status_code == 200  # and redelivered
    assert services.dispatcher.wait_idle(5)
    assert len(seen) == 1
    assert len(responses.calls) == 1


@responses.activate
def test_admin_echo_is_parsed_as_echo_for_customer(wired):
    client, services, seen = wired
    post_event(client, load_payload("echo_admin.json"))
    assert services.dispatcher.wait_idle(5)
    (ev,) = seen
    assert ev.kind == ECHO and ev.customer_id == CUSTOMER and ev.page_id == PAGE
    assert ev.app_id == "263902037430900" and ev.metadata == ""
    assert len(responses.calls) == 0


def test_bot_echo_carries_metadata():
    (ev,) = list(parse_webhook(load_payload("echo_bot.json")))
    assert ev.kind == ECHO and ev.metadata == "vcute_bot" and ev.app_id == "1000000000000001"


@responses.activate
def test_bad_signature_rejected(wired):
    client, services, seen = wired
    fixture = load_payload("bad_signature.json")
    r = post_event(client, fixture["body"], signature=fixture["headers"]["X-Hub-Signature-256"])
    assert r.status_code == 403
    raw = json.dumps(fixture["body"]).encode()
    r2 = client.post("/webhook", data=raw, headers={"Content-Type": "application/json"})  # no header at all
    assert r2.status_code == 403
    services.dispatcher.wait_idle(1)
    assert seen == [] and len(responses.calls) == 0


def test_missing_app_secret_rejects_everything(settings):
    settings.fb_app_secret = ""
    services = build_services(settings)
    client = create_app(settings, services, warmup=False).test_client()
    r = post_event(client, load_payload("text.json"), signature="sha256=")
    assert r.status_code == 403
    services.shutdown()


def test_ack_does_not_wait_for_processing(settings):
    release = threading.Event()
    services = build_services(settings, handler=lambda ev: release.wait(5))
    client = create_app(settings, services, warmup=False).test_client()
    t0 = time.monotonic()
    r = post_event(client, load_payload("text.json"))
    elapsed = time.monotonic() - t0
    assert r.status_code == 200 and elapsed < 0.5
    assert services.dispatcher.pending == 1
    release.set()
    services.shutdown()


def test_non_page_object_ignored(wired):
    client, services, seen = wired
    assert post_event(client, {"object": "user", "entry": []}).status_code == 200
    assert seen == []
