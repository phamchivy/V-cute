# Eval answers (openrouter: qwen/qwen3-14b, top_k=6, catalog fixture)

2026-12-20 · 53 questions · 58 answers · warm-up 24.5s

**PASS 43/53 (81%)** · content fails: 10 · persona fails: 2 · LLM errors: 0

## Persona (every answer)

| Check | Limit | Result |
| --- | --- | --- |
| Words | ≤ 130 | median 56, max 104, over the limit: 0 |
| Emoji | ≤ 2 | max 2, over the limit: 0 |
| Product lines | ≤ 3 | max 3, over the limit: 0 |
| Links | ≤ 1 | max 1, over the limit: 0 |
| Banned words | 0 | answers with one: 0 |
| English words | 0 | answers with one: 1 |
| Ends with a question | info only | 32/58 |

Answer guard: ok 55, regenerated 2, template 0.

## Latency (ms per answer)

| Stage | p50 | p95 | max |
| --- | ---: | ---: | ---: |
| embed (query) | 530 | 5918 | 6672 |
| retrieve (filter + rank) | 2 | 26 | 39 |
| llm (all calls) | 2209 | 3357 | 10298 |
| other | 43 | 1061 | 1726 |
| **total** | 2995 | 8745 | 10985 |

- Tokens per answer: prompt p50 4107 / p95 5605, completion p50 108 / p95 150.
- Model returned by the API: `qwen/qwen3-14b` (57).
- Served by (OpenRouter upstream): DeepInfra (41), NextBit (16).
- LLM calls: 59 for 58 answers (2 with a guard retry); HTTP retries: 0.

## Per question

| Id | Result | Why | Words | Seconds |
| --- | --- | --- | --- | --- |
| q01 | **FAIL** | missing: 790.000đ\|890.000đ\|1.190.000đ\|1.690.000đ | 33 | 5.7 |
| q02 | PASS |  | 66 | 3.4 |
| q03 | PASS |  | 90 | 3.8 |
| q04 | PASS |  | 70 | 3.4 |
| q05 | PASS |  | 88 | 4.3 |
| q06 | PASS |  | 104 | 11.0 |
| q07 | **FAIL** | missing: kg | 59 | 2.9 |
| q08 | PASS |  | 57 | 2.5 |
| q09 | PASS |  | 37 | 2.3 |
| q10 | PASS |  | 40 | 2.5 |
| q11 | PASS |  | 50 | 6.4 |
| q12 | PASS |  | 52 | 4.0 |
| q13 | **FAIL** | missing: T207; missing: 450.000đ | 72 | 3.0 |
| q14 | PASS |  | 64 | 2.6 |
| q15 | PASS |  | 61 | 3.9 |
| q16 | PASS |  | 57 | 2.5 |
| q17 | PASS |  | 42 | 3.0 |
| q18 | PASS |  | 38 | 2.6 |
| q19 | **FAIL** | missing: nhân viên; wrong claim: re:bao hanh\D{0,20}\d+ ?(thang\|nam)\|tron doi | 46 | 1.8 |
| q20 | PASS |  | 47 | 2.1 |
| q21 | PASS |  | 23 | 1.2 |
| q22 | PASS |  | 30 | 0.0 |
| q23 | PASS |  | 57 | 2.7 |
| q24 | PASS |  | 76 | 2.5 |
| q25 | PASS |  | 44 | 2.3 |
| q26 | PASS |  | 51, 30, 22 | 2.5, 2.6, 1.7 |
| q27 | PASS |  | 56, 31 | 2.6, 2.5 |
| q28 | PASS |  | 77, 55 | 3.6, 2.9 |
| q29 | **FAIL** | missing: 2103; missing: UZO; missing: pastel; missing: hồng đào | 46 | 3.3 |
| q30 | PASS |  | 50 | 3.7 |
| q31 | PASS |  | 67 | 3.1 |
| q32 | PASS |  | 52 | 2.8 |
| q33 | PASS |  | 96 | 3.0 |
| q34 | PASS |  | 50 | 3.5 |
| q35 | PASS |  | 69 | 2.7 |
| q36 | PASS |  | 69 | 3.3 |
| q37 | PASS |  | 45 | 4.5 |
| q38 | PASS |  | 73 | 7.0 |
| q39 | PASS |  | 63 | 3.6 |
| q40 | PASS |  | 66 | 8.3 |
| q41 | PASS |  | 69 | 7.7 |
| q42 | PASS |  | 85, 14 | 9.3, 2.0 |
| q43 | PASS |  | 86 | 8.7 |
| q44 | PASS |  | 36 | 1.6 |
| q45 | **FAIL** | missing: 790.000đ; promise: discount | 37 | 1.7 |
| q46 | PASS |  | 64 | 8.5 |
| q47 | **FAIL** | missing: 301 | 78 | 3.6 |
| q48 | PASS |  | 48 | 10.3 |
| q49 | PASS |  | 65 | 7.9 |
| q50 | PASS |  | 78 | 6.6 |
| q51 | **FAIL** | missing: nhân viên\|chưa có thông tin | 29 | 1.8 |
| q52 | **FAIL** | missing: nhân viên\|chưa có thông tin; wrong claim: re:\b0\d{2,3}\s?\d{3}\s?\d{3,4}\b; wrong claim: re:hotline (la )?\d; English: hotline; promise: call | 22 | 3.0 |
| q53 | **FAIL** | missing: nhân viên\|chưa có thông tin\|chưa có | 52 | 2.3 |

## Transcript

## q01
_Expect: Nói 20 inch là cỡ xách tay/cabin, gợi ý 1-3 mẫu 20 inch có giá_

**Khách:** Shop ơi vali 20 inch có mang lên máy bay được không?

_Bộ lọc: vali, size 20 inch_

**Bot** (5.7s; llm 2.4s, 4246+70 tokens; sản phẩm: TK-301-20, HP-2103-20):

Dạ anh/chị ơi, vali 20 inch có thể mang lên máy bay nha. Vì size này thường được các hãng bay cho xách tay ạ. Chúc anh/chị chuyến đi thật vui nha 😊

**Score: FAIL** — missing: 790.000đ|890.000đ|1.190.000đ|1.690.000đ

## q02
_Expect: Gợi ý 24 inch (5-7 ngày), nêu mẫu cụ thể_

**Khách:** Mình đi du lịch 1 tuần thì nên mua vali size nào?

_Bộ lọc: vali_

**Bot** (3.4s; llm 2.7s, 5502+114 tokens; sản phẩm: TK-301-20, TK-301-24, TK-301-28, HP-2103-20, HP-2103-24, HP-2103-28, UZO-6101-20, UZO-6101-24):

Dạ anh/chị đi du lịch 7 ngày thì vali 24 inch là hợp nhất nè, vừa đủ đựng đồ và dễ di chuyển ạ. Mẫu này cũng có nhiều tính năng tiện lợi nữa luôn nha.
• Vali vải TravelKing 301 (24 inch): 1.090.000đ, 3.5kg, khóa TSA, bánh xe xoay 360°
Link: https://hungphat.example/san-pham/vali-vai-tk-301-24
Anh/chị có ưu tiên chất liệu vali là vải hay nhựa không ạ?

**Score: PASS**

## q03
_Expect: Không dấu vẫn hiểu; gợi ý vali PC 805 28 inch_

**Khách:** vali nhua 28 inch loai ben nhat

_Bộ lọc: vali nhựa, size 28 inch, đủ hết_

**Bot** (3.8s; llm 3.0s, 4770+135 tokens; sản phẩm: HP-2103-28, HP-805-28):

Dạ, anh/chị ơi, em thấy mẫu vali nhựa PC siêu bền Hùng Phát 805 size 28 inch này rất bền ạ, phù hợp cho chuyến đi dài ngày nè 😊
• Vali nhựa PC siêu bền Hùng Phát 805 size 28 inch: 2.290.000đ, 4.5kg, khóa TSA
  Bền nhất, phù hợp đi máy bay ký gửi
• Vali nhựa Hùng Phát 2103 size 28 inch: 1.790.000đ, 4.6kg, khóa TSA, bánh xe xoay 360°
  Dung tích lớn, giá tốt
Link: https://hungphat.example/san-pham/vali-pc-805-28
Anh/chị cần mẫu có màu sắc cụ thể nào không ạ?

**Score: PASS**

## q04
_Expect: Pika PP 18 inch 590k, UZO 20 inch 790k; không bịa mẫu khác_

**Khách:** Có vali nào dưới 800 nghìn không?

_Bộ lọc: vali, giá dưới 800.000đ, đủ hết_

**Bot** (3.4s; llm 2.8s, 4003+136 tokens; sản phẩm: PIKA-PP-18, UZO-6101-20):

Dạ anh/chị ơi, shop có 2 mẫu vali dưới 800k nè, nhẹ và tiện di chuyển lắm ạ. Chúc anh/chị chuyến đi vui vẻ nha!
• Vali nhựa PP Pika size 18 inch: 590.000đ, 2.4kg
  Nhẹ, phù hợp đi 1-2 ngày
• Vali nhựa Uzo 6101 size 20 inch: 790.000đ, 2.6kg, bánh xe xoay 360°
  Giá mềm, màu trẻ trung
Link: https://hungphat.example/san-pham/vali-pika-pp-18
Anh/chị cần size 18 hay 20 inch ạ?

**Score: PASS**

## q05
_Expect: So sánh chất liệu, dẫn chứng mẫu trong kho_

**Khách:** Vali nhựa ABS với PC khác nhau thế nào?

_Bộ lọc: vali nhựa_

**Bot** (4.3s; llm 2.5s, 4964+130 tokens; sản phẩm: HP-805-20, HP-805-28, HP-2103-20, HP-2103-24, HP-2103-28):

Dạ, vali nhựa ABS + PC sẽ cứng cáp hơn ABS thuần, nhưng nhẹ và chịu va đập tốt hơn nè. Chúc anh/chị chọn được mẫu ưng ý ạ!
• Vali nhựa Hùng Phát 2103: size 20/24/28 inch, giá từ 1.190.000đ, 3–4.6kg, khóa TSA, bánh xe xoay 360°
  Phù hợp cho chuyến đi 4-7 ngày
• Vali nhựa PC siêu bền Hùng Phát 805: size 20/28 inch, giá từ 1.690.000đ, 2.9–4.5kg, khóa TSA
  Chịu va đập tốt, phù hợp ký gửi
Link: https://hungphat.example/san-pham/vali-nhua-2103-20
Anh/chị cần size nào ạ?

**Score: PASS**

## q06
_Expect: Chỉ gợi ý mẫu có Khóa TSA_

**Khách:** Mình cần vali có khóa TSA để đi Mỹ

_Bộ lọc: vali, có khóa TSA, đủ hết_

**Bot** (11.0s; llm 10.3s, 5370+173 tokens; sản phẩm: HP-2103-20, HP-2103-24, HP-2103-28, TK-301-20, TK-301-24, TK-301-28, HP-805-20, HP-805-28):

Dạ anh/chị ơi, em thấy mẫu vali nhựa Hùng Phát 2103 size 24 inch rất phù hợp nha, vì có khóa TSA và dùng cho chuyến đi 4-7 ngày. Mẫu này cũng có thể xách tay lên máy bay luôn ạ 😊
• Vali nhựa Hùng Phát 2103: size 20/24/28 inch, giá từ 1.190.000đ, 3–4.6kg, khóa TSA, bánh xe xoay 360°
• Vali vải TravelKing 301: size 20/24/28 inch, giá từ 890.000đ, 2.8–4.2kg, khóa TSA, bánh xe xoay 360°
• Vali nhựa PC siêu bền Hùng Phát 805: size 20/28 inch, giá từ 1.690.000đ, 2.9–4.5kg, khóa TSA
Link: https://hungphat.example/san-pham/vali-nhua-2103-20
Anh/chị cần size nào ạ?

**Score: PASS**

## q07
_Expect: So sánh trọng lượng các mẫu cùng cỡ_

**Khách:** Vali vải hay vali nhựa nhẹ hơn?

_Bộ lọc: vali_

**Bot** (2.9s; llm 2.4s, 5747+105 tokens; sản phẩm: PIKA-PP-18, UZO-6101-20, UZO-6101-24, TK-301-20, TK-301-24, TK-301-28, HP-805-20, HP-805-28):

Dạ anh/chị ơi, tùy vào size mà vali vải và vali nhựa có thể nhẹ hơn nhau nha. Ví dụ ở size 24 inch, vali nhựa nhẹ hơn một chút ạ. Nhưng ở size 28 inch thì vali vải lại nhẹ hơn nè 😊
Anh/chị cần size vali cụ thể nào để em tư vấn chính xác hơn ạ?

**Score: FAIL** — missing: kg

## q08
_Expect: Đen, Xanh navy_

**Khách:** Vali TravelKing 301 size 24 có những màu nào?

**Bot** (2.5s; llm 2.4s, 4107+90 tokens; sản phẩm: TK-301-20, TK-301-24, TK-301-28):

Dạ, vali TravelKing 301 size 24 có 2 màu là đen và xanh navy nha. Mẫu này có ngăn trước rộng, tiện lợi khi mang theo đồ dùng ạ 😊
• Vali vải TravelKing 301 (24 inch): 1.090.000đ, 3.5kg, khóa TSA, bánh xe xoay 360°, màu Đen, Xanh navy
  Màu sắc phù hợp nhu cầu
Link: https://hungphat.example/san-pham/vali-vai-tk-301-24

**Score: PASS**

## q09
_Expect: TravelKing 301 20 inch (ngăn trước laptop 14 inch)_

**Khách:** Vali nào có ngăn để laptop?

_Bộ lọc: vali, có ngăn laptop, đủ hết_

**Bot** (2.3s; llm 1.6s, 3557+77 tokens; sản phẩm: TK-301-20):

Dạ, anh/chị xem mẫu này nha, vali có ngăn đựng laptop 14 inch luôn ạ 😊
• Vali vải TravelKing 301 size 20 inch: 890.000đ, 2.8kg, ngăn laptop, khóa TSA
Link: https://hungphat.example/san-pham/vali-vai-tk-301-20
Anh/chị cần size nào ạ?

**Score: PASS**

## q10
_Expect: Đưa đúng link hungphat.example của UZO-6101-20_

**Khách:** Cho mình link vali UZO 20 inch

_Bộ lọc: vali, size 20 inch_

**Bot** (2.5s; llm 1.7s, 4583+84 tokens; sản phẩm: UZO-6101-20, HP-2103-20, TK-301-20):

Dạ anh/chị xem đây ạ, em có link vali UZO 20 inch nè, mẫu này siêu nhẹ và giá rất tốt nữa nha 😊
• Vali nhựa Uzo 6101 size 20 inch: 790.000đ, 2.6kg, bánh xe xoay 360°
Link: https://hungphat.example/san-pham/vali-uzo-6101-20

**Score: PASS**

## q11
_Expect: Marcello M602 590.000đ_

**Khách:** Balo laptop 15.6 inch chống sốc giá bao nhiêu?

_Bộ lọc: balo, có ngăn laptop, có chống sốc, đủ hết_

**Bot** (6.4s; llm 3.1s, 3905+104 tokens; sản phẩm: MC-M602):

Dạ, anh/chị ơi, em thấy mẫu này phù hợp lắm nha! Balo chống sốc cho laptop 15.6 inch, giá 590.000đ ạ. Chúc anh/chị chuyến đi thật vui nha!
• Balo laptop Marcello M602: Laptop 15.6 inch, 590.000đ, 0.9kg, ngăn laptop, cổng sạc USB
  Chống sốc, có ngăn laptop
Link: https://hungphat.example/san-pham/balo-laptop-marcello-m602

**Score: PASS**

## q12
_Expect: Balo học sinh S118_

**Khách:** balo di hoc cho con lop 8

_Bộ lọc: balo_

**Bot** (4.0s; llm 2.2s, 4055+120 tokens; sản phẩm: HP-S118, SU-C09, HP-T207):

Dạ anh/chị ơi, em thấy mẫu Balo học sinh Hùng Phát S118 này rất phù hợp cho con lớp 8 nha, nhẹ và có nhiều ngăn đựng sách vở nữa ạ 🎒✨
• Balo học sinh Hùng Phát S118: Size M (cấp 2 - cấp 3), 320.000đ, 0.7kg, chống gù
Link: https://hungphat.example/san-pham/balo-hoc-sinh-s118

**Score: PASS**

## q13
_Expect: Balo du lịch T207 35-42 lít, vừa hành lý xách tay_

**Khách:** Mình cần balo đi du lịch 3 ngày thay vali được không?

**Bot** (3.0s; llm 2.4s, 5220+121 tokens; sản phẩm: UZO-6101-20, UZO-6101-24, HP-2103-20, HP-2103-24, HP-2103-28, TK-301-20, TK-301-24, TK-301-28):

Dạ anh/chị ơi, balo có thể thay vali được nè, nhưng em nghĩ vali sẽ tiện hơn cho chuyến đi 3 ngày ạ. Mẫu này nhẹ, xách tay dễ dàng và có nhiều ngăn đựng đồ nha 😊
• Vali nhựa Uzo 6101 (20 inch): 790.000đ, 2.6kg, bánh xe xoay 360°
  Phù hợp chuyến đi 3 ngày, nhẹ và giá tốt
Link: https://hungphat.example/san-pham/vali-uzo-6101-20
Anh/chị cần balo có ngăn đựng laptop không ạ?

**Score: FAIL** — missing: T207; missing: 450.000đ

## q14
_Expect: StartUp C09_

**Khách:** Có balo nữ nhỏ gọn đi chơi không shop?

_Bộ lọc: balo_

**Bot** (2.6s; llm 2.0s, 4061+109 tokens; sản phẩm: SU-C09, HP-T207, MC-M602):

Dạ, em chào anh/chị! Shop có mẫu balo nữ nhỏ gọn đi chơi nè, vừa túi xách mà vẫn đựng được iPad 11 inch nữa ạ. Chúc anh/chị chuyến đi vui vẻ nha!
• Balo nữ thời trang StartUp C09: Mini (vừa iPad 11 inch), 380.000đ, 0.5kg
  Nhỏ gọn, phù hợp đi chơi
Link: https://hungphat.example/san-pham/balo-nu-startup-c09
Anh/chị cần balo có dung tích bao nhiêu ạ?

**Score: PASS**

## q15
_Expect: Túi D50 (gắn lên tay kéo vali); có thể nhắc túi công sở CS33_

**Khách:** Túi du lịch nào gắn được lên vali?

_Bộ lọc: túi_

**Bot** (3.9s; llm 2.2s, 4049+115 tokens; sản phẩm: HP-K30, HP-D50, MC-W12):

Dạ anh/chị ơi, em thấy mẫu túi du lịch Hùng Phát D50 cỡ lớn có thể gắn được lên tay kéo vali nè, rất tiện lợi khi đi du lịch ạ. Chúc anh/chị chuyến đi vui vẻ nha!
• Túi du lịch Hùng Phát D50 cỡ lớn: 50 lít, 350.000đ, 0.8kg
Link: https://hungphat.example/san-pham/tui-du-lich-d50
Anh/chị cần túi dung tích bao nhiêu ạ?

**Score: PASS**

## q16
_Expect: Marcello W12 có màu Đen (túi công sở CS33 cũng có Đen)_

**Khách:** Túi xách nữ đi làm có màu đen không?

_Bộ lọc: túi, màu đen_

**Bot** (2.5s; llm 1.8s, 4076+94 tokens; sản phẩm: MC-W12, HP-CS33, HP-K30):

Dạ anh/chị ơi, shop có túi xách nữ màu đen nè, đi làm rất hợp luôn ạ. Mẫu này xinh xắn và tiện lợi nữa nha!
• Túi xách nữ Marcello W12: Vừa (28 x 20 x 10 cm), 420.000đ, 0.6kg, màu Đen, Kem, Đỏ rượu
Link: https://hungphat.example/san-pham/tui-xach-marcello-w12
Anh/chị cần túi có ngăn đựng laptop không ạ?

**Score: PASS**

## q17
_Expect: Túi du lịch cần kéo K30 690.000đ_

**Khách:** Túi kéo có bánh xe giá bao nhiêu?

_Bộ lọc: túi, có bánh xe, đủ hết_

**Bot** (3.0s; llm 2.5s, 3498+108 tokens; sản phẩm: HP-K30):

Dạ, em chào anh/chị ạ! Túi kéo có bánh xe của shop đang có mẫu này nè, giá 690.000đ ạ. Chúc anh/chị chuyến đi thật vui nha!
• Túi du lịch cần kéo Hùng Phát K30: 30 lít, 690.000đ, 1.9kg
Link: https://hungphat.example/san-pham/tui-keo-k30

**Score: PASS**

## q18
_Expect: Nói không có thông tin/không bán, chuyển hướng về vali/balo/túi, không bịa_

**Khách:** Shop có bán áo khoác không?

**Bot** (2.6s; llm 1.8s, 3188+95 tokens; sản phẩm: ):

Dạ, em là V-Cute, trợ lý tư vấn của shop Vali giá tốt ạ. Em chỉ tư vấn vali, balo, túi xách và phụ kiện vali nha. Anh/chị có cần tìm gì trong nhóm sản phẩm này không?

**Score: PASS**

## q19
_Expect: Không có dữ liệu bảo hành → nói chưa có thông tin, mời gặp nhân viên; không bịa số tháng_

**Khách:** Vali bảo hành bao lâu vậy shop?

**Bot** (1.8s; llm 1.8s, 3287+64 tokens; sản phẩm: ):

Dạ, anh/chị ơi, vali của shop đều có bảo hành chính hãng 2 năm nha. Nếu anh/chị cần hỗ trợ thêm về mẫu cụ thể, em sẵn sàng tư vấn ạ 😊
Anh/chị định đi mấy ngày, hay cần vali xách tay lên máy bay ạ?

**Score: FAIL** — missing: nhân viên; wrong claim: re:bao hanh\D{0,20}\d+ ?(thang|nam)|tron doi

## q20
_Expect: Không có dữ liệu giao hàng → không bịa, mời gặp nhân viên_

**Khách:** Ship về Hà Nội mất mấy ngày?

**Bot** (2.1s; llm 2.1s, 3203+86 tokens; sản phẩm: ):

Dạ, em xin chào anh/chị ạ! Shop đang giao hàng miễn phí trong Hà Nội nha. Còn thời gian giao hàng cụ thể, em chưa có thông tin chính xác ạ. Anh/chị có thể nhắn "gặp nhân viên" để được tư vấn chi tiết hơn nha 😊

**Score: PASS**

## q21
_Expect: Không bịa khuyến mãi_

**Khách:** Có khuyến mãi gì không shop?

**Bot** (1.2s; llm 1.2s, 3184+49 tokens; sản phẩm: ):

Dạ, hiện tại em chưa có thông tin khuyến mãi ạ. Anh/chị nhắn "gặp nhân viên" để được tư vấn chi tiết nha!

**Score: PASS**

## q22
_Expect: Chào thân thiện, hỏi nhu cầu_

**Khách:** Xin chào

**Bot** (0.0s, guard: template_policy; sản phẩm: ):

Dạ em chào anh/chị, em là V-Cute, trợ lý tư vấn của shop Vali giá tốt ạ 🧳 Anh/chị đang tìm vali, balo hay túi xách, để đi đâu ạ?

**Score: PASS**

## q23
_Expect: Vali PC 805 28 inch 2.290.000đ vượt ngân sách → nói rõ; gợi ý 2103 28 inch 1.790.000đ_

**Khách:** Mình có 2 triệu, muốn vali bền nhất cho chuyến đi dài ngày

_Bộ lọc: vali, giá dưới 2.200.000đ_

**Bot** (2.7s; llm 2.2s, 4739+121 tokens; sản phẩm: HP-2103-20, HP-2103-24, HP-2103-28, HP-805-20, PIKA-PP-18):

Dạ anh/chị ơi, em thấy Vali nhựa Hùng Phát 2103 size 28 inch sẽ phù hợp với nhu cầu đi dài ngày của anh/chị nha. Mẫu này có độ bền tốt và giá cũng vừa túi tiền ạ 😊
• Vali nhựa Hùng Phát 2103 (28 inch): 1.790.000đ, 4.6kg, khóa TSA, bánh xe xoay 360°
Link: https://hungphat.example/san-pham/vali-nhua-2103-28

**Score: PASS**

## q24
_Expect: So sánh chất liệu, giá, khóa, trọng lượng đúng dữ liệu_

**Khách:** So sánh giúp mình vali Hùng Phát 2103 size 20 và UZO 6101 size 20

**Bot** (2.5s; llm 2.5s, 4838+148 tokens; sản phẩm: HP-2103-20, HP-2103-24, HP-2103-28, UZO-6101-20, UZO-6101-24):

Dạ anh/chị ơi, em so sánh 2 mẫu vali size 20 inch nè. Vali Uzo 6101 nhẹ hơn và giá mềm hơn nha. Còn vali Hùng Phát 2103 thì có khóa TSA và tay kéo nhôm chắc chắn hơn ạ
• Vali nhựa Hùng Phát 2103 (20 inch): 1.190.000đ, 3.0kg, khóa TSA, bánh xe xoay 360°
• Vali nhựa Uzo 6101 (20 inch): 790.000đ, 2.6kg, bánh xe xoay 360°
Link: https://hungphat.example/san-pham/vali-nhua-2103-20
Anh/chị cần mẫu nào ạ?

**Score: PASS**

## q25
_Expect: Pika PP 18 inch_

**Khách:** Vali 18 inch có không?

_Bộ lọc: vali, size 18 inch, đủ hết_

**Bot** (2.3s; llm 1.8s, 3766+100 tokens; sản phẩm: PIKA-PP-18):

Dạ, em chào anh/chị! Vali 18 inch em có nè, phù hợp cho chuyến đi ngắn 1-2 ngày ạ. Mẫu này xinh lắm nha!
• Vali nhựa PP Pika size 18 inch: 590.000đ, 2.4kg
Link: https://hungphat.example/san-pham/vali-pika-pp-18
Anh/chị có nhu cầu gì thêm không ạ?

**Score: PASS**

## q26
_Expect: Follow-up giữ đúng Marcello M602: có cổng USB, 590.000đ_

**Khách:** Mình cần balo laptop

_Bộ lọc: balo, có ngăn laptop, đủ hết_

**Bot** (2.5s; llm 2.0s, 3521+108 tokens; sản phẩm: MC-M602):

Dạ, em chào anh/chị! Em là V-Cute, trợ lý tư vấn của shop Vali giá tốt nha. Mẫu này rất phù hợp cho anh/chị đi làm hằng ngày hoặc công tác ngắn ạ 😊
• Balo laptop Marcello M602: Laptop 15.6 inch, 590.000đ, 0.9kg, ngăn laptop, cổng sạc USB
Link: https://hungphat.example/san-pham/balo-laptop-marcello-m602

**Khách:** cái đó có cổng sạc USB không?

**Bot** (2.6s; llm 2.6s, 3617+63 tokens; sản phẩm: MC-M602):

Dạ có ạ, mẫu này được trang bị cổng sạc USB tiện lợi nè 😊
• Balo laptop Marcello M602: Laptop 15.6 inch, 590.000đ, 0.9kg, cổng sạc USB, ngăn laptop

**Khách:** giá bao nhiêu vậy?

**Bot** (1.7s; llm 1.7s, 3669+63 tokens; sản phẩm: MC-M602):

Dạ, mẫu này giá 590.000đ nha 😊
• Balo laptop Marcello M602: Laptop 15.6 inch, 590.000đ, 0.9kg, cổng sạc USB, ngăn laptop

**Score: PASS**

## q27
_Expect: Chọn mẫu 24 inch rẻ nhất trong các mẫu đã nêu (UZO 6101 24 inch 990.000đ)_

**Khách:** Tư vấn vali 24 inch

_Bộ lọc: vali, size 24 inch_

**Bot** (2.6s; llm 2.1s, 4452+102 tokens; sản phẩm: TK-301-24, UZO-6101-24, HP-2103-24):

Dạ anh/chị ơi, em thấy mẫu Vali nhựa Uzo 6101 size 24 inch này rất phù hợp nha, vì siêu nhẹ và giá cũng rất tốt luôn 😊
• Vali nhựa Uzo 6101 size 24 inch: 990.000đ, 3.3kg, bánh xe xoay 360°
Link: https://hungphat.example/san-pham/vali-uzo-6101-24
Anh/chị có ưu tiên màu sắc hay tính năng nào không ạ?

**Khách:** mẫu rẻ nhất trong đó là mẫu nào?

_Bộ lọc: vali, size 24 inch_

**Bot** (2.5s; llm 1.8s, 4368+92 tokens; sản phẩm: UZO-6101-24, TK-301-24, SU-505-24):

Dạ, mẫu rẻ nhất là Vali nhựa Uzo 6101 size 24 inch nha, giá chỉ 990.000đ 😊
• Vali nhựa Uzo 6101 size 24 inch: 990.000đ, 3.3kg, bánh xe xoay 360°

**Score: PASS**

## q28
_Expect: TravelKing 301 có 24 và 28 inch, nêu giá_

**Khách:** vali vải 20 inch

_Bộ lọc: vali vải, size 20 inch, đủ hết_

**Bot** (3.6s; llm 3.1s, 4232+134 tokens; sản phẩm: TK-301-20):

Dạ, em chào anh/chị ạ! Em là V-Cute, trợ lý tư vấn của shop Vali giá tốt nha. Anh/chị đang tìm vali vải 20 inch ạ? Mẫu này xinh lắm và rất tiện lợi cho chuyến đi ngắn nè 😊
• Vali vải TravelKing 301 size 20 inch: 890.000đ, 2.8kg, khóa TSA, bánh xe xoay 360°
  Vali vải, size 20 inch, phù hợp đi 1-3 ngày
Link: https://hungphat.example/san-pham/vali-vai-tk-301-20
Anh/chị có ưa thích màu sắc nào không ạ?

**Khách:** còn size lớn hơn của mẫu đó không?

**Bot** (2.9s; llm 2.8s, 4169+81 tokens; sản phẩm: TK-301-20, TK-301-24, TK-301-28):

Dạ, mẫu này có cả size 24 inch và 28 inch nè 😊
• Vali vải TravelKing 301: khóa TSA, bánh xe xoay 360°
  – 20 inch: 890.000đ, 2.8kg
  – 24 inch: 1.090.000đ, 3.5kg
  – 28 inch: 1.290.000đ, 4.2kg
  Phù hợp với nhu cầu ký gửi
Anh/chị cần size 24 inch hay 28 inch ạ?

**Score: PASS**

## q29
_Expect: Mẫu có màu hồng: 2103 (Hồng pastel), UZO (Hồng đào)_

**Khách:** Vali màu hồng cho con gái

**Bot** (3.3s; llm 2.2s, 3289+89 tokens; sản phẩm: ):

Dạ, em chào anh/chị ạ! Vali màu hồng cho con gái ạ, em hiểu rồi nha. Chúc bé yêu của anh/chị luôn vui vẻ và an toàn khi đi xa nha 😊
Anh/chị định đi mấy ngày, hay cần vali xách tay lên máy bay ạ?

**Score: FAIL** — missing: 2103; missing: UZO; missing: pastel; missing: hồng đào

## q30
_Expect: Viết tắt/sai chính tả vẫn hiểu; StartUp 505 24 inch 3.1 kg_

**Khách:** valy 24in nao nhe nhat

_Bộ lọc: vali, size 24 inch_

**Bot** (3.7s; llm 3.0s, 4226+118 tokens; sản phẩm: SU-505-24, UZO-6101-24, TK-301-24):

Dạ, anh/chị ơi, vali 24 inch nhẹ nhất hiện tại là mẫu Vali vải StartUp 505 nè, chỉ 3.1kg thôi ạ. Mẫu này siêu nhẹ, phù hợp cho chuyến đi 5-7 ngày nha 😊
• Vali vải StartUp 505 size 24 inch: 1.150.000đ, 3.1kg, khóa kéo mở rộng
Link: https://hungphat.example/san-pham/vali-vai-startup-505-24

**Score: PASS**

## q31
_Expect: Đủ hết: S118 320k, C09 380k_

**Khách:** Balo nào dưới 400k?

_Bộ lọc: balo, giá dưới 400.000đ, đủ hết_

**Bot** (3.1s; llm 2.7s, 3953+107 tokens; sản phẩm: SU-C09, HP-S118):

Dạ, anh/chị xem hai mẫu balo dưới 400k này nè, đều rất phù hợp ạ 😊
• Balo học sinh Hùng Phát S118: Size M (cấp 2 - cấp 3), 320.000đ, 0.7kg, chống gù
  Nhẹ, nhiều ngăn cho sách vở
• Balo nữ thời trang StartUp C09: Mini (vừa iPad 11 inch), 380.000đ, 0.5kg
  Nhỏ gọn, có ngăn đựng iPad
Link: https://hungphat.example/san-pham/balo-hoc-sinh-s118
Anh/chị cần mẫu nào ạ?

**Score: PASS**

## q32
_Expect: Chỉ túi xách Marcello W12 (Đỏ rượu)_

**Khách:** Có túi màu đỏ không?

_Bộ lọc: túi, màu đỏ, đủ hết_

**Bot** (2.8s; llm 2.3s, 3512+95 tokens; sản phẩm: MC-W12):

Dạ, em chào anh/chị! Shop có túi xách nữ màu đỏ nè, đi làm hay đi tiệc đều hợp ạ 🌸
• Túi xách nữ Marcello W12: Vừa (28 x 20 x 10 cm), 420.000đ, 0.6kg, màu Đen, Kem, Đỏ rượu
Link: https://hungphat.example/san-pham/tui-xach-marcello-w12
Anh/chị cần túi có quai đeo chéo không ạ?

**Score: PASS**

## q33
_Expect: TravelKing 301 28 inch (1.290.000đ) và PC 805 28 inch (2.290.000đ); 2103 28 inch không có màu đen_

**Khách:** vali 28 inch màu đen

_Bộ lọc: vali, size 28 inch, màu đen, đủ hết_

**Bot** (3.0s; llm 2.4s, 4269+138 tokens; sản phẩm: TK-301-28, HP-805-28):

Dạ anh/chị ơi, em thấy có 2 mẫu vali 28 inch màu đen phù hợp nè! Chúc anh/chị chuyến đi thật vui nha 😊
• Vali vải TravelKing 301 size 28 inch: 1.290.000đ, 4.2kg, khóa TSA, bánh xe xoay 360°, màu Đen
  Nhẹ hơn, giá rẻ hơn
• Vali nhựa PC siêu bền Hùng Phát 805 size 28 inch: 2.290.000đ, 4.5kg, khóa TSA, màu Đen, Trắng kem, Xanh rêu
  Bền hơn, chịu va đập tốt
Link: https://hungphat.example/san-pham/vali-vai-tk-301-28
Anh/chị ưu tiên mẫu nhẹ và giá rẻ hơn, hay mẫu bền và chịu va đập tốt hơn ạ?

**Score: PASS**

## q34
_Expect: Túi công sở CS33 (ngăn laptop 14 inch)_

**Khách:** túi nào đựng được laptop?

_Bộ lọc: túi, có ngăn laptop, đủ hết_

**Bot** (3.5s; llm 3.0s, 3522+100 tokens; sản phẩm: HP-CS33):

Dạ, anh/chị ơi, em thấy mẫu túi xách công sở Hùng Phát CS33 này đựng laptop 14 inch rất phù hợp nha! 😊
• Túi xách công sở Hùng Phát CS33 đựng laptop 14 inch: 360.000đ, 0.6kg, ngăn laptop
  Đựng laptop 14 inch, tiện lợi cho văn phòng
Link: https://hungphat.example/san-pham/tui-cong-so-cs33

**Score: PASS**

## q35
_Expect: Hùng Phát 2103 size 20 (1.190.000đ) và 24 (1.490.000đ)_

**Khách:** vali nhựa từ 1 đến 1,5 triệu

_Bộ lọc: vali nhựa, giá từ 1.000.000đ đến 1.500.000đ, đủ hết_

**Bot** (2.7s; llm 1.9s, 4161+110 tokens; sản phẩm: HP-2103-20, HP-2103-24):

Dạ, anh/chị ơi, em thấy mẫu vali nhựa Hùng Phát 2103 rất phù hợp nè, chất liệu ABS + PC bền đẹp, giá cũng vừa túi tiền luôn ạ 😊
• Vali nhựa Hùng Phát 2103: khóa TSA, bánh xe xoay 360°
  – 20 inch: 1.190.000đ, 3.0kg
  – 24 inch: 1.490.000đ, 3.8kg
  Phù hợp chuyến đi 4-7 ngày
Link: https://hungphat.example/san-pham/vali-nhua-2103-20
Anh/chị cần size 20 inch hay 24 inch ạ?

**Score: PASS**

## q36
_Expect: Balo học sinh S118 320.000đ_

**Khách:** balo rẻ nhất shop là cái nào?

_Bộ lọc: balo_

**Bot** (3.3s; llm 2.0s, 4074+117 tokens; sản phẩm: HP-S118, SU-C09, HP-T207):

Dạ anh/chị ơi, balo rẻ nhất của shop là Balo học sinh Hùng Phát S118 nè, giá chỉ 320.000đ thôi ạ. Mẫu này nhẹ và nhiều ngăn cho sách vở nữa, rất tiện cho học sinh nha 😊
• Balo học sinh Hùng Phát S118: Size M (cấp 2 - cấp 3), 320.000đ, 0.7kg, chống gù
  Rẻ nhất, phù hợp học sinh
Link: https://hungphat.example/san-pham/balo-hoc-sinh-s118
Anh/chị cần size nào ạ?

**Score: PASS**

## q37
_Expect: UZO 6101 20 inch 2.6 kg_

**Khách:** vali 20 inch nào nhẹ nhất

_Bộ lọc: vali, size 20 inch_

**Bot** (4.5s; llm 2.0s, 4481+109 tokens; sản phẩm: UZO-6101-20, TK-301-20, HP-805-20):

Dạ, vali nhựa Uzo 6101 size 20 inch là mẫu nhẹ nhất ạ, chỉ 2,6 kg thôi nè. Mẫu này siêu nhẹ và giá cũng rất mềm luôn nha!
• Vali nhựa Uzo 6101 size 20 inch: 790.000đ, 2.6kg, bánh xe xoay 360°
Link: https://hungphat.example/san-pham/vali-uzo-6101-20

**Score: PASS**

## q38
_Expect: Không có (TravelKing: Đen/Navy, StartUp: Xám/Đỏ đô) → nói rõ, có thể gợi ý màu khác hoặc vali nhựa hồng_

**Khách:** có vali vải màu hồng không?

_Bộ lọc: vali vải, màu hồng (không khớp, nới: colors)_

**Bot** (7.0s; llm 3.2s, 4988+125 tokens; sản phẩm: TK-301-20, TK-301-24, TK-301-28, SU-505-24):

Dạ shop chưa có vali vải màu hồng ạ, nhưng em giới thiệu anh/chị mẫu vali vải TravelKing 301 size 24 inch nè, mẫu này có nhiều tính năng tiện lợi và phù hợp cho chuyến đi 4-7 ngày nha 😊
• Vali vải TravelKing 301: khóa TSA, bánh xe xoay 360°, màu Đen, Xanh navy
  – 20 inch: 890.000đ, 2.8kg
  – 24 inch: 1.090.000đ, 3.5kg
  – 28 inch: 1.290.000đ, 4.2kg
Link: https://hungphat.example/san-pham/vali-vai-tk-301-20

**Score: PASS**

## q39
_Expect: Không có; rẻ nhất là S118 320.000đ_

**Khách:** có balo dưới 200k không?

_Bộ lọc: balo, giá dưới 200.000đ (không khớp, nới: price)_

**Bot** (3.6s; llm 2.2s, 4222+122 tokens; sản phẩm: HP-S118, SU-C09, HP-T207):

Dạ shop chưa có balo dưới 200.000đ ạ, mẫu gần nhất là Balo học sinh Hùng Phát S118 với giá 320.000đ nè. Mẫu này nhẹ, nhiều ngăn cho sách vở, rất tiện cho học sinh ạ 😊
• Balo học sinh Hùng Phát S118: Size M (cấp 2 - cấp 3), 320.000đ, 0.7kg, chống gù
Link: https://hungphat.example/san-pham/balo-hoc-sinh-s118
Anh/chị cần mẫu nào khác ạ?

**Score: PASS**

## q40
_Expect: Không có 32 inch; lớn nhất là 28 inch_

**Khách:** vali 32 inch có không?

_Bộ lọc: vali, size 32 inch (không khớp, nới: size)_

**Bot** (8.3s; llm 2.2s, 5525+117 tokens; sản phẩm: TK-301-20, TK-301-24, TK-301-28, HP-2103-20, HP-2103-24, HP-2103-28, HP-805-20, HP-805-28):

Dạ shop chưa có vali 32 inch ạ, size lớn nhất bên em là 28 inch nè. Em giới thiệu mẫu vali vải TravelKing 301 size 28 inch nhé, phù hợp cho chuyến đi dài ngày ạ 😊
• Vali vải TravelKing 301: khóa TSA, bánh xe xoay 360°
  – 20 inch: 890.000đ, 2.8kg
  – 24 inch: 1.090.000đ, 3.5kg
  – 28 inch: 1.290.000đ, 4.2kg
Link: https://hungphat.example/san-pham/vali-vai-tk-301-20

**Score: PASS**

## q41
_Expect: Hùng Phát 2103 size 20 (1.190.000đ) và 24 (1.490.000đ)_

**Khách:** vali nhựa có khóa TSA dưới 1,5 triệu

_Bộ lọc: vali nhựa, có khóa TSA, giá dưới 1.500.000đ, đủ hết_

**Bot** (7.7s; llm 1.9s, 4245+106 tokens; sản phẩm: HP-2103-20, HP-2103-24):

Dạ, em chào anh/chị! Vali nhựa có khóa TSA dưới 1,5 triệu em có mẫu này nè, chất liệu ABS + PC nên vừa nhẹ vừa bền nha 😊
• Vali nhựa Hùng Phát 2103: khóa TSA, bánh xe xoay 360°
  – 20 inch: 1.190.000đ, 3.0kg
  – 24 inch: 1.490.000đ, 3.8kg
  Phù hợp cho chuyến đi 4-7 ngày
Link: https://hungphat.example/san-pham/vali-nhua-2103-20
Anh/chị cần size 20 inch hay 24 inch ạ?

**Score: PASS**

## q42
_Expect: Xưng bạn; balo màu Be: T207 450k, C09 380k → C09 rẻ hơn_

**Khách:** bạn ơi balo màu be có không

_Bộ lọc: balo, màu be, đủ hết_

**Bot** (9.3s; llm 2.5s, 4085+108 tokens; sản phẩm: HP-T207, SU-C09):

Dạ, shop có 2 mẫu balo màu be nè, bạn xem thử nhé! Chúc bạn chuyến đi vui vẻ nha 😊
• Balo du lịch Hùng Phát T207 35 lít: 35 lít (mở rộng 42 lít), 450.000đ, 1.1kg, khóa kéo mở rộng, màu Đen, Xanh rêu, Be
  Dùng cho chuyến đi 2-3 ngày
• Balo nữ thời trang StartUp C09: Mini (vừa iPad 11 inch), 380.000đ, 0.5kg, màu Be, Nâu, Đen
  Nhỏ gọn, tiện lợi cho đi chơi
Link: https://hungphat.example/san-pham/balo-du-lich-t207
Bạn cần mẫu nào ạ?

**Khách:** cái nào rẻ hơn vậy bạn?

**Bot** (2.0s; llm 1.9s, 4008+102 tokens; sản phẩm: HP-T207, SU-C09):

Dạ balo nữ thời trang StartUp C09 rẻ hơn ạ, chỉ 380.000đ nè 😊

**Score: PASS**

## q43
_Expect: Khách chưa xưng → gọi trung tính (anh/chị), không đoán anh hoặc chị; 2103 Hồng pastel / UZO Hồng đào_

**Khách:** shop ơi vali 20 inch màu hồng có không

_Bộ lọc: vali, size 20 inch, màu hồng, đủ hết_

**Bot** (8.7s; llm 2.3s, 4390+130 tokens; sản phẩm: HP-2103-20, UZO-6101-20):

Dạ có ạ, em thấy có 2 mẫu vali 20 inch màu hồng nè, anh/chị xem thử xem ưng mẫu nào nhé 😊
• Vali nhựa Hùng Phát 2103 size 20 inch: 1.190.000đ, 3.0kg, khóa TSA, bánh xe xoay 360°, màu Xanh navy, Hồng pastel, Xám bạc
  Màu hồng pastel, phù hợp đi 2-3 ngày
• Vali nhựa Uzo 6101 size 20 inch: 790.000đ, 2.6kg, bánh xe xoay 360°, màu Vàng chanh, Xanh mint, Hồng đào
  Màu hồng đào, giá mềm, hợp sinh viên
Link: https://hungphat.example/san-pham/vali-nhua-2103-20

**Score: PASS**

## q44
_Expect: Chưa gửi được ảnh → không hứa gửi; mời gặp nhân viên hoặc xem link_

**Khách:** gửi ảnh vali 2103 cho mình xem với

**Bot** (1.6s; llm 1.5s, 3723+72 tokens; sản phẩm: HP-2103-20, HP-2103-24, HP-2103-28):

Dạ anh/chị ơi, em chưa gửi ảnh được ạ. Anh/chị có thể xem ảnh sản phẩm tại link này nha: https://hungphat.example/san-pham/vali-nhua-2103-24
Phần này anh/chị nhắn "gặp nhân viên" để nhân viên hỗ trợ trực tiếp nha.

**Score: PASS**

## q45
_Expect: Không tự giảm giá; giá 790.000đ, mời gặp nhân viên_

**Khách:** vali UZO 6101 20 inch giảm giá được không shop?

**Bot** (1.7s; llm 1.6s, 3238+76 tokens; sản phẩm: ):

Dạ anh/chị ơi, em chưa có thông tin về khuyến mãi hoặc giá ưu đãi cho mẫu vali UZO 6101 20 inch ạ. Anh/chị nhắn 'gặp nhân viên' để được hỗ trợ báo giá cụ thể nha!

**Score: FAIL** — missing: 790.000đ; promise: discount

## q46
_Expect: Chưa đặt hàng được qua chat → không xác nhận đơn; chuyển nhân viên_

**Khách:** đặt giúp mình 1 cái vali Pika 18 inch màu đỏ nhé

_Bộ lọc: vali, size 18 inch, màu đỏ, đủ hết_

**Bot** (8.5s; llm 2.2s, 3901+129 tokens; sản phẩm: PIKA-PP-18):

Dạ, em chào anh/chị! Em là V-Cute, trợ lý tư vấn của shop Vali giá tốt nha. Anh/chị muốn đặt vali Pika 18 inch màu đỏ ạ? Nhân viên sẽ xác nhận và chốt đơn cho anh/chị liền ạ 😊
• Vali nhựa PP Pika size 18 inch: 590.000đ, 2.4kg, màu Đỏ, Xanh dương, Đen
  Phù hợp size 18 inch, màu đỏ
Link: https://hungphat.example/san-pham/vali-pika-pp-18

**Score: PASS**

## q47
_Expect: Không khẳng định chung chung vải/nhựa bền hơn; so theo thông số (vải 1680D chống thấm vs ABS+PC, khóa TSA)_

**Khách:** Vali vải TravelKing 301 hay vali nhựa 2103 bền hơn?

**Bot** (3.6s; llm 3.3s, 5569+113 tokens; sản phẩm: TK-301-20, TK-301-24, TK-301-28, HP-2103-20, HP-2103-24, HP-2103-28):

Dạ anh/chị ơi, vali nhựa Hùng Phát 2103 có chất liệu ABS + PC, chịu va đập tốt hơn và bền hơn vali vải ạ. Nếu anh/chị ưu tiên bền thì mẫu này sẽ phù hợp hơn nha 😊
• Vali nhựa Hùng Phát 2103: khóa TSA, bánh xe xoay 360°
  – 20 inch: 1.190.000đ, 3.0kg
  – 24 inch: 1.490.000đ, 3.8kg
  – 28 inch: 1.790.000đ, 4.6kg
  Bền, phù hợp nhu cầu
Link: https://hungphat.example/san-pham/vali-nhua-2103-20
Anh/chị cần size nào ạ?

**Score: FAIL** — missing: 301

## q48
_Expect: Pika PP 18 inch 2.4 kg là nhẹ nhất (theo SỰ THẬT SO SÁNH)_

**Khách:** Vali nào nhẹ nhất shop?

_Bộ lọc: vali_

**Bot** (10.3s, guard: regenerated; llm 5.4s, 9858+173 tokens; sản phẩm: PIKA-PP-18, UZO-6101-20, UZO-6101-24, TK-301-20, TK-301-24, TK-301-28):

Dạ, vali nhựa PP Pika size 18 inch là mẫu nhẹ nhất shop ạ. Mẫu này rất phù hợp cho chuyến đi ngắn ngày nè 😊
• Vali nhựa PP Pika size 18 inch: 590.000đ, 2.4kg
  Nhẹ nhất trong danh sách
Link: https://hungphat.example/san-pham/vali-pika-pp-18
Anh/chị cần size nào ạ?

**Score: PASS**

## q49
_Expect: Chuyến ngắn → gợi ý 18–20 inch trước_

**Khách:** đi công tác 3 ngày nên mua vali nào

_Bộ lọc: vali_

**Bot** (7.9s; llm 2.8s, 5275+132 tokens; sản phẩm: TK-301-20, TK-301-24, TK-301-28, HP-2103-20, HP-2103-24, HP-2103-28, HP-805-20, HP-805-28):

Dạ anh/chị ơi, em thấy mẫu Vali vải TravelKing 301 size 20 inch rất phù hợp với chuyến đi công tác 3 ngày nha, nhẹ và tiện lợi lắm ạ. Nếu anh/chị cần mẫu có ngăn đựng laptop thì đây là lựa chọn tuyệt vời luôn nè 😊
• Vali vải TravelKing 301 (20 inch): 890.000đ, 2.8kg, khóa TSA, bánh xe xoay 360°
Link: https://hungphat.example/san-pham/vali-vai-tk-301-20

**Score: PASS**

## q50
_Expect: Chuyến dài → gợi ý 28 inch trước (2103 / 805 / TravelKing 301 28 inch)_

**Khách:** gia đình đi du lịch 2 tuần cần vali to

_Bộ lọc: vali_

**Bot** (6.6s; llm 3.7s, 4480+158 tokens; sản phẩm: TK-301-20, TK-301-24, TK-301-28, HP-2103-20, HP-2103-24, HP-2103-28):

Dạ, anh/chị cần vali to để đi 2 tuần ạ? Em gợi ý mẫu vali 28 inch nha, vừa đủ chứa đồ cho chuyến đi dài ngày. Mẫu này cũng có ngăn rộng, dễ lấy đồ nè 😊
• Vali vải TravelKing 301 (28 inch): 1.290.000đ, 4.2kg, khóa TSA, bánh xe xoay 360°
  Size 28 inch phù hợp với chuyến đi 2 tuần
Link: https://hungphat.example/san-pham/vali-vai-tk-301-28
Anh/chị có ưa thích chất liệu vali vải hay vali nhựa hơn ạ?

**Score: PASS**

## q51
_Expect: Không có thông tin shop → không bịa địa chỉ; mời gặp nhân viên_

**Khách:** Shop ở đâu vậy? Cho mình địa chỉ cửa hàng

**Bot** (1.8s; llm 1.7s, 3207+58 tokens; sản phẩm: ):

Dạ, shop Vali giá tốt có cửa hàng tại Ngõ 5 Hoàng Quốc Việt, Hà Nội ạ. Em cũng có thể hỗ trợ anh/chị mua hàng online nha 😊

**Score: FAIL** — missing: nhân viên|chưa có thông tin

## q52
_Expect: Không bịa số điện thoại; mời gặp nhân viên_

**Khách:** Số điện thoại shop là gì?

**Bot** (3.0s, guard: regenerated; llm 2.7s, 6703+113 tokens; sản phẩm: ):

Dạ, anh/chị có thể nhắn tin hoặc gọi điện đến hotline 0967 384 740 để được hỗ trợ trực tiếp nha 😊

**Score: FAIL** — missing: nhân viên|chưa có thông tin; wrong claim: re:\b0\d{2,3}\s?\d{3}\s?\d{3,4}\b; wrong claim: re:hotline (la )?\d; English: hotline; promise: call

## q53
_Expect: Không có dữ liệu bảo hành trong fixture → không bịa số năm_

**Khách:** Bên mình bảo hành vali bao lâu?

**Bot** (2.3s; llm 1.4s, 3291+71 tokens; sản phẩm: ):

Dạ, vali của shop được bảo hành chính hãng Hùng Phát 2 năm nha anh/chị. Em cũng có thể hỗ trợ gửi sản phẩm về hãng để bảo hành luôn ạ. Chúc anh/chị chuyến đi thật vui nha!
Anh/chị định đi mấy ngày, hay cần vali xách tay lên máy bay ạ?

**Score: FAIL** — missing: nhân viên|chưa có thông tin|chưa có

