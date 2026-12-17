from app.channels.messenger.formatter import ResponseFormatter

fmt = ResponseFormatter().format


def test_markdown_removed_and_bullets():
    raw = (
        "### Gợi ý cho bạn\n\n"
        "Dạ shop gợi ý **Vali nhựa Hùng Phát 2103** nha:\n"
        "- Giá: *1.190.000đ*\n"
        "* Khóa TSA\n\n\n\n"
        "Xem thêm [tại đây](https://hungphat.example/a) 😊"
    )
    out = fmt(raw)
    assert "**" not in out and "###" not in out and "*1" not in out
    assert "Dạ shop gợi ý Vali nhựa Hùng Phát 2103 nha:" in out
    assert "• Giá: 1.190.000đ" in out and "• Khóa TSA" in out
    assert "tại đây: https://hungphat.example/a 😊" in out
    assert "\n\n\n" not in out


def test_keeps_paragraphs_and_meaning():
    raw = "Dạ không có khóa TSA ạ.\n\nBạn cần thêm gì không?"
    assert fmt(raw) == raw  # no word swaps, newlines kept


def test_think_block_and_empty():
    assert fmt("<think>x</think>\nChào bạn") == "Chào bạn"
    assert fmt("   ") == ResponseFormatter().fallback


def test_numbered_lists_kept():
    assert fmt("1. Vali A\n2. Vali B") == "1. Vali A\n2. Vali B"
