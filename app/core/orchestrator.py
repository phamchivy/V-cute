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
from app.core import conversation
from app.core.commands import Command, parse_admin_command, parse_command
from app.core.conversation import ConversationState, TurnUpdate, mentioned, state_note
from app.core.intent import IntentRouter, Understanding
from app.core.state_store import StateStore
from app.llm.base import Completion, LLMClient, LLMError, Message
from app.logging_setup import hash_sender
from app.rag.answer_guard import AnswerGuard, add_link, correction_note, offer_staff, safe_answer
from app.rag.comparison import compute_facts
from app.rag.persona import address_form, fix_address, self_identification, tidy, trim_words
from app.rag.prompt_builder import PromptBuilder, search_note
from app.rag.retriever import RetrievedProduct, Retriever, SearchResult

log = logging.getLogger(__name__)

# Customer-facing texts (emoji allowed here, never in logs). Persona: V-Cute says "em", the customer is "anh/chị".
FALLBACK_TEXT = (
    "Dạ hệ thống tư vấn đang bận một chút ạ. Anh/chị nhắn lại giúp em sau ít phút nha, "
    'hoặc nhắn "gặp nhân viên" để nhân viên hỗ trợ trực tiếp ạ.'
)
HANDOFF_TEXT = (
    "Dạ em đã báo nhân viên rồi ạ, anh/chị chờ một chút nhân viên sẽ trả lời ngay nha. "
    '(Muốn chat lại với V-Cute thì anh/chị nhắn "bật bot" ạ.)'
)
BOT_OFF_TEXT = (
    "Dạ V-Cute tạm nghỉ trong cuộc trò chuyện này ạ, nhân viên shop sẽ trả lời anh/chị. "
    'Khi cần em tư vấn lại, anh/chị nhắn "bật bot" nha.'
)
BOT_ON_TEXT = "Dạ V-Cute quay lại rồi đây ạ 🥰 Anh/chị cần em tư vấn vali, balo hay túi xách nào ạ?"
ATTACHMENT_TEXT = (
    "Dạ em nhận được hình/tệp của anh/chị rồi ạ. Hiện em chỉ đọc được tin nhắn chữ thôi, anh/chị mô tả giúp em "
    'sản phẩm cần tìm nha (ví dụ: "vali nhựa 24 inch dưới 1,5 triệu").'
)
WELCOME_TEXT = (
    "Dạ em chào anh/chị, em là V-Cute, trợ lý tư vấn của shop Vali giá tốt ạ 🧳 Em tư vấn vali, balo, túi xách "
    "chính hãng Hùng Phát. Anh/chị đang tìm sản phẩm gì ạ?"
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
class AnswerStats:
    """Where the time and tokens of one answer went. Logged with every answer; the eval reports p50/p95."""

    embed_ms: float = 0.0  # query embedding
    retrieve_ms: float = 0.0  # filtering + ranking, without the embedding
    llm_ms: float = 0.0  # every LLM call of the answer, guard regeneration included
    llm_calls: int = 0
    retries: int = 0  # extra HTTP attempts inside those calls
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    model: str = ""  # model id as returned by the API
    upstream: str = ""  # who served it (OpenRouter `provider`), when the API says
    router_ms: float = 0.0  # intent router call (P1-2), when the rules were unsure

    def add_call(self, ms: float, completion: Optional[Completion] = None, attempts: int = 1) -> None:
        self.llm_ms += ms
        self.llm_calls += 1
        self.retries += max((completion.attempts if completion else attempts) - 1, 0)
        if completion:
            self.model = completion.model or self.model
            self.upstream = completion.upstream or self.upstream
            if completion.prompt_tokens is not None:
                self.prompt_tokens = (self.prompt_tokens or 0) + completion.prompt_tokens
            if completion.completion_tokens is not None:
                self.completion_tokens = (self.completion_tokens or 0) + completion.completion_tokens

    def log_fields(self) -> dict:
        fields: dict = {"embed_ms": round(self.embed_ms), "retrieve_ms": round(self.retrieve_ms)}
        if self.router_ms:
            fields["router_ms"] = round(self.router_ms)
        if self.llm_calls:
            fields.update(llm_ms=round(self.llm_ms), llm_calls=self.llm_calls, retries=self.retries)
        if self.model:
            fields["model"] = self.model
        if self.upstream:
            fields["upstream"] = self.upstream
        if self.prompt_tokens is not None:
            fields["prompt_tokens"] = self.prompt_tokens
        if self.completion_tokens is not None:
            fields["completion_tokens"] = self.completion_tokens
        return fields

@dataclass
class Answer:
    text: str
    products: list[RetrievedProduct] = field(default_factory=list)
    ok: bool = True  # False = fallback text was used
    search: Optional[SearchResult] = None
    guard: str = "ok"  # ok | regenerated | trimmed | template
    problems: list[str] = field(default_factory=list)  # guard findings on the first answer: price | size | english
    raw: str = ""  # first model output, before formatting (eval diagnostics)
    stats: AnswerStats = field(default_factory=AnswerStats)
    state: Optional[ConversationState] = None  # conversation state after this turn (P1-1)
    intent: Optional[Understanding] = None  # what the customer was doing (P1-2)

    @property
    def product_ids(self) -> list[str]:
        return [pid for p in self.products for pid in p.product_ids]

    def log_fields(self) -> dict:
        fields: dict = {"product_ids": self.product_ids}
        if self.intent is not None:
            fields.update(intent=self.intent.intent, intent_source=self.intent.source)
        if self.search and self.search.filtered and self.search.constraints and not self.search.constraints.is_empty():
            fields["filters"] = self.search.constraints.as_dict()
            if self.search.relaxed:
                fields["relaxed"] = list(self.search.relaxed)
        if self.guard != "ok":
            fields.update(guard=self.guard, guard_problems=self.problems)
        fields.update(self.stats.log_fields())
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
        guard: Optional[AnswerGuard] = None,
        history_turns: int = 5,
        top_k: int = 4,
        clock: Callable[[], float] = time.time,
        router: Optional[IntentRouter] = None,
    ):
        self.settings = settings
        self.store = store
        self.client = client
        self.retriever = retriever
        self.llm = llm
        self.prompts = prompts
        self.formatter = formatter or ResponseFormatter()
        self.guard = guard or AnswerGuard()
        self.history_turns = history_turns
        self.top_k = top_k
        self._clock = clock
        self.router = router or IntentRouter(None, "", "off")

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
        # conversation state (P1-1): slots, topic, products shown, referents
        state = ConversationState.from_dict(self.store.get_state(customer))
        turn = conversation.update(state, question, now=self._clock())
        # intent + slots (P1-2): rules, the router model when they are unsure
        last_bot = next((t for r, t in reversed(history) if r == "assistant"), "")
        understanding = self.router.understand(
            question, topic=state.topic, shown_names=state.shown_names, last_bot=last_bot,
            has_reference=turn.reference is not None and (bool(turn.reference.product_id) or turn.reference.kind != "code"))
        turn = conversation.apply_slots(state, turn, understanding.slots)
        state.last_intent = understanding.intent
        # follow-ups ("cái đó giá sao?") carry little product signal: search with the previous user turn too
        query = f"{previous_user}\n{question}" if previous_user and turn.followup else question
        stats = AnswerStats()
        if understanding.source == "llm" or understanding.llm_ms:
            stats.router_ms = understanding.llm_ms
        t = time.perf_counter()
        try:
            referred = self._referents(turn, state)
            focus = referred[0] if len(referred) == 1 else None
            if referred:
                result = SearchResult(referred, constraints=turn.constraints)
            else:
                result = self.retriever.retrieve(query, self.top_k, turn.constraints)
        except Exception:
            log.exception("retrieval failed")
            self.store.save_state(customer, state.to_dict())
            return Answer(FALLBACK_TEXT, ok=False, stats=stats)
        stats.embed_ms = result.embed_ms
        stats.retrieve_ms = max((time.perf_counter() - t) * 1000 - result.embed_ms, 0.0)
        customer_texts = [*previous_users, question]
        identified = self_identification(question)
        if identified:
            self.store.set_address(customer, identified)
        address = address_form(customer_texts, identified or self.store.get_address(customer))
        facts = compute_facts(result.products).block()
        note = "\n".join(x for x in (state_note(state, turn, referred), search_note(result)) if x)
        messages = self.prompts.build(question, result.products, history, note=note, address=address, facts=facts)
        try:
            raw = self._complete(messages, stats)
        except LLMError as exc:
            log.warning("llm failed, sending fallback", extra={"llm_provider": exc.provider, "error": exc.kind})
            self.store.save_state(customer, state.to_dict())
            return Answer(FALLBACK_TEXT, result.products, ok=False, search=result, stats=stats)

        names = [p.name for p in result.products]
        text = self._polish(raw, address, names)
        report = self.guard.check(text, result.products, customer_texts)
        answer = Answer(text, result.products, search=result, raw=raw, stats=stats)
        self._checked(answer, report, messages, raw, address, names, customer_texts, result)
        answer.text = offer_staff(answer.text, question, address, self.guard.shop_info)
        answer.text = add_link(answer.text, question, result.products)
        conversation.record_shown(state, mentioned(answer.text, result.products),
                                  focus=(focus.id, focus.name) if focus is not None else None)
        self.store.save_state(customer, state.to_dict())
        answer.state = state
        answer.intent = understanding
        return answer

    def _referents(self, turn: TurnUpdate, state: ConversationState) -> list[RetrievedProduct]:
        """The products a referent points to ("cái đó", "mẫu thứ 2", "con 620", "so sánh 620 với 2103"), from the
        catalog; [] when there is none or a model number is ambiguous / unknown."""
        ref = turn.reference
        if ref is None:
            return []
        if ref.product_id:
            hit = self.retriever.get(ref.product_id)
            return [hit] if hit is not None else []
        out = []
        for code in ref.codes or (ref.code,):
            hits = self.retriever.find_code(code, state.topic or None) or self.retriever.find_code(code)
            if len(hits) == 1 and hits[0].id not in {p.id for p in out}:
                out.append(hits[0])
        return out

    def _checked(self, answer: Answer, report, messages: list[Message], raw: str, address: str, names: list[str],
                 customer_texts: list[str], result) -> None:
        """Answer guard: keep a clean answer, else ask once more, else trim or fall back to the template."""
        text, stats = answer.text, answer.stats
        if report.ok:
            return
        # one more try with the problems spelled out, then a templated answer from the context only
        answer.problems = report.kinds
        retry = [*messages, {"role": "assistant", "content": raw}, {"role": "user", "content": correction_note(report)}]
        try:
            second = self._polish(self._complete(retry, stats), address, names)
        except LLMError:
            second = ""
        second_report = self.guard.check(second, result.products, customer_texts) if second else None
        soft = {"length", "noprice"}  # an answer with only these problems is still worth sending
        if second_report and second_report.ok:
            answer.text, answer.guard = second, "regenerated"
        elif second_report and set(second_report.kinds) <= soft:
            # correct but long (shorten, keep the facts) or still without a price: better than the template
            answer.text = trim_words(second) if second_report.words else second
            answer.guard = "trimmed" if second_report.words else "regenerated"
        elif set(report.kinds) <= soft:
            answer.text = trim_words(text) if report.words else text
            answer.guard = "trimmed" if report.words else "ok"
        else:
            handoff = bool({"promise", "contact", "warranty", "service"} & set(report.kinds))
            answer.text, answer.guard = safe_answer(result.products, address, result, handoff=handoff), "template"

    def _polish(self, raw: str, address: str, names: list[str]) -> str:
        """Deterministic clean-up of a model answer: Markdown, persona wording, form of address."""
        return fix_address(tidy(self.formatter.format(raw), address), address, names)

    def _complete(self, messages: list[Message], stats: AnswerStats) -> str:
        t = time.perf_counter()
        try:
            completion = self.llm.complete(messages)
        except LLMError as exc:
            stats.add_call((time.perf_counter() - t) * 1000, attempts=exc.attempts)
            raise
        stats.add_call((time.perf_counter() - t) * 1000, completion)
        return completion.text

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
