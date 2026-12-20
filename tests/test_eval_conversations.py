"""P1-8: helpers of scripts/eval_conversations.py (no model calls)."""
import pytest

from scripts import eval_conversations as ev


@pytest.mark.parametrize("spec,n,ok", [(0, 0, True), (0, 1, False), ("1-2", 2, True), ("1-2", 3, False),
                                       (">=1", 0, False), ("<=1", 1, True), (None, 5, True)])
def test_product_count_expectations(spec, n, ok):
    assert ev._count_ok(spec, n) is ok


def _conv(*turns):
    return ev.Conversation("x", "", [ev.Turn(say, reply, expect) for say, reply, expect in turns])


def test_rules():
    conv = _conv(("chào shop", "Dạ em chào anh/chị ạ, em là V-Cute.", {"allow_intro": True}),
                 ("vali 20 inch", "Dạ em chào anh/chị! Mẫu HP_123 nha. Anh/chị cần size nào ạ?", {"products": 1}),
                 ("balo", "Dạ shop chưa có màu hồng ạ. Anh/chị cần size nào ạ?", {}),
                 ("gặp nhân viên", "Dạ em đã báo nhân viên rồi ạ.", {"must": ["sẽ đọc tin"]}),
                 ("alo", None, {"silent": True}))
    ev.check(conv)
    t = conv.turns
    assert t[0].failures == []
    assert {"rule:regreet", "rule:internal_id", "products 0 (expected 1)"} <= set(t[1].failures)
    assert {"rule:stale_colour", "rule:repeat_closing"} <= set(t[2].failures)
    assert {"rule:false_report", "missing /sẽ đọc tin/"} <= set(t[3].failures)
    assert t[4].failures == []


def test_plan_product_rule():
    conv = _conv(("cảm ơn", "Dạ\n• Vali A: 2kg", {}))
    conv.turns[0].plan_products, conv.turns[0].plan_max = "none", 0
    ev.check(conv)
    assert "rule:plan_products" in conv.turns[0].failures


def test_phase_f_parsing(tmp_path):
    path = tmp_path / "t.md"
    path.write_text("# x\n\n## Người nhắn 1 (PSID …1): 3 tin\n_Trạng thái: bot bật_\n\n**Khách** · 19/12 21:43:55  \n"
                    "Xin chào  \ntôi muốn mua vali\n\n**Bot** · 19/12 21:43:56  \nDạ chào\n\n"
                    "**Khách** · 19/12 21:44:30  \nBạn là ai\n\n## Người nhắn 2 (PSID …2): 1 tin\n\n"
                    "**Khách** · 19/12 22:00:00  \nship mấy ngày\n", encoding="utf-8")
    convs = ev.phase_f_turns(path)
    assert convs == [("phase_f_1", [{"say": "Xin chào\ntôi muốn mua vali"}, {"say": "Bạn là ai"}]),
                     ("phase_f_2", [{"say": "ship mấy ngày"}])]


def test_judge_parsing():
    assert ev._parse_judge('```json\n{"answered": 2, "products": null, "asking": 1, "tone": 2, "issue": ""}\n```') == {
        "answered": 2, "products": None, "asking": 1, "tone": 2, "issue": ""}
    assert ev._parse_judge('{"answered": 5, "asking": 1, "tone": 2}')["answered"] is None
    assert ev._parse_judge("không phải json") is None
