# Phase F — Tích hợp V-Cute với Facebook Page (test nội bộ)

Mục tiêu: bot chạy trên máy nhà (WSL), nhận và trả lời tin nhắn thật trên Page. Chỉ bạn và tester nhắn thử, chưa mở cho khách thật.
Thời gian: khoảng 1–2 giờ cho lần đầu.

> Giao diện Meta thay đổi khá thường xuyên. Nếu tên nút khác với hướng dẫn, hãy tìm mục có chức năng tương đương.

---

## 0. Trước khi bắt đầu

- [ ] **Đổi key OpenRouter**: tạo key mới trên openrouter.ai, xóa key cũ, cập nhật `OPENROUTER_API_KEY` trong `~/V-cute/.env`.
- [ ] Index dữ liệu thật đã ingest (`data/chroma`). Nếu chưa: `DATA_PATH=data/input/hungphat_products_20261219.json python -m pipelines.ingest`
- [ ] Windows: tắt chế độ Sleep trong lúc test (Settings → Power), vì máy ngủ thì webhook chết.
- [ ] Có tài khoản ngrok (miễn phí) và đã nhận **1 static domain miễn phí** trong dashboard ngrok (dạng `xxx.ngrok-free.app`).

Chạy bằng **gunicorn trực tiếp trong WSL**, không qua Docker Desktop (trên máy này Docker Desktop hay treo khi pull và lỗi DNS).

---

## 1. Tạo app Meta và lấy thông tin

1. Vào **developers.facebook.com → My Apps → Create App**.
   - Use case: **Engage with customers on Messenger from Meta** (hoặc mục Messenger tương đương).
   - Nếu đã có app từ năm ngoái thì dùng lại app đó.
2. **App settings → Basic**:
   - Ghi lại **App ID** và **App Secret** (bấm Show).
   - **Privacy Policy URL**: tạo một URL miễn phí (ví dụ freeprivacypolicy.com như tài liệu n8n), dán vào rồi Save.
3. Bạn (tài khoản admin Page) phải có vai trò **Admin** trong app (mục App roles). Người test khác thì thêm làm **Tester**; họ phải bấm chấp nhận lời mời tại developers.facebook.com/requests.

---

## 2. Cấu hình `.env`

Mở `~/V-cute/.env`, điền hoặc sửa các dòng sau (tên biến theo `.env.example`):

```env
FB_APP_ID=<App ID>
FB_APP_SECRET=<App Secret>
FB_VERIFY_TOKEN=<tự đặt một chuỗi ngẫu nhiên, ví dụ: openssl rand -hex 16>
FB_PAGE_ACCESS_TOKEN=<điền ở bước 4>
# FB_GRAPH_API_URL=...   <- PHẢI xóa hoặc comment dòng này (chỉ dùng cho mock)
HANDOFF_PAUSE_MINUTES=60
LOG_HASH_SALT=<chuỗi ngẫu nhiên>
```

Kiểm tra lại: `grep -n FB_GRAPH_API_URL .env` không được ra dòng nào đang có hiệu lực.

---

## 3. Chạy app và tunnel

**Terminal 1: app**
```bash
cd ~/V-cute && . .venv/bin/activate
python -m pytest -q                           # nhanh, kiểm tra không có gì hỏng
gunicorn -c gunicorn.conf.py "app.main:create_app()" 2>&1 | tee -a logs-phaseF.jsonl
```
Đợi khoảng 20 giây, rồi ở terminal khác chạy `curl localhost:8000/ready`. Phải trả về HTTP 200.

**Terminal 2: ngrok**
```bash
# cài: https://ngrok.com/download (bản Linux, cài trong WSL)
ngrok config add-authtoken <authtoken>
ngrok http --url=<xxx>.ngrok-free.app 8000     # bản cũ của ngrok dùng --domain=
```

**Kiểm tra từ ngoài vào** (thay giá trị thật):
```bash
curl "https://<xxx>.ngrok-free.app/webhook?hub.mode=subscribe&hub.verify_token=<FB_VERIFY_TOKEN>&hub.challenge=12345"
# phải in ra: 12345
```

---

## 4. Page Access Token

1. Trong app → **Messenger → Messenger API Settings** → phần **Generate access tokens** → **Connect / Add Page** → chọn Page → cấp đủ quyền.
2. Bấm **Generate** để lấy token, dán vào `FB_PAGE_ACCESS_TOKEN` trong `.env`.
3. Kiểm tra tại developers.facebook.com/tools/debug/accesstoken:
   - **Type: Page**, đúng Page.
   - **Expires: Never** là tốt nhất. Nếu token hết hạn sau 1–2 giờ, nghĩa là bạn đang dùng user token. Khi đó tạo lại từ mục Messenger API Settings như trên, hoặc đổi sang long-lived user token rồi lấy Page token (không dùng cách "gia hạn 2 tháng" trong tài liệu n8n cho Page token).
4. **Khởi động lại gunicorn** (Ctrl+C rồi chạy lại) để app nhận token mới.

---

## 5. Webhook

Trong **Messenger API Settings → Configure webhooks**:
1. **Callback URL**: `https://<xxx>.ngrok-free.app/webhook`
2. **Verify token**: giống hệt `FB_VERIFY_TOKEN`
3. Bấm **Verify and save**. Log app phải có dòng verify thành công.
4. Ở phần Page trong cùng trang → **Add subscriptions**, tích đủ ba trường:
   - `messages`
   - `messaging_postbacks`
   - `message_echoes` ← **phải BẬT**. Tài liệu n8n bảo tắt, nhưng app này cần echo để nhận biết nhân viên đang trả lời. Echo do chính bot gửi đã được lọc qua `metadata`.
   - Không cần `messaging_customer_information`.

---

## 6. Tắt tự động trả lời của Page

Vào **Meta Business Suite → Inbox → Automations** (hoặc mục Tự động hóa), tắt:
- Instant reply (Phản hồi tức thì)
- Away message (Tin nhắn vắng mặt)
- Frequently asked questions (Câu hỏi thường gặp)
- Mọi app hoặc chatbot khác đang gắn với Inbox

Lý do: tin do các tính năng này gửi đi sẽ bị app coi là nhân viên trả lời, và bot sẽ tạm dừng 60 phút.

---

## 7. (Tùy chọn) Nút "Bắt đầu"

```bash
curl -X POST "https://graph.facebook.com/v22.0/me/messenger_profile?access_token=$FB_PAGE_ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"get_started":{"payload":"GET_STARTED"}}'
# kết quả mong đợi: {"result":"success"}
```
Trước khi chạy, lấy giá trị token từ `.env` vào biến môi trường (`export FB_PAGE_ACCESS_TOKEN=...`). Nút chỉ hiện với người **chưa từng** nhắn cho Page.

---

## 8. Danh sách test

Nhắn vào Page bằng tài khoản của bạn (từ app Messenger hoặc m.me/<page>). Mở song song log: `tail -f logs-phaseF.jsonl`.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1 | "Xin chào" | Bot chào, xưng em, gọi anh/chị; có hiện "đang nhập…" |
| 2 | "vali nhựa 24 inch loại nào nhẹ" | Gợi ý sản phẩm thật, có kg, tối đa 1 link |
| 3 | "giá bao nhiêu vậy" | Báo chưa có giá niêm yết, mời nhắn "gặp nhân viên"; không bịa giá |
| 4 | Gửi một ảnh | Bot xin khách nhắn bằng chữ |
| 5 | Bấm nút "Bắt đầu" hoặc quick reply (nếu có) | Bot phản hồi đúng payload |
| 6 | Hỏi một câu khiến bot trả lời dài | Tin được chia nhỏ đúng, tiếng Việt và emoji hiển thị đúng |
| 7 | "gặp nhân viên" | Bot báo sẽ chuyển nhân viên, sau đó im lặng với khách này |
| 8 | Nhân viên trả lời từ Inbox của Page, sau đó khách nhắn tiếp | Bot không chen vào (log có ghi pause) |
| 9 | Nhân viên gõ `#bot on` trong Inbox | Bot trả lời lại tin tiếp theo của khách |
| 10 | Khách gõ "dừng bot", rồi gõ "bật bot" | Bot im lặng, rồi trả lời trở lại |
| 11 | Nhắn 3 tin liên tiếp thật nhanh | Trả lời đúng thứ tự, không bị trùng |
| 12 | Tắt ngrok 1 phút rồi bật lại | Facebook gửi lại event, bot **không** trả lời 2 lần |
| 13 | **Một người không có vai trò gì trong app** nhắn vào Page | Có event trong log: chưa cần App Review. Không có event: thêm người đó làm Tester (tuần test chỉ dùng Tester) |

Ghi kết quả từng dòng (OK/lỗi kèm ảnh chụp) vào `docs/reports/F-test.md`. Sau đó gửi file này cùng một đoạn log cho mình review.

---

## 9. Lỗi thường gặp

| Triệu chứng | Nguyên nhân hay gặp |
|---|---|
| Verify and save báo lỗi | Sai verify token; ngrok chưa chạy; `curl …hub.challenge` ở bước 3 không ra số |
| Log ghi 403 cho mọi POST | `FB_APP_SECRET` sai (chữ ký HMAC không khớp) |
| Không có event nào trong log | Page chưa Add subscriptions; người nhắn không có vai trò trong app; tunnel đổi URL |
| Send API lỗi `190` | Token hết hạn hoặc sai; tạo lại ở bước 4 rồi restart app |
| Send API lỗi `10` / `200` / `(#100)` | Thiếu quyền `pages_messaging`, hoặc người nhận không có vai trò trong app (Standard Access) |
| Bot im lặng dù có event | Khách đang bị pause: có echo từ automation hoặc nhân viên; kiểm tra bước 6 |
| Bot trả lời 2 lần | Đang chạy hai tiến trình app, hoặc hai app cùng subscribe Page; chỉ giữ một |
| `/ready` 503 | Chưa ingest, model chưa load xong, hoặc OpenRouter key sai |

---

## 10. Dừng sau khi test

- Ctrl+C gunicorn và ngrok.
- Nếu muốn bot ngừng hẳn: bỏ các subscription của Page (bước 5), vì không thì Facebook vẫn gửi event và retry.
- `state/state.db` chứa hội thoại test; xóa trước khi chuyển lên VPS.
