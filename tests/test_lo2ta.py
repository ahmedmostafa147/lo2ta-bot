import tempfile
import unittest
from pathlib import Path

from lo2ta import (
    Deal,
    DealStore,
    build_affiliate_url,
    build_post,
    extract_asin,
    parse_submission,
)


class AmazonLinkTests(unittest.TestCase):
    def test_extracts_asin_from_supported_amazon_urls(self):
        urls = [
            "https://www.amazon.eg/dp/B0ABCDEFGH",
            "https://amazon.eg/gp/product/B0ABCDEFGH?ref_=abc",
            "https://www.amazon.eg/product/B0ABCDEFGH",
        ]

        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(extract_asin(url), "B0ABCDEFGH")

    def test_rejects_non_amazon_hosts(self):
        with self.assertRaisesRegex(ValueError, "Amazon"):
            extract_asin("https://evil.example/dp/B0ABCDEFGH")

    def test_does_not_guess_arbitrary_ten_character_paths(self):
        with self.assertRaisesRegex(ValueError, "ASIN"):
            extract_asin("https://www.amazon.eg/s?k=ABCDEFGHIJ")

    def test_builds_egypt_affiliate_url(self):
        self.assertEqual(
            build_affiliate_url("B0ABCDEFGH", "lo2ta-21"),
            "https://www.amazon.eg/dp/B0ABCDEFGH?tag=lo2ta-21",
        )


class SubmissionTests(unittest.TestCase):
    def test_parses_structured_arabic_submission(self):
        deal = parse_submission(
            "\n".join(
                [
                    "https://www.amazon.eg/dp/B0ABCDEFGH",
                    "اسم: شاحن سريع 20 وات",
                    "السعر: 499",
                    "قبل: 699",
                ]
            ),
            "lo2ta-21",
        )

        self.assertEqual(deal.title, "شاحن سريع 20 وات")
        self.assertEqual(deal.price, 499)
        self.assertEqual(deal.old_price, 699)
        self.assertEqual(deal.discount_percent, 29)

    def test_plain_link_remains_supported(self):
        deal = parse_submission(
            "https://www.amazon.eg/dp/B0ABCDEFGH",
            "lo2ta-21",
        )

        self.assertEqual(deal.asin, "B0ABCDEFGH")
        self.assertIsNone(deal.price)

    def test_post_contains_prices_discount_and_disclosure(self):
        post = build_post(
            Deal(
                asin="B0ABCDEFGH",
                url="https://www.amazon.eg/dp/B0ABCDEFGH?tag=lo2ta-21",
                title="شاحن سريع",
                price=499,
                old_price=699,
            )
        )

        self.assertIn("شاحن سريع", post)
        self.assertIn("499", post)
        self.assertIn("699", post)
        self.assertIn("29%", post)
        self.assertIn("عمولة", post)


class DealStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = DealStore(Path(self.temp_dir.name) / "test.db")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_duplicate_active_asin_returns_existing_offer(self):
        deal = Deal(
            asin="B0ABCDEFGH",
            url="https://www.amazon.eg/dp/B0ABCDEFGH?tag=lo2ta-21",
        )

        first, created_first = self.store.add_or_get(deal, owner_id=10)
        second, created_second = self.store.add_or_get(deal, owner_id=10)

        self.assertTrue(created_first)
        self.assertFalse(created_second)
        self.assertEqual(first.id, second.id)

    def test_approving_offer_adds_it_to_due_queue(self):
        deal, _ = self.store.add_or_get(
            Deal(
                asin="B0ABCDEFGH",
                url="https://www.amazon.eg/dp/B0ABCDEFGH?tag=lo2ta-21",
            ),
            owner_id=10,
        )

        self.store.approve(deal.id)
        due = self.store.due_offers(limit=5)

        self.assertEqual([offer.id for offer in due], [deal.id])
        self.assertEqual(due[0].status, "approved")


if __name__ == "__main__":
    unittest.main()
