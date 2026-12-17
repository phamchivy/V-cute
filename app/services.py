"""Builds and holds the long-lived objects of one app process."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from app.channels.messenger.client import MessengerClient
from app.channels.messenger.events import IncomingEvent
from app.config import Settings
from app.core.dispatcher import SenderDispatcher
from app.core.state_store import StateStore

log = logging.getLogger(__name__)

Handler = Callable[[IncomingEvent], None]


def _log_only_handler(event: IncomingEvent) -> None:
    log.info("event received (no handler wired)", extra={"kind": event.kind, "mid": event.mid})


@dataclass
class Services:
    settings: Settings
    store: StateStore
    client: MessengerClient
    handler: Handler = _log_only_handler
    dispatcher: SenderDispatcher = field(init=False)
    extras: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # late-bound so the handler can be replaced after construction (tests, wiring)
        self.dispatcher = SenderDispatcher(lambda ev: self.handler(ev), max_workers=self.settings.worker_threads)

    def shutdown(self, timeout: float = 30.0) -> None:
        log.info("draining event queue", extra={"pending": self.dispatcher.pending})
        self.dispatcher.shutdown(wait=True, timeout=timeout)
        self.store.close()


def build_services(settings: Settings, handler: Optional[Handler] = None) -> Services:
    store = StateStore(settings.state_db_path)
    client = MessengerClient(settings.fb_page_access_token, settings.graph_messages_url)
    services = Services(settings=settings, store=store, client=client)
    if handler is not None:
        services.handler = handler
    return services
