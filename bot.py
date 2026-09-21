import os
import re
import httpx

from dotenv import load_dotenv
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
AMAZON_TAG = os.getenv("AMAZON_TAG")
CHANNEL_ID = os.getenv("CHANNEL_ID")


async def make_affiliate_link(url: str) -> str:

    # فك Amazon short link
    if "link.amazon" in url:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=15
        ) as client:
            response = await client.get(url)
            url = str(response.url)

    patterns = [
        r"/dp/([A-Z0-9]{10})",
        r"/gp/product/([A-Z0-9]{10})",
        r"/product/([A-Z0-9]{10})",
    ]

    asin = None

    for pattern in patterns:
        match = re.search(pattern, url, re.IGNORECASE)

        if match:
            asin = match.group(1).upper()
            break

    if not asin:
        match = re.search(
            r"([A-Z0-9]{10})",
            url,
            re.IGNORECASE
        )

        if match:
            asin = match.group(1).upper()

    if not asin:
        raise ValueError("مش قادر أحدد المنتج من اللينك")

    return (
        f"https://www.amazon.eg/dp/"
        f"{asin}?tag={AMAZON_TAG}"
    )


async def handle_message(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    url = update.message.text.strip()

    try:

        affiliate_url = await make_affiliate_link(url)

        # نخزن اللينك مؤقتًا للمستخدم
        context.user_data["affiliate_url"] = affiliate_url

        keyboard = [
            [
                InlineKeyboardButton(
                    "🚀 نشر في لقطة",
                    callback_data="publish"
                )
            ],
            [
                InlineKeyboardButton(
                    "❌ إلغاء",
                    callback_data="cancel"
                )
            ]
        ]

        await update.message.reply_text(
            f"""
🔥 لقطة جاهزة

🛒 شوف العرض على Amazon 👇

{affiliate_url}

قد نحصل على عمولة عند الشراء من خلال الرابط.
""",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    except Exception as e:

        await update.message.reply_text(
            f"حصلت مشكلة: {e}"
        )


async def button_handler(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    await query.answer()

    if query.data == "cancel":

        await query.edit_message_text(
            "تم إلغاء العرض."
        )

        return

    if query.data == "publish":

        affiliate_url = context.user_data.get(
            "affiliate_url"
        )

        if not affiliate_url:

            await query.edit_message_text(
                "العرض انتهت صلاحيته. ابعت اللينك تاني."
            )

            return

        post = f"""
🔥 لقطة جديدة

🛒 شوف العرض على Amazon 👇

{affiliate_url}

قد نحصل على عمولة عند الشراء من خلال الرابط.
"""

        await context.bot.send_message(
            chat_id=CHANNEL_ID,
            text=post
        )

        await query.edit_message_text(
            "✅ اتنشر في قناة لقطة"
        )


def main():

    if not BOT_TOKEN:
        raise ValueError(
            "TELEGRAM_BOT_TOKEN مش موجود"
        )

    if not CHANNEL_ID:
        raise ValueError(
            "CHANNEL_ID مش موجود"
        )

    app = (
        Application
        .builder()
        .token(BOT_TOKEN)
        .build()
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_message
        )
    )

    app.add_handler(
        CallbackQueryHandler(button_handler)
    )

    print("Lo2ta Bot is running...")

    app.run_polling()


if __name__ == "__main__":
    main()