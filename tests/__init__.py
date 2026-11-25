import os

# Set testing environment flags to disable background scheduler and bot polling during tests
os.environ["TESTING"] = "1"
os.environ["TELEGRAM_BOT_LISTENER"] = "0"
