import os
import sys
import threading
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, redirect, url_for

# Ensure Playwright uses system node on macOS arm64 if available to prevent driver exit code 247
if os.path.exists("/opt/homebrew/bin/node") and "PLAYWRIGHT_NODEJS_PATH" not in os.environ:
    os.environ["PLAYWRIGHT_NODEJS_PATH"] = "/opt/homebrew/bin/node"

# Load environment variables
load_dotenv()

from database import (
    init_db, get_items, get_item, add_item, update_item, delete_item,
    get_latest_store_results, get_item_price_history,
    get_setting, set_setting, get_all_settings, get_recent_alerts,
    AVAILABLE_STORES, get_global_enabled_stores, set_global_enabled_stores,
    get_item_effective_stores, update_item_stores, toggle_item_store
)
from notifier import (
    send_telegram_message, start_telegram_bot, restart_telegram_bot,
    test_telegram_connection
)
from scrapers.manager import (
    run_sync_scrape_item, run_sync_scrape_all, get_scraping_status,
    enqueue_item_scrape, enqueue_scrape_all
)
from scheduler import start_scheduler, update_scheduler_interval, get_scheduler_info, trigger_scheduled_job_now

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "crawler-secret-key-2026")

@app.context_processor
def inject_global_stores():
    return {
        "all_stores": AVAILABLE_STORES,
        "global_enabled_stores": get_global_enabled_stores()
    }

@app.after_request
def add_no_cache_headers(response):
    if response.content_type and "text/html" in response.content_type:
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

# --- HTML Routes ---

@app.route("/")
def index():
    items = get_items()
    tg_enabled = get_setting("telegram_enabled", "0") in ("1", "true", "True")
    return render_template("index.html", items=items, telegram_enabled=tg_enabled)

@app.route("/item/<int:item_id>")
def item_detail(item_id):
    item = get_item(item_id)
    if not item:
        return redirect(url_for("index"))
    latest_results = get_latest_store_results(item_id)
    history = get_item_price_history(item_id, limit=50)
    effective_stores = get_item_effective_stores(item_id)
    return render_template(
        "item_detail.html",
        item=item,
        latest_results=latest_results,
        history=history,
        effective_stores=effective_stores,
        all_stores=AVAILABLE_STORES
    )

@app.route("/settings")
def settings_page():
    settings = get_all_settings()
    alerts = get_recent_alerts(limit=30)
    scheduler_info = get_scheduler_info()
    return render_template("settings.html", settings=settings, alerts=alerts, scheduler_info=scheduler_info)

# --- API Endpoints ---

@app.route("/api/items", methods=["POST"])
def api_add_item():
    data = request.get_json() or {}
    query = data.get("query", "").strip()
    target_price = data.get("target_price")
    excluded_keywords = data.get("excluded_keywords", data.get("notes", "")).strip()
    allow_refurbished = 1 if data.get("allow_refurbished") else 0
    auto_scrape = data.get("auto_scrape", True)

    if not query:
        return jsonify({"success": False, "error": "Il nome o query dell'articolo è obbligatorio"}), 400
    try:
        target_price = float(target_price)
        if target_price <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "Il prezzo soglia deve essere un numero valido maggiore di 0"}), 400

    init_status = "scraping" if auto_scrape else "pending"
    enabled_stores = data.get("enabled_stores")
    item_id = add_item(query, target_price, excluded_keywords=excluded_keywords, allow_refurbished=allow_refurbished, status=init_status, enabled_stores=enabled_stores)

    if auto_scrape:
        enqueue_item_scrape(item_id)

    return jsonify({"success": True, "item_id": item_id})

@app.route("/api/items/<int:item_id>", methods=["PUT"])
def api_update_item(item_id):
    data = request.get_json() or {}
    query = data.get("query", "").strip()
    target_price = data.get("target_price")
    excluded_keywords = data.get("excluded_keywords", data.get("notes", "")).strip()
    allow_refurbished = 1 if data.get("allow_refurbished") else 0
    enabled_stores = data.get("enabled_stores")

    if not query:
        return jsonify({"success": False, "error": "Il nome o query dell'articolo è obbligatorio"}), 400
    try:
        target_price = float(target_price)
        if target_price <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"success": False, "error": "Il prezzo soglia deve essere valido"}), 400

    update_item(item_id, query, target_price, is_active=1, excluded_keywords=excluded_keywords, allow_refurbished=allow_refurbished, enabled_stores=enabled_stores)
    return jsonify({"success": True})

@app.route("/api/items/<int:item_id>/stores/toggle", methods=["POST"])
def api_toggle_item_store_route(item_id):
    item = get_item(item_id)
    if not item:
        return jsonify({"success": False, "error": "Articolo non trovato"}), 404
    data = request.get_json() or {}
    store_id = data.get("store_id", "").strip().lower()
    if not store_id:
        return jsonify({"success": False, "error": "ID store mancante"}), 400
    
    res = toggle_item_store(item_id, store_id)
    return jsonify({"success": True, **res})

@app.route("/api/items/<int:item_id>/stores", methods=["POST"])
def api_update_item_stores_route(item_id):
    item = get_item(item_id)
    if not item:
        return jsonify({"success": False, "error": "Articolo non trovato"}), 404
    data = request.get_json() or {}
    stores = data.get("stores")
    updated = update_item_stores(item_id, stores)
    return jsonify({"success": True, "enabled_stores": updated})

@app.route("/api/settings/stores", methods=["GET", "POST"])
def api_settings_stores():
    if request.method == "POST":
        data = request.get_json() or {}
        stores = data.get("stores", [])
        if not stores or not isinstance(stores, list):
            return jsonify({"success": False, "error": "Seleziona almeno uno store attivo"}), 400
        saved = set_global_enabled_stores(stores)
        return jsonify({"success": True, "enabled_stores": saved})
    else:
        return jsonify({
            "all_stores": AVAILABLE_STORES,
            "enabled_stores": get_global_enabled_stores()
        })

@app.route("/api/items/<int:item_id>", methods=["DELETE"])
def api_delete_item(item_id):
    delete_item(item_id)
    return jsonify({"success": True})

@app.route("/api/items/<int:item_id>/scrape", methods=["POST"])
def api_scrape_item(item_id):
    item = get_item(item_id)
    if not item:
        return jsonify({"success": False, "error": "Articolo non trovato"}), 404

    enqueue_item_scrape(item_id)
    return jsonify({"success": True, "message": "Scansione avviata o aggiunta alla coda!"})

@app.route("/api/scrape-all", methods=["POST"])
def api_scrape_all():
    enqueued = enqueue_scrape_all()
    if not enqueued:
        return jsonify({"success": False, "error": "Una scansione è già in corso o in coda."}), 409

    return jsonify({"success": True, "message": "Scansione globale avviata in background!"})

@app.route("/api/status")
def api_status():
    return jsonify(get_scraping_status())

@app.route("/api/settings", methods=["POST"])
def api_save_settings():
    data = request.get_json() or {}
    telegram_changed = False
    for key in ["telegram_bot_token", "telegram_chat_id", "telegram_enabled", "scrape_interval_minutes", "proxy_url"]:
        if key in data:
            set_setting(key, data[key])
            if key.startswith("telegram_"):
                telegram_changed = True

    # Update scheduler interval if changed
    if "scrape_interval_minutes" in data:
        try:
            update_scheduler_interval(int(data["scrape_interval_minutes"]))
        except Exception:
            pass

    if telegram_changed:
        restart_telegram_bot()

    return jsonify({"success": True})

@app.route("/api/scheduler/status")
def api_scheduler_status():
    return jsonify(get_scheduler_info())

@app.route("/api/scheduler/trigger", methods=["POST"])
def api_trigger_scheduler():
    trigger_scheduled_job_now()
    return jsonify({"success": True, "message": "Scansione programmata avviata adesso in background!"})

@app.route("/api/telegram/test", methods=["POST"])
def api_test_telegram():
    data = request.get_json() or {}
    token = data.get("token") or get_setting("telegram_bot_token")
    chat_id = data.get("chat_id") or get_setting("telegram_chat_id")

    if not token or not chat_id:
        return jsonify({"success": False, "error": "Token Bot e Chat ID sono obbligatori per il test"}), 400

    success, err = test_telegram_connection(token, chat_id)
    if success:
        return jsonify({"success": True, "message": "Messaggio di test inviato con successo!"})
    else:
        return jsonify({"success": False, "error": err}), 400

# --- App Initialization ---

def init_app():
    init_db()
    is_test = (
        os.getenv("TESTING") == "1"
        or "unittest" in sys.modules
        or any("test" in arg.lower() for arg in sys.argv)
    )
    if not is_test:
        start_scheduler()
        start_telegram_bot()

# Start background services unconditionally upon app load (unless under test)
init_app()

if __name__ == "__main__":
    port = int(os.getenv("FLASK_PORT", 5001))
    debug = os.getenv("FLASK_DEBUG", "0") == "1"
    print(f"\n🚀 PriceHunter Server avviato su http://127.0.0.1:{port}\n")
    app.run(host="0.0.0.0", port=port, debug=debug)
