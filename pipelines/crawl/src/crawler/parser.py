"""
src/crawler/parser.py

Chỉ trách nhiệm: parse HTML, extract product data.
Không fetch, không lưu file, không classify.
"""

import re
import html
import json
import hashlib
from urllib.parse import urljoin
from bs4 import BeautifulSoup

from pipelines.crawl.log_service import get_logger
from pipelines.crawl.src.models import Product, ProductVariant

logger = get_logger(__name__)


class Parser:
    """Parse HTML page → Product object."""

    _TITLE_SELECTORS = [
        "h1.product-title", "h1", ".product-title",
        ".title", "h2", ".product-name",
    ]

    _DESC_SELECTORS = [
        ".product-description", ".product-content",
        ".content", ".description", ".detail",
        ".product-summary", ".summary",
    ]

    _IMG_SELECTORS = [
        ".product-image img", ".main-image img",
        ".gallery img", ".product-gallery img",
        "img[src*='product']", "img[src*='vali']",
    ]

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def parse_product(self, url: str, html_content: bytes) -> Product | None:
        """
        Parse HTML content → Product object.

        Args:
            url: Source URL của product page.
            html_content: Raw bytes từ response.content.

        Returns:
            Product object, hoặc None nếu không parse được title.
        """
        soup = BeautifulSoup(html_content, "html.parser")

        title = self._extract_title(soup)
        if not title:
            logger.warning(f"No title found: {url}")
            return None

        info = self._extract_info(soup)
        ld = self._extract_ld_product(soup)
        description = self._extract_site_description(soup) or self._extract_description(soup)
        specs, variants = self._extract_specifications(soup)
        table = self._extract_spec_table(soup)
        if table["variants"]:
            variants = table["variants"]
        bullets = [li.get_text(" ", strip=True) for li in soup.select(".tg_short_desc li")]
        bullets = [re.sub(r"\s+", " ", b).strip(" .") for b in bullets if b.strip()]
        images = self._extract_images(soup, url)
        sku = info.get("sku", "")
        product_id = self._sku_id(sku) if sku else self._generate_id(title, url)
        for v in variants:
            v.price = v.price or info.get("price", "")

        return Product(
            id=product_id,
            name=title,
            brand=info.get("brand") or "Hùng Phát",
            category="",       # classifier sẽ điền sau
            subcategory="",    # classifier sẽ điền sau
            material=table["material"] or specs.get("material", ""),
            color_options=table["colors"] or self._colors_from_text(soup) or specs.get("colors", []),
            features=bullets or specs.get("features", []),
            variants=variants,
            images=images,
            source_url=url,
            description=description or ld.get("description", "")[:500],
            warranty=table["warranty"] or specs.get("warranty", ""),
            sku=sku,
            site_category=html.unescape(ld.get("category", "")),
        )

    # ------------------------------------------------------------------
    # Private — hungphat-jsc.com (WooCommerce theme "tg_*", 2026)
    # ------------------------------------------------------------------

    _INFO_LABELS = {"thương hiệu": "brand", "mã sản phẩm": "sku", "giá bán": "price"}

    def _extract_info(self, soup: BeautifulSoup) -> dict:
        """'Thương hiệu: Uzo', 'Mã sản phẩm: UZO 225', 'Giá bán: ...' (price/stock are commented out on the site)."""
        out = {}
        for li in soup.select(".tg_info_single_pd li"):
            text = re.sub(r"\s+", " ", li.get_text(" ", strip=True))
            label, _, value = text.partition(":")
            key = self._INFO_LABELS.get(label.strip().lower())
            if key and value.strip():
                out[key] = value.strip()
        return out

    @staticmethod
    def _extract_ld_product(soup: BeautifulSoup) -> dict:
        for tag in soup.find_all("script", {"type": "application/ld+json"}):
            try:
                data = json.loads(tag.string or "")
            except ValueError:
                continue
            nodes = data.get("@graph", [data]) if isinstance(data, dict) else data
            for node in nodes if isinstance(nodes, list) else []:
                if isinstance(node, dict) and node.get("@type") == "Product":
                    return node
        return {}

    @staticmethod
    def _extract_site_description(soup: BeautifulSoup, max_chars: int = 500) -> str:
        """First paragraphs of the product description tab (marketing copy, no tables)."""
        box = soup.select_one(".tg_tab_description_left")
        if not box:
            return ""
        parts, total = [], 0
        for p in box.find_all("p"):
            text = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
            if len(text) < 20:
                continue
            parts.append(text)
            total += len(text)
            if total >= max_chars:
                break
        return " ".join(parts)[:max_chars].strip()

    @staticmethod
    def _size_text(value: str) -> str:
        m = re.search(r"(\d{2}(?:[.,]\d)?)\s*(?:inch|icnh|inh|in\b|\"|″|′|'|”|’)", value, re.IGNORECASE)
        if not m:  # a bare number in the "Size" row: "20"
            m = re.fullmatch(r"\s*(\d{2})\s*", value)
        return f"{m.group(1)} inch" if m else value.strip()

    def _extract_spec_table(self, soup: BeautifulSoup) -> dict:
        """The 'THÔNG SỐ KỸ THUẬT' table: one column per size; colspan cells apply to every size."""
        out = {"variants": [], "material": "", "colors": [], "warranty": ""}
        for table in soup.find_all("table"):
            rows = []
            for tr in table.find_all("tr"):
                cells = tr.find_all(["td", "th"])
                if len(cells) < 2:
                    continue
                label = re.sub(r"\s+", " ", cells[0].get_text(" ", strip=True)).lower()
                values = []
                for c in cells[1:]:
                    text = re.sub(r"\s+", " ", c.get_text(" ", strip=True)).strip()
                    values.extend([text] * int(c.get("colspan") or 1))
                rows.append((label, values))
            if not any(l.startswith(("size", "kích thước", "trọng lượng")) for l, _ in rows):
                continue
            n = max(len(v) for _, v in rows)
            variants = [ProductVariant() for _ in range(n)]
            for label, values in rows:
                values = values + [values[-1]] * (n - len(values)) if values else [""] * n
                if label.startswith("size") or label.startswith("kích cỡ"):
                    for v, val in zip(variants, values):
                        v.size = self._size_text(val)
                elif label.startswith("kích thước"):
                    for v, val in zip(variants, values):
                        v.dimensions = val
                elif label.startswith("trọng lượng"):
                    for v, val in zip(variants, values):
                        v.weight = val.replace(" ", "")
                elif label.startswith("dung tích"):
                    for v, val in zip(variants, values):
                        v.capacity = val
                elif label.startswith("sức chứa") or label.startswith("tải trọng"):
                    for v, val in zip(variants, values):
                        v.load = val
                elif label.startswith("giá"):
                    for v, val in zip(variants, values):
                        v.price = val
                elif label.startswith("chất liệu"):
                    out["material"] = values[0]
                elif label.startswith("màu"):
                    out["colors"] = [c.strip() for c in re.split(r"[,;/]| - ", values[0]) if c.strip()]
                elif "bảo hành" in label:
                    out["warranty"] = values[0]
            out["variants"] = [v for v in variants if v.size or v.dimensions or v.weight or v.capacity]
            if out["variants"]:
                break
        return out

    @staticmethod
    def _colors_from_text(soup: BeautifulSoup) -> list[str]:
        box = soup.select_one(".tg_tab_description_left") or soup
        m = re.search(r"Màu(?: sắc)?\s*:\s*([^\n.]{3,80})", box.get_text("\n"))
        if not m:
            return []
        return [c.strip() for c in re.split(r",|/| và ", m.group(1)) if 1 < len(c.strip()) < 25]

    @staticmethod
    def _sku_id(sku: str) -> str:
        return "HP_" + re.sub(r"[^A-Z0-9]+", "-", sku.upper()).strip("-")

    # ------------------------------------------------------------------
    # Private — extract
    # ------------------------------------------------------------------

    def _extract_title(self, soup: BeautifulSoup) -> str:
        for selector in self._TITLE_SELECTORS:
            elem = soup.select_one(selector)
            if elem:
                return elem.get_text(strip=True)
        return ""

    def _extract_description(self, soup: BeautifulSoup) -> str:
        for selector in self._DESC_SELECTORS:
            elem = soup.select_one(selector)
            if elem:
                return elem.get_text(strip=True)
        return ""

    def _extract_images(self, soup: BeautifulSoup, base_url: str) -> dict:
        images = {"main": [], "gallery": [], "detail": []}
        for selector in self._IMG_SELECTORS:
            for img in soup.select(selector):
                src = img.get("src") or img.get("data-src")
                if src:
                    full_url = urljoin(base_url, src)
                    if full_url not in images["main"]:
                        images["main"].append(full_url)
        return images

    def _extract_specifications(self, soup: BeautifulSoup) -> tuple[dict, list[ProductVariant]]:
        """Extract specs dict và variants list từ HTML."""
        specs = {
            "material": "",
            "colors": [],
            "features": [],
            "warranty": "",
        }

        variants = self._extract_variants_from_table(soup)

        # Material từ meta keywords
        meta = soup.find("meta", {"name": "keywords"})
        if meta:
            kw = meta.get("content", "").lower()
            if "abs" in kw and "pc" in kw:
                specs["material"] = "ABS + PC"
            elif "abs" in kw:
                specs["material"] = "ABS"
            elif "pc" in kw:
                specs["material"] = "PC"
            elif "pp" in kw:
                specs["material"] = "PP"
            elif "nhựa" in kw:
                specs["material"] = "Nhựa"
            elif "vải" in kw:
                specs["material"] = "Vải"

        # Features từ product summary
        summary = soup.select_one(".product-summary")
        if summary:
            text = summary.get_text().lower()
            feature_patterns = [
                (r"bánh xe.*?360",          "360° Spinner Wheels"),
                (r"khóa số",                "TSA Lock"),
                (r"mở rộng.*?25%",          "Expandable (+25%)"),
                (r"móc treo",               "Hanging Hook"),
                (r"góc bo kim loại",        "Metal Corner Guards"),
                (r"tay kéo.*?chắc chắn",   "Sturdy Handle"),
                (r"bảo mật",               "Security Lock"),
                (r"chống trầy",            "Scratch Resistant"),
                (r"chịu lực",              "Durable"),
                (r"không gây tiếng ồn",    "Silent Wheels"),
            ]
            for pattern, feature_name in feature_patterns:
                if re.search(pattern, text):
                    specs["features"].append(feature_name)

        # Warranty
        page_text = soup.get_text().lower()
        match = re.search(r"bảo hành[:\s]*(\d+)\s*năm", page_text)
        if match:
            specs["warranty"] = f"{match.group(1)} năm"

        return specs, variants

    def _extract_variants_from_table(self, soup: BeautifulSoup) -> list[ProductVariant]:
        """Extract variants từ HTML table."""
        variants = []

        for table in soup.find_all("table"):
            table_text = table.get_text().lower()
            if not any(kw in table_text for kw in ["size", "kích thước", "trọng lượng", "dung tích"]):
                continue

            rows = table.find_all("tr")
            if len(rows) < 2:
                continue

            headers = [th.get_text(strip=True) for th in rows[0].find_all(["th", "td"])]
            size_columns = [
                i for i, h in enumerate(headers[1:], 1)
                if re.search(r"\d+\s*inch|size", h.lower())
            ] or list(range(1, len(headers)))

            # Khởi tạo variants theo số cột
            for col_idx in size_columns:
                if col_idx < len(headers):
                    variant = ProductVariant()
                    match = re.search(r'(\d+)\s*inch|(\d+)\s*"', headers[col_idx])
                    if match:
                        variant.size = f"{match.group(1) or match.group(2)} inch"
                    variants.append(variant)

            # Điền data vào từng variant
            for row in rows[1:]:
                cells = row.find_all(["td", "th"])
                if len(cells) < 2:
                    continue

                label = cells[0].get_text(strip=True).lower()

                for i, col_idx in enumerate(size_columns):
                    if col_idx >= len(cells) or i >= len(variants):
                        continue

                    value = cells[col_idx].get_text(strip=True)

                    if "kích thước" in label or "dimension" in label:
                        m = re.search(r"(\d+)\s*[x×]\s*(\d+)\s*[x×]\s*(\d+)", value)
                        if m:
                            variants[i].dimensions = f"{m.group(1)}x{m.group(2)}x{m.group(3)}cm"

                    elif "trọng lượng" in label or "weight" in label:
                        m = re.search(r"([0-9.,]+)\s*(kg|g)", value)
                        if m:
                            variants[i].weight = f"{m.group(1)}{m.group(2)}"

                    elif "dung tích" in label or "capacity" in label:
                        m = re.search(r"([0-9.,]+)\s*l", value.lower())
                        if m:
                            variants[i].capacity = f"{m.group(1)}L"

                    elif "size" in label and not variants[i].size:
                        m = re.search(r'(\d+)\s*inch|(\d+)\s*"', value)
                        if m:
                            variants[i].size = f"{m.group(1) or m.group(2)} inch"

        return [v for v in variants if v.size or v.dimensions or v.weight or v.capacity]

    # ------------------------------------------------------------------
    # Private — utils
    # ------------------------------------------------------------------

    def _generate_id(self, title: str, url: str) -> str:
        content = f"{title}{url}".encode("utf-8")
        return f"HP_{hashlib.md5(content).hexdigest()[:8].upper()}"