from __future__ import annotations

import io
import os
from pathlib import Path

import arabic_reshaper
from PIL import Image, ImageDraw, ImageFont, ImageOps
from bidi.algorithm import get_display

from lo2ta import Deal


WIDTH = 1080
HEIGHT = 1080
NAVY = "#102331"
NAVY_LIGHT = "#18394B"
CYAN = "#45D6E8"
MAGENTA = "#D94CF3"
GOLD = "#FFBE3D"
WHITE = "#FFFFFF"
MUTED = "#B9CAD4"


def _font_path() -> str:
    configured = os.getenv("CARD_FONT_PATH")
    candidates = [
        configured,
        str(Path(__file__).with_name("assets") / "NotoSansArabic-Bold.ttf"),
        "C:/Windows/Fonts/tahomabd.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    raise RuntimeError("لم يتم العثور على خط يدعم العربية. اضبط CARD_FONT_PATH")


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(_font_path(), size=size)


def _format_price(value: float) -> str:
    return f"{value:,.0f}" if value.is_integer() else f"{value:,.2f}"


def _rtl(text: str) -> str:
    return get_display(arabic_reshaper.reshape(text))


def _wrap_rtl(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        candidate = " ".join([*current, word])
        bbox = draw.textbbox((0, 0), _rtl(candidate), font=font)
        if current and bbox[2] - bbox[0] > max_width:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))
    return lines[:2]


def _place_product(canvas: Image.Image, product_bytes: bytes | None) -> None:
    box = (70, 175, 1010, 690)
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(box, radius=36, fill=WHITE)
    if not product_bytes:
        draw.ellipse((430, 315, 650, 535), fill="#EEF4F6")
        draw.text((540, 425), "LO2TA", font=_font(44), fill=NAVY_LIGHT, anchor="mm")
        return

    try:
        product = Image.open(io.BytesIO(product_bytes))
    except (OSError, ValueError) as exc:
        raise ValueError("صورة المنتج غير صالحة") from exc
    if product.width * product.height > 20_000_000:
        raise ValueError("أبعاد صورة المنتج كبيرة جدًا")
    product = product.convert("RGBA")
    product = ImageOps.contain(product, (800, 455), Image.Resampling.LANCZOS)
    x = (WIDTH - product.width) // 2
    y = 205 + (455 - product.height) // 2
    canvas.alpha_composite(product, (x, y))


def render_deal_card(deal: Deal, product_bytes: bytes | None = None) -> bytes:
    if not deal.title and not deal.price:
        raise ValueError("الكارت يحتاج عنوان أو سعر")

    canvas = Image.new("RGBA", (WIDTH, HEIGHT), NAVY)
    draw = ImageDraw.Draw(canvas)

    draw.rounded_rectangle((0, 0, WIDTH - 1, HEIGHT - 1), radius=24, outline=MAGENTA, width=8)
    draw.ellipse((-120, -170, 370, 320), fill="#16394A")
    draw.ellipse((850, 820, 1210, 1180), fill="#16394A")

    draw.text((70, 78), "LO2TA", font=_font(46), fill=CYAN, anchor="lm")
    draw.text((1010, 78), _rtl("عروض تستاهل"), font=_font(42), fill=WHITE, anchor="rm")
    draw.line((70, 132, 1010, 132), fill="#315365", width=2)

    _place_product(canvas, product_bytes)

    if deal.discount_percent:
        draw.rounded_rectangle((90, 205, 300, 295), radius=28, fill=MAGENTA)
        draw.text((230, 250), _rtl("خصم"), font=_font(32), fill=WHITE, anchor="mm")
        draw.text((140, 250), f"{deal.discount_percent}%", font=_font(32), fill=WHITE, anchor="mm")

    title_font = _font(43)
    title = deal.title or "عرض جديد من أمازون"
    title_lines = _wrap_rtl(draw, title, title_font, 900)
    title_y = 748
    for line in title_lines:
        draw.text((990, title_y), _rtl(line), font=title_font, fill=WHITE, anchor="rt")
        title_y += 58

    price_y = max(865, title_y + 8)
    if deal.price:
        draw.text((990, price_y), _rtl("السعر الآن"), font=_font(28), fill=MUTED, anchor="rt")
        draw.text(
            (990, price_y + 40),
            _rtl(f"{_format_price(deal.price)} ج.م"),
            font=_font(58),
            fill=GOLD,
            anchor="rt",
        )
        if deal.old_price and deal.old_price > deal.price:
            old_text = f"بدلًا من {_format_price(deal.old_price)} ج.م"
            draw.text((70, price_y + 54), _rtl(old_text), font=_font(28), fill=MUTED, anchor="lt")

    draw.rounded_rectangle((70, 1010, 1010, 1055), radius=20, fill=CYAN)
    draw.text((540, 1032), _rtl("اضغط على الرابط وشوف العرض قبل ما يخلص"), font=_font(27), fill=NAVY, anchor="mm")

    output = io.BytesIO()
    canvas.convert("RGB").save(output, format="PNG", optimize=True)
    return output.getvalue()
