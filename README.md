# 🛒 Lo2ta Bot

> A Telegram bot that posts affiliate deals for Lo2ta, with an auto-generated Arabic deal card image.

## Features
- Turns a product link into a ready post
- Generates a deal card image with correct Arabic text (Pillow + reshaper + bidi)
- Scheduled posting with the job queue
- Inline buttons to the deal

## Tech
Python · python-telegram-bot · httpx · Pillow

## Run it
```bash
pip install -r requirements.txt
# put BOT_TOKEN etc. in .env
python bot.py
```

---
Built by [Ahmed Mostafa](https://github.com/ahmedmostafa147)
