# 🛒 Lo2ta Bot

> A Telegram bot that turns an Amazon Egypt link into a ready Arabic deal post for a channel.

## What it does
- Send a link with the name and prices; it adds the affiliate tag and writes the post
- Draws a deal card image with correct Arabic text
- Publish now, or add to a queue that posts at set times
- Only the owner's Telegram accounts can use it
- Tests in `tests/`

## Built with
Python · python-telegram-bot · httpx · Pillow · SQLite

## Run it
Put these in a `.env` file: `TELEGRAM_BOT_TOKEN`, `CHANNEL_ID`, `AMAZON_TAG`, `OWNER_USER_IDS`, `POSTING_TIMES`.

```bash
pip install -r requirements.txt
python bot.py
```

---
Built by [Ahmed Mostafa](https://github.com/ahmedmostafa147)
