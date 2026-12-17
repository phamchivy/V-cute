import json

import pytest
import requests
import responses

from app.channels.messenger.client import BOT_METADATA, MessengerClient, SendError, split_message
from tests.conftest import SEND_URL


@pytest.fixture
def client():
    return MessengerClient("PAGE_TOKEN", SEND_URL, sleep=lambda s: None)


def _bodies():
    return [json.loads(c.request.body) for c in responses.calls]


def test_split_short_and_empty():
    assert split_message("  xin chào ") == ["xin chào"]
    assert split_message("   ") == []


def test_split_prefers_paragraphs():
    para = "Vali nhựa 20 inch rất bền. " * 30  # ~810 chars
    text = "\n\n".join([para.strip()] * 4)  # ~3250 chars
    chunks = split_message(text, 2000)
    assert len(chunks) == 2
    assert all(len(c) <= 2000 for c in chunks)
    assert "".join(c.replace("\n", "") for c in chunks).replace(" ", "") == text.replace("\n", "").replace(" ", "")


def test_split_without_spaces_hard_cuts():
    chunks = split_message("x" * 4500, 2000)
    assert [len(c) for c in chunks] == [2000, 2000, 500]


@responses.activate
def test_send_text_payload(client):
    responses.post(SEND_URL, json={"recipient_id": "u1", "message_id": "mid.1"})
    ids = client.send_text("u1", "Dạ shop chào bạn", quick_replies=[{"content_type": "text", "title": "Vali", "payload": "VALI_20"}])
    assert ids == ["mid.1"]
    (body,) = _bodies()
    assert body["recipient"] == {"id": "u1"} and body["messaging_type"] == "RESPONSE"
    assert body["message"]["text"] == "Dạ shop chào bạn"
    assert body["message"]["metadata"] == BOT_METADATA
    assert body["message"]["quick_replies"][0]["payload"] == "VALI_20"
    assert "access_token=PAGE_TOKEN" in responses.calls[0].request.url


@responses.activate
def test_long_text_split_quick_replies_on_last(client):
    responses.post(SEND_URL, json={"message_id": "m"})
    client.send_text("u1", ("Câu dài. " * 300).strip(), quick_replies=[{"content_type": "text", "title": "x", "payload": "X"}])
    bodies = _bodies()
    assert len(bodies) == 2
    assert all(len(b["message"]["text"]) <= 2000 for b in bodies)
    assert "quick_replies" not in bodies[0]["message"] and "quick_replies" in bodies[1]["message"]


@responses.activate
def test_retry_on_429_and_5xx(client):
    responses.post(SEND_URL, status=429, json={"error": {"message": "rate"}})
    responses.post(SEND_URL, status=503)
    responses.post(SEND_URL, json={"message_id": "ok"})
    assert client.send_text("u1", "hi") == ["ok"]
    assert len(responses.calls) == 3


@responses.activate
def test_retry_on_connection_error(client):
    responses.post(SEND_URL, body=requests.exceptions.ConnectionError("conn refused to " + SEND_URL + "?access_token=PAGE_TOKEN"))
    responses.post(SEND_URL, json={"message_id": "ok"})
    assert client.send_text("u1", "hi") == ["ok"]


@responses.activate
def test_gives_up_after_max_attempts(client):
    for _ in range(3):
        responses.post(SEND_URL, status=500)
    with pytest.raises(SendError):
        client.send_text("u1", "hi")
    assert len(responses.calls) == 3


@responses.activate
def test_client_error_not_retried_and_token_not_in_error(client):
    responses.post(SEND_URL, status=400, json={"error": {"message": "invalid recipient"}})
    with pytest.raises(SendError) as exc:
        client.send_text("u1", "hi")
    assert len(responses.calls) == 1
    assert "PAGE_TOKEN" not in str(exc.value)


@responses.activate
def test_typing_is_best_effort(client):
    responses.post(SEND_URL, status=500)
    assert client.typing("u1") is False
    assert len(responses.calls) == 1
    assert _bodies()[0]["sender_action"] == "typing_on"
