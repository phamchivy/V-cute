import pytest

from app.core.commands import Command, normalize, parse_admin_command, parse_command


@pytest.mark.parametrize("text", [
    "gặp nhân viên", "Gặp Nhân Viên", "GAP NHAN VIEN", "gap nhan vien!!!", "Cho mình gặp nhân viên với ạ",
    "shop ơi cho em gặp   nhân viên", "mình muốn nói chuyện với nhân viên", "gặp người thật đi",
])
def test_handoff(text):
    assert parse_command(text) == Command.HANDOFF


@pytest.mark.parametrize("text", ["dừng bot", "Dừng Bot", "dung bot", "tắt bot giúp mình", "TAT BOT"])
def test_bot_off(text):
    assert parse_command(text) == Command.BOT_OFF


@pytest.mark.parametrize("text", ["bật bot", "Bật bot lên", "bat bot", "BẬT BOT!", "mở bot"])
def test_bot_on(text):
    assert parse_command(text) == Command.BOT_ON


@pytest.mark.parametrize("text", [
    "vali 20 inch giá bao nhiêu", "nhân viên giao hàng mấy giờ tới?", "balo bột màu", "", "bot là gì vậy",
])
def test_not_commands(text):
    assert parse_command(text) is None


def test_payload_commands():
    assert parse_command("Gặp nhân viên", payload="HANDOFF") == Command.HANDOFF
    assert parse_command("", payload="BOT_ON") == Command.BOT_ON
    assert parse_command("Vali 20 inch", payload="VALI_20") is None


@pytest.mark.parametrize("text,expected", [
    ("#bot on", Command.ADMIN_BOT_ON), ("#BOT ON", Command.ADMIN_BOT_ON), ("  #bot on nhé", Command.ADMIN_BOT_ON),
    ("bot on", None), ("Dạ em chào chị", None), ("", None),
])
def test_admin(text, expected):
    assert parse_admin_command(text) == expected


def test_normalize():
    assert normalize("  Gặp   NHÂN viên!! ") == "gap nhan vien"
