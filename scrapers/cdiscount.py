import asyncio
import urllib.parse
from typing import Dict, Any, Optional
from scrapers.base import BaseScraper, evaluate_candidate, parse_price


class CdiscountScraper(BaseScraper):
    def __init__(self):
        super().__init__(name="Cdiscount", domain="cdiscount.com")

    async def scrape(
        self,
        query: str,
        page,
        target_price: Optional[float] = None,
        allow_refurbished: bool = False,
        excluded_keywords: Optional[str] = None
    ) -> Dict[str, Any]:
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

        encoded_query = urllib.parse.quote_plus(query.strip())
        url = f"https://www.cdiscount.com/search/10/{encoded_query}.html"
        result["url"] = url

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            await asyncio.sleep(1.5)

            # Dismiss cookie banner
            try:
                cookie_btn = (
                    await page.query_selector("#footer_tc_privacy_button_2") or
                    await page.query_selector("#footer_tc_privacy_button_3") or
                    await page.query_selector("button:has-text('Accepter & Fermer')") or
                    await page.query_selector("button:has-text('Continuer sans accepter')")
                )
                if cookie_btn and await cookie_btn.is_visible():
                    await cookie_btn.click()
                    await asyncio.sleep(0.5)
            except Exception:
                pass

            page_title = await page.title()
            if any(w in page_title.lower() for w in ["captcha", "robot", "attention required", "access denied"]):
                result["error_message"] = "Verifica captcha o blocco di accesso da Cdiscount"
                return result

            # Wait for product cards
            try:
                await page.wait_for_selector(
                    ".offerWrapper, article[data-e2e='offer-item'], li[data-sku], .jsPrdList",
                    timeout=6000
                )
            except Exception:
                pass

            # Scroll down slightly to trigger lazy-loaded cards
            try:
                await page.evaluate("window.scrollBy(0, 1000)")
                await asyncio.sleep(0.5)
            except Exception:
                pass

            cards = await page.query_selector_all(
                ".offerWrapper, article[data-e2e='offer-item'], li[data-sku], .jsPrdList, article"
            )

            if not cards:
                result["error_message"] = "Nessun prodotto trovato su Cdiscount"
                return result

            valid_candidates = []
            seen_urls = set()

            for rank, card in enumerate(cards[:35]):
                # Title (prioritize [data-e2e='lplr-title'] or h3/h2 over container with reviews)
                title_el = (
                    await card.query_selector("[data-e2e='lplr-title']") or
                    await card.query_selector("h3, h2") or
                    await card.query_selector("a[title]") or
                    await card.query_selector("[class*='title'], [class*='Title']")
                )
                title = ""
                if title_el:
                    h_child = await title_el.query_selector("h3, h2, [data-e2e='lplr-title']")
                    if h_child:
                        title = (await h_child.inner_text()).strip()
                    else:
                        title = (await title_el.inner_text()).strip()
                    if not title:
                        title = (await title_el.get_attribute("title") or "").strip()
                if "\n" in title:
                    title = title.split("\n")[0].strip()

                # Clean Title
                clean_title = " ".join(title.split())

                # Price (prioritize [data-e2e='lplr-price'] or .prdtPrice / .price over comparison price containers)
                price_el = (
                    await card.query_selector("[data-e2e='lplr-price']") or
                    await card.query_selector(".prdtPrice") or
                    await card.query_selector(".price") or
                    await card.query_selector("[class*='price']") or
                    await card.query_selector("span:has-text('€')")
                )
                price_val = None
                if price_el:
                    price_txt = (await price_el.inner_text()).strip()
                    price_val = parse_price(price_txt)

                # Link
                href = await card.evaluate("""e => {
                    const a = e.closest("a") || e.querySelector("a");
                    return a ? a.getAttribute("href") : "";
                }""")
                if href:
                    href = href.split("?")[0].split("#")[0]
                    if href.startswith("//"):
                        href = f"https:{href}"
                    elif not href.startswith("http"):
                        if not href.startswith("/"):
                            href = f"/{href}"
                        href = f"https://www.cdiscount.com{href}"

                if href in seen_urls:
                    continue
                if href:
                    seen_urls.add(href)

                # Image
                img_el = await card.query_selector("img[src*='cdiscount'], img")
                img_src = (await img_el.get_attribute("src")) if img_el else ""
                if img_src and img_src.startswith("//"):
                    img_src = f"https:{img_src}"

                # Badges / Condition (Reconditionné / Occasion)
                badge_el = await card.query_selector("[class*='condition'], [class*='badge'], [class*='state'], .prdtEtat")
                badge_text = (await badge_el.inner_text()).strip() if badge_el else ""

                if clean_title and price_val:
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
            result["error_message"] = f"Errore scansione Cdiscount: {str(e)[:100]}"

        return result
