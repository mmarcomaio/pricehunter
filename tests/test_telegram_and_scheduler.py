import unittest
from datetime import datetime
from notifier import parse_add_command
from scheduler import get_scheduler_info, start_scheduler, update_scheduler_interval
from database import add_item, get_item, update_item_status, update_item_best_price, delete_item


class TestTelegramAndScheduler(unittest.TestCase):
    """
    Test suite for Telegram command parsing, item status management, and scheduler info.
    """

    # --- Telegram Command Parser Tests ---

    def test_parse_add_command_standard_formats(self):
        cases = [
            ("/a sonoff zigbee dongle p 21", "sonoff zigbee dongle p", 21.0),
            ("/a sonoff zigbee dongle p 21.00", "sonoff zigbee dongle p", 21.0),
            ("/a sonoff zigbee dongle p 21,50", "sonoff zigbee dongle p", 21.5),
            ("/a sonoff zigbee dongle p 21€", "sonoff zigbee dongle p", 21.0),
            ("/a sonoff zigbee dongle p 21.99 €", "sonoff zigbee dongle p", 21.99),
            ("/add AirPods Pro 2 199.90", "AirPods Pro 2", 199.90),
            ("/aggiungi PlayStation 5 Slim 449", "PlayStation 5 Slim", 449.0),
        ]
        for cmd, expected_q, expected_p in cases:
            with self.subTest(cmd=cmd):
                q, p = parse_add_command(cmd)
                self.assertEqual(q, expected_q)
                self.assertAlmostEqual(p, expected_p, places=2)

    def test_parse_add_command_pipe_format(self):
        cases = [
            ("/a sonoff zigbee dongle p | 21", "sonoff zigbee dongle p", 21.0),
            ("/a Nintendo Switch OLED - Bianco | 280.00", "Nintendo Switch OLED - Bianco", 280.0),
            ("/add Apple Watch Ultra 2 | 749 €", "Apple Watch Ultra 2", 749.0),
        ]
        for cmd, expected_q, expected_p in cases:
            with self.subTest(cmd=cmd):
                q, p = parse_add_command(cmd)
                self.assertEqual(q, expected_q)
                self.assertAlmostEqual(p, expected_p, places=2)

    def test_parse_add_command_invalid_formats(self):
        invalid_cases = [
            "",
            "/a",
            "/add",
            "/a solo_nome_senza_prezzo",
            "/a -10",
            "/s",
            "/list",
            "messaggio normale senza comando",
        ]
        for cmd in invalid_cases:
            with self.subTest(cmd=cmd):
                q, p = parse_add_command(cmd)
                self.assertIsNone(q)
                self.assertIsNone(p)

    # --- Item Status Management Tests ---

    def test_item_status_transitions(self):
        # 1. Add item with 'scraping' status (as happens when auto_scrape=True)
        item_id = add_item("test status item", 50.0, notes="Unit test", status="scraping")
        self.assertIsNotNone(item_id)

        try:
            item = get_item(item_id)
            self.assertEqual(item["status"], "scraping")

            # 2. Transition to active when best deal is found
            update_item_best_price(
                item_id=item_id,
                best_price=45.0,
                best_store="Amazon.it",
                best_url="https://amazon.it/test",
                best_title="Test Item Title",
                status="active"
            )
            item = get_item(item_id)
            self.assertEqual(item["status"], "active")
            self.assertEqual(item["best_price"], 45.0)
            self.assertIsNotNone(item["last_scraped_at"])

            # 3. Transition to not_found when no valid deal is found
            update_item_status(item_id, "not_found")
            item = get_item(item_id)
            self.assertEqual(item["status"], "not_found")

        finally:
            delete_item(item_id)

    # --- Scheduler Info Tests ---

    def test_calculate_next_run_time_logic(self):
        from scheduler import calculate_next_run_time
        from database import set_setting
        from datetime import timedelta

        # 1. Overdue scenario: last scan was 2 hours ago, interval is 30m -> must run in ~5s
        set_setting("last_scheduler_run", (datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"))
        next_dt = calculate_next_run_time(30)
        diff_sec = (next_dt - datetime.now()).total_seconds()
        self.assertLessEqual(diff_sec, 10, "Overdue job must be scheduled to run immediately (~5s)")

        # 2. Recent scenario: last scan was 10 minutes ago, interval is 30m -> remaining time ~20m (1200s)
        set_setting("last_scheduler_run", (datetime.now() - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S"))
        next_recent = calculate_next_run_time(30)
        diff_recent = (next_recent - datetime.now()).total_seconds()
        self.assertTrue(1100 <= diff_recent <= 1300, "Recent scan must schedule remaining interval")

    def test_scheduler_info_structure(self):
        from scheduler import stop_scheduler
        try:
            start_scheduler()
            info = get_scheduler_info()
            self.assertIsInstance(info, dict)
            self.assertTrue(info["is_running"])
            self.assertIn("interval_minutes", info)
            self.assertIn("next_run", info)
            self.assertIn("last_run", info)
            self.assertIsNotNone(info["next_run"])

            # Test updating interval
            update_scheduler_interval(30)
            updated_info = get_scheduler_info()
            self.assertEqual(updated_info["interval_minutes"], 30)
        finally:
            stop_scheduler()

    def test_telegram_listener_enabled_flag(self):
        import os
        from notifier import is_telegram_listener_enabled, start_telegram_bot, stop_telegram_bot

        orig = os.environ.get("TELEGRAM_BOT_LISTENER")
        try:
            # 1. Disabled scenarios
            for val in ["0", "false", "no", "off"]:
                os.environ["TELEGRAM_BOT_LISTENER"] = val
                self.assertFalse(is_telegram_listener_enabled(), f"Expected disabled for {val}")

            # 2. Enabled scenarios
            for val in ["1", "true", "yes", "on"]:
                os.environ["TELEGRAM_BOT_LISTENER"] = val
                self.assertTrue(is_telegram_listener_enabled(), f"Expected enabled for {val}")

            # 3. Test start_telegram_bot does not run when disabled
            stop_telegram_bot()
            os.environ["TELEGRAM_BOT_LISTENER"] = "0"
            start_telegram_bot()
            import notifier
            self.assertFalse(notifier._bot_running, "Bot should not start when TELEGRAM_BOT_LISTENER=0")
        finally:
            if orig is not None:
                os.environ["TELEGRAM_BOT_LISTENER"] = orig
            else:
                os.environ.pop("TELEGRAM_BOT_LISTENER", None)
            stop_telegram_bot()

    def test_api_test_telegram_endpoint(self):
        from app import app
        from unittest.mock import patch
        client = app.test_client()

        with patch("app.test_telegram_connection", return_value=(True, None)):
            res = client.post("/api/telegram/test", json={"token": "fake_token", "chat_id": "12345"})
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.get_json()["success"])

        with patch("app.test_telegram_connection", return_value=(False, "Unauthorized: bot token invalid")):
            res = client.post("/api/telegram/test", json={"token": "bad_token", "chat_id": "12345"})
            self.assertEqual(res.status_code, 400)
            self.assertFalse(res.get_json()["success"])

        with patch("app.get_setting", return_value=""):
            res = client.post("/api/telegram/test", json={"token": "", "chat_id": ""})
            self.assertEqual(res.status_code, 400)
            self.assertFalse(res.get_json()["success"])

    def test_telegram_interactive_detail_and_list_commands(self):
        from database import add_item, save_store_results, delete_item, set_setting
        from notifier import handle_telegram_list_command, handle_telegram_detail_command, process_telegram_message
        from unittest.mock import patch

        item_id = add_item("interactive pixel test", 500.0, status="active")
        save_store_results(item_id, [
            {"store": "Dealabs", "title": "Pixel 11 Promo", "price": 429.0, "url": "https://www.dealabs.com/test", "available": True},
            {"store": "Amazon.it", "title": "Google Pixel 11", "price": 649.0, "url": "https://www.amazon.it/test", "available": True},
            {"store": "Amazon.fr", "title": "Google Pixel 11", "price": 650.0, "url": "https://www.amazon.fr/test", "available": True},
            {"store": "Boulanger", "title": None, "price": None, "url": None, "available": False, "error_message": "Non trovato"}
        ])

        sent_messages = []
        def fake_send(msg, chat_id=None):
            sent_messages.append((msg, chat_id))
            return True, None

        set_setting("telegram_chat_id", "123456")

        try:
            with patch("notifier.send_telegram_message", side_effect=fake_send):
                # 1. Test /list output contains /d_<id> command link
                handle_telegram_list_command("123456")
                self.assertTrue(len(sent_messages) > 0)
                list_msg = sent_messages[-1][0]
                self.assertIn(f"/d_{item_id}", list_msg)
                self.assertIn("Mostra tutte le offerte", list_msg)

                # 2. Test /d_<id> detail breakdown
                handle_telegram_detail_command("123456", item_id)
                detail_msg = sent_messages[-1][0]
                self.assertIn("Confronto Negozi", detail_msg)
                self.assertIn("Dealabs:", detail_msg)
                self.assertIn("429.00 €", detail_msg)
                self.assertIn("Amazon.it:", detail_msg)
                self.assertIn("649.00 €", detail_msg)
                self.assertIn(f"/s_{item_id}", detail_msg)

                # 3. Test routing through process_telegram_message for /d_12
                process_telegram_message({"chat": {"id": 123456}, "text": f"/d_{item_id}"})
                routed_msg = sent_messages[-1][0]
                self.assertIn("Confronto Negozi", routed_msg)

                # 4. Test routing for /dettagli 12
                process_telegram_message({"chat": {"id": 123456}, "text": f"/dettagli {item_id}"})
                routed_msg2 = sent_messages[-1][0]
                self.assertIn("Confronto Negozi", routed_msg2)
        finally:
            delete_item(item_id)


if __name__ == "__main__":
    unittest.main()
