import asyncio
import traceback
from typing import List, Dict, Any
from playwright.async_api import async_playwright
from playwright_stealth import Stealth

from scrapers.amazon import AmazonScraper
from scrapers.boulanger import BoulangerScraper
from scrapers.dealabs import DealabsScraper
from database import (
    get_item, get_items, save_store_results,
    update_item_best_price, update_item_status, get_setting
)
from notifier import send_price_alert

# Global scraping state to prevent concurrent overlapping runs
_is_scraping = False
_current_task_info = ""

def get_scraping_status():
    return {
        "is_scraping": _is_scraping,
        "current_task": _current_task_info
    }

class ScraperManager:
    def __init__(self):
        self.scrapers = [
            AmazonScraper("amazon.it", "Amazon.it"),
            AmazonScraper("amazon.fr", "Amazon.fr"),
            AmazonScraper("amazon.es", "Amazon.es"),
            AmazonScraper("amazon.de", "Amazon.de"),
            BoulangerScraper(),
            DealabsScraper(),
        ]
        self.stealth = Stealth()

    async def _create_browser_context(self, p):
        proxy_url = get_setting("proxy_url", "").strip()
        proxy_dict = {"server": proxy_url} if proxy_url else None
        
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu"
            ]
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            locale="it-IT",
            proxy=proxy_dict,
            viewport={"width": 1280, "height": 800}
        )
        return browser, context

    async def scrape_single_item(self, item_id: int) -> Dict[str, Any]:
        global _is_scraping, _current_task_info
        _is_scraping = True
        
        item = get_item(item_id)
        if not item:
            _is_scraping = False
            return {"success": False, "error": "Articolo non trovato"}
            
        update_item_status(item_id, "scraping")
        query = item["query"]
        target_price = item.get("target_price")
        allow_refurbished = bool(item.get("allow_refurbished", 0))
        refurb_txt = " (Ricondizionato ammesso)" if allow_refurbished else " (Solo Nuovo)"
        _current_task_info = f"Scansione per: '{query}'{refurb_txt}"
        print(f"[Manager] Inizio scansione per articolo #{item_id}: '{query}' (Soglia: {target_price}€){refurb_txt}")

        results = []
        from database import get_item_effective_stores
        effective_stores = set(get_item_effective_stores(item_id))
        print(f"[Manager] Store attivi per articolo #{item_id}: {sorted(list(effective_stores))}")

        try:
            async with async_playwright() as p:
                browser, context = await self._create_browser_context(p)
                page = await context.new_page()
                await self.stealth.apply_stealth_async(page)
                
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
                    try:
                        res = await scraper.scrape(
                            query=query,
                            page=page,
                            target_price=target_price,
                            allow_refurbished=allow_refurbished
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
                    await asyncio.sleep(1)

                await browser.close()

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
            _is_scraping = False
            _current_task_info = ""

    async def scrape_all_active_items(self):
        global _is_scraping, _current_task_info
        items = get_items(active_only=True)
        if not items:
            print("[Manager] Nessun articolo attivo da scansionare.")
            return

        print(f"[Manager] Avvio scansione batch per {len(items)} articoli...")
        try:
            for item in items:
                await self.scrape_single_item(item["id"])
                await asyncio.sleep(2)
        finally:
            _is_scraping = False
            _current_task_info = ""
        print("[Manager] Scansione batch completata.")

def run_sync_scrape_item(item_id: int):
    manager = ScraperManager()
    return asyncio.run(manager.scrape_single_item(item_id))

def run_sync_scrape_all():
    manager = ScraperManager()
    return asyncio.run(manager.scrape_all_active_items())
