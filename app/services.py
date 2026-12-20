"""Builds and holds the long-lived objects of one app process."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from app.channels.messenger.client import MessengerClient
from app.channels.messenger.events import IncomingEvent
from app.config import Settings
from app.core.dispatcher import SenderDispatcher
from app.core.intent import IntentRouter
from app.core.notifier import build_notifier
from app.core.orchestrator import Orchestrator
from app.core.state_store import StateStore
from app.llm.base import LLMClient
from app.llm.factory import build_llm
from app.rag.chroma_retriever import ChromaRetriever
from app.rag.filtered_retriever import FilteredRetriever
from app.rag.knowledge import Knowledge
from app.rag.answer_guard import AnswerGuard
from app.rag.prompt_builder import PromptBuilder, load_shop_info
from app.rag.retriever import Retriever

log = logging.getLogger(__name__)

Handler = Callable[[IncomingEvent], None]


@dataclass
class Services:
    settings: Settings
    store: StateStore
    client: MessengerClient
    retriever: Optional[Retriever] = None
    llm: Optional[LLMClient] = None
    orchestrator: Optional[Orchestrator] = None
    handler: Optional[Handler] = None
    dispatcher: SenderDispatcher = field(init=False)
    extras: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.handler is None:
            self.handler = self.orchestrator.handle if self.orchestrator else _log_only_handler
        # late-bound so the handler can be replaced after construction (tests)
        self.dispatcher = SenderDispatcher(lambda ev: self.handler(ev), max_workers=self.settings.worker_threads)

    def readiness(self) -> dict[str, bool]:
        """Components behind /ready: index loaded, model loaded, LLM reachable, state DB usable."""
        status = self.retriever.status() if self.retriever else {"index": False, "model": False}
        llm_ping = self.extras.get("llm_ping")
        status["llm"] = bool(llm_ping and llm_ping())
        status["state_db"] = self.store.ping()
        return status

    def warmup(self) -> None:
        """Load the embedding model and open the index (slow: ~20 s for bge-m3)."""
        if self.retriever is None:
            return
        try:
            self.retriever.warmup()
        except Exception:
            log.exception("warmup failed; /ready stays 503")

    def start_warmup(self) -> threading.Thread:
        thread = threading.Thread(target=self.warmup, name="vcute-warmup", daemon=True)
        thread.start()
        return thread

    def shutdown(self, timeout: float = 30.0) -> None:
        log.info("draining event queue", extra={"pending": self.dispatcher.pending})
        self.dispatcher.shutdown(wait=True, timeout=timeout)
        self.store.close()


def _log_only_handler(event: IncomingEvent) -> None:
    log.info("event received (no handler wired)", extra={"kind": event.kind, "mid": event.mid})


class CachedPing:
    """LLM reachability for /ready without hitting the gateway on every probe."""

    def __init__(self, llm: LLMClient, ok_ttl_s: float = 60, fail_ttl_s: float = 10, clock: Callable[[], float] = time.monotonic):
        self.llm = llm
        self.ok_ttl_s = ok_ttl_s
        self.fail_ttl_s = fail_ttl_s
        self._clock = clock
        self._lock = threading.Lock()
        self._value = False
        self._expires = 0.0

    def __call__(self) -> bool:
        with self._lock:
            now = self._clock()
            if now >= self._expires:
                self._value = bool(self.llm.ping())
                self._expires = now + (self.ok_ttl_s if self._value else self.fail_ttl_s)
                if not self._value:
                    log.warning("llm not reachable", extra={"llm_provider": self.llm.name})
            return self._value


def build_router(settings: Settings, models: dict, llm: LLMClient, reuse: bool = False) -> IntentRouter:
    """Intent router (P1-2): `llm.router` in config/models.yaml; the answer client itself when one was injected."""
    cfg = models["llm"].get("router", {}) or {}
    mode = settings.llm_router_mode or cfg.get("mode", "auto")
    router_llm: Optional[LLMClient] = llm
    if mode != "off" and not reuse:
        router_llm = build_llm(settings, models, name=cfg.get("provider") or None,
                               overrides={k: cfg.get(k) for k in ("model", "temperature", "max_tokens")})
    return IntentRouter.from_file(router_llm, Path(settings.prompts_dir) / "router_prompt.txt", mode)


def build_services(
    settings: Settings,
    handler: Optional[Handler] = None,
    *,
    retriever: Optional[Retriever] = None,
    llm: Optional[LLMClient] = None,
    embedder: Any = None,
) -> Services:
    models = settings.models
    store = StateStore(settings.state_db_path)
    client = MessengerClient(settings.fb_page_access_token, settings.graph_messages_url)
    if retriever is None:
        if embedder is None:
            from app.rag.embedder import Embedder

            emb_cfg = models.get("embedding", {})
            embedder = Embedder(
                settings.embedding_model_path,
                device=settings.embedding_device,
                batch_size=emb_cfg.get("batch_size", 16),
                max_seq_length=emb_cfg.get("max_seq_length", 512),
                normalize=emb_cfg.get("normalize", True),
            )
        retrieval = models["retrieval"]
        mode = retrieval.get("mode", "filtered")
        if mode not in ("filtered", "dense"):
            raise ValueError(f"retrieval.mode must be filtered or dense, got {mode!r}")
        cls = FilteredRetriever if mode == "filtered" else ChromaRetriever
        retriever = cls(settings.chroma_path, retrieval["collection"], embedder)
    explicit_llm = llm is not None
    llm = llm or build_llm(settings, models)
    router = build_router(settings, models, llm, reuse=explicit_llm)
    shop_info = load_shop_info(settings.shop_info_path)
    if shop_info:
        log.info("shop info loaded", extra={"path": str(settings.shop_info_path), "chars": len(shop_info)})
    orchestrator = Orchestrator(
        settings, store, client, retriever, llm, PromptBuilder(settings.prompts_dir, shop_info),
        guard=AnswerGuard(shop_info=shop_info),
        history_turns=models.get("conversation", {}).get("history_turns", 5),
        top_k=models["retrieval"].get("top_k", 4),
        router=router,
        knowledge=Knowledge.load(settings.knowledge_dir),
        structured=(settings.llm_answer_format or models["llm"].get("answer_format", "text")) == "json",
        notifier=build_notifier(settings),
    )
    services = Services(settings=settings, store=store, client=client, retriever=retriever, llm=llm,
                        orchestrator=orchestrator, handler=handler)
    services.extras["llm_ping"] = CachedPing(llm)
    return services
