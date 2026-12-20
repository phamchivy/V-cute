"""One incoming event -> commands -> handoff/pause check -> RAG -> format -> send -> persist."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field, replace
from typing import Callable, Optional

from app.channels.messenger.client import BOT_METADATA, MessengerClient, SendError
from app.channels.messenger.events import ATTACHMENT, ECHO, POSTBACK, TEXT, IncomingEvent
from app.channels.messenger.formatter import ResponseFormatter
from app.config import Settings
from app.core import conversation
from app.core.commands import Command, parse_admin_command, parse_command
from app.core.conversation import ConversationState, TurnUpdate, mentioned, state_note
from app.core import policy
from app.core.intent import IntentRouter, Understanding
from app.core import notifier as nt
from app.core.notifier import Alert, Notifier, NullNotifier
from app.core.state_store import StateStore
from app.llm.base import Completion, LLMClient, LLMError, Message
from app.logging_setup import hash_sender
from app.rag.answer_guard import (PRICE_OFFER, STAFF_OFFER, AnswerGuard, add_link, correction_note, offer_staff,
                                  safe_answer)
from app.rag.query_parser import price_amounts
from app.rag.comparison import compute_facts
from app.rag.knowledge import Knowledge
from app.rag.persona import address_form, fix_address, self_identification, tidy, trim_words
from app.rag.prompt_builder import PromptBuilder, search_note
from app.rag.retriever import RetrievedProduct, Retriever, SearchResult
from app.rag.shop_facts import complete_fact
from app.rag import structured as sa

log = logging.getLogger(__name__)

# Customer-facing texts (emoji allowed here, never in logs). Persona: V-Cute says "em", the customer is "anh/chị".
FALLBACK_TEXT = (
    "Dạ hệ thống tư vấn đang bận một chút ạ. Anh/chị nhắn lại giúp em sau ít phút nha, "
    'hoặc nhắn "gặp nhân viên" để nhân viên hỗ trợ trực tiếp ạ.'
)
# hand-off wording depends on whether staff were really alerted and are on shift (P1-6, app/core/notifier.py);
# this is the in-hours text without a notification channel, the default of a fresh install
HANDOFF_TEXT = nt.handoff_text(notified=False, in_hours=True, hours=nt.DEFAULT_HOURS, phone="")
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
HANDOFF_OFFER_INTRO = ('Dạ phần này em chưa hỗ trợ được ạ, {address} nhắn "gặp nhân viên" để nhân viên hỗ trợ trực tiếp '
                       "nha. Mẫu phù hợp bên em:")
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
    guard: str = "ok"  # ok | regenerated | trimmed | template | template_policy (fixed text, no model call)
    problems: list[str] = field(default_factory=list)  # guard findings on the first answer: price | size | english
    raw: str = ""  # first model output, before formatting (eval diagnostics)
    stats: AnswerStats = field(default_factory=AnswerStats)
    state: Optional[ConversationState] = None  # conversation state after this turn (P1-1)
    intent: Optional[Understanding] = None  # what the customer was doing (P1-2)
    plan: Optional[policy.Plan] = None  # what the dialogue policy decided (P1-3)
    handoff: bool = False  # the customer asked for a person (router intent): run the hand-off command
    knowledge: list[str] = field(default_factory=list)  # knowledge sections given to the model (P1-4)
    structured: bool = False  # the model answered in JSON and the product lines were rendered (P1-5)
    dropped: list[str] = field(default_factory=list)  # product labels the model invented (P1-5)

    @property
    def product_ids(self) -> list[str]:
        return [pid for p in self.products for pid in p.product_ids]

    def log_fields(self) -> dict:
        fields: dict = {"product_ids": self.product_ids}
        if self.intent is not None:
            fields.update(intent=self.intent.intent, intent_source=self.intent.source)
        if self.plan is not None:
            fields.update(plan_products=self.plan.products, plan_max=self.plan.max_products)
            if self.plan.clarify:
                fields["clarify"] = self.plan.clarify
        if self.knowledge:
            fields["knowledge"] = self.knowledge
        if self.structured:
            fields["answer_format"] = "json"
            if self.dropped:
                fields["dropped_labels"] = self.dropped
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
        knowledge: Optional[Knowledge] = None,
        structured: bool = False,
        notifier: Optional[Notifier] = None,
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
        self.knowledge = knowledge or Knowledge({})
        self.structured = structured and bool(getattr(prompts, "json_template", ""))
        self.notifier = notifier or NullNotifier()
        self.hours = nt.staff_hours(self.guard.shop_info)
        self.hotline = nt.hotline(self.guard.shop_info)
        self.in_hours: Callable[[], bool] = lambda: nt.on_shift(self._clock(), self.hours)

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
        self.store.mark_staff_reply(event.customer_id)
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
        sender = self.store.get_sender(customer)
        now = self._clock()
        if not sender.bot_enabled or sender.is_paused(now):
            self.store.add_message(customer, "user", question)
            return "paused"
        resumed = sender.handoff_unanswered(now)
        if sender.paused_until is not None:  # the pause ran out: the bot is back for this customer
            self.store.resume(customer)

        self.client.typing(customer, True)
        answer = self.answer(customer, question)
        if answer.handoff:
            return self._on_command(customer, Command.HANDOFF, question, ctx)
        self._alert_staff(customer, question, answer, ctx)
        if resumed:  # P1-6: nobody answered the hand-off in time
            note = nt.RESUME_TEXT.format(address=self._address(customer))
            answer.text = f"{note}\n{answer.text}" if answer.text else note
            ctx["handoff_resumed"] = True
        ctx.update(answer.log_fields(), llm_provider=self.llm.name)
        self.store.add_message(customer, "user", question)
        if self._safe_send(customer, answer.text, ctx):
            self.store.add_message(customer, "assistant", answer.text)
        return "answered" if answer.ok else "fallback"

    def _on_command(self, customer: str, command: Command, text: str, ctx: dict) -> str:
        reply = COMMAND_TEXTS[command]
        if command == Command.HANDOFF:
            notified = self._notify(customer, "handoff", text, ctx)
            reply = nt.handoff_text(notified=notified, in_hours=self.in_hours(), hours=self.hours,
                                    phone=self.hotline, address=self._address(customer))
            self.store.pause(customer, self.settings.handoff_pause_minutes)
            self.store.mark_handoff(customer)
        self.store.add_message(customer, "user", text)
        if command == Command.BOT_OFF:
            self.store.set_bot_enabled(customer, False)
        elif command == Command.BOT_ON:
            self.store.resume(customer)
        if self._safe_send(customer, reply, ctx):
            self.store.add_message(customer, "assistant", reply)
        return f"command_{command.value}"

    # -- staff alerts (P1-6) -----------------------------------------------------------------------
    def _address(self, customer: str) -> str:
        return self.store.get_address(customer) or "anh/chị"

    def _notify(self, customer: str, kind: str, question: str, ctx: dict,
                state: Optional[ConversationState] = None) -> bool:
        """Send one alert to staff; True only when it was delivered."""
        if not self.notifier.enabled:
            return False
        state = state or ConversationState.from_dict(self.store.get_state(customer))
        products = [state.focus_name] if state.focus_name else list(state.shown_names)
        alert = Alert(hash_sender(customer, self.settings.log_hash_salt), kind, question,
                      {k: v for k, v in state.profile.items() if v not in (None, "", [])}, products,
                      self.store.recent_history(customer, 3), self.settings.page_inbox_url)
        try:
            ok = self.notifier.notify(alert)
        except Exception:  # a notification problem must never cost the customer their answer
            log.exception("staff notification crashed")
            ok = False
        ctx.update(staff_alert=kind, staff_notified=ok)
        return ok

    @staticmethod
    def _alert_kind(answer: Answer) -> str:
        """Order / wholesale / price questions that staff should follow up (once per customer and intent)."""
        u = answer.intent
        if u is None:
            return ""
        if u.intent == "order":
            return "order"
        if u.intent == "shop_info" and u.topic == "wholesale":
            return "wholesale"
        if u.intent == "price" and not price_amounts(answer.text):
            return "price"  # no listed price: staff quote it
        return ""

    def _alert_staff(self, customer: str, question: str, answer: Answer, ctx: dict) -> None:
        kind = self._alert_kind(answer)
        state = answer.state
        if not kind or state is None or not self.notifier.enabled:
            return
        now = self._clock()
        last = state.notified.get(kind)
        if last is not None and now - last < self.settings.notify_repeat_hours * 3600:
            return
        if not self._notify(customer, kind, question, ctx, state):
            return
        state.notified[kind] = now
        self.store.save_state(customer, state.to_dict())
        address = self._address(customer)
        note = nt.staff_note(notified=True, in_hours=self.in_hours(), address=address)
        if note:  # replace "nhắn 'gặp nhân viên' để ..." by the truth: staff already know
            offers = {STAFF_OFFER.format(address=address), PRICE_OFFER.format(address=address)}
            lines = [line for line in answer.text.split("\n") if line.strip() not in offers]
            answer.text = "\n".join([*lines, note])

    # -- RAG -----------------------------------------------------------------------------------
    def answer(self, customer: str, question: str) -> Answer:
        """state -> intent -> policy -> retrieval -> answer -> guard (P1-1 .. P1-3)."""
        history = self.store.recent_history(customer, self.history_turns)
        previous_users = [t for r, t in history if r == "user"]
        previous_user = previous_users[-1] if previous_users else ""
        last_bot = next((t for r, t in reversed(history) if r == "assistant"), "")
        # conversation state (P1-1): slots, topic, products shown, referents
        state = ConversationState.from_dict(self.store.get_state(customer))
        material_before = (state.profile.get("material"), state.set_at.get("material"))
        turn = conversation.update(state, question, now=self._clock())
        # intent + slots (P1-2): rules, the router model when they are unsure
        understanding = self.router.understand(
            question, topic=state.topic, shown_names=state.shown_names, last_bot=last_bot,
            has_reference=turn.reference is not None and (bool(turn.reference.product_id) or turn.reference.kind != "code"))
        turn = conversation.apply_slots(state, turn, understanding.slots)
        if understanding.intent in ("knowledge", "compare"):
            # "khung nhôm có gì tốt" asks about a material, it does not choose it: later searches are not filtered
            turn = conversation.restore_slot(state, turn, "material", *material_before)
        state.last_intent = understanding.intent
        stats = AnswerStats(router_ms=understanding.llm_ms)

        customer_texts = [*previous_users, question]
        identified = self_identification(question)
        if identified:
            self.store.set_address(customer, identified)
        address = address_form(customer_texts, identified or self.store.get_address(customer))

        def done(answer: Answer) -> Answer:
            answer.state, answer.intent = state, understanding
            self.store.save_state(customer, state.to_dict())
            return answer

        if understanding.intent == "handoff":
            return done(Answer("", handoff=True, stats=stats))

        # dialogue policy (P1-3)
        referred_hint = turn.reference is not None and (bool(turn.reference.product_id) or bool(turn.reference.codes))
        plan = policy.decide(understanding, state, turn, address=address, question=question,
                             facts=self.guard.shop_facts, has_referents=referred_hint)
        if plan.template:
            return done(Answer(plan.template, guard="template_policy", stats=stats, plan=plan))

        t = time.perf_counter()
        try:
            result, referred = self._products_for(plan, turn, state, question, previous_user)
        except Exception:
            log.exception("retrieval failed")
            return done(Answer(FALLBACK_TEXT, ok=False, stats=stats, plan=plan))
        stats.embed_ms = result.embed_ms
        stats.retrieve_ms = max((time.perf_counter() - t) * 1000 - result.embed_ms, 0.0)
        focus = referred[0] if len(referred) == 1 else None
        policy.widen_for_complete(plan, result, turn.parsed)

        facts = compute_facts(result.products).block() if plan.max_products > 1 else ""
        note = "\n".join(x for x in (state_note(state, turn, referred), search_note(result) if plan.products == "search" else "") if x)
        topics = self._knowledge_topics(plan, question)
        knowledge = self.knowledge.text(topics)
        answer_knowledge = knowledge  # for the guard: sizes and words of the knowledge are sourced
        messages = self.prompts.build(question, result.products, history, note=note, address=address, facts=facts,
                                      instructions=plan.instruction_text(), with_products=plan.products != "none",
                                      extra_system=self.knowledge.block(topics), structured=self.structured)
        try:
            raw = self._complete(messages, stats)
        except LLMError as exc:
            log.warning("llm failed, sending fallback", extra={"llm_provider": exc.provider, "error": exc.kind})
            return done(Answer(FALLBACK_TEXT, result.products, ok=False, search=result, stats=stats, plan=plan))

        names = [p.name for p in result.products]
        if self.structured:
            answer = self._structured_answer(messages, raw, stats, plan, result, question, state, turn, address,
                                             names, last_bot, customer_texts, answer_knowledge, topics)
            shown = answer.products if answer.guard != "template" else []
            answer.products = result.products
            return done(self._tail(understanding.topic, answer, plan, question, address, result, state, focus, shown))
        text = self._finish(self._polish(raw, address, names), plan, last_bot)
        report = self.guard.check(text, result.products, customer_texts, answer_knowledge)
        if policy.premium_advice(text, plan.budget_cap):
            report.service.append("khách có ngân sách thấp: không đề xuất vali khung nhôm / nhôm nguyên khối")
        answer = Answer(text, result.products, search=result, raw=raw, stats=stats, plan=plan, knowledge=topics)
        self._checked(answer, report, messages, raw, address, names, customer_texts, result)
        answer.text = self._finish(answer.text, plan, last_bot)
        return done(self._tail(understanding.topic, answer, plan, question, address, result, state, focus))

    def _tail(self, topic: str, answer: Answer, plan: policy.Plan, question: str, address: str, result: SearchResult,
              state: ConversationState, focus: Optional[RetrievedProduct],
              shown: Optional[list[RetrievedProduct]] = None) -> Answer:
        """Shop fact completion, hand-over line, link on request, products shown, clarification count."""
        if plan.intent == "shop_info" and topic:
            answer.text = complete_fact(answer.text, self.guard.shop_info, topic)
        if plan.products != "none" or plan.handoff_offer:
            answer.text = offer_staff(answer.text, question, address, self.guard.shop_info)
        answer.text = add_link(answer.text, question, result.products)
        if shown is None or answer.guard == "template":
            pairs = mentioned(answer.text, result.products)
        else:
            pairs = [(p.id, p.name) for p in shown]
        conversation.record_shown(state, pairs, focus=(focus.id, focus.name) if focus is not None else None)
        if plan.clarify:
            state.clarify_count += 1
        elif pairs:
            state.clarify_count = 0
        return answer

    # -- structured answers (P1-5) ---------------------------------------------------------------------------
    def _structured_answer(self, messages: list[Message], raw: str, stats: AnswerStats, plan: policy.Plan,
                           result: SearchResult, question: str, state: ConversationState, turn: TurnUpdate,
                           address: str, names: list[str], last_bot: str, customer_texts: list[str],
                           knowledge: str, topics: list[str]) -> Answer:
        """JSON reply -> rendered text -> guard on the model's own words. Invalid JSON: one retry, then a template;
        a guard problem: one corrected retry, then a template. `Answer.products` holds the products presented."""
        products = result.products
        max_products = plan.max_products if plan.products != "none" else 0
        sizes = self._wanted_sizes(turn, state)
        priorities = state.profile.get("priorities") or ()
        repeated = list(state.shown)  # products of the previous answer (record_shown runs after this turn)
        polish = lambda text: self._polish(text, address, names)  # noqa: E731

        must_pick = (plan.products == "search" and plan.intent in ("product_search", "need_advice")
                     and not plan.clarify and products and max_products)

        def compose(raw_text: str):
            reply = sa.parse_reply(raw_text, len(products), max_products)
            if reply is None:
                return None
            if plan.clarify_text:
                # one question only (P1-8 judge: "hỏi dồn hai câu"): the policy's, none from the model's message
                reply.message = sa.drop_questions(reply.message)
                reply.ask = plan.clarify_text
            if must_pick and not reply.picks:
                reply.picks.append(sa.Pick(0))  # the plan presents a product: the top-ranked one (live eval)
                reply.dropped.append("auto:P1")
            if plan.show_all:
                picked = {pick.index for pick in reply.picks}
                reply.picks += [sa.Pick(i) for i in range(min(len(products), max_products)) if i not in picked]
            text, shown = sa.render(reply, products, fallback_sizes=sizes, question=question, priorities=priorities,
                                    last_bot=last_bot, polish=polish, repeated=repeated)
            text = self._finish(text, plan, last_bot)
            report = self.guard.check(polish(sa.prose(reply)), products, customer_texts, knowledge)
            report.unpriced = []  # rendered lines carry the price whenever the data has one
            if policy.premium_advice(text, plan.budget_cap):
                report.service.append("khách có ngân sách thấp: không đề xuất vali khung nhôm / nhôm nguyên khối")
            return reply, text, shown, report

        answer = Answer("", products, search=result, raw=raw, stats=stats, plan=plan, knowledge=topics,
                        structured=True)
        first = compose(raw)
        history = [*messages, {"role": "assistant", "content": raw}]
        if first is None:
            answer.problems = ["json"]
            second = self._retry(history, sa.JSON_RETRY, stats, compose)
            if second is None:
                return self._structured_template(answer, products, address, result, sizes, question, plan)
            first, history = second
            answer.guard = "regenerated"
        reply, text, shown, report = first
        answer.dropped = reply.dropped
        if report.ok or set(report.kinds) <= {"length"}:
            answer.text, answer.products = text, shown
            return answer
        answer.problems = [*answer.problems, *report.kinds]
        second = self._retry(history, correction_note(report) + " " + sa.JSON_REMINDER, stats, compose)
        if second is not None and set(second[0][3].kinds) <= {"length"}:
            reply, text, shown, _ = second[0]
            answer.text, answer.products, answer.guard = text, shown, "regenerated"
            answer.dropped = reply.dropped
            return answer
        handoff = bool({"promise", "contact", "warranty", "service"} & set(report.kinds))
        return self._structured_template(answer, products, address, result, sizes, question, plan, handoff)

    def _retry(self, history: list[Message], note: str, stats: AnswerStats, compose):
        """One more model call with `note`; (composed, history) or None."""
        try:
            raw = self._complete([*history, {"role": "user", "content": note}], stats)
        except LLMError:
            return None
        out = compose(raw)
        return (out, [*history, {"role": "user", "content": note}, {"role": "assistant", "content": raw}]) if out else None

    def _structured_template(self, answer: Answer, products: list[RetrievedProduct], address: str,
                             result: SearchResult, sizes: list, question: str, plan: policy.Plan,
                             handoff: bool = False) -> Answer:
        if not products or plan.products == "none":
            answer.text = safe_answer([], address, result, handoff=handoff)
        else:
            if handoff:
                intro = HANDOFF_OFFER_INTRO.format(address=address)
            elif result.relaxed and result.constraints:
                intro = f"Dạ shop chưa có mẫu đúng yêu cầu ({result.constraints.describe()}) ạ, các mẫu gần nhất là:"
            else:
                intro = f"Dạ em gửi {address} mẫu phù hợp ạ:"
            answer.text = sa.template(products, address, intro, max_products=max(plan.max_products, 1),
                                      fallback_sizes=sizes, question=question)
        answer.guard = "template"
        return answer

    @staticmethod
    def _wanted_sizes(turn: TurnUpdate, state: ConversationState) -> list:
        """Sizes to show for a product line, in order: this message, the profile, the trip length."""
        c = turn.constraints
        if getattr(c, "size_cmp", None):
            return []  # "còn size lớn hơn không?": show the sizes, not the one asked before
        out = [getattr(c, "size_inch", None), state.profile.get("size")]
        out += list(getattr(c, "trip_sizes", ()) or ())
        return [x for x in out if x is not None]

    def _knowledge_topics(self, plan: policy.Plan, question: str) -> list[str]:
        """Knowledge sections for this turn (P1-4): what the question is about; for knowledge / compare questions
        without a clear topic, the plan's defaults for the category."""
        if plan.products == "none" and plan.intent not in ("confused", "complaint"):
            return []
        found = self.knowledge.topics_for(question)
        if plan.intent in ("knowledge", "compare") and not found:
            found = plan.knowledge
        return found

    def _finish(self, text: str, plan: policy.Plan, last_bot: str) -> str:
        """Policy clean-up of a model answer: no greeting after the first turn, no repeated closing question."""
        if not plan.greet:
            text = policy.strip_regreeting(text)
        return policy.vary_closing(text, last_bot)

    def _products_for(self, plan: policy.Plan, turn: TurnUpdate, state: ConversationState, question: str,
                      previous_user: str) -> tuple[SearchResult, list[RetrievedProduct]]:
        """The candidate products of this turn, as the plan says: none, the referred ones, the ones just shown, or a
        catalog search (follow-ups search with the previous user turn too)."""
        if plan.products == "none":
            return SearchResult([], constraints=turn.constraints), []
        referred = self._referents(turn, state) if plan.products in ("referred", "search", "shown") else []
        if referred:
            return SearchResult(referred[: max(plan.candidates, 1)], constraints=turn.constraints), referred
        if plan.products in ("shown", "referred"):
            ids = ([state.focus] if state.focus and plan.max_products == 1 else []) + state.shown
            shown = [p for p in (self.retriever.get(pid) for pid in dict.fromkeys(ids)) if p is not None]
            if shown:
                return SearchResult(shown[: max(plan.candidates, 1)], constraints=turn.constraints), []
        query = f"{previous_user}\n{question}" if previous_user and turn.followup else question
        result = self.retriever.retrieve(query, max(self.top_k, plan.candidates), turn.constraints)
        products, dropped = policy.apply_budget(result.products, plan.budget_cap)
        products = policy.adults_first(policy.priorities_first(products, state), state)
        products = policy.new_first(products, state, question)
        result = replace(result, products=products[: max(plan.candidates, 1)],
                         complete=result.complete and not dropped and len(products) <= plan.candidates)
        return result, []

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
        second_report = (self.guard.check(second, result.products, customer_texts, self.knowledge.text(answer.knowledge))
                         if second else None)
        if second_report and answer.plan and policy.premium_advice(second, answer.plan.budget_cap):
            second_report.service.append("khách có ngân sách thấp: không đề xuất vali khung nhôm / nhôm nguyên khối")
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
