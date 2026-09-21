from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse


AMAZON_HOSTS = {"amazon.eg", "www.amazon.eg"}
ASIN_PATTERNS = (
    re.compile(r"/(?:dp|product)/([A-Z0-9]{10})(?:[/?#]|$)", re.IGNORECASE),
    re.compile(r"/gp/product/([A-Z0-9]{10})(?:[/?#]|$)", re.IGNORECASE),
)


@dataclass(slots=True)
class Deal:
    asin: str
    url: str
    title: str | None = None
    price: float | None = None
    old_price: float | None = None
    image_url: str | None = None
    id: int | None = None
    status: str = "draft"
    scheduled_at: str | None = None
    telegram_message_id: int | None = None

    @property
    def discount_percent(self) -> int | None:
        if not self.price or not self.old_price or self.old_price <= self.price:
            return None
        return round((self.old_price - self.price) / self.old_price * 100)


def _amazon_host(url: str) -> str:
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in AMAZON_HOSTS:
        raise ValueError("الرابط لازم يكون من Amazon Egypt")
    return host


def extract_asin(url: str) -> str:
    _amazon_host(url)
    path = urlparse(url).path
    for pattern in ASIN_PATTERNS:
        match = pattern.search(path)
        if match:
            return match.group(1).upper()
    raise ValueError("مش قادر أحدد ASIN من رابط المنتج")


def build_affiliate_url(asin: str, amazon_tag: str) -> str:
    if not amazon_tag:
        raise ValueError("AMAZON_TAG مش موجود")
    if not re.fullmatch(r"[A-Z0-9]{10}", asin, re.IGNORECASE):
        raise ValueError("ASIN غير صالح")
    return f"https://www.amazon.eg/dp/{asin.upper()}?tag={amazon_tag}"


def _parse_amount(value: str) -> float:
    cleaned = value.replace(",", "").replace("ج.م", "").replace("EGP", "").strip()
    try:
        amount = float(cleaned)
    except ValueError as exc:
        raise ValueError(f"سعر غير صالح: {value}") from exc
    if amount <= 0:
        raise ValueError("السعر لازم يكون أكبر من صفر")
    return amount


def parse_submission(text: str, amazon_tag: str) -> Deal:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        raise ValueError("ابعت رابط المنتج")

    source_url = next((line for line in lines if line.startswith(("http://", "https://"))), None)
    if not source_url:
        raise ValueError("مش لاقي رابط في الرسالة")

    asin = extract_asin(source_url)
    fields: dict[str, str] = {}
    aliases = {
        "اسم": "title",
        "العنوان": "title",
        "title": "title",
        "السعر": "price",
        "price": "price",
        "قبل": "old_price",
        "السعر القديم": "old_price",
        "old price": "old_price",
        "صورة": "image_url",
        "image": "image_url",
    }
    for line in lines:
        if ":" not in line or line == source_url:
            continue
        key, value = (part.strip() for part in line.split(":", 1))
        normalized = aliases.get(key.lower())
        if normalized and value:
            fields[normalized] = value

    price = _parse_amount(fields["price"]) if "price" in fields else None
    old_price = _parse_amount(fields["old_price"]) if "old_price" in fields else None
    image_url = fields.get("image_url")
    if image_url:
        parsed_image = urlparse(image_url)
        if parsed_image.scheme not in {"http", "https"}:
            raise ValueError("رابط الصورة غير صالح")

    title = fields.get("title")
    if title and len(title) > 180:
        raise ValueError("اسم المنتج لازم يكون 180 حرف أو أقل")

    return Deal(
        asin=asin,
        url=build_affiliate_url(asin, amazon_tag),
        title=title,
        price=price,
        old_price=old_price,
        image_url=image_url,
    )


def _format_price(value: float) -> str:
    return f"{value:,.0f}" if value.is_integer() else f"{value:,.2f}"


def build_post(deal: Deal) -> str:
    lines = ["🔥 لقطة جديدة"]
    if deal.title:
        lines.extend(["", f"🛍 {deal.title}"])
    if deal.price:
        lines.extend(["", f"💰 السعر: {_format_price(deal.price)} ج.م"])
    if deal.old_price and deal.old_price > (deal.price or 0):
        lines.append(f"🏷 بدلًا من: {_format_price(deal.old_price)} ج.م")
    if deal.discount_percent:
        lines.append(f"⚡ خصم حوالي {deal.discount_percent}%")
    lines.extend(
        [
            "",
            "🛒 شوف العرض على Amazon 👇",
            deal.url,
            "",
            "قد نحصل على عمولة عند الشراء من خلال الرابط.",
            "الأسعار والتوفر قد يتغيران.",
        ]
    )
    return "\n".join(lines)


class DealStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._create_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _create_schema(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS deals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    asin TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT,
                    price REAL,
                    old_price REAL,
                    image_url TEXT,
                    status TEXT NOT NULL DEFAULT 'draft',
                    owner_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    scheduled_at TEXT,
                    published_at TEXT,
                    telegram_message_id INTEGER
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_deals_queue ON deals(status, scheduled_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_deals_asin_created ON deals(asin, created_at)"
            )

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Deal:
        return Deal(
            id=row["id"],
            asin=row["asin"],
            url=row["url"],
            title=row["title"],
            price=row["price"],
            old_price=row["old_price"],
            image_url=row["image_url"],
            status=row["status"],
            scheduled_at=row["scheduled_at"],
            telegram_message_id=row["telegram_message_id"],
        )

    def get(self, deal_id: int) -> Deal | None:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM deals WHERE id = ?", (deal_id,)).fetchone()
        return self._from_row(row) if row else None

    def add_or_get(self, deal: Deal, owner_id: int) -> tuple[Deal, bool]:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM deals
                WHERE asin = ? AND created_at >= ? AND status != 'cancelled'
                ORDER BY id DESC LIMIT 1
                """,
                (deal.asin, cutoff),
            ).fetchone()
            if row:
                return self._from_row(row), False

            cursor = connection.execute(
                """
                INSERT INTO deals (
                    asin, url, title, price, old_price, image_url, owner_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    deal.asin,
                    deal.url,
                    deal.title,
                    deal.price,
                    deal.old_price,
                    deal.image_url,
                    owner_id,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            deal_id = cursor.lastrowid
        return replace(deal, id=deal_id), True

    def approve(self, deal_id: int, scheduled_at: datetime | None = None) -> None:
        when = scheduled_at or datetime.now(timezone.utc)
        when = when.astimezone(timezone.utc)
        with self._connect() as connection:
            connection.execute(
                "UPDATE deals SET status = 'approved', scheduled_at = ? WHERE id = ? AND status = 'draft'",
                (when.isoformat(), deal_id),
            )

    def cancel(self, deal_id: int) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE deals SET status = 'cancelled' WHERE id = ? AND status IN ('draft', 'approved')",
                (deal_id,),
            )

    def due_offers(self, limit: int = 5) -> list[Deal]:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM deals
                WHERE status = 'approved' AND scheduled_at <= ?
                ORDER BY scheduled_at, id LIMIT ?
                """,
                (now, limit),
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def list_pending(self, limit: int = 10) -> list[Deal]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM deals WHERE status IN ('draft', 'approved')
                ORDER BY id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def mark_published(self, deal_id: int, message_id: int) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE deals SET status = 'published', published_at = ?, telegram_message_id = ?
                WHERE id = ? AND status = 'approved'
                """,
                (datetime.now(timezone.utc).isoformat(), message_id, deal_id),
            )
