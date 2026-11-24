import urllib.parse
import asyncio
from typing import Optional
from scrapers.base import BaseScraper, parse_price, evaluate_candidate

async def safe_text(el) -> str:
    if not el:
        return ""
    try:
        t = await el.text_content()
        return t.strip() if t else ""
    except Exception:
        return ""

class BoulangerScraper(BaseScraper):
    def __init__(self):
        super().__init__(name="Boulanger", domain="boulanger.com")

    async def scrape(
        self,
        query: str,
        page,
        target_price: Optional[float] = None,
        allow_refurbished: bool = False,
        excluded_keywords: Optional[str] = None
    ) -> dict:
        result = {
            "store": self.name,
            "title": None,
            "price": None,
            "currency": "€",
            "url": None,
            "image_url": None,
            "available": False,
            "error_message": None
        }
        
        encoded_query = urllib.parse.quote_plus(query)
        url = f"https://www.boulanger.com/resultats?tr={encoded_query}"
        result["url"] = url
        
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            await asyncio.sleep(2)
            
            # Dismiss cookie consent
            try:
                cookie_btn = await page.query_selector("#didomi-notice-agree-button") or \
                             await page.query_selector("button:has-text('Continuer sans accepter')")
                if cookie_btn:
                    await cookie_btn.click()
                    await asyncio.sleep(1)
            except Exception:
                pass

            # Wait for products to load and scroll to trigger lazy loading
            try:
                await page.wait_for_selector(
                    ".product-list-item, article.product-item, div[data-product-id], .productTile",
                    timeout=6000
                )
            except Exception:
                pass

            try:
                await page.evaluate("window.scrollBy(0, 1000)")
                await asyncio.sleep(0.5)
            except Exception:
                pass

            products = await page.query_selector_all(
                ".product-list-item, article.product-item, div[data-product-id], .productTile, article"
            )
            
            if not products:
                result["error_message"] = "Nessun prodotto trovato su Boulanger"
                return result

            valid_candidates = []
            for rank, prod in enumerate(products[:35]):
                # Brand
                brand_el = await prod.query_selector(".brand, [class*='brand']")
                brand_txt = await safe_text(brand_el)
                
                # Title
                title_el = await prod.query_selector("h2, .product-title, .title, a[class*='title'], [class*='name']")
                raw_title = await safe_text(title_el)
                
                clean_title = " ".join(raw_title.split())
                if brand_txt and brand_txt.lower() not in clean_title.lower():
                    clean_title = f"{brand_txt} {clean_title}"
                
                # Check badges / condition (e.g. Reconditionné / Occasion)
                badge_el = await prod.query_selector(".product-state, .badge, [class*='state'], [class*='condition']")
                badge_text = await safe_text(badge_el)

                # Link
                a_el = await prod.query_selector("a[href*='/ref/']") or await prod.query_selector("a[href]")
                href = (await a_el.get_attribute("href")) if a_el else ""
                if href and not href.startswith("http"):
                    href = f"https://www.boulanger.com{href}"
                    
                # Price (strictly prioritize actual selling price over old/reference prices)
                price_el = (
                    await prod.query_selector("p.price__amount, .price__amount") or
                    await prod.query_selector(".product-list__product-price-main, .price__content") or
                    await prod.query_selector(".product-price:not([class*='old']):not([class*='reference'])") or
                    await prod.query_selector(".price:not([class*='old']):not([class*='reference'])") or
                    await prod.query_selector("[class*='price']:not([class*='old']):not([class*='reference'])")
                )
                price_val = None
                if price_el:
                    price_txt = await safe_text(price_el)
                    price_val = parse_price(price_txt)

                img_el = await prod.query_selector("img[src*='boulanger'], img")
                img_src = (await img_el.get_attribute("src")) if img_el else ""

                if clean_title and len(clean_title) > 3 and price_val:
                    score = evaluate_candidate(
                        query=query,
                        title=clean_title,
                        price=price_val,
                        target_price=target_price,
                        rank=rank,
                        allow_refurbished=allow_refurbished,
                        extra_text=badge_text,
                        excluded_keywords=excluded_keywords
                    )
                    if score > 0:
                        valid_candidates.append({
                            "title": clean_title,
                            "price": price_val,
                            "url": href or url,
                            "image_url": img_src,
                            "rank": rank,
                            "score": score
                        })

            if valid_candidates:
                best = min(valid_candidates, key=lambda x: x["price"])
                result["title"] = best["title"]
                result["price"] = best["price"]
                result["url"] = best["url"]
                result["image_url"] = best["image_url"]
                result["available"] = True
            else:
                result["error_message"] = "Nessun prodotto corrispondente trovato (accessori o ricondizionati esclusi)"

        except Exception as e:
            result["error_message"] = f"Errore scansione Boulanger: {str(e)[:100]}"

        return result
