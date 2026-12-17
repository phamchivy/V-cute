# Test fixtures

- `sample_products.json`: 20 **mock** products in the Hùng Phát style (made-up models, prices and
  `hungphat.example` links). Used by tests and as the default `DATA_PATH` in dev. Real data replaces it
  via `DATA_PATH` (same JSON format, or the crawler's raw JSON / summary CSV).
- `fb_payloads/`: Messenger webhook bodies used by the webhook tests.
