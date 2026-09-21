from __future__ import annotations

import asyncio
import io
import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from deal_card import render_deal_card
from lo2ta import Deal, DealStore, build_post, parse_submission


load_dotenv(dotenv_path=Path(__file__).with_name(".env"))

LOGGER = logging.getLogger("lo2ta")
URL_PATTERN = re.compile(r"https?://\S+", re.IGNORECASE)
SHORT_AMAZON_HOSTS = {"link.amazon"}
CAIRO = ZoneInfo("Africa/Cairo")
TRUSTED_IMAGE_SUFFIXES = (".media-amazon.com", ".ssl-images-amazon.com")


def parse_owner_ids(raw: str | None) -> set[int]:
    if not raw or not raw.strip():
        return set()
    try:
        owner_ids = {int(part.strip()) for part in raw.split(",") if part.strip()}
    except ValueError as exc:
        raise ValueError("OWNER_USER_IDS لازم يكون أرقام مفصولة بفواصل") from exc
    if any(owner_id <= 0 for owner_id in owner_ids):
        raise ValueError("OWNER_USER_IDS لازم يحتوي على أرقام موجبة")
    return owner_ids


def parse_schedule_slots(raw: str | None) -> list[str]:
    slots = [part.strip() for part in (raw or "10:00,14:00,19:00").split(",") if part.strip()]
    if not slots:
        raise ValueError("POSTING_TIMES لازم يحتوي على ميعاد واحد على الأقل")
    normalized = []
    for slot in slots:
        match = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", slot)
        if not match:
            raise ValueError(f"ميعاد نشر غير صالح: {slot}")
        normalized.append(f"{int(match.group(1)):02d}:{match.group(2)}")
    return sorted(set(normalized))


def next_schedule_time(now: datetime, slots: list[str]) -> datetime:
    if now.tzinfo is None:
        raise ValueError("now لازم يحتوي على timezone")
    for slot in sorted(slots):
        hour, minute = (int(part) for part in slot.split(":", 1))
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate > now:
            return candidate
    first_hour, first_minute = (int(part) for part in sorted(slots)[0].split(":", 1))
    tomorrow = now + timedelta(days=1)
    return tomorrow.replace(hour=first_hour, minute=first_minute, second=0, microsecond=0)


async def resolve_amazon_url(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host in {"amazon.eg", "www.amazon.eg"}:
        return url
    if host not in SHORT_AMAZON_HOSTS:
        raise ValueError("الرابط لازم يكون من Amazon Egypt")

    async with httpx.AsyncClient(follow_redirects=True, timeout=15) as client:
        response = await client.get(url)
        response.raise_for_status()
    resolved = str(response.url)
    resolved_host = (urlparse(resolved).hostname or "").lower()
    if resolved_host not in {"amazon.eg", "www.amazon.eg"}:
        raise ValueError("الرابط المختصر لم يصل إلى Amazon Egypt")
    return resolved


async def fetch_product_image(url: str | None) -> bytes | None:
    if not url:
        return None
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host.endswith(suffix) for suffix in TRUSTED_IMAGE_SUFFIXES):
        LOGGER.warning("Ignoring untrusted product image host: %s", host)
        return None
    async with httpx.AsyncClient(follow_redirects=False, timeout=15) as client:
        response = await client.get(url)
        response.raise_for_status()
    content_type = response.headers.get("content-type", "").lower()
    if not content_type.startswith("image/"):
        raise ValueError("رابط صورة المنتج لا يعيد صورة")
    if len(response.content) > 8 * 1024 * 1024:
        raise ValueError("صورة المنتج أكبر من 8MB")
    return response.content


async def make_card_file(deal: Deal) -> io.BytesIO | None:
    if not deal.title and not deal.price:
        return None
    try:
        product_bytes = await fetch_product_image(deal.image_url)
        card_bytes = render_deal_card(deal, product_bytes)
    except (ValueError, OSError, httpx.HTTPError):
        LOGGER.warning("Falling back to a card without product image for deal %s", deal.id, exc_info=True)
        card_bytes = render_deal_card(deal)
    card = io.BytesIO(card_bytes)
    card.name = f"lo2ta-{deal.asin}.png"
    return card


def _config(context: ContextTypes.DEFAULT_TYPE) -> dict:
    return context.application.bot_data["config"]


def _store(context: ContextTypes.DEFAULT_TYPE) -> DealStore:
    return context.application.bot_data["store"]


async def require_owner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    owners: set[int] = _config(context)["owner_ids"]
    if user and user.id in owners:
        return True
    if update.callback_query:
        await update.callback_query.answer("غير مصرح لك", show_alert=True)
    elif update.effective_message:
        user_id = user.id if user else "غير معروف"
        await update.effective_message.reply_text(
            f"⛔ البوت خاص بإدارة لقطة.\nTelegram ID: `{user_id}`",
            parse_mode="Markdown",
        )
    return False


async def id_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    del context
    user_id = update.effective_user.id if update.effective_user else "غير معروف"
    await update.effective_message.reply_text(f"Telegram ID بتاعك: `{user_id}`", parse_mode="Markdown")


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_owner(update, context):
        return
    await update.effective_message.reply_text(
        "أهلاً بيك في إدارة لقطة 👋\n\n"
        "ابعت رابط Amazon فقط، أو ابعت بالشكل ده:\n\n"
        "https://www.amazon.eg/dp/ASIN\n"
        "اسم: اسم المنتج\n"
        "السعر: 499\n"
        "قبل: 699\n"
        "صورة: https://...\n\n"
        "/queue — العروض المنتظرة\n"
        "/id — Telegram ID",
    )


async def queue_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_owner(update, context):
        return
    offers = _store(context).list_pending()
    if not offers:
        await update.effective_message.reply_text("الـQueue فاضي ✅")
        return
    lines = ["📋 آخر العروض المنتظرة:"]
    for offer in offers:
        label = offer.title or offer.asin
        schedule = f" — {offer.scheduled_at}" if offer.scheduled_at else ""
        lines.append(f"#{offer.id} — {label} — {offer.status}{schedule}")
    await update.effective_message.reply_text("\n".join(lines))


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_owner(update, context):
        return
    text = (update.effective_message.text or "").strip()
    match = URL_PATTERN.search(text)
    if not match:
        await update.effective_message.reply_text("ابعت رابط Amazon أو استخدم /start لمعرفة الصيغة.")
        return

    try:
        resolved_url = await resolve_amazon_url(match.group(0))
        normalized_text = text[: match.start()] + resolved_url + text[match.end() :]
        deal = parse_submission(normalized_text, _config(context)["amazon_tag"])
        saved, created = _store(context).add_or_get(deal, update.effective_user.id)
        if not created:
            await update.effective_message.reply_text(
                f"⚠️ العرض ده موجود بالفعل برقم #{saved.id} وحالته: {saved.status}"
            )
            return

        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("🚀 نشر الآن", callback_data=f"publish:{saved.id}"),
                    InlineKeyboardButton("🕒 إضافة للجدول", callback_data=f"queue:{saved.id}"),
                ],
                [InlineKeyboardButton("❌ إلغاء", callback_data=f"cancel:{saved.id}")],
            ]
        )
        preview = f"✅ معاينة العرض #{saved.id}\n\n{build_post(saved)}"
        card = await make_card_file(saved)
        if card:
            await update.effective_message.reply_photo(
                photo=card,
                caption=preview,
                reply_markup=keyboard,
            )
        else:
            await update.effective_message.reply_text(
                preview,
                reply_markup=keyboard,
                disable_web_page_preview=False,
            )
    except (ValueError, httpx.HTTPError) as exc:
        await update.effective_message.reply_text(f"❌ {exc}")
    except Exception:
        LOGGER.exception("Unexpected error while preparing a deal")
        await update.effective_message.reply_text("حصلت مشكلة غير متوقعة. راجع الـlogs.")


async def _send_deal(context: ContextTypes.DEFAULT_TYPE, deal: Deal):
    post = build_post(deal)
    channel_id = _config(context)["channel_id"]
    card = await make_card_file(deal)
    if card:
        try:
            return await context.bot.send_photo(chat_id=channel_id, photo=card, caption=post)
        except TelegramError:
            LOGGER.warning("Card failed for deal %s; publishing as text", deal.id, exc_info=True)
    return await context.bot.send_message(chat_id=channel_id, text=post)


async def publish_deal(context: ContextTypes.DEFAULT_TYPE, deal_id: int) -> bool:
    lock: asyncio.Lock = context.application.bot_data["publish_lock"]
    async with lock:
        store = _store(context)
        deal = store.get(deal_id)
        if not deal or deal.status != "approved":
            return False
        message = await _send_deal(context, deal)
        store.mark_published(deal.id, message.message_id)
        return True


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await require_owner(update, context):
        return
    query = update.callback_query
    await query.answer()
    try:
        action, raw_id = query.data.split(":", 1)
        deal_id = int(raw_id)
    except (AttributeError, ValueError):
        await query.edit_message_text("الطلب غير صالح.")
        return

    store = _store(context)
    deal = store.get(deal_id)
    if not deal:
        await query.edit_message_text("العرض غير موجود.")
        return

    if action == "cancel":
        store.cancel(deal_id)
        await query.edit_message_text(f"تم إلغاء العرض #{deal_id}.")
        return

    if action == "queue":
        scheduled = next_schedule_time(datetime.now(CAIRO), _config(context)["posting_times"])
        store.approve(deal_id, scheduled)
        await query.edit_message_text(
            f"✅ العرض #{deal_id} اتضاف للجدول: {scheduled:%Y-%m-%d %H:%M} بتوقيت القاهرة"
        )
        return

    if action == "publish":
        store.approve(deal_id)
        try:
            published = await publish_deal(context, deal_id)
        except Exception:
            LOGGER.exception("Failed to publish deal %s", deal_id)
            await query.edit_message_text(f"❌ فشل نشر العرض #{deal_id}. ما زال محفوظًا للمحاولة.")
            return
        await query.edit_message_text(
            f"✅ اتنشر العرض #{deal_id} في قناة لقطة" if published else "العرض لم يعد جاهزًا للنشر."
        )
        return

    await query.edit_message_text("الإجراء غير معروف.")


async def publish_due_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    for deal in _store(context).due_offers(limit=3):
        try:
            await publish_deal(context, deal.id)
            LOGGER.info("Published scheduled deal %s", deal.id)
        except Exception:
            LOGGER.exception("Failed to publish scheduled deal %s", deal.id)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    del update
    LOGGER.exception("Telegram update failed", exc_info=context.error)


def load_config() -> dict:
    config = {
        "bot_token": os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        "amazon_tag": os.getenv("AMAZON_TAG", "").strip(),
        "channel_id": os.getenv("CHANNEL_ID", "").strip(),
        "owner_ids": parse_owner_ids(os.getenv("OWNER_USER_IDS")),
        "posting_times": parse_schedule_slots(os.getenv("POSTING_TIMES")),
        "database_path": os.getenv("DATABASE_PATH", "lo2ta.db").strip(),
    }
    missing = [key for key in ("bot_token", "amazon_tag", "channel_id") if not config[key]]
    if missing:
        raise ValueError(f"إعدادات ناقصة: {', '.join(missing)}")
    return config


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    )
    # httpx includes the full Telegram Bot API URL (and therefore the token)
    # in INFO logs. Keep transport logs quiet to avoid leaking credentials.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    config = load_config()
    if not config["owner_ids"]:
        LOGGER.warning("OWNER_USER_IDS is empty. Only /id will work until an owner is configured.")

    app = Application.builder().token(config["bot_token"]).build()
    app.bot_data["config"] = config
    app.bot_data["store"] = DealStore(config["database_path"])
    app.bot_data["publish_lock"] = asyncio.Lock()

    app.add_handler(CommandHandler("id", id_command))
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", start_command))
    app.add_handler(CommandHandler("queue", queue_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_error_handler(error_handler)

    if app.job_queue is None:
        raise RuntimeError("ثبت python-telegram-bot[job-queue] لتفعيل الجدولة")
    app.job_queue.run_repeating(publish_due_job, interval=30, first=5, name="publish-due-deals")

    LOGGER.info("Lo2ta Bot is running")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False)


if __name__ == "__main__":
    main()
