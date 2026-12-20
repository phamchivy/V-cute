"""P1-6: staff notifications and a hand-off that tells the truth."""
import time
from datetime import datetime

import pytest
import requests
import responses

from app.core import notifier as nt
from app.core.notifier import Alert, Notifier, TelegramNotifier
from tests.conftest import CUSTOMER
from tests.test_orchestrator import bot, echo_event  # noqa: F401 (fixture)

SHOP = "- Hotline: **0967 384 740**.\n- Nhân viên trực chat: **8h00 – 24h00** hằng ngày."


class FakeNotifier(Notifier):
    name, enabled = "fake", True

    def __init__(self, ok=True):
        self.ok, self.alerts = ok, []

    def notify(self, alert):
        self.alerts.append(alert)
        return self.ok


def vn(hour, minute=0):
    return datetime(2026, 12, 20, hour, minute, tzinfo=nt.VN_TZ).timestamp()


# -- unit ----------------------------------------------------------------------------------------------------------
def test_shop_hours_and_hotline_from_shop_info():
    assert nt.staff_hours(SHOP) == (8, 24)
    assert nt.staff_hours("") == nt.DEFAULT_HOURS
    assert nt.hotline(SHOP) == "0967 384 740"


@pytest.mark.parametrize("hour,minute,expected", [(7, 59, False), (8, 0, True), (23, 59, True), (0, 30, False)])
def test_on_shift_in_vietnam_time(hour, minute, expected):
    assert nt.on_shift(vn(hour, minute), (8, 24)) is expected


def test_wording_matrix():
    told = nt.handoff_text(notified=True, in_hours=True, hours=(8, 24), phone="0967 384 740")
    untold = nt.handoff_text(notified=False, in_hours=True, hours=(8, 24), phone="0967 384 740")
    night = nt.handoff_text(notified=True, in_hours=False, hours=(8, 24), phone="0967 384 740")
    assert "đã báo" in told
    assert "đã báo" not in untold and "sẽ đọc tin" in untold
    assert "đã báo" not in night and "8h sáng" in night and "0967 384 740" in night
    assert all("bật bot" not in t for t in (told, untold, night))
    assert nt.staff_note(notified=True, in_hours=False) == ""


def test_alert_text_has_context_but_no_raw_id():
    alert = Alert("a1b2c3", "order", "chốt cho mình con 620 size 24", {"size": 24, "priorities": ["nhe", "ben"]},
                  ["Vali nhựa Hùng Phát 620"], [("user", "vali 24 inch"), ("assistant", "Dạ em gợi ý ...")],
                  "https://inbox.example/page")
    text = alert.text()
    assert "Khách muốn đặt hàng" in text and "a1b2c3" in text and "size=24" in text and "priorities=nhe, ben" in text
    assert "Vali nhựa Hùng Phát 620" in text and "- Khách: vali 24 inch" in text and "https://inbox.example/page" in text
    assert CUSTOMER not in text


@responses.activate
def test_telegram_success_and_failures():
    url = "https://tg.example/botTOKEN/sendMessage"
    tg = TelegramNotifier("TOKEN", "42", api_base="https://tg.example")
    responses.post(url, json={"ok": True})
    assert tg.notify(Alert("x", "handoff")) is True
    assert responses.calls[0].request.body and b'"chat_id": "42"' in responses.calls[0].request.body
    responses.replace(responses.POST, url, json={"ok": False}, status=400)
    assert tg.notify(Alert("x", "handoff")) is False
    responses.replace(responses.POST, url, body=requests.ConnectionError("down"))
    assert tg.notify(Alert("x", "handoff")) is False


def test_build_notifier_needs_both_settings(settings):
    assert not nt.build_notifier(settings).enabled
    assert not nt.build_notifier(settings.model_copy(update={"telegram_bot_token": "t"})).enabled
    tg = nt.build_notifier(settings.model_copy(update={"telegram_bot_token": "t", "telegram_chat_id": "1"}))
    assert tg.enabled and tg.name == "telegram"


# -- end to end ----------------------------------------------------------------------------------------------------
def test_handoff_says_reported_only_when_it_was(bot):
    orch = bot.services.orchestrator
    assert "đã báo" not in bot.say("gặp nhân viên")[0]  # no notifier configured
    bot.say("bật bot")
    orch.notifier = FakeNotifier(ok=True)
    (reply,) = bot.say("gặp nhân viên")
    assert "đã báo" in reply and "bật bot" not in reply
    assert orch.notifier.alerts[-1].intent == "handoff" and orch.notifier.alerts[-1].customer != CUSTOMER
    bot.say("bật bot")
    orch.notifier = FakeNotifier(ok=False)
    assert "đã báo" not in bot.say("gặp nhân viên")[0]
    bot.say("bật bot")
    orch.notifier, orch.in_hours = FakeNotifier(ok=True), lambda: False
    (reply,) = bot.say("gặp nhân viên")
    assert "8h sáng" in reply and "đã báo" not in reply


def _expire_pause(bot):
    bot.services.store._upsert(CUSTOMER, "paused_until = ?", (time.time() - 1,))


def test_unanswered_handoff_resumes_with_a_note(bot):
    bot.say("gặp nhân viên")
    assert bot.say("vali 24 inch") == []  # paused
    _expire_pause(bot)
    (reply,) = bot.say("vali 24 inch")
    assert reply.startswith("Dạ nhân viên chưa kịp phản hồi, em hỗ trợ anh/chị trước nha.\n")
    assert bot.services.store.get_sender(CUSTOMER).paused_until is None
    (again,) = bot.say("vali 28 inch")
    assert "chưa kịp phản hồi" not in again


def test_answered_handoff_resumes_quietly(bot):
    bot.say("gặp nhân viên")
    bot.send(echo_event("Dạ em là nhân viên, em hỗ trợ ạ"))
    _expire_pause(bot)
    (reply,) = bot.say("vali 24 inch")
    assert "chưa kịp phản hồi" not in reply


def test_order_alerts_staff_once_and_says_so(bot):
    orch = bot.services.orchestrator
    orch.notifier = FakeNotifier(ok=True)
    (reply,) = bot.say("mình muốn đặt hàng vali 24 inch")
    assert [a.intent for a in orch.notifier.alerts] == ["order"]
    assert reply.endswith("Em đã báo nhân viên, nhân viên sẽ nhắn anh/chị sớm nha.")
    assert 'nhắn "gặp nhân viên"' not in reply.split("\n")[-2]
    bot.say("mình muốn đặt hàng vali 24 inch")
    assert len(orch.notifier.alerts) == 1  # not again within notify_repeat_hours


def test_wholesale_alerts_staff(bot):
    orch = bot.services.orchestrator
    orch.notifier = FakeNotifier(ok=True)
    bot.say("shop có bán sỉ không, mình lấy 50 cái")
    assert [a.intent for a in orch.notifier.alerts] == ["wholesale"]


def test_no_notifier_no_alert_claims(bot):
    (reply,) = bot.say("mình muốn đặt hàng vali 24 inch")
    assert "đã báo" not in reply
