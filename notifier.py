import os
import re
import html
import time
import requests
import threading
from typing import Tuple, Optional
from database import get_setting, set_setting, log_alert, record_alert_sent

# Global Bot State
_bot_running = False
_bot_thread = None
_bot_lock = threading.Lock()

def is_telegram_listener_enabled() -> bool:
    """
    Checks whether the background getUpdates polling listener should run.
    Can be disabled via environment variable TELEGRAM_BOT_LISTENER=0
    (useful when testing locally to avoid HTTP 409 conflicts with a deployed Docker instance).
    """
    env_val = os.getenv("TELEGRAM_BOT_LISTENER", "1").strip().lower()
    return env_val not in ("0", "false", "no", "off")

def get_telegram_config() -> Tuple[str, str, bool]:
    token = get_setting("telegram_bot_token", "").strip()
    chat_id = get_setting("telegram_chat_id", "").strip()
    enabled = get_setting("telegram_enabled", "0") in ("1", "true", "True")
    return token, chat_id, enabled

def send_telegram_message(message_html: str, bot_token: Optional[str] = None, chat_id: Optional[str] = None) -> Tuple[bool, Optional[str]]:
    """
    Sends an HTML formatted message via Telegram Bot API.
    Returns: (success: bool, error_msg: str or None)
    """
    token = (bot_token or get_setting("telegram_bot_token", "")).strip()
    target_chat = (chat_id or get_setting("telegram_chat_id", "")).strip()
    
    if not token or not target_chat:
        return False, "Token Bot o Chat ID non configurati."
        
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": str(target_chat),
        "text": message_html,
        "parse_mode": "HTML",
        "disable_web_page_preview": False
    }
    
    try:
        response = requests.post(url, json=payload, timeout=12)
        data = response.json()
        if response.status_code == 200 and data.get("ok"):
            return True, None
        else:
            description = data.get("description", "Errore sconosciuto Telegram")
            return False, f"Errore Telegram: {description}"
    except Exception as e:
        return False, f"Eccezione di connessione: {str(e)}"

def test_telegram_connection(bot_token: str, chat_id: str) -> Tuple[bool, Optional[str]]:
    """
    Sends a test message to verify the bot token and chat ID.
    """
    msg = (
        "🚀 <b>Test Notifiche Prezzo Crawler</b>\n\n"
        "✅ Configurazione Telegram completata con successo!\n"
        "Da adesso riceverai un messaggio automatico ogni volta che un articolo inserito scende sotto la soglia di prezzo che hai impostato.\n\n"
        "<b>Comandi disponibili:</b>\n"
        "• <code>/s</code> - Avvia subito la scansione di tutti gli articoli\n"
        "• <code>/a &lt;nome&gt; &lt;soglia&gt;</code> - Aggiunge un nuovo articolo al monitoraggio\n"
        "• <code>/list</code> - Mostra tutti gli articoli monitorati\n"
        "• <code>/help</code> - Guida comandi"
    )
    return send_telegram_message(msg, bot_token=bot_token, chat_id=chat_id)

def send_price_alert(item: dict, best_deal: dict) -> Tuple[bool, Optional[str]]:
    """
    Sends an alert message if price <= target_price.
    item: dict from items table
    best_deal: dict with store, price, url, title
    """
    token, chat_id, enabled = get_telegram_config()
    if not enabled:
        print("[Notifier] Telegram disabilitato nelle impostazioni.")
        return False, "Telegram disabilitato"
        
    price = best_deal.get("price")
    target = item.get("target_price")
    store = best_deal.get("store", "Negozio")
    url = best_deal.get("url", "")
    title = best_deal.get("title") or item.get("query")
    
    if price is None:
        return False, "Nessun prezzo valido da notificare"
        
    # Check if price dropped below target
    if price > target:
        return False, f"Prezzo ({price}€) superiore alla soglia ({target}€)"
        
    # Prevent duplicate spam if last alert was for the same or lower price
    last_alert = item.get("last_alert_price")
    if last_alert is not None and price >= last_alert:
        return False, f"Allerta già inviata per prezzo {last_alert}€"
        
    diff = round(target - price, 2)
    pct = round((diff / target) * 100, 1) if target > 0 else 0
    
    msg = (
        f"🚨 <b>OFFERTA TROVATA SOTTO SOGLIA!</b> 🚨\n\n"
        f"📦 <b>Articolo:</b> {html.escape(item['query'])}\n"
        f"💰 <b>Miglior Prezzo:</b> <b>{price:.2f} €</b>\n"
        f"🎯 <b>Tua Soglia:</b> {target:.2f} €\n"
        f"📉 <b>Risparmio:</b> {diff:.2f} € (-{pct}%)\n"
        f"🏪 <b>Store:</b> {html.escape(store)}\n"
        f"🏷️ <b>Nome:</b> {html.escape(title[:120])}\n\n"
    )
    if url:
        msg += f"🔗 <a href=\"{html.escape(url)}\">👉 <b>Vai all'Offerta su {html.escape(store)}</b></a>"
        
    success, err = send_telegram_message(msg, token, chat_id)
    
    status_str = "success" if success else f"failed: {err}"
    log_alert(item["id"], price, store, msg, status_str)
    
    if success:
        record_alert_sent(item["id"], price)
        print(f"[Notifier] Notifica inviata con successo per {item['query']} ({price}€)")
    else:
        print(f"[Notifier] Errore invio notifica: {err}")
        
    return success, err


# --- Telegram Command Parser & Handlers ---

def parse_add_command(text: str) -> Tuple[Optional[str], Optional[float]]:
    """
    Parses commands like:
    /a sonoff zigbee dongle p 21
    /a sonoff zigbee dongle p 21.00
    /a sonoff zigbee dongle p 21,50
    /a sonoff zigbee dongle p 21€
    /a sonoff zigbee dongle p | 21
    /add AirPods Pro 2 199.90
    Returns: (query, target_price) or (None, None)
    """
    if not text:
        return None, None
        
    cmd_match = re.match(r"^/(?:a|add|aggiungi)(?:@\w+)?\s+(.*)$", text.strip(), re.IGNORECASE | re.DOTALL)
    if not cmd_match:
        return None, None
    content = cmd_match.group(1).strip()
    if not content:
        return None, None

    # Check pipe separator format: /a query | price
    if "|" in content:
        parts = content.split("|", 1)
        q = parts[0].strip()
        p_str = parts[1].strip().replace("€", "").replace("euro", "").strip()
        p_str = p_str.replace(",", ".")
        try:
            p = float(p_str)
            if q and p > 0:
                return q, p
        except ValueError:
            return None, None

    # Check price at the end: e.g. "sonoff zigbee dongle p 21.00" or "ps5 slim 449€"
    match = re.search(r"^(.*?)\s+([0-9]+(?:[.,][0-9]{1,2})?)\s*€?\s*$", content, re.IGNORECASE)
    if match:
        q = match.group(1).strip()
        p_str = match.group(2).replace(",", ".")
        try:
            p = float(p_str)
            if q and p > 0:
                return q, p
        except ValueError:
            pass

    return None, None

def handle_telegram_scan_command(chat_id: str):
    from scrapers.manager import get_scraping_status, enqueue_scrape_all
    from database import get_items

    status = get_scraping_status()
    if status["is_scraping"]:
        current = status.get("current_task") or "in corso"
        send_telegram_message(
            f"⏳ <b>Scansione già in corso</b>\nAttività: <i>{html.escape(current)}</i>\nAttendi il completamento.",
            chat_id=chat_id
        )
        return

    send_telegram_message(
        "🔍 <b>Scansione globale avviata!</b>\nSto confrontando tutti gli articoli attivi su Amazon (IT, FR, ES, DE) e Boulanger...",
        chat_id=chat_id
    )

    def on_scan_completed(_res=None):
        items = get_items(active_only=True)
        if not items:
            send_telegram_message("ℹ️ Nessun articolo attivo monitorato.", chat_id=chat_id)
            return

        summary = "✅ <b>Scansione completata!</b>\n\n<b>Riepilogo Prezzi:</b>\n"
        for it in items:
            p = it.get("best_price")
            target = it.get("target_price", 0)
            store = it.get("best_store") or "N/D"
            q_esc = html.escape(it["query"])
            if p:
                if p <= target:
                    summary += f"🔥 <b>{q_esc}</b>: <b>{p:.2f} €</b> ({html.escape(store)}) <i>[Sotto soglia {target:.2f}€]</i>\n"
                else:
                    summary += f"📦 <b>{q_esc}</b>: {p:.2f} € ({html.escape(store)}) <i>[Soglia: {target:.2f}€]</i>\n"
            else:
                summary += f"⚪ <b>{q_esc}</b>: <i>Nessun risultato valido</i> <i>[Soglia: {target:.2f}€]</i>\n"

        send_telegram_message(summary, chat_id=chat_id)

    enqueue_scrape_all(on_complete=on_scan_completed)

def handle_telegram_add_command(chat_id: str, text: str):
    query, target_price = parse_add_command(text)
    if not query or not target_price:
        msg = (
            "⚠️ <b>Formato comando non valido</b>\n\n"
            "Usa il formato: <code>/a &lt;nome articolo&gt; &lt;prezzo soglia&gt;</code>\n\n"
            "<b>Esempi:</b>\n"
            "• <code>/a sonoff zigbee dongle p 21.00</code>\n"
            "• <code>/a AirPods Pro 2 199.90</code>\n"
            "• <code>/a PlayStation 5 Slim 449€</code>\n"
            "• <code>/a Nintendo Switch OLED | 280</code>"
        )
        send_telegram_message(msg, chat_id=chat_id)
        return

    from database import add_item, get_item
    from scrapers.manager import enqueue_item_scrape

    item_id = add_item(query, target_price, notes="Aggiunto via Telegram Bot", allow_refurbished=0, status="scraping")
    send_telegram_message(
        f"✅ <b>Articolo aggiunto al monitoraggio!</b>\n\n"
        f"📦 <b>Nome:</b> {html.escape(query)}\n"
        f"🎯 <b>Soglia Alert:</b> {target_price:.2f} €\n\n"
        f"🔍 <i>Avvio subito la prima scansione multi-store in background...</i>",
        chat_id=chat_id
    )

    def on_single_scrape_completed(_res=None):
        fresh_item = get_item(item_id)
        if fresh_item and fresh_item.get("best_price"):
            best_p = fresh_item["best_price"]
            store = fresh_item.get("best_store", "Store")
            title = fresh_item.get("best_title", query)
            url = fresh_item.get("best_url", "")
            msg = (
                f"📊 <b>Prima scansione completata per '{html.escape(query)}':</b>\n\n"
                f"💰 <b>Miglior Prezzo:</b> <b>{best_p:.2f} €</b>\n"
                f"🏪 <b>Store:</b> {html.escape(store)}\n"
                f"🏷️ <b>Nome:</b> {html.escape(title[:100])}\n"
            )
            if best_p <= target_price:
                msg += f"🚨 <b>OFFERTA GIÀ SOTTO SOGLIA ({target_price:.2f} €)!</b>\n"
            else:
                diff = best_p - target_price
                msg += f"📈 +{diff:.2f} € sopra la tua soglia desiderata ({target_price:.2f} €)\n"
            if url:
                msg += f"🔗 <a href=\"{html.escape(url)}\">👉 Vai all'offerta</a>"
            send_telegram_message(msg, chat_id=chat_id)
        else:
            send_telegram_message(
                f"⚠️ <b>Prima scansione completata per '{html.escape(query)}':</b>\n"
                f"Nessuna offerta trovata corrispondente a questo nome sui negozi monitorati.",
                chat_id=chat_id
            )

    enqueue_item_scrape(item_id, on_complete=on_single_scrape_completed)

def handle_telegram_list_command(chat_id: str):
    from database import get_items
    items = get_items(active_only=True)
    if not items:
        send_telegram_message("ℹ️ Nessun articolo monitorato attualmente.", chat_id=chat_id)
        return

    msg = f"📋 <b>Articoli Monitorati ({len(items)}):</b>\n\n"
    for it in items:
        p = it.get("best_price")
        target = it.get("target_price", 0)
        store = it.get("best_store") or "N/D"
        q_esc = html.escape(it["query"])
        if p:
            if p <= target:
                msg += f"🔥 <b>{q_esc}</b>\n   Prezzo: <b>{p:.2f} €</b> ({html.escape(store)}) • Soglia: {target:.2f} €\n"
            else:
                msg += f"📦 <b>{q_esc}</b>\n   Prezzo: {p:.2f} € ({html.escape(store)}) • Soglia: {target:.2f} €\n"
        else:
            status_txt = "In scansione..." if it.get("status") == "scraping" else "Non ancora scansionato"
            msg += f"⚪ <b>{q_esc}</b>\n   Stato: <i>{status_txt}</i> • Soglia: {target:.2f} €\n"

    send_telegram_message(msg, chat_id=chat_id)

def handle_telegram_help_command(chat_id: str):
    msg = (
        "🤖 <b>PriceHunter Bot - Comandi Disponibili:</b>\n\n"
        "• <code>/s</code> oppure <code>/scan</code>\n"
        "  <i>Avvia subito una scansione globale di tutti gli articoli monitorati.</i>\n\n"
        "• <code>/a &lt;nome&gt; &lt;soglia&gt;</code> oppure <code>/add</code>\n"
        "  <i>Aggiunge un nuovo articolo ed esegue subito la prima scansione.</i>\n"
        "  <i>Es:</i> <code>/a sonoff zigbee dongle p 21.00</code>\n\n"
        "• <code>/list</code> oppure <code>/l</code>\n"
        "  <i>Mostra tutti gli articoli e i migliori prezzi attuali.</i>\n\n"
        "• <code>/help</code>\n"
        "  <i>Mostra questo messaggio di aiuto.</i>"
    )
    send_telegram_message(msg, chat_id=chat_id)

def process_telegram_message(message: dict):
    chat = message.get("chat", {})
    chat_id = str(chat.get("id", ""))
    text = (message.get("text") or "").strip()
    if not text:
        return

    # Strip any bot username suffix e.g. /command@botname -> /command
    clean_text = re.sub(r"^/([a-zA-Z0-9_]+)@\w+", r"/\1", text.strip())
    clean_lower = clean_text.lower()

    configured_chat_id = str(get_setting("telegram_chat_id", "")).strip()

    # Authorization Check
    if configured_chat_id and chat_id != configured_chat_id:
        print(f"[Telegram Bot] Messaggio ignorato da chat non autorizzata ({chat_id})")
        return

    # If chat_id not configured, help user set it up
    if not configured_chat_id:
        welcome_msg = (
            f"👋 <b>Benvenuto in PriceHunter Bot!</b>\n\n"
            f"Il tuo Telegram Chat ID è: <code>{chat_id}</code>\n\n"
            f"Inserisci questo Chat ID nella pagina <b>Impostazioni</b> di PriceHunter per autorizzare il bot e ricevere gli alert."
        )
        send_telegram_message(welcome_msg, chat_id=chat_id)
        return

    print(f"[Telegram Bot] Comando ricevuto da {chat_id}: '{clean_text}'")

    # Route commands
    if clean_lower in ("/s", "/scan", "/scansiona") or clean_lower.startswith(("/s ", "/scan ", "/scansiona ")):
        handle_telegram_scan_command(chat_id)
    elif clean_lower.startswith(("/a ", "/a\n", "/add ", "/add\n", "/aggiungi ", "/aggiungi\n")):
        handle_telegram_add_command(chat_id, clean_text)
    elif clean_lower in ("/list", "/l", "/articoli", "/items"):
        handle_telegram_list_command(chat_id)
    elif clean_lower in ("/help", "/h", "/start", "/guida", "/info"):
        handle_telegram_help_command(chat_id)
    else:
        # Default unknown command feedback
        fallback_msg = (
            f"Comando non riconosciuto: <code>{html.escape(text[:30])}</code>\n\n"
            f"Usa <code>/s</code> per scansionare, <code>/a &lt;nome&gt; &lt;soglia&gt;</code> per aggiungere un articolo, o <code>/help</code>."
        )
        send_telegram_message(fallback_msg, chat_id=chat_id)


# --- Polling Worker Thread ---

def _telegram_polling_worker():
    global _bot_running
    offset = None
    conflict_count = 0
    print("[Telegram Bot] Listener comandi avviato in background.")

    while _bot_running:
        token, chat_id, enabled = get_telegram_config()
        if not enabled or not token:
            time.sleep(5)
            continue

        try:
            url = f"https://api.telegram.org/bot{token}/getUpdates"
            params = {"timeout": 20}
            if offset:
                params["offset"] = offset

            resp = requests.get(url, params=params, timeout=25)
            if resp.status_code == 200:
                conflict_count = 0
                data = resp.json()
                if data.get("ok"):
                    for update in data.get("result", []):
                        offset = update["update_id"] + 1
                        msg = update.get("message") or update.get("edited_message")
                        if msg:
                            try:
                                process_telegram_message(msg)
                            except Exception as e:
                                print(f"[Telegram Bot] Errore elaborazione comando: {e}")
            elif resp.status_code == 409:
                conflict_count += 1
                backoff = min(60, 10 * conflict_count)
                print(f"[Telegram Bot] Avviso 409: Conflitto con un'altra istanza bot. Riprovo tra {backoff}s...")
                time.sleep(backoff)
            elif resp.status_code in (401, 404):
                print(f"[Telegram Bot] Errore {resp.status_code}: Token Telegram non valido.")
                time.sleep(15)
            else:
                print(f"[Telegram Bot] Risposta HTTP inattesa {resp.status_code}: {resp.text}")
                time.sleep(3)
        except requests.exceptions.Timeout:
            # Normal long-polling timeout when no new messages arrived
            continue
        except Exception as err:
            print(f"[Telegram Bot] Errore di rete getUpdates: {err}")
            time.sleep(4)

    print("[Telegram Bot] Listener comandi terminato.")

def start_telegram_bot():
    global _bot_running, _bot_thread
    if not is_telegram_listener_enabled():
        print("[Telegram Bot] Listener comandi disabilitato da configurazione (TELEGRAM_BOT_LISTENER=0).")
        return

    with _bot_lock:
        if not _bot_running:
            _bot_running = True
            _bot_thread = threading.Thread(target=_telegram_polling_worker, daemon=True)
            _bot_thread.start()

def stop_telegram_bot():
    global _bot_running
    with _bot_lock:
        _bot_running = False

def restart_telegram_bot():
    stop_telegram_bot()
    time.sleep(0.5)
    start_telegram_bot()
