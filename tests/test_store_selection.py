import unittest
import sqlite3
from database import (
    init_db, add_item, get_item,
    get_global_enabled_stores, set_global_enabled_stores,
    get_item_effective_stores, update_item_stores, toggle_item_store,
    ALL_STORE_IDS
)
from scrapers.manager import ScraperManager
import asyncio


class TestStoreSelection(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        init_db()
        set_global_enabled_stores(ALL_STORE_IDS)

    def test_global_enabled_stores_defaults(self):
        """Verify default global enabled stores includes all 7 stores."""
        stores = get_global_enabled_stores()
        self.assertEqual(len(stores), 7)
        self.assertIn("amazon.it", stores)
        self.assertIn("amazon.fr", stores)
        self.assertIn("dealabs.com", stores)
        self.assertIn("cdiscount.com", stores)

    def test_set_global_enabled_stores(self):
        """Verify updating global enabled stores filters invalid and persists."""
        custom = ["amazon.it", "amazon.fr", "dealabs.com", "fake_store.com"]
        saved = set_global_enabled_stores(custom)
        self.assertEqual(saved, ["amazon.it", "amazon.fr", "dealabs.com"])
        
        current = get_global_enabled_stores()
        self.assertEqual(current, ["amazon.it", "amazon.fr", "dealabs.com"])

        # Reset back to all stores
        set_global_enabled_stores(ALL_STORE_IDS)

    def test_item_effective_stores_fallback_and_override(self):
        """Verify item inherits global stores unless specifically overridden."""
        set_global_enabled_stores(["amazon.it", "amazon.fr", "dealabs.com"])
        
        # Item with no custom stores
        item_id = add_item("test query", 100.0)
        effective = get_item_effective_stores(item_id)
        self.assertEqual(effective, ["amazon.it", "amazon.fr", "dealabs.com"])

        # Override item with custom stores
        update_item_stores(item_id, ["amazon.it", "boulanger.com"])
        custom_effective = get_item_effective_stores(item_id)
        self.assertEqual(custom_effective, ["amazon.it", "boulanger.com"])

        # Toggle store for item
        res = toggle_item_store(item_id, "dealabs.com")
        self.assertTrue(res["is_enabled"])
        self.assertIn("dealabs.com", res["enabled_stores"])

        # Toggle it back off
        res2 = toggle_item_store(item_id, "dealabs.com")
        self.assertFalse(res2["is_enabled"])
        self.assertNotIn("dealabs.com", res2["enabled_stores"])

        # Reset item to inherit global
        update_item_stores(item_id, None)
        self.assertEqual(get_item_effective_stores(item_id), ["amazon.it", "amazon.fr", "dealabs.com"])

        # Reset global
        set_global_enabled_stores(ALL_STORE_IDS)

    async def test_scraper_manager_skips_disabled_stores(self):
        """
        Verify that ScraperManager respects effective stores and does not execute
        disabled scrapers.
        """
        # Create item enabled ONLY for Dealabs
        item_id = add_item("test s340 item", 200.0, enabled_stores=["dealabs.com"])
        effective = get_item_effective_stores(item_id)
        self.assertEqual(effective, ["dealabs.com"])

        manager = ScraperManager()
        # Mock scrapers to avoid network calls
        executed = []
        for s in manager.scrapers:
            orig_domain = s.domain
            async def mock_scrape(query, page, domain=orig_domain, name=s.name, **kwargs):
                executed.append(domain)
                return {"store": name, "available": True, "price": 99.0, "currency": "€", "title": "Test Title", "url": "https://dealabs.com/test"}
            s.scrape = mock_scrape

        # Run scrape_single_item
        await manager.scrape_single_item(item_id)

        # Assert ONLY dealabs was executed! Amazon and Boulanger must have been skipped.
        self.assertEqual(executed, ["dealabs.com"], f"Only dealabs should be executed, but got: {executed}")

    def test_recalculate_item_best_price_immediate_update(self):
        """
        Verify that excluding stores immediately recalculates best_price
        without requiring a re-scan.
        """
        from database import save_store_results, recalculate_item_best_price
        
        item_id = add_item("Google Pixel 11", 500.0)
        # Mock 3 store results
        mock_results = [
            {"store": "Dealabs", "price": 429.0, "currency": "€", "url": "https://dealabs.com/1", "image_url": "", "available": True, "error_message": None},
            {"store": "Amazon.fr", "price": 649.0, "currency": "€", "url": "https://amazon.fr/1", "image_url": "", "available": True, "error_message": None},
            {"store": "Amazon.it", "price": 679.0, "currency": "€", "url": "https://amazon.it/1", "image_url": "", "available": True, "error_message": None},
        ]
        save_store_results(item_id, mock_results)
        
        # Initial recalculation: all stores enabled -> Dealabs 429.0€
        best = recalculate_item_best_price(item_id)
        self.assertEqual(best["price"], 429.0)
        self.assertEqual(best["store"], "Dealabs")
        
        # User excludes Dealabs for this item -> Amazon.fr at 649.0€ becomes best price immediately!
        update_item_stores(item_id, ["amazon.fr", "amazon.it"])
        item_after = get_item(item_id)
        self.assertEqual(item_after["best_price"], 649.0, "Excluding Dealabs must immediately update best_price to Amazon.fr 649.0€")
        self.assertEqual(item_after["best_store"], "Amazon.fr")

        # User excludes Amazon.fr -> Amazon.it at 679.0€ becomes best price immediately!
        update_item_stores(item_id, ["amazon.it"])
        item_it_only = get_item(item_id)
        self.assertEqual(item_it_only["best_price"], 679.0)
        self.assertEqual(item_it_only["best_store"], "Amazon.it")

        # User re-enables Dealabs -> 429.0€ restored as best price immediately!
        toggle_item_store(item_id, "dealabs.com")
        item_restored = get_item(item_id)
        self.assertEqual(item_restored["best_price"], 429.0)
        self.assertEqual(item_restored["best_store"], "Dealabs")


if __name__ == "__main__":
    unittest.main()
