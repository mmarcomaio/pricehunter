import urllib.parse
import asyncio
from typing import Optional
from scrapers.base import BaseScraper, parse_price, evaluate_candidate, extract_coupon_discount


class DealabsScraper(BaseScraper):
    def __init__(self):
        super().__init__(name="Dealabs", domain="dealabs.com")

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
        url = f"https://www.dealabs.com/search?q={encoded_query}"
        result["url"] = url

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            await asyncio.sleep(2)

            # Dismiss cookie banner if present
            try:
                accept_cookies = await page.query_selector('button[data-t="acceptAllButton"], #onetrust-accept-btn-handler, button:has-text("Accepter")')
                if accept_cookies and await accept_cookies.is_visible():
                    await accept_cookies.click()
                    await asyncio.sleep(0.5)
            except Exception:
                pass

            page_title = await page.title()
            if "Cloudflare" in page_title or "Attention Required" in page_title or "Just a moment" in page_title:
                result["error_message"] = "Verifica Cloudflare richiesta da Dealabs"
                return result

            try:
                await page.wait_for_selector(".thread-title a, strong.thread-title a, a[data-t='threadTitle'], article", timeout=5000)
            except Exception:
                pass

            try:
                await page.evaluate("window.scrollBy(0, 1000)")
                await asyncio.sleep(0.5)
            except Exception:
                pass

            # Query deal links
            deal_links = await page.query_selector_all(".thread-title a, strong.thread-title a, a[data-t='threadTitle']")
            if not deal_links:
                deal_links = await page.query_selector_all("a[href*='/bons-plans/']:not([class*='btn']):not([class*='avatar'])")

            if not deal_links:
                result["error_message"] = "Nessuna offerta trovata su Dealabs"
                return result

            valid_candidates = []
            seen_urls = set()

            for rank, link in enumerate(deal_links[:35]):
                title = (await link.inner_text()).strip()
                item_href = (await link.get_attribute("href") or "").strip()
                if item_href and not item_href.startswith("http"):
                    if not item_href.startswith("/"):
                        item_href = f"/{item_href}"
                    item_href = f"https://www.dealabs.com{item_href}"

                if not title or not item_href or item_href in seen_urls:
                    continue
                seen_urls.add(item_href)

                card = await link.evaluate_handle('e => e.closest(".thread-clickRoot, article, .threadGrid") || e.closest(".threadListCard")')
                if not card:
                    continue

                # Check if deal is expired (checks badge, status classes, and card text)
                is_expired = await card.evaluate('''e => {
                    if (!e) return false;
                    const text = e.innerText.toLowerCase();
                    const expEl = e.querySelector(".isExpired, [class*='expired'], [class*='is-expired'], [class*='mute--text'], [class*='badge--expired']");
                    const hasExpWord = text.includes("expiré") || text.includes("expire ") || text.includes("terminé") || text.includes("plus disponible");
                    return !!expEl || hasExpWord;
                }''')
                if is_expired:
                    continue

                # Extract price element
                p_el = (
                    await card.query_selector(".thread-price") or
                    await card.query_selector("span[class*='size--all-xl']:not([class*='lineThrough'])") or
                    await card.query_selector("span[class*='size--fromW3-xxl']:not([class*='lineThrough'])") or
                    await card.query_selector("span:not([class*='lineThrough']):has-text('€')")
                )
                price_txt = (await p_el.inner_text()).strip() if p_el else ""
                price_val = parse_price(price_txt)

                # Check coupons/vouchers inside card text
                coupon_note = None
                if price_val:
                    try:
                        card_text = await card.evaluate("e => e.innerText")
                        discounted_p, coupon_note = extract_coupon_discount(price_val, card_text)
                        if discounted_p < price_val:
                            price_val = discounted_p
                    except Exception:
                        pass

                # Extract image
                img_el = await card.query_selector("img")
                img_src = await img_el.get_attribute("src") if img_el else ""

                # Extract merchant/store info (e.g. Amazon, Cdiscount, Eufy)
                merchant_el = await card.query_selector(".text--color-greyShade, [class*='merchant'], span.overflow--ellipsis")
                merchant_txt = (await merchant_el.inner_text()).replace("Dispo. chez", "").strip() if merchant_el else ""

                if title and price_val:
                    score = evaluate_candidate(
                        query=query,
                        title=title,
                        price=price_val,
                        target_price=target_price,
                        rank=rank,
                        allow_refurbished=allow_refurbished,
                        excluded_keywords=excluded_keywords
                    )
                    if score > 0:
                        candidate_title = title
                        if merchant_txt:
                            candidate_title = f"{candidate_title} ({merchant_txt})"
                        if coupon_note:
                            candidate_title = f"{candidate_title} [{coupon_note}]"

                        valid_candidates.append({
                            "title": candidate_title,
                            "price": price_val,
                            "url": item_href,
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
                result["error_message"] = "Nessun prodotto valido corrispondente trovato su Dealabs"

        except Exception as e:
            result["error_message"] = f"Errore scansione Dealabs: {str(e)[:100]}"

        return result
