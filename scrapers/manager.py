import asyncio
import queue
import threading
import traceback
from typing import List, Dict, Any, Optional, Callable
from playwright.async_api import async_playwright
from playwright_stealth import Stealth

from scrapers.amazon import AmazonScraper
from scrapers.boulanger import BoulangerScraper
from scrapers.dealabs import DealabsScraper
from scrapers.cdiscount import CdiscountScraper
from database import (
    get_item, get_items, save_store_results,
    update_item_best_price, update_item_status, get_setting,
    get_item_effective_stores
)
from notifier import send_price_alert

# --- Centralized Queue & Concurrency Management ---

_scraping_queue = queue.Queue()
_queue_lock = threading.Lock()
_scrape_lock = threading.Lock()  # Ensures strictly ONE Playwright browser runs at a time
_enqueued_items = set()          # Set of item_ids currently waiting in queue
_is_scraping = False
_current_task_info = ""
_current_item_id: Optional[int] = None
_worker_thread: Optional[threading.Thread] = None


def get_scraping_status() -> Dict[str, Any]:
    with _queue_lock:
        return {
            "is_scraping": _is_scraping,
            "current_task": _current_task_info,
            "current_item_id": _current_item_id,
            "queue_length": _scraping_queue.qsize() + (1 if _is_scraping else 0),
            "queued_count": _scraping_queue.qsize(),
            "queued_item_ids": list(_enqueued_items),
        }


def _worker_loop():
    global _is_scraping, _current_task_info, _current_item_id
    while True:
        try:
            job = _scraping_queue.get(timeout=2.0)
        except queue.Empty:
            continue

        job_type = job.get("type")
        on_complete = job.get("on_complete")

        try:
            if job_type == "item":
                item_id = job.get("item_id")
                with _queue_lock:
                    _enqueued_items.discard(item_id)
                    _is_scraping = True
                    _current_item_id = item_id

                update_item_status(item_id, "scraping")
                res = run_sync_scrape_item(item_id)
                if on_complete and callable(on_complete):
                    try:
                        on_complete(res)
                    except Exception as cb_err:
                        print(f"[Worker] Errore callback per item #{item_id}: {cb_err}")

            elif job_type == "all":
                with _queue_lock:
                    _is_scraping = True
                    _current_item_id = None

                res = run_sync_scrape_all()
                if on_complete and callable(on_complete):
                    try:
                        on_complete(res)
                    except Exception as cb_err:
                        print(f"[Worker] Errore callback per scansione globale: {cb_err}")

        except Exception as e:
            print(f"[Worker] Errore durante esecuzione job {job}: {e}")
            traceback.print_exc()
        finally:
            with _queue_lock:
                _is_scraping = False
                _current_task_info = ""
                _current_item_id = None
            _scraping_queue.task_done()


def _ensure_worker_running():
    global _worker_thread
    if _worker_thread is None or not _worker_thread.is_alive():
        _worker_thread = threading.Thread(target=_worker_loop, daemon=True, name="ScraperQueueWorker")
        _worker_thread.start()


def enqueue_item_scrape(item_id: int, on_complete: Optional[Callable] = None) -> bool:
    """
    Enqueues a single item for scraping without crashing or overloading the system.
    If another scan is in progress, updates the item's status to 'queued'.
    """
    item = get_item(item_id)
    if not item:
        return False

    with _queue_lock:
        if item_id in _enqueued_items:
            print(f"[Queue] Articolo #{item_id} già presente in coda.")
            return True
        if _is_scraping and _current_item_id == item_id:
            print(f"[Queue] Articolo #{item_id} è già in scansione attiva.")
            return True

        if _is_scraping:
            update_item_status(item_id, "queued")
            print(f"[Queue] Scansione in corso: articolo #{item_id} ('{item['query']}') aggiunto in coda.")
        else:
            update_item_status(item_id, "scraping")
            print(f"[Queue] Coda libera: articolo #{item_id} ('{item['query']}') pronto all'avvio.")

        _enqueued_items.add(item_id)
        _scraping_queue.put({
            "type": "item",
            "item_id": item_id,
            "on_complete": on_complete
        })
        _ensure_worker_running()
        return True


def enqueue_scrape_all(on_complete: Optional[Callable] = None) -> bool:
    """
    Enqueues a full batch scrape of all active items.
    """
    with _queue_lock:
        _scraping_queue.put({
            "type": "all",
            "on_complete": on_complete
        })
        _ensure_worker_running()
        return True


# --- Scraper Manager Implementation ---

class ScraperManager:
    def __init__(self):
        self.scrapers = [
            AmazonScraper("amazon.it", "Amazon.it"),
            AmazonScraper("amazon.fr", "Amazon.fr"),
            AmazonScraper("amazon.es", "Amazon.es"),
            AmazonScraper("amazon.de", "Amazon.de"),
            BoulangerScraper(),
            DealabsScraper(),
            CdiscountScraper(),
        ]
        self.stealth = Stealth()

    async def _create_browser_context(self, p):
        proxy_url = get_setting("proxy_url", "").strip()
        proxy_dict = {"server": proxy_url} if proxy_url else None

        launch_args = [
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--disable-extensions",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-breakpad",
            "--disable-component-update",
            "--disable-sync",
            "--mute-audio",
        ]

        browser = await p.chromium.launch(
            headless=True,
            args=launch_args
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            locale="it-IT",
            proxy=proxy_dict,
            viewport={"width": 1280, "height": 800}
        )

        # Block heavy media resources (images, fonts, video) to reduce RAM usage by ~80%
        # Image URLs are already present in HTML src attributes and don't need byte downloads.
        async def _block_heavy_resources(route):
            try:
                if route.request.resource_type in ["image", "media", "font"]:
                    await route.abort()
                else:
                    await route.continue_()
            except Exception:
                pass

        await context.route("**/*", _block_heavy_resources)
        return browser, context

    async def scrape_single_item(self, item_id: int) -> Dict[str, Any]:
        global _is_scraping, _current_task_info, _current_item_id
        with _queue_lock:
            _is_scraping = True
            _current_item_id = item_id

        item = get_item(item_id)
        if not item:
            with _queue_lock:
                _is_scraping = False
                _current_item_id = None
            return {"success": False, "error": "Articolo non trovato"}

        update_item_status(item_id, "scraping")
        query = item["query"]
        target_price = item.get("target_price")
        allow_refurbished = bool(item.get("allow_refurbished", 0))
        excluded_keywords = (item.get("excluded_keywords") or item.get("notes") or "").strip()
        refurb_txt = " (Ricondizionato ammesso)" if allow_refurbished else " (Solo Nuovo)"
        ex_txt = f" [Esclusioni: {excluded_keywords}]" if excluded_keywords else ""
        _current_task_info = f"Scansione per: '{query}'{refurb_txt}{ex_txt}"
        print(f"[Manager] Inizio scansione per articolo #{item_id}: '{query}' (Soglia: {target_price}€){refurb_txt}{ex_txt}")

        results = []
        effective_stores = set(get_item_effective_stores(item_id))
        print(f"[Manager] Store attivi per articolo #{item_id}: {sorted(list(effective_stores))}")

        try:
            async with async_playwright() as p:
                browser, context = await self._create_browser_context(p)

                for scraper in self.scrapers:
                    if scraper.domain.lower() not in effective_stores:
                        print(f"[Manager] -> Store {scraper.name} ({scraper.domain}) disabilitato, salto.")
                        results.append({
                            "store": scraper.name,
                            "title": None,
                            "price": None,
                            "currency": "€",
                            "url": None,
                            "image_url": None,
                            "available": False,
                            "error_message": "Disabilitato nelle impostazioni"
                        })
                        continue

                    _current_task_info = f"Scansione {scraper.name} per '{query}'"
                    print(f"[Manager] -> Esecuzione {scraper.name}...")

                    # Browser auto-recovery if disconnected or killed
                    try:
                        if not browser.is_connected():
                            print(f"[Manager] Browser disconnesso prima di {scraper.name}, riavvio istanza Chromium...")
                            browser, context = await self._create_browser_context(p)
                    except Exception:
                        browser, context = await self._create_browser_context(p)

                    # Fresh isolated page per store: prevents memory leaks and ensures 1 crash doesn't poison others
                    page = None
                    try:
                        page = await context.new_page()
                        await self.stealth.apply_stealth_async(page)
                        res = await scraper.scrape(
                            query=query,
                            page=page,
                            target_price=target_price,
                            allow_refurbished=allow_refurbished,
                            excluded_keywords=excluded_keywords
                        )
                        results.append(res)
                        print(f"[Manager]    Risultato {scraper.name}: Prezzo={res.get('price')}€, Disp={res.get('available')}, Titolo={str(res.get('title'))[:45]}")
                    except Exception as err:
                        print(f"[Manager]    Errore con {scraper.name}: {err}")
                        results.append({
                            "store": scraper.name,
                            "title": None,
                            "price": None,
                            "currency": "€",
                            "url": None,
                            "image_url": None,
                            "available": False,
                            "error_message": str(err)[:100]
                        })
                    finally:
                        if page is not None:
                            try:
                                if not page.is_closed():
                                    await page.close()
                            except Exception:
                                pass

                    await asyncio.sleep(0.5)

                try:
                    if browser.is_connected():
                        await browser.close()
                except Exception:
                    pass

            # Save store results in DB
            save_store_results(item_id, results)

            # Find the best genuine deal among available results
            valid_results = [r for r in results if r.get("available") and r.get("price") is not None and r.get("price") > 0]
            if valid_results:
                best_deal = min(valid_results, key=lambda x: x["price"])
                update_item_best_price(
                    item_id=item_id,
                    best_price=best_deal.get("price"),
                    best_store=best_deal.get("store"),
                    best_url=best_deal.get("url"),
                    best_title=best_deal.get("title"),
                    status="active"
                )
                print(f"[Manager] Miglior prezzo valido per '{query}': {best_deal.get('price')}€ su {best_deal.get('store')} ({best_deal.get('title')})")

                # Check target price and trigger Telegram alert
                fresh_item = get_item(item_id)
                send_price_alert(fresh_item, best_deal)
            else:
                update_item_best_price(
                    item_id=item_id,
                    best_price=None,
                    best_store=None,
                    best_url=None,
                    best_title=None,
                    status="not_found"
                )
                print(f"[Manager] Nessun prodotto valido corrispondente a '{query}' (accessori scartati)")

            return {"success": True, "results": results}

        except Exception as e:
            traceback.print_exc()
            update_item_status(item_id, "not_found")
            return {"success": False, "error": str(e)}
        finally:
            with _queue_lock:
                if _scraping_queue.empty():
                    _is_scraping = False
                    _current_task_info = ""
                    _current_item_id = None

    async def scrape_all_active_items(self):
        items = get_items(active_only=True)
        if not items:
            print("[Manager] Nessun articolo attivo da scansionare.")
            return

        print(f"[Manager] Avvio scansione batch per {len(items)} articoli...")
        for item in items:
            await self.scrape_single_item(item["id"])
            await asyncio.sleep(1)
        print("[Manager] Scansione batch completata.")


def run_sync_scrape_item(item_id: int):
    with _scrape_lock:
        manager = ScraperManager()
        return asyncio.run(manager.scrape_single_item(item_id))


def run_sync_scrape_all():
    with _scrape_lock:
        manager = ScraperManager()
        return asyncio.run(manager.scrape_all_active_items())
