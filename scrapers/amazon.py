import urllib.parse
import asyncio
from typing import Optional
from scrapers.base import BaseScraper, parse_price, evaluate_candidate, extract_coupon_discount

AMAZON_DOMESTIC_POSTAL_CODES = {
    "amazon.it": "15121",
    "amazon.fr": "75001",
    "amazon.de": "10115",
    "amazon.es": "28001",
}

class AmazonScraper(BaseScraper):
    def __init__(self, domain: str = "amazon.it", name: str = None):
        super().__init__(name=name or f"Amazon ({domain.replace('amazon.', '').upper()})", domain=domain)

    async def _ensure_domestic_location(self, page):
        zip_code = AMAZON_DOMESTIC_POSTAL_CODES.get(self.domain)
        if not zip_code:
            return
        try:
            loc_slot = await page.query_selector("#nav-global-location-slot")
            if not loc_slot:
                return

            loc_text = await loc_slot.inner_text()
            if zip_code in loc_text:
                return

            try:
                accept_cookies = await page.query_selector("#sp-cc-accept")
                if accept_cookies and await accept_cookies.is_visible():
                    await accept_cookies.click()
                    await asyncio.sleep(0.3)
            except Exception:
                pass

            await loc_slot.click()
            await page.wait_for_selector("#GLUXZipUpdateInput, #GLUXChangePostalCodeLink", timeout=3000)

            change_link = await page.query_selector("#GLUXChangePostalCodeLink")
            if change_link and await change_link.is_visible():
                await change_link.click()
                await asyncio.sleep(0.4)

            inp = await page.query_selector("#GLUXZipUpdateInput")
            if inp:
                await inp.fill(zip_code)
                btn = await page.query_selector("#GLUXZipUpdate .a-button-inner, #GLUXZipUpdate input")
                if btn:
                    await btn.click()
                    await asyncio.sleep(1.5)
                    done = await page.query_selector("button[name='glowDoneButton']")
                    if done and await done.is_visible():
                        try:
                            async with page.expect_navigation(wait_until="domcontentloaded", timeout=10000):
                                await done.click()
                        except Exception:
                            try:
                                await done.click()
                            except Exception:
                                pass
                            await asyncio.sleep(2.0)
        except Exception:
            pass

    async def _fetch_dp_price(self, page, href: str, allow_refurbished: bool = False):
        try:
            await page.goto(href, wait_until="domcontentloaded", timeout=15000)
            await asyncio.sleep(1.5)

            p_val = None

            # 1. New accordion row
            new_row = await page.query_selector("#newAccordionRow, #buyNew_section, #newAccordionRow_feature_div")
            if new_row:
                p_el = await new_row.query_selector(".a-price:not([data-a-strike='true']) .a-offscreen, .priceToPay, #newBuyBoxPrice")
                if p_el:
                    p_val = parse_price(await p_el.inner_text())

            # 2. General selectors
            if not p_val:
                selectors = [
                    "#apex-pricetopay-accessibility-label",
                    "#buybox .a-price:not([data-a-strike='true']) .a-offscreen",
                    "#newBuyBoxPrice",
                    "#price_inside_buybox",
                    "#corePriceDisplay_desktop_feature_div .priceToPay",
                    "#corePrice_desktop .a-price:not([data-a-strike='true']) .a-offscreen",
                    "#corePriceDisplay_desktop_feature_div .a-price:not([data-a-strike='true']) .a-offscreen",
                ]
                for sel in selectors:
                    el = await page.query_selector(sel)
                    if el:
                        txt = await el.inner_text()
                        val = parse_price(txt)
                        if val and val > 0:
                            is_used = False
                            try:
                                is_used = await el.evaluate('e => !!e.closest("#usedAccordionRow, #buyUsed_section, #usedAccordionRow_feature_div")')
                            except Exception:
                                pass

                            if not allow_refurbished and is_used:
                                continue
                            p_val = val
                            break

            # 3. Buybox text verification
            if p_val and not allow_refurbished:
                buybox = await page.query_selector("#buybox, #desktop_buybox")
                if buybox:
                    bb_txt = (await buybox.inner_text()).lower()
                    if any(w in bb_txt for w in ["usato:", "seconda mano", "used:"]) and not any(w in bb_txt for w in ["acquista nuovo", "buy new", "nuovo"]):
                        return None, None

            if p_val and p_val > 0:
                body_txt = await page.inner_text("body")
                disc_p, note = extract_coupon_discount(p_val, body_txt[:4000])
                return disc_p, note
        except Exception:
            pass
        return None, None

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
        url = f"https://www.{self.domain}/s?k={encoded_query}"
        result["url"] = url
        
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            await asyncio.sleep(1.0)

            # Dismiss cookie banner
            try:
                accept_cookies = await page.query_selector("#sp-cc-accept")
                if accept_cookies and await accept_cookies.is_visible():
                    await accept_cookies.click()
                    await asyncio.sleep(0.5)
            except Exception:
                pass

            # Ensure domestic shipping location is active so Amazon returns domestic deals & vouchers
            await self._ensure_domestic_location(page)

            page_title = await page.title()
            if "Robot Check" in page_title or "Captcha" in page_title:
                result["error_message"] = "Verifica captcha richiesta da Amazon"
                return result

            # Wait for search results or brand cards to appear in the DOM
            try:
                await page.wait_for_selector(
                    'div[data-component-type="s-search-result"]',
                    timeout=8000
                )
            except Exception:
                pass

            # Scroll down smoothly to trigger lazy-loaded cards and offscreen prices
            try:
                await page.evaluate("window.scrollBy(0, 1200)")
                await asyncio.sleep(0.6)
                await page.evaluate("window.scrollBy(0, 1200)")
                await asyncio.sleep(0.6)
            except Exception:
                pass

            raw_items = await page.query_selector_all(
                'div[data-component-type="s-search-result"], div[data-asin]:not([data-asin=""])'
            )
            items = []
            seen_card_asins = set()
            for it in raw_items:
                asin = await it.get_attribute("data-asin") or ""
                if asin and asin in seen_card_asins:
                    continue
                has_title = await it.query_selector("h2 a span, h2, .a-truncate-full, img[alt], a[aria-label]")
                if not has_title:
                    continue
                if asin:
                    seen_card_asins.add(asin)
                items.append(it)
                if len(seen_card_asins) >= 50:
                    break

            if not items:
                result["error_message"] = "Nessun prodotto trovato"
                return result

            valid_candidates = []
            pending_dp_candidates = []
            seen_asins = set()

            for rank, item in enumerate(items):
                asin = await item.get_attribute("data-asin") or ""
                if asin:
                    if asin in seen_asins:
                        continue
                    seen_asins.add(asin)

                title_el = (
                    await item.query_selector("h2 a span, h2, .a-truncate-full") or
                    await item.query_selector("img[alt]") or
                    await item.query_selector("a[aria-label]")
                )
                title = ""
                if title_el:
                    title = (await title_el.inner_text()).strip()
                    if not title:
                        title = (await title_el.get_attribute("alt") or await title_el.get_attribute("aria-label") or "").strip()

                # Extract subtitle / feature snippet / variation descriptor (e.g. on Amazon.fr cards)
                sub_text = await item.evaluate('''e => {
                    const h2 = e.querySelector("h2");
                    if (!h2) return "";
                    const candidates = Array.from(e.querySelectorAll(".a-section.a-spacing-none.a-spacing-top-micro, div:has(> span.a-size-base.a-color-secondary)"));
                    for (const c of candidates) {
                        if (c.querySelector("[class*='star'], [class*='review'], [class*='icon-star']")) continue;
                        const txt = c.innerText.trim();
                        if (/\\b\\d[,.]\\d\\s*(sur|out of|su|von|de)\\s*5\\b/i.test(txt)) continue;
                        if (/^\\(?\\d+([kK]|\\+)?\\)?$/.test(txt)) continue;
                        if (c.querySelector(".a-price, [class*='price']") || txt.includes("€") || /(ancien|list price|mediano|prix de|rabais)/i.test(txt)) continue;
                        if (/(sponsoris|sponsored|adholder|avis|achet[eé]s?|bought|livraison|delivery|spedizione|versand|env[ií]o)/i.test(txt)) continue;
                        if (txt.length >= 8) {
                            return txt;
                        }
                    }
                    return "";
                }''')
                full_title = f"{title} {sub_text}".strip() if sub_text else title
                
                # Check for badges (e.g. Amazon Renewed, Reconditionné)
                badge_el = await item.query_selector(".a-badge-text, .s-label-popover-hover, [class*='badge']")
                badge_text = (await badge_el.inner_text()).strip() if badge_el else ""

                link_el = await item.query_selector("a:has(h2), h2 a, a.s-no-outline, a[href*='/dp/']")
                item_href = await link_el.get_attribute("href") if link_el else ""
                if asin:
                    item_href = f"https://www.{self.domain}/dp/{asin}"
                elif item_href:
                    if not item_href.startswith("http"):
                        item_href = f"https://www.{self.domain}{item_href}"
                    if "/dp/" in item_href:
                        item_href = item_href.split("?")[0]

                img_el = await item.query_selector("img.s-image, img")
                img_src = await img_el.get_attribute("src") if img_el else ""

                price_val = None
                price_el = await item.query_selector(".a-price:not([data-a-strike='true']) .a-offscreen") or await item.query_selector(".a-price .a-offscreen")
                if price_el:
                    price_text = await price_el.inner_text()
                    price_val = parse_price(price_text)
                    
                if not price_val:
                    whole_el = await item.query_selector(".a-price:not([data-a-strike='true']) .a-price-whole")
                    frac_el = await item.query_selector(".a-price:not([data-a-strike='true']) .a-price-fraction")
                    if whole_el:
                        whole_txt = (await whole_el.inner_text()).strip().replace(".", "").replace(",", "")
                        frac_txt = (await frac_el.inner_text()).strip() if frac_el else "00"
                        price_val = parse_price(f"{whole_txt}.{frac_txt}")

                # Check for coupon / voucher discounts
                coupon_note = None
                if price_val:
                    try:
                        card_text = await item.inner_text()
                        coupon_el = await item.query_selector(".s-coupon-highlight-color, [data-component-type='s-coupon-component'], [class*='coupon'], [class*='voucher']")
                        if coupon_el:
                            c_txt = await coupon_el.inner_text()
                            card_text = f"{card_text}\n{c_txt}"

                        discounted_p, coupon_note = extract_coupon_discount(price_val, card_text)
                        if discounted_p < price_val:
                            price_val = discounted_p
                    except Exception:
                        pass

                if full_title and price_val:
                    score = evaluate_candidate(
                        query=query,
                        title=full_title,
                        price=price_val,
                        target_price=target_price,
                        rank=rank,
                        allow_refurbished=allow_refurbished,
                        extra_text=badge_text,
                        excluded_keywords=excluded_keywords
                    )
                    if score > 0:
                        candidate_title = f"{title} [{coupon_note}]" if coupon_note else title
                        valid_candidates.append({
                            "title": candidate_title,
                            "price": price_val,
                            "url": item_href or url,
                            "image_url": img_src,
                            "rank": rank,
                            "score": score
                        })
                elif full_title and not price_val and item_href:
                    # Test title match (for items showing 'Visualizza opzioni' / variations)
                    score_title = evaluate_candidate(
                        query=query,
                        title=full_title,
                        price=target_price or 100.0,
                        target_price=None,
                        rank=rank,
                        allow_refurbished=allow_refurbished,
                        extra_text=badge_text,
                        excluded_keywords=excluded_keywords
                    )
                    if score_title > 0:
                        pending_dp_candidates.append((rank, title, item_href, img_src, badge_text))

            # If no price was found on search cards, resolve from top matching detail page
            if not valid_candidates and pending_dp_candidates:
                rank, title, item_href, img_src, badge_text = pending_dp_candidates[0]
                dp_price, dp_coupon_note = await self._fetch_dp_price(page, item_href, allow_refurbished=allow_refurbished)
                if dp_price:
                    score = evaluate_candidate(
                        query=query,
                        title=title,
                        price=dp_price,
                        target_price=target_price,
                        rank=rank,
                        allow_refurbished=allow_refurbished,
                        extra_text=badge_text,
                        excluded_keywords=excluded_keywords
                    )
                    if score > 0:
                        candidate_title = f"{title} [{dp_coupon_note}]" if dp_coupon_note else title
                        valid_candidates.append({
                            "title": candidate_title,
                            "price": dp_price,
                            "url": item_href or url,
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
            result["error_message"] = f"Errore scansione {self.name}: {str(e)[:100]}"

        return result
