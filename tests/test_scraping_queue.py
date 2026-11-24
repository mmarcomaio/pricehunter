import unittest
import time
from unittest.mock import patch, MagicMock
from database import add_item, get_item, update_item_status, delete_item, cleanup_stale_scraping_status
from scrapers.manager import (
    enqueue_item_scrape, enqueue_scrape_all, get_scraping_status,
    _scraping_queue, _enqueued_items, _queue_lock
)
from app import app
from scheduler import stop_scheduler


class TestScrapingQueue(unittest.TestCase):
    def setUp(self):
        stop_scheduler()
        self.test_item_ids = []
        self.client = app.test_client()

        # Start mocking before touching queue
        self.scrape_patcher = patch("scrapers.manager.run_sync_scrape_item", return_value={"success": True})
        self.mock_scrape = self.scrape_patcher.start()

        # Drain any residual jobs from queue while patched
        while not _scraping_queue.empty():
            try:
                _scraping_queue.get_nowait()
                _scraping_queue.task_done()
            except Exception:
                pass
        with _queue_lock:
            _enqueued_items.clear()

        # Wait until worker becomes completely idle
        deadline = time.time() + 2.0
        while time.time() < deadline:
            st = get_scraping_status()
            if not st["is_scraping"]:
                break
            time.sleep(0.05)

    def tearDown(self):
        # Drain queue while still patched so worker never runs unmocked Playwright
        while not _scraping_queue.empty():
            try:
                _scraping_queue.get_nowait()
                _scraping_queue.task_done()
            except Exception:
                pass
        with _queue_lock:
            _enqueued_items.clear()

        deadline = time.time() + 2.0
        while time.time() < deadline:
            status = get_scraping_status()
            if not status["is_scraping"]:
                break
            time.sleep(0.02)

        self.scrape_patcher.stop()

        for i_id in self.test_item_ids:
            try:
                delete_item(i_id)
            except Exception:
                pass

    def test_cleanup_stale_scraping_status_includes_queued(self):
        """Verify cleanup_stale_scraping_status resets both 'scraping' and 'queued' to 'pending'."""
        id1 = add_item("test queue clean 1", 100.0, status="queued")
        id2 = add_item("test queue clean 2", 150.0, status="scraping")
        self.test_item_ids.extend([id1, id2])

        cleanup_stale_scraping_status()

        it1 = get_item(id1)
        it2 = get_item(id2)
        self.assertEqual(it1["status"], "pending")
        self.assertEqual(it2["status"], "pending")

    def test_duplicate_enqueue_prevention(self):
        """Verify that enqueuing the exact same item multiple times does not create duplicates."""
        item_id = add_item("test dedup item", 250.0, status="pending")
        self.test_item_ids.append(item_id)

        self.mock_scrape.side_effect = lambda x: time.sleep(0.2)

        # First enqueue
        res1 = enqueue_item_scrape(item_id)
        self.assertTrue(res1)

        # Rapid duplicate enqueue
        res2 = enqueue_item_scrape(item_id)
        self.assertTrue(res2)

        st = get_scraping_status()
        all_queued = st.get("queued_item_ids", [])
        self.assertLessEqual(all_queued.count(item_id), 1)

    def test_rapid_multiple_items_enqueued_safely(self):
        """Verify that adding multiple items rapidly marks later items as 'queued' and processes sequentially."""
        ids = []
        for i in range(4):
            it_id = add_item(f"test item {i}", 100.0 + i, status="pending")
            ids.append(it_id)
            self.test_item_ids.append(it_id)

        processed_order = []

        def fake_scrape(i_id):
            processed_order.append(i_id)
            time.sleep(0.05)
            return {"success": True}

        self.mock_scrape.side_effect = fake_scrape

        # Enqueue all 4 items rapidly
        for it_id in ids:
            enqueue_item_scrape(it_id)

        # Check status: queue length should reflect pending jobs
        st = get_scraping_status()
        self.assertTrue(st["is_scraping"] or st["queue_length"] > 0)

        # Wait for worker to finish processing all 4 items
        max_wait = 5.0
        start = time.time()
        while time.time() - start < max_wait:
            if len(processed_order) == len(ids):
                break
            time.sleep(0.05)

        self.assertEqual(processed_order, ids, "All items should be processed sequentially in FIFO order")

    def test_flask_api_rapid_add_items(self):
        """Verify POST /api/items handles rapid concurrent additions without failing or throwing errors."""
        created_ids = []

        for name in ["Samsung S25", "Samsung S26", "Samsung S27"]:
            resp = self.client.post("/api/items", json={
                "query": name,
                "target_price": 799.0,
                "auto_scrape": True
            })
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertTrue(data.get("success"))
            item_id = data.get("item_id")
            created_ids.append(item_id)
            self.test_item_ids.append(item_id)

        status_resp = self.client.get("/api/status")
        self.assertEqual(status_resp.status_code, 200)
        st_data = status_resp.get_json()
        self.assertIn("is_scraping", st_data)
        self.assertIn("queued_count", st_data)

    def test_flask_api_scrape_item_endpoint(self):
        """Verify POST /api/items/<id>/scrape enqueues item and returns immediately with success."""
        item_id = add_item("test manual scrape trigger", 300.0, status="active")
        self.test_item_ids.append(item_id)

        resp = self.client.post(f"/api/items/{item_id}/scrape")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data.get("success"))
        self.assertIn("coda", data.get("message", "").lower())

    def test_render_index_and_detail_templates(self):
        """Ensure Jinja2 templates index.html and item_detail.html compile and render properly."""
        item_id = add_item("template test item", 499.0, status="queued")
        self.test_item_ids.append(item_id)

        resp_index = self.client.get("/")
        self.assertEqual(resp_index.status_code, 200)
        self.assertIn(b"template test item", resp_index.data)

        resp_detail = self.client.get(f"/item/{item_id}")
        self.assertEqual(resp_detail.status_code, 200)
        self.assertIn(b"template test item", resp_detail.data)

    def test_excluded_keywords_api_flow(self):
        """Verify adding and updating an item with excluded_keywords via Flask API."""
        resp = self.client.post("/api/items", json={
            "query": "samsung s25",
            "target_price": 500.0,
            "excluded_keywords": "fe plus ultra",
            "auto_scrape": False
        })
        self.assertEqual(resp.status_code, 200)
        item_id = resp.get_json()["item_id"]
        self.test_item_ids.append(item_id)

        it = get_item(item_id)
        self.assertEqual(it["excluded_keywords"], "fe plus ultra")

        # Test updating excluded keywords via PUT
        resp_update = self.client.put(f"/api/items/{item_id}", json={
            "query": "samsung s25",
            "target_price": 550.0,
            "excluded_keywords": "fe"
        })
        self.assertEqual(resp_update.status_code, 200)
        it_updated = get_item(item_id)
        self.assertEqual(it_updated["excluded_keywords"], "fe")


if __name__ == "__main__":
    unittest.main()
