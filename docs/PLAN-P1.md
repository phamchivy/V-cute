# V-cute — P1 plan: from product lookup to a real sales assistant

Input: Phase F test (3 real users, 110 messages, `conversations-20261220-0843.md`), review notes, `shop_info.md`.
Environment: home WSL `~/V-cute`, branch `p0.6` → create `p1`. LLM via OpenRouter. Same rules as before:
one commit per task, `pytest -q` green before ticking, report `docs/reports/P1-X.md`, update `SUMMARY.md` at the end,
no secrets in output/commits, blocked → note in `docs/PLAN.md`, skip, continue.

## Problems to solve (from the Phase F transcript)

1. Every message gets ~3 products, even "bạn là ai", "xin chào", ":)))". Same template every turn ("Em xin gửi… • • • Anh/chị cần size nào ạ? 😊"), greeting repeated every reply.
2. The actual question is not answered: "khung nhôm có gì tốt", "khung nhôm vs vải chọn cái nào, tại sao", "1 triệu đổ xuống chọn chất liệu/hãng nào" (bot recommended aluminium), "1 tuần nên size nào" (said 28), "giảm giá được không", "đặt giúp mình", "màu gì", "5 màu hot trend là màu gì".
3. Context bugs: stale filters ("shop chưa có vali màu hồng" repeated for 5 turns; "vải" carried into a size question; "T chưa bt" switched to balo), lost referent ("cái đó bảo hành bao lâu" ignored product 620).
4. Hallucinations: "ship về Hà Nội 2–3 ngày", "shop ở Hà Nội" (unsourced), "vali khung nhôm Hùng Phát 022" (022 is fabric), internal id "HP_8D7081BC" shown.
5. Hand-off lies: "Em đã báo nhân viên rồi ạ" — nobody is notified. A buyer ("chốt cho tôi gặp nhân viên") waited and left.
6. Wrong identity: bot says it is staff of "Hùng Phát"; the Page is **Vali giá tốt**, a seller of genuine Hùng Phát products.

## P1-0 Identity, shop info, data hygiene
- [ ] Copy `shop_info.md` to `config/shop_info.md`; activate the P0.6-5 loader. Persona: "V-Cute, trợ lý tư vấn của shop Vali giá tốt" (genuine Hùng Phát products). Creator/manager name only when asked.
- [ ] Shop facts (address, hotline, hours, shipping times, free ship HN, COD, warranty, wholesale) are answerable; everything marked "(chưa có)" → say not available + offer staff. Guard: contact info, shipping times/fees, payment and warranty statements must match `shop_info` or product data.
- [ ] Data fixes: never show internal ids (`HP_…`) in names; audit material/category labels (aluminium frame vs "KN nhựa PC", fabric lines mislabelled) from `site_category` + name + material; one canonical display name per line; report what was changed.

## P1-1 Conversation state
- [ ] Per-sender state in SQLite (JSON column or table): `profile` slots — purpose (du lịch/công tác/đi học/du học), trip_days, carry (xách tay/ký gửi), size, material, budget, colours, brand, user (người lớn/trẻ em), priorities (bền/nhẹ/rẻ/chống vỡ/đẹp); `topic` (category being discussed); `shown` (ordered product ids last shown); `focus` (product under discussion); `turn_count`; `clarify_count`.
- [ ] Update rules: a new value replaces the old one in the same slot; changing category/topic clears category-specific slots and `shown`; one-off constraints (colour, "loại nhẹ") apply to the turn that states them and its direct follow-ups only; explicit "không cần màu đó nữa"/new request resets. Unit tests for every bug in problem 3.
- [ ] Referent resolution: "cái đó / mẫu đó / con đầu / mẫu thứ 2 / con 620 / mẫu vừa rồi" → `focus` or `shown[i]`.

## P1-2 Intent + slot understanding
- [ ] One LLM call returning strict JSON (`intent`, `slots`, `references`, `asks_list`), with the existing rule parser merged in for numbers/sizes/prices (rules win on numbers). Invalid JSON → rule-only fallback. Router model configurable (`llm.router`), default same model.
- [ ] Intents: `greeting`, `identity` (bạn là ai, ai tạo ra), `capability`, `smalltalk`/`thanks`/`bye`, `need_advice` (wants help, needs unclear), `product_search`, `product_detail` (about focus/shown), `compare`, `knowledge` (chất liệu, size theo số ngày, chống vỡ, TSA, hãng), `shop_info` (address, hours, ship, payment, warranty, wholesale), `price`, `photo`, `discount`, `order`, `complaint`/`confused` ("ơ mình hỏi vali mà", ":)))"), `handoff`, `out_of_scope`.
- [ ] Tests: every customer message in the Phase F transcript has an expected intent (fixture file), ≥ 90 % correct.

## P1-3 Dialogue policy (deterministic, in code)
- [ ] Decide per turn: retrieve or not; how many products; ask or answer.
  - greeting/identity/capability/smalltalk/thanks/bye/shop_info/complaint: **no products**. Greeting only on the first turn of a session; later turns never re-greet.
  - need_advice with missing key slots (purpose/trip_days or size, carry, priority): ask **one** short question; max 2 clarifying turns in a row, then recommend with stated assumptions.
  - product_search/advice with enough slots: **1 main pick + reason tied to the customer's profile**, optional 1 alternative ("nếu anh/chị ưu tiên … thì …"). Up to 3 only when the customer asks for a list ("có những loại nào", "so sánh các dòng").
  - knowledge/compare: answer the question first (from knowledge, P1-4), then at most 1–2 products as examples, only if relevant.
  - price/discount/photo/order/wholesale: answer what is known (shop_info), then hand-off (P1-6); for `order`, confirm model + size and ask the customer to leave phone/address for staff (optional, not required).
  - complaint/confused: apologise briefly, restate what was understood, ask one question; no product dump.
- [ ] Closing line: vary; only when it moves the sale forward; no fixed "Anh/chị cần size nào ạ? 😊".
- [ ] Budget sanity: never recommend a premium material (aluminium frame, PC cao cấp) for a low budget unless no alternative; say why.

## P1-4 Knowledge layer
- [ ] `config/knowledge/*.md`, short curated sections: materials (vải, ABS, PC, ABS+PC, PP, khung nhôm: bền/nhẹ/chống vỡ/giá tương đối/hợp với ai), size guide (18–20 xách tay 1–3 ngày, 24 cho 4–7 ngày, 28+ cho >7 ngày/du học; typical cabin 7 kg — phrase as general guidance, airlines differ), anti-break advice, TSA, brands sold (from site data only, no invented claims), care tips.
- [ ] Loaded by intent/topic (no vector search needed). Mark the files "cần chủ shop duyệt" in the report; I will review the wording.
- [ ] Guard accepts claims that come from knowledge/shop_info; generic claims outside them must be phrased as general advice, never as shop facts.

## P1-5 Structured generation
- [ ] The answer model returns JSON: `message` (prose, no product facts), `products` [{`id`, `reason`}] chosen only from the candidate ids given, `ask` (optional question). Code renders product lines (display name, size, weight, key features, warranty, link) from data, then joins message + products + ask. Unknown id → dropped; invalid JSON → one retry → safe template.
- [ ] Simplify `answer_guard` accordingly: keep contact/shop-fact, promise, English, length checks; remove product-number regex patches made unnecessary by rendering. Report what was removed.

## P1-6 Hand-off that tells the truth
- [ ] `app/core/notifier.py`: pluggable; Telegram implementation via `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` (optional). Message: customer label (hashed PSID + first name if available), intent (handoff/order/wholesale/price), profile slots, focus/shown products, last 6 messages, link to Page inbox.
- [ ] Wording depends on reality: notifier succeeded + within 8:00–24:00 (Asia/Ho_Chi_Minh) → "em đã báo nhân viên, anh/chị chờ chút nha"; no notifier → "nhân viên sẽ đọc tin và trả lời anh/chị sớm nhất" (never "đã báo"); outside hours → "nhân viên trực từ 8h sáng, sẽ phản hồi ngay khi vào ca; anh/chị có thể gọi hotline …".
- [ ] Hand-off text no longer explains "bật bot"; customers can still type it. While paused, a customer "bật bot" works as before; `#bot on` stays admin-only.
- [ ] Auto-resume after `HANDOFF_PAUSE_MINUTES` with no staff reply: next customer message gets a short "nhân viên chưa kịp phản hồi, em hỗ trợ trước nha" and the bot continues.

## P1-7 Price / colour sheet import (ready for later data)
- [ ] `pipelines/price_sheet.py`: optional CSV/XLSX keyed by SKU or name+size (`sku, size, price, colors, in_stock, note`), merged during ingest; report unmatched rows. Template file `data/input/price_sheet_template.csv`. No real data yet: tests with a tiny sample.

## P1-8 Conversation-level eval
- [ ] Replay the 3 Phase F conversations (customer turns only) + ~15 scripted scenarios: identity/creator, capability, greeting then need, unclear need → clarifying question, 1-week trip, budget ≤ 1 triệu, aluminium vs fabric "tại sao", anti-break worry, referent ("cái đó"), topic switch (no stale colour filter), colour unknown, frustration, shop info (address, ship HN/tỉnh/HCM, COD, warranty, hours, wholesale), order → hand-off with truthful wording, outside working hours.
- [ ] Scoring: rule checks (product count by intent, no re-greeting, no stale filter phrase, shop facts exact, no "đã báo" without notifier) + LLM-as-judge rubric per turn (answered the question? appropriate products? asked when needed? natural tone?) using a stronger OpenRouter model; report judge cost.
- [ ] Also run old single-turn sets (fixture + real) as regression; small drops acceptable if explained.
- [ ] Optionally compare answer models (qwen3-14b vs one larger model on OpenRouter) on the same eval: quality, latency, cost per 1,000 messages; recommend one.

## P1-9 Hand-off
- [ ] Update `CLAUDE.md` (architecture: state → intent → policy → retrieval/knowledge → structured answer → render → guard), `docs/DEPLOY.md` (Telegram vars, shop_info, price sheet, VPS notes: 2 vCPU / 4 GB RAM minimum).
- [ ] Commit, push branch `p1` (or export release), copy reports to the Windows folder given in the prompt.
