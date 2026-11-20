import unittest
from scrapers.base import parse_price, extract_coupon_discount


class TestPriceParser(unittest.TestCase):
    """
    Test suite for parse_price in scrapers/base.py.
    """

    def test_comma_decimal_formats(self):
        cases = [
            ("21,14 €", 21.14),
            ("21,14€", 21.14),
            ("1.419,00 €", 1419.00),
            ("1.419,50 €", 1419.50),
            ("1419,00 €", 1419.00),
            ("9,99 €", 9.99),
            ("0,99 €", 0.99),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                val = parse_price(raw)
                self.assertAlmostEqual(val, expected, places=2)

    def test_dot_decimal_formats(self):
        cases = [
            ("21.14 €", 21.14),
            ("1,419.00 €", 1419.00),
            ("1419.50 €", 1419.50),
            ("1200.00", 1200.00),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                val = parse_price(raw)
                self.assertAlmostEqual(val, expected, places=2)

    def test_integer_formats(self):
        cases = [
            ("21 €", 21.0),
            ("1419 €", 1419.0),
            ("1.419 €", 1419.0),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                val = parse_price(raw)
                self.assertAlmostEqual(val, expected, places=2)

    def test_space_thousands_separator_formats(self):
        cases = [
            ("1 479,00 €", 1479.00),
            ("1\u202f479,00 €", 1479.00),
            ("1 279€", 1279.00),
            ("1 279 €", 1279.00),
            ("2 979,00 €", 2979.00),
            ("1 099,00 €", 1099.00),
            ("1 384,65€", 1384.65),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                val = parse_price(raw)
                self.assertAlmostEqual(val, expected, places=2)

    def test_invalid_and_empty_formats(self):
        cases = [
            "",
            "N/A",
            "Gratis",
            "0 €",
            "-10 €",
            None,
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                val = parse_price(raw)
                self.assertIsNone(val)


class TestCouponParser(unittest.TestCase):
    """
    Test suite for extract_coupon_discount in scrapers/base.py.
    """

    def test_direct_voucher_prices(self):
        cases = [
            (109.99, "You pay €99.99 with voucher", 99.99),
            (109.99, "Paghi 99,99 € con coupon", 99.99),
            (109.99, "Paga 99,99 € con coupon", 99.99),
            (109.99, "Pagas 99,99 € con cupón", 99.99),
            (129.00, "Paga € 114.50 con voucher", 114.50),
            (149.99, "Payez 129,99 € avec coupon", 129.99),
        ]
        for base_p, text, expected_p in cases:
            with self.subTest(text=text):
                final_p, note = extract_coupon_discount(base_p, text)
                self.assertAlmostEqual(final_p, expected_p, places=2)
                self.assertIsNotNone(note)

    def test_fixed_amount_coupons(self):
        cases = [
            (109.99, "Applica coupon da 10 €", 99.99),
            (109.99, "Risparmia 10,00 € con coupon", 99.99),
            (89.90, "Save €15.00 with voucher", 74.90),
            (250.00, "Applica voucher di 30 € al check-out", 220.00),
        ]
        for base_p, text, expected_p in cases:
            with self.subTest(text=text):
                final_p, note = extract_coupon_discount(base_p, text)
                self.assertAlmostEqual(final_p, expected_p, places=2)
                self.assertIsNotNone(note)

    def test_percentage_coupons(self):
        cases = [
            (100.00, "Applica coupon del 10%", 90.00),
            (200.00, "Risparmia il 15% con coupon", 170.00),
            (50.00, "Save 20% with voucher", 40.00),
        ]
        for base_p, text, expected_p in cases:
            with self.subTest(text=text):
                final_p, note = extract_coupon_discount(base_p, text)
                self.assertAlmostEqual(final_p, expected_p, places=2)
                self.assertIsNotNone(note)

    def test_multi_buy_exclusions(self):
        cases = [
            (109.99, "Risparmia 5% ogni 2 o più"),
            (75.99, "Risparmia il 10% acquistando 3 articoli"),
            (49.99, "Risparmia 5% su 2 articoli"),
        ]
        for base_p, text in cases:
            with self.subTest(text=text):
                final_p, note = extract_coupon_discount(base_p, text)
                self.assertEqual(final_p, base_p)
                self.assertIsNone(note)


if __name__ == "__main__":
    unittest.main()
