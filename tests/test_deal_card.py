import io
import unittest

from PIL import Image

from deal_card import render_deal_card
from lo2ta import Deal


class DealCardTests(unittest.TestCase):
    def test_renders_square_png_with_product_image(self):
        product = Image.new("RGB", (500, 700), "white")
        product_bytes = io.BytesIO()
        product.save(product_bytes, format="PNG")
        deal = Deal(
            asin="B0ABCDEFGH",
            url="https://www.amazon.eg/dp/B0ABCDEFGH?tag=lo2ta-21",
            title="حليب كامل الدسم 900 مل",
            price=37.99,
            old_price=46,
        )

        result = render_deal_card(deal, product_bytes.getvalue())
        rendered = Image.open(io.BytesIO(result))

        self.assertEqual(rendered.format, "PNG")
        self.assertEqual(rendered.size, (1080, 1080))

    def test_renders_without_product_image(self):
        deal = Deal(
            asin="B0ABCDEFGH",
            url="https://www.amazon.eg/dp/B0ABCDEFGH?tag=lo2ta-21",
            title="منتج مميز بسعر ممتاز لفترة محدودة",
            price=499,
        )

        result = render_deal_card(deal)

        self.assertGreater(len(result), 10_000)

    def test_requires_useful_content(self):
        deal = Deal(
            asin="B0ABCDEFGH",
            url="https://www.amazon.eg/dp/B0ABCDEFGH?tag=lo2ta-21",
        )

        with self.assertRaisesRegex(ValueError, "عنوان أو سعر"):
            render_deal_card(deal)


if __name__ == "__main__":
    unittest.main()
