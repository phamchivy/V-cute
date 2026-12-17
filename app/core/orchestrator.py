"""One incoming event -> commands -> handoff/pause check -> RAG -> format -> send -> persist."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from app.channels.messenger.client import BOT_METADATA, MessengerClient, SendError
from app.channels.messenger.events import ATTACHMENT, ECHO, POSTBACK, TEXT, IncomingEvent
from app.channels.messenger.formatter import ResponseFormatter
from app.config import Settings
from app.core.commands import Command, parse_admin_command, parse_command
from app.core.state_store import StateStore
from app.llm.base import LLMClient, LLMError
from app.logging_setup import hash_sender
from app.rag.prompt_builder import PromptBuilder, search_note
from app.rag.query_parser import parse_conversation
from app.rag.retriever import RetrievedProduct, Retriever, SearchResult

log = logging.getLogger(__name__)

# Customer-facing texts (emoji allowed here, never in logs)
FALLBACK_TEXT = (
    "Dạ hệ thống tư vấn đang bận một chút ạ 🥺 Bạn nhắn lại giúp shop sau ít phút nha, "
    'hoặc nhắn "gặp nhân viên" để nhân viên hỗ trợ trực tiếp ạ.'
)
HANDOFF_TEXT = (
    "Dạ shop đã báo nhân viên rồi ạ, bạn chờ một chút nhân viên sẽ trả lời bạn ngay nha 💁‍♀️ "
    '(Muốn chat lại với V-CUTE thì bạn nhắn "bật bot" nhé.)'
)
BOT_OFF_TEXT = (
    "Dạ V-CUTE đã tạm nghỉ trong cuộc trò chuyện này ạ, nhân viên shop sẽ trả lời bạn. "
    'Khi cần V-CUTE tư vấn lại, bạn nhắn "bật bot" nha.'
)
BOT_ON_TEXT = "Dạ V-CUTE quay lại rồi đây ạ 🥰 Bạn cần tư vấn vali, balo hay túi xách nào nè?"
ATTACHMENT_TEXT = (
    "Dạ shop nhận được hình/tệp của bạn rồi ạ. Hiện V-CUTE chỉ đọc được tin nhắn chữ thôi, bạn mô tả giúp shop "
    'sản phẩm bạn cần nha (ví dụ: "vali nhựa 24 inch dưới 1,5 triệu").'
)
WELCOME_TEXT = (
    "Dạ chào bạn, mình là V-CUTE của Hùng Phát nè 🧳 Mình tư vấn vali, balo, túi xách cho bạn. "
    "Bạn đang tìm sản phẩm gì ạ?"
)
QUICK_REPLIES = [
    {"content_type": "text", "title": "Vali 20 inch", "payload": "VALI_20"},
    {"content_type": "text", "title": "Balo laptop", "payload": "BALO_LAPTOP"},
    {"content_type": "text", "title": "Túi xách", "payload": "TUI_XACH"},
    {"content_type": "text", "title": "Giá rẻ", "payload": "GIA_RE"},
    {"content_type": "text", "title": "Gặp nhân viên", "payload": "HANDOFF"},
]
PAYLOAD_QUERIES = {
    "VALI_20": "Tư vấn giúp mình vali 20 inch",
    "BALO_LAPTOP": "Tư vấn giúp mình balo laptop",
    "TUI_XACH": "Tư vấn giúp mình túi xách",
    "GIA_RE": "Shop có sản phẩm nào giá rẻ dưới 500 nghìn không?",
}
COMMAND_TEXTS = {Command.HANDOFF: HANDOFF_TEXT, Command.BOT_OFF: BOT_OFF_TEXT, Command.BOT_ON: BOT_ON_TEXT}


@dataclass
class Answer:
    text: str
    products: list[RetrievedProduct] = field(default_factory=list)
    ok: bool = True  # False = fallback text was used
    search: Optional[SearchResult] = None

    @property
    def product_ids(self) -> list[str]:
        return [pid for p in self.products for pid in p.product_ids]

    def log_fields(self) -> dict:
        fields: dict = {"product_ids": self.product_ids}
        if self.search and self.search.filtered and self.search.constraints and not self.search.constraints.is_empty():
            fields["filters"] = self.search.constraints.as_dict()
            if self.search.relaxed:
                fields["relaxed"] = list(self.search.relaxed)
        return fields


class Orchestrator:
    def __init__(
        self,
        settings: Settings,
        store: StateStore,
        client: MessengerClient,
        retriever: Retriever,
        llm: LLMClient,
        prompts: PromptBuilder,
        formatter: Optional[ResponseFormatter] = None,
        *,
        history_turns: int = 5,
        top_k: int = 4,
        clock: Callable[[], float] = time.time,
    ):
        self.settings = settings
        self.store = store
        self.client = client
        self.retriever = retriever
        self.llm = llm
        self.prompts = prompts
        self.formatter = formatter or ResponseFormatter()
        self.history_turns = history_turns
        self.top_k = top_k
        self._clock = clock

    # -- entry point (runs in a dispatcher worker, one event per customer at a time) ----------
    def handle(self, event: IncomingEvent) -> None:
        t0 = time.monotonic()
        log_ctx = {"mid": event.mid, "sender": hash_sender(event.customer_id, self.settings.log_hash_salt), "kind": event.kind}
        try:
            outcome = self._dispatch(event, log_ctx)
        except Exception:
            log.exception("event failed", extra=log_ctx)
            outcome = "error"
            if event.kind in (TEXT, POSTBACK):
                self._safe_send(event.customer_id, FALLBACK_TEXT, log_ctx)
        log.info("event handled", extra={**log_ctx, "outcome": outcome, "latency_ms": int((time.monotonic() - t0) * 1000)})

    def _dispatch(self, event: IncomingEvent, ctx: dict) -> str:
        if event.kind == ECHO:
            return self._on_echo(event, ctx)
        if event.kind in (TEXT, POSTBACK):
            return self._on_message(event, ctx)
        if event.kind == ATTACHMENT:
            if not self._bot_active(event.customer_id):
                return "paused"
            self._safe_send(event.customer_id, ATTACHMENT_TEXT, ctx)
            return "attachment_reply"
        return "ignored"

    # -- echoes: our own messages vs admin replies from Page Inbox -----------------------------
    def _on_echo(self, event: IncomingEvent, ctx: dict) -> str:
        ours = event.metadata == BOT_METADATA or (self.settings.fb_app_id and event.app_id == self.settings.fb_app_id)
        if ours:
            return "own_echo"
        if parse_admin_command(event.text) == Command.ADMIN_BOT_ON:
            self.store.resume(event.customer_id)
            return "admin_resume"
        if event.text:
            self.store.add_message(event.customer_id, "staff", event.text)
        self.store.pause(event.customer_id, self.settings.handoff_pause_minutes)
        return "admin_pause"

    # -- customer text / postback ---------------------------------------------------------------
    def _on_message(self, event: IncomingEvent, ctx: dict) -> str:
        customer = event.customer_id
        command = parse_command(event.text, event.payload)
        if command is not None:
            return self._on_command(customer, command, event.text or event.payload, ctx)

        if event.payload == "GET_STARTED":
            self._safe_send(customer, WELCOME_TEXT, ctx, quick_replies=QUICK_REPLIES)
            return "welcome"

        question = PAYLOAD_QUERIES.get(event.payload) or event.text
        if not question.strip():
            return "ignored"
        if not self._bot_active(customer):
            self.store.add_message(customer, "user", question)
            return "paused"

        self.client.typing(customer, True)
        answer = self.answer(customer, question)
        ctx.update(answer.log_fields(), llm_provider=self.llm.name)
        self.store.add_message(customer, "user", question)
        if self._safe_send(customer, answer.text, ctx):
            self.store.add_message(customer, "assistant", answer.text)
        return "answered" if answer.ok else "fallback"

    def _on_command(self, customer: str, command: Command, text: str, ctx: dict) -> str:
        self.store.add_message(customer, "user", text)
        if command == Command.HANDOFF:
            self.store.pause(customer, self.settings.handoff_pause_minutes)
        elif command == Command.BOT_OFF:
            self.store.set_bot_enabled(customer, False)
        elif command == Command.BOT_ON:
            self.store.resume(customer)
        reply = COMMAND_TEXTS[command]
        if self._safe_send(customer, reply, ctx):
            self.store.add_message(customer, "assistant", reply)
        return f"command_{command.value}"

    # -- RAG -----------------------------------------------------------------------------------
    def answer(self, customer: str, question: str) -> Answer:
        history = self.store.recent_history(customer, self.history_turns)
        previous_users = [t for r, t in history if r == "user"]
        previous_user = previous_users[-1] if previous_users else ""
        # follow-ups ("cái đó giá sao?") carry little product signal: search with the previous user turn too
        query = f"{previous_user}\n{question}" if previous_user else question
        constraints = parse_conversation(question, previous_users)
        try:
            result = self.retriever.retrieve(query, self.top_k, constraints)
        except Exception:
            log.exception("retrieval failed")
            return Answer(FALLBACK_TEXT, ok=False)
        messages = self.prompts.build(question, result.products, history, note=search_note(result))
        try:
            raw = self.llm.chat(messages)
        except LLMError as exc:
            log.warning("llm failed, sending fallback", extra={"llm_provider": exc.provider, "error": exc.kind})
            return Answer(FALLBACK_TEXT, result.products, ok=False, search=result)
        return Answer(self.formatter.format(raw), result.products, search=result)

    # -- helpers ---------------------------------------------------------------------------------
    def _bot_active(self, customer: str) -> bool:
        state = self.store.get_sender(customer)
        return state.bot_enabled and not state.is_paused(self._clock())

    def _safe_send(self, customer: str, text: str, ctx: dict, quick_replies: Optional[list] = None) -> bool:
        try:
            self.client.send_text(customer, text, quick_replies=quick_replies)
            return True
        except SendError as exc:
            log.error("send failed", extra={**ctx, "error": str(exc)[:200]})
            return False
