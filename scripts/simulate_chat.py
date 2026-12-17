"""Chat with the running app as a fake Messenger customer.

Starts a mock Send API sink, signs fake webhook events with FB_APP_SECRET, posts them to the app
and prints what the bot would send. Facebook is never contacted.

1. Start the app with the Graph API pointed at the sink, e.g.
       FB_GRAPH_API_URL=http://127.0.0.1:8099 gunicorn -c gunicorn.conf.py "app.main:create_app()"
   (in Docker: FB_GRAPH_API_URL=http://host.docker.internal:8099)
2. python -m scripts.simulate_chat [--app-url http://127.0.0.1:8000] [--script scripts/demo_chat.txt]

Input lines:
    <text>               customer message
    /postback PAYLOAD    button / quick reply payload (GET_STARTED, VALI_20, HANDOFF, ...)
    /admin <text>        staff reply from Page Inbox (echo without our metadata) -> pauses the bot
    /expect reply|silence  check the previous turn (script mode; exit code 1 on failure)
    /quit
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import itertools
import json
import queue
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from app.config import get_settings

PAGE_ID = "111111111111111"
ADMIN_INBOX_APP_ID = 263902037430900  # Page Inbox / Business Suite
_ids = itertools.count(1)
_RUN = uuid.uuid4().hex[:8]  # mids must be unique across runs: the app dedups them in state.db


class Sink:
    """Mock Graph API: records /me/messages calls and (optionally) echoes them back like Facebook does."""

    def __init__(self, port: int, version: str, on_message=None):
        self.events: "queue.Queue[dict]" = queue.Queue()
        self.on_message = on_message
        sink = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                mid = f"m_sink_{_RUN}_{next(_ids)}"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"recipient_id": body.get("recipient", {}).get("id"), "message_id": mid}).encode())
                sink.events.put(body)
                if "message" in body and sink.on_message:
                    sink.on_message(body, mid)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
        self.port = self.server.server_address[1]
        self.path = f"/{version}/me/messages"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def drain(self) -> None:
        while not self.events.empty():
            self.events.get_nowait()


class Chat:
    def __init__(self, app_url: str, secret: str, sender: str, sink: Sink, timeout: float, echo: bool,
                 quiet_wait: float = 5.0):
        self.app_url = app_url.rstrip("/")
        self.secret = secret
        self.sender = sender
        self.sink = sink
        self.timeout = timeout
        self.quiet_wait = quiet_wait  # no typing_on after this long = the bot stays silent
        self.last_replies: list[str] = []
        if echo:
            sink.on_message = self._echo_back

    # -- webhook events ----------------------------------------------------------
    def _post(self, messaging: dict) -> int:
        body = {"object": "page", "entry": [{"id": PAGE_ID, "time": int(time.time() * 1000), "messaging": [messaging]}]}
        raw = json.dumps(body, ensure_ascii=False).encode()
        sig = "sha256=" + hmac.new(self.secret.encode(), raw, hashlib.sha256).hexdigest()
        req = urllib.request.Request(f"{self.app_url}/webhook", data=raw, method="POST",
                                     headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status
        except urllib.error.HTTPError as exc:
            return exc.code

    def _base(self, sender: str, recipient: str) -> dict:
        return {"sender": {"id": sender}, "recipient": {"id": recipient}, "timestamp": int(time.time() * 1000)}

    def customer_text(self, text: str) -> int:
        return self._post({**self._base(self.sender, PAGE_ID), "message": {"mid": f"m_sim_{_RUN}_{next(_ids)}", "text": text}})

    def postback(self, payload: str) -> int:
        return self._post({**self._base(self.sender, PAGE_ID),
                           "postback": {"mid": f"m_sim_{_RUN}_{next(_ids)}", "title": payload, "payload": payload}})

    def admin(self, text: str) -> int:
        return self._post({**self._base(PAGE_ID, self.sender),
                           "message": {"mid": f"m_sim_{_RUN}_{next(_ids)}", "is_echo": True, "app_id": ADMIN_INBOX_APP_ID, "text": text}})

    def _echo_back(self, body: dict, mid: str) -> None:
        """Facebook echoes every page message back to the webhook; do the same (with our metadata)."""
        msg = body["message"]
        threading.Thread(target=self._post, daemon=True, args=({
            **self._base(PAGE_ID, body["recipient"]["id"]),
            "message": {"mid": mid, "is_echo": True, "app_id": 1, "metadata": msg.get("metadata", ""), "text": msg.get("text", "")},
        },)).start()

    # -- replies -----------------------------------------------------------------
    def collect(self, expect_answer: bool = True) -> list[str]:
        """Wait for the bot: typing_on means an answer is coming (wait up to timeout); otherwise a short wait."""
        replies: list[str] = []
        deadline = time.monotonic() + (self.timeout if expect_answer else 2.0)
        first_wait = time.monotonic() + self.quiet_wait
        typing = False
        while time.monotonic() < deadline:
            try:
                ev = self.sink.events.get(timeout=0.3)
            except queue.Empty:
                if replies and self.sink.events.empty():
                    time.sleep(1.0)  # more chunks of a split message?
                    if self.sink.events.empty():
                        break
                if not typing and not replies and time.monotonic() > first_wait:
                    break
                continue
            if ev.get("recipient", {}).get("id") != self.sender:
                continue  # a reply to another (earlier) conversation
            if ev.get("sender_action") == "typing_on":
                typing = True
                print("   (bot đang soạn...)")
            elif "message" in ev:
                text = ev["message"].get("text", "")
                replies.append(text)
                qr = ev["message"].get("quick_replies")
                print("BOT> " + text.replace("\n", "\n     "))
                if qr:
                    print("     [" + " | ".join(q["title"] for q in qr) + "]")
        if not replies and expect_answer:
            print("   (không có trả lời: bot đang tạm dừng cho khách này?)")
        self.last_replies = replies
        return replies


def wait_ready(app_url: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{app_url.rstrip('/')}/ready", timeout=5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def run(chat: Chat, lines, interactive: bool) -> int:
    failures = 0
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if not interactive:
            print(f"\nYOU> {line}")
        if line == "/quit":
            break
        if line.startswith("/expect"):
            want = line.split(maxsplit=1)[1].strip() if " " in line else "reply"
            ok = bool(chat.last_replies) == (want == "reply")
            failures += 0 if ok else 1
            print(f"   [expect {want}: {'OK' if ok else 'FAILED'}]")
            continue
        chat.sink.drain()
        if line.startswith("/admin "):
            status = chat.admin(line[len("/admin "):])
            expect_answer = False
        elif line.startswith("/postback "):
            status = chat.postback(line.split(maxsplit=1)[1])
            expect_answer = True
        else:
            status = chat.customer_text(line)
            expect_answer = True
        if status != 200:
            print(f"   (webhook trả về HTTP {status})")
            failures += 1
            continue
        chat.collect(expect_answer)
    return failures


def main(argv: Optional[list[str]] = None) -> int:
    settings = get_settings()
    p = argparse.ArgumentParser(description="Fake Messenger customer for a running V-cute app")
    p.add_argument("--app-url", default="http://127.0.0.1:8000")
    p.add_argument("--sink-port", type=int, default=8099)
    p.add_argument("--sender", default="9000000000000001", help="fake customer PSID")
    p.add_argument("--script", help="file with one input line per turn (non-interactive)")
    p.add_argument("--timeout", type=float, default=90, help="max seconds to wait for an answer")
    p.add_argument("--no-echo", action="store_true", help="do not echo bot messages back to the webhook")
    p.add_argument("--wait-ready", type=float, default=120, help="seconds to wait for /ready (0 = skip)")
    args = p.parse_args(argv)

    if not settings.fb_app_secret:
        print("FB_APP_SECRET is empty (.env): the app would reject unsigned events.", file=sys.stderr)
        return 2
    sink = Sink(args.sink_port, settings.fb_graph_api_version)
    print(f"Mock Send API: http://0.0.0.0:{args.sink_port}{sink.path}  (app needs FB_GRAPH_API_URL=http://<this host>:{args.sink_port})")
    if args.wait_ready and not wait_ready(args.app_url, args.wait_ready):
        print(f"{args.app_url}/ready is not 200 after {args.wait_ready:.0f}s", file=sys.stderr)
        return 2
    chat = Chat(args.app_url, settings.fb_app_secret, args.sender, sink, args.timeout, echo=not args.no_echo)
    if args.script:
        with open(args.script, encoding="utf-8") as f:
            failures = run(chat, f.readlines(), interactive=False)
        print(f"\n{'OK' if not failures else f'{failures} check(s) FAILED'}")
        return 1 if failures else 0
    print("Gõ tin nhắn (/admin <text>, /postback PAYLOAD, /quit).")

    def lines():
        while True:
            try:
                yield input("YOU> ")
            except EOFError:
                return

    run(chat, lines(), interactive=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
