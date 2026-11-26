import os
import sqlite3
from datetime import datetime

DB_PATH = os.getenv("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "crawler.db"))

def get_db():
    db_dir = os.path.dirname(DB_PATH)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with get_db() as conn:
        cursor = conn.cursor()
        
        # Items table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                query TEXT NOT NULL,
                target_price REAL NOT NULL,
                notes TEXT,
                excluded_keywords TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_scraped_at TIMESTAMP,
                best_price REAL,
                best_store TEXT,
                best_url TEXT,
                best_title TEXT,
                status TEXT DEFAULT 'pending',
                is_active INTEGER DEFAULT 1,
                allow_refurbished INTEGER DEFAULT 0,
                last_alert_price REAL,
                last_alert_at TIMESTAMP
            )
        """)
        
        # Migration: ensure excluded_keywords column exists
        cursor.execute("PRAGMA table_info(items)")
        item_cols = [col[1] for col in cursor.fetchall()]
        if "excluded_keywords" not in item_cols:
            cursor.execute("ALTER TABLE items ADD COLUMN excluded_keywords TEXT DEFAULT ''")
        
        # Check and migrate allow_refurbished and enabled_stores columns if table already exists
        cursor.execute("PRAGMA table_info(items)")
        item_cols = [col[1] for col in cursor.fetchall()]
        if "allow_refurbished" not in item_cols:
            cursor.execute("ALTER TABLE items ADD COLUMN allow_refurbished INTEGER DEFAULT 0")
        if "enabled_stores" not in item_cols:
            cursor.execute("ALTER TABLE items ADD COLUMN enabled_stores TEXT DEFAULT NULL")
        
        # Store results / crawl results
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS store_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER NOT NULL,
                store TEXT NOT NULL,
                title TEXT,
                price REAL,
                currency TEXT DEFAULT '€',
                url TEXT,
                image_url TEXT,
                scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                available INTEGER DEFAULT 1,
                error_message TEXT,
                FOREIGN KEY (item_id) REFERENCES items (id) ON DELETE CASCADE
            )
        """)
        
        # Settings table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        
        # Alert logs
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS alert_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER,
                price REAL,
                store TEXT,
                message TEXT,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                status TEXT,
                FOREIGN KEY (item_id) REFERENCES items (id) ON DELETE SET NULL
            )
        """)
        
        # Insert default settings if not exists
        default_settings = [
            ("telegram_bot_token", os.getenv("TELEGRAM_BOT_TOKEN", "")),
            ("telegram_chat_id", os.getenv("TELEGRAM_CHAT_ID", "")),
            ("telegram_enabled", os.getenv("TELEGRAM_ENABLED", "0")),
            ("scrape_interval_minutes", os.getenv("SCRAPE_INTERVAL_MINUTES", "60")),
            ("proxy_url", os.getenv("PROXY_URL", "")),
            ("global_enabled_stores", "amazon.it,amazon.fr,amazon.es,amazon.de,boulanger.com,dealabs.com,cdiscount.com"),
        ]
        for key, val in default_settings:
            cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, str(val)))

        # Migration: ensure cdiscount.com is present in global_enabled_stores
        cursor.execute("SELECT value FROM settings WHERE key = 'global_enabled_stores'")
        row = cursor.fetchone()
        if row and row[0]:
            curr_stores = [s.strip() for s in row[0].split(",") if s.strip()]
            if "cdiscount.com" not in curr_stores:
                curr_stores.append("cdiscount.com")
                cursor.execute("UPDATE settings SET value = ? WHERE key = 'global_enabled_stores'", (",".join(curr_stores),))

        # Reset any leftover 'scraping' or 'queued' status from previous server restart/interruption
        cursor.execute("UPDATE items SET status = 'pending' WHERE status IN ('scraping', 'queued') AND best_price IS NULL")
        cursor.execute("UPDATE items SET status = 'active' WHERE status IN ('scraping', 'queued') AND best_price IS NOT NULL")

        # Fix any relative Dealabs URLs from earlier crawler runs
        cursor.execute("UPDATE items SET best_url = 'https://www.dealabs.com' || best_url WHERE best_url LIKE '/bons-plans/%'")
        cursor.execute("UPDATE store_results SET url = 'https://www.dealabs.com' || url WHERE url LIKE '/bons-plans/%'")
            
        conn.commit()

# --- Store Definitions & Helpers ---

AVAILABLE_STORES = [
    {"id": "amazon.it", "name": "Amazon.it", "domain": "amazon.it", "short": "IT", "group": "amazon"},
    {"id": "amazon.fr", "name": "Amazon.fr", "domain": "amazon.fr", "short": "FR", "group": "amazon"},
    {"id": "amazon.es", "name": "Amazon.es", "domain": "amazon.es", "short": "ES", "group": "amazon"},
    {"id": "amazon.de", "name": "Amazon.de", "domain": "amazon.de", "short": "DE", "group": "amazon"},
    {"id": "boulanger.com", "name": "Boulanger", "domain": "boulanger.com", "short": "BLG", "group": "other"},
    {"id": "dealabs.com", "name": "Dealabs", "domain": "dealabs.com", "short": "DL", "group": "other"},
    {"id": "cdiscount.com", "name": "Cdiscount", "domain": "cdiscount.com", "short": "CD", "group": "other"},
]

ALL_STORE_IDS = [s["id"] for s in AVAILABLE_STORES]

def get_global_enabled_stores() -> list:
    val = get_setting("global_enabled_stores", "")
    if not val:
        return ALL_STORE_IDS.copy()
    stores = [s.strip().lower() for s in val.split(",") if s.strip() and s.strip().lower() in ALL_STORE_IDS]
    return stores if stores else ALL_STORE_IDS.copy()

def set_global_enabled_stores(stores: list) -> list:
    valid_stores = [s.strip().lower() for s in stores if s.strip().lower() in ALL_STORE_IDS]
    val = ",".join(valid_stores) if valid_stores else ALL_STORE_IDS[0]
    set_setting("global_enabled_stores", val)
    # Recalculate best prices for items inheriting global settings
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM items WHERE enabled_stores IS NULL")
            for row in cursor.fetchall():
                recalculate_item_best_price(row[0])
    except Exception:
        pass
    return valid_stores if valid_stores else [ALL_STORE_IDS[0]]

def get_item_effective_stores(item_id: int) -> list:
    item = get_item(item_id)
    if not item:
        return get_global_enabled_stores()
    custom = item.get("enabled_stores")
    if custom:
        stores = [s.strip().lower() for s in custom.split(",") if s.strip() and s.strip().lower() in ALL_STORE_IDS]
        if stores:
            return stores
    return get_global_enabled_stores()

def recalculate_item_best_price(item_id: int):
    """
    Recalculates best_price, best_store, best_url, best_title for an item
    considering ONLY the currently effective enabled stores, without re-scraping.
    """
    effective_stores = set(get_item_effective_stores(item_id))
    latest_results = get_latest_store_results(item_id)

    valid_deals = []
    for r in latest_results:
        if not r.get("available") or r.get("price") is None or r.get("price") <= 0:
            continue
        store_name = r.get("store", "")
        sid = None
        if "amazon.it" in store_name.lower(): sid = "amazon.it"
        elif "amazon.fr" in store_name.lower(): sid = "amazon.fr"
        elif "amazon.es" in store_name.lower(): sid = "amazon.es"
        elif "amazon.de" in store_name.lower(): sid = "amazon.de"
        elif "boulanger" in store_name.lower(): sid = "boulanger.com"
        elif "dealabs" in store_name.lower(): sid = "dealabs.com"

        if sid in effective_stores:
            valid_deals.append(r)

    if valid_deals:
        best_deal = min(valid_deals, key=lambda x: x["price"])
        update_item_best_price(
            item_id=item_id,
            best_price=best_deal.get("price"),
            best_store=best_deal.get("store"),
            best_url=best_deal.get("url"),
            best_title=best_deal.get("title"),
            status="active"
        )
        return best_deal
    else:
        update_item_best_price(
            item_id=item_id,
            best_price=None,
            best_store=None,
            best_url=None,
            best_title=None,
            status="not_found"
        )
        return None

def update_item_stores(item_id: int, stores: list = None) -> list:
    with get_db() as conn:
        cursor = conn.cursor()
        if stores is None:
            cursor.execute("UPDATE items SET enabled_stores = NULL WHERE id = ?", (item_id,))
            conn.commit()
            recalculate_item_best_price(item_id)
            return get_global_enabled_stores()
        valid_stores = [s.strip().lower() for s in stores if s.strip().lower() in ALL_STORE_IDS]
        val = ",".join(valid_stores) if valid_stores else None
        cursor.execute("UPDATE items SET enabled_stores = ? WHERE id = ?", (val, item_id))
        conn.commit()
    recalculate_item_best_price(item_id)
    return valid_stores if valid_stores else get_global_enabled_stores()

def toggle_item_store(item_id: int, store_id: str) -> dict:
    current = get_item_effective_stores(item_id)
    store_id = store_id.strip().lower()
    if store_id in current:
        if len(current) > 1: # Don't leave zero enabled stores
            current.remove(store_id)
    else:
        current.append(store_id)
    update_item_stores(item_id, current)
    return {
        "item_id": item_id,
        "store_id": store_id,
        "is_enabled": store_id in current,
        "enabled_stores": current
    }

def cleanup_stale_scraping_status():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE items SET status = 'pending' WHERE status IN ('scraping', 'queued') AND best_price IS NULL")
        cursor.execute("UPDATE items SET status = 'active' WHERE status IN ('scraping', 'queued') AND best_price IS NOT NULL")
        conn.commit()

# --- Items Operations ---

def add_item(query, target_price, excluded_keywords="", allow_refurbished=0, status="pending", enabled_stores=None, notes=None):
    if notes is not None and not excluded_keywords:
        excluded_keywords = notes
    with get_db() as conn:
        cursor = conn.cursor()
        stores_val = None
        if enabled_stores:
            if isinstance(enabled_stores, list):
                stores_val = ",".join(s for s in enabled_stores if s in ALL_STORE_IDS)
            else:
                stores_val = str(enabled_stores).strip()
        cursor.execute(
            """INSERT INTO items (query, target_price, notes, excluded_keywords, allow_refurbished, status, enabled_stores) 
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (query.strip(), float(target_price), excluded_keywords.strip(), excluded_keywords.strip(), 1 if allow_refurbished else 0, status, stores_val)
        )
        conn.commit()
        return cursor.lastrowid

def update_item_status(item_id, status):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE items SET status = ? WHERE id = ?", (status, item_id))
        conn.commit()

def get_latest_scrape_time():
    """
    Returns the most recent last_scraped_at timestamp across all active items, or None.
    """
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT MAX(last_scraped_at) FROM items WHERE is_active = 1")
        row = cursor.fetchone()
        return row[0] if (row and row[0]) else None

def get_items(active_only=False):
    with get_db() as conn:
        cursor = conn.cursor()
        if active_only:
            cursor.execute("SELECT * FROM items WHERE is_active = 1 ORDER BY id DESC")
        else:
            cursor.execute("SELECT * FROM items ORDER BY id DESC")
        return [dict(row) for row in cursor.fetchall()]

def get_item(item_id):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM items WHERE id = ?", (item_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

def update_item(item_id, query, target_price, is_active=1, excluded_keywords="", allow_refurbished=0, enabled_stores=None, notes=None):
    if notes is not None and not excluded_keywords:
        excluded_keywords = notes
    with get_db() as conn:
        cursor = conn.cursor()
        stores_val = None
        if enabled_stores is not None:
            if isinstance(enabled_stores, list):
                stores_val = ",".join(s for s in enabled_stores if s in ALL_STORE_IDS)
            else:
                stores_val = str(enabled_stores).strip() if enabled_stores else None
            cursor.execute(
                """UPDATE items 
                   SET query = ?, target_price = ?, is_active = ?, notes = ?, excluded_keywords = ?, allow_refurbished = ?, enabled_stores = ?
                   WHERE id = ?""",
                (query.strip(), float(target_price), int(is_active), excluded_keywords.strip(), excluded_keywords.strip(), 1 if allow_refurbished else 0, stores_val, item_id)
            )
        else:
            cursor.execute(
                """UPDATE items 
                   SET query = ?, target_price = ?, is_active = ?, notes = ?, excluded_keywords = ?, allow_refurbished = ?
                   WHERE id = ?""",
                (query.strip(), float(target_price), int(is_active), excluded_keywords.strip(), excluded_keywords.strip(), 1 if allow_refurbished else 0, item_id)
            )
        conn.commit()

def delete_item(item_id):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM items WHERE id = ?", (item_id,))
        conn.commit()

def update_item_best_price(item_id, best_price, best_store, best_url, best_title, status="active"):
    if best_url and best_url.startswith("/bons-plans/"):
        best_url = f"https://www.dealabs.com{best_url}"
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """UPDATE items 
               SET best_price = ?, best_store = ?, best_url = ?, best_title = ?, 
                   last_scraped_at = CURRENT_TIMESTAMP, status = ?
               WHERE id = ?""",
            (best_price, best_store, best_url, best_title, status, item_id)
        )
        conn.commit()

def record_alert_sent(item_id, price):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """UPDATE items 
               SET last_alert_price = ?, last_alert_at = CURRENT_TIMESTAMP, status = 'alert_sent'
               WHERE id = ?""",
            (price, item_id)
        )
        conn.commit()

# --- Store Results Operations ---

def save_store_results(item_id, results):
    """
    results: list of dicts with keys:
    [store, title, price, currency, url, image_url, available, error_message]
    """
    with get_db() as conn:
        cursor = conn.cursor()
        for r in results:
            url_val = r.get("url")
            if url_val and url_val.startswith("/bons-plans/"):
                url_val = f"https://www.dealabs.com{url_val}"
            cursor.execute(
                """INSERT INTO store_results 
                   (item_id, store, title, price, currency, url, image_url, available, error_message)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    item_id,
                    r.get("store"),
                    r.get("title"),
                    r.get("price"),
                    r.get("currency", "€"),
                    url_val,
                    r.get("image_url"),
                    1 if r.get("available", True) else 0,
                    r.get("error_message")
                )
            )
        conn.commit()

def get_latest_store_results(item_id):
    """
    Returns the most recent result for each store for a given item.
    """
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM store_results
            WHERE id IN (
                SELECT MAX(id) FROM store_results
                WHERE item_id = ?
                GROUP BY store
            )
            ORDER BY price ASC NULLS LAST
        """, (item_id,))
        return [dict(row) for row in cursor.fetchall()]

def get_item_price_history(item_id, limit=60):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM store_results
            WHERE item_id = ? AND price IS NOT NULL AND price > 0
            ORDER BY scraped_at DESC
            LIMIT ?
        """, (item_id, limit))
        return [dict(row) for row in cursor.fetchall()]

# --- Settings Operations ---

def get_setting(key, default=None):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = cursor.fetchone()
        return row["value"] if row and row["value"] is not None else default

def set_setting(key, value):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value) if value is not None else "")
        )
        conn.commit()

def get_all_settings():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT key, value FROM settings")
        return {row["key"]: row["value"] for row in cursor.fetchall()}

# --- Alert Logs Operations ---

def log_alert(item_id, price, store, message, status="sent"):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO alert_logs (item_id, price, store, message, status) VALUES (?, ?, ?, ?, ?)",
            (item_id, price, store, message, status)
        )
        conn.commit()

def get_recent_alerts(limit=25):
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT a.*, i.query as item_query
            FROM alert_logs a
            LEFT JOIN items i ON a.item_id = i.id
            ORDER BY a.sent_at DESC
            LIMIT ?
        """, (limit,))
        return [dict(row) for row in cursor.fetchall()]
