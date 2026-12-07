import unittest
from playwright.async_api import async_playwright
from scrapers.amazon import AmazonScraper
from scrapers.dealabs import DealabsScraper
from scrapers.boulanger import BoulangerScraper
from scrapers.cdiscount import CdiscountScraper


class TestScrapersIntegration(unittest.IsolatedAsyncioTestCase):
    """
    Component & Integration tests for scrapers using real DOM/HTML structures
    captured from Amazon (IT, FR) and Dealabs, mocked via Playwright route interception.
    Runs fast, 100% deterministically, and completely offline.
    """

    async def asyncSetUp(self):
        self.p = await async_playwright().start()
        self.browser = await self.p.chromium.launch(headless=True)
        self.context = await self.browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            locale="it-IT",
            viewport={"width": 1280, "height": 800}
        )
        self.page = await self.context.new_page()

    async def asyncTearDown(self):
        await self.browser.close()
        await self.p.stop()

    def _mock_route(self, html: str):
        return lambda route: route.fulfill(
            status=200,
            headers={"content-type": "text/html; charset=utf-8"},
            body=html.encode("utf-8")
        )

    # --- Amazon.it Integration Tests ---

    async def test_amazon_it_bundle_s340_2_plus_1(self):
        """
        Verify that Amazon.it detects the 2+1 bundle in a brand showcase card (ASIN B0FL21QWTY at 303.99€)
        even with 'Compatibile con HomeBase 3' in the title.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Amazon.it : eufy s340 2+1</title></head>
        <body>
            <div id="nav-global-location-slot">Il tuo indirizzo di consegna: 15121</div>
            <!-- Other irrelevant search cards -->
            <div data-component-type="s-search-result" data-asin="B0FL1S2MXR">
                <h2><a class="a-link-normal" href="/dp/B0FL1S2MXR"><span>eufy Security SoloCam S340 Confezione da 2</span></a></h2>
                <div class="a-section a-spacing-none a-spacing-top-micro"><span>Sorveglianza a 360°, Wi-Fi a 2,4 GHz, Compatibile HomeBase 3.</span></div>
                <div class="a-price"><span class="a-offscreen">250,00 €</span></div>
            </div>
            <!-- Brand showcase card for the 2+1 bundle (B0FL21QWTY at 303.99€) -->
            <div data-asin="B0FL21QWTY" class="a-section a-spacing-none _c2Itd_container_1AABc">
                <a class="a-link-normal" href="https://www.amazon.it/dp/B0FL21QWTY"
                   aria-label="eufy by Anker SoloCam S340 2+1, Telecamera Wi-Fi Esterno Energia Solare | Nessun Punto Cieco, Wi-Fi 2,4 GHz, Senza Costi, Compatibile con HomeBase 3, Sorveglianza Esterna.">
                    <span class="a-truncate-full a-offscreen">eufy by Anker SoloCam S340 2+1, Telecamera Wi-Fi Esterno Energia Solare | Nessun Punto Cieco, Wi-Fi 2,4 GHz, Senza Costi, Compatibile con HomeBase 3, Sorveglianza Esterna.</span>
                </a>
                <div class="a-price"><span class="a-offscreen">303,99 €</span></div>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = AmazonScraper("amazon.it", "Amazon.it")
        res = await scraper.scrape("eufy s340 2+1", self.page, target_price=350.0)

        self.assertTrue(res["available"], f"Scraper should find available item: {res}")
        self.assertEqual(res["price"], 303.99)
        self.assertEqual(res["store"], "Amazon.it")
        self.assertIn("B0FL21QWTY", res["url"])
        self.assertIn("2+1", res["title"])

    async def test_amazon_fr_bundle_s340_2_plus_1(self):
        """
        Verify that Amazon.fr detects the 2+1 bundle at 319.99€ via its subtitle
        'paquet de 2+HomeBase 3' and CamelCase 'SoloCamS340', rejecting the 2-pack at 214.99€.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Amazon.fr : eufy s340 2+1</title></head>
        <body>
            <div id="nav-global-location-slot">Livrer à: 75001</div>
            <!-- Card 0: 2+1 Bundle (319.99€) with CamelCase SoloCamS340 and HomeBase in subtitle -->
            <div data-component-type="s-search-result" data-asin="B0FL21QWTY">
                <h2><a href="/dp/B0FL21QWTY"><span>eufy SoloCamS340 3K Caméra surveillance wifi extérieur sans fil</span></a></h2>
                <div class="a-section a-spacing-none a-spacing-top-micro">
                    <span class="a-size-base a-color-secondary">Caméras solaire, 360° PTZ,sans frais,suivi auto,détection IA, vision nocturne,paquet de 2+HomeBase 3,stockage intégré de 8 Go</span>
                </div>
                <div class="a-price"><span class="a-offscreen">319,99 €</span></div>
            </div>
            <!-- Card 1: 2-Pack without HomeBase (214.99€) -->
            <div data-component-type="s-search-result" data-asin="B0FL1S2MXR">
                <h2><a href="/dp/B0FL1S2MXR"><span>eufy SoloCamS340 3K Caméra surveillance wifi extérieur sans fil</span></a></h2>
                <div class="a-section a-spacing-none a-spacing-top-micro">
                    <span class="a-size-base a-color-secondary">Caméras solaire,360° PTZ, sans frais, suivi auto, détection IA vision nocturne couleurs, paquet de 2</span>
                </div>
                <div class="a-price"><span class="a-offscreen">214,99 €</span></div>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = AmazonScraper("amazon.fr", "Amazon.fr")
        res = await scraper.scrape("eufy s340 2+1", self.page, target_price=350.0)

        self.assertTrue(res["available"], f"Scraper should find available item: {res}")
        self.assertEqual(res["price"], 319.99)
        self.assertEqual(res["store"], "Amazon.fr")
        self.assertIn("B0FL21QWTY", res["url"])

    async def test_amazon_it_single_s340_with_voucher(self):
        """
        Verify that Amazon.it extracts the single camera and applies the 'Paghi 99,99 € con coupon' voucher.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Amazon.it : eufy s340</title></head>
        <body>
            <div id="nav-global-location-slot">Il tuo indirizzo: 15121</div>
            <div data-component-type="s-search-result" data-asin="B0CF8R2P24">
                <h2><a href="/dp/B0CF8R2P24"><span>eufy by Anker S340 Doppio Obiettivo Telecamera Wi-Fi Esterno con Solare</span></a></h2>
                <div class="a-price"><span class="a-offscreen">109,99 €</span></div>
                <div class="s-coupon-highlight-color">
                    <span class="a-color-base">Paghi 99,99 € con coupon</span>
                </div>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = AmazonScraper("amazon.it", "Amazon.it")
        res = await scraper.scrape("eufy s340", self.page, target_price=120.0)

        self.assertTrue(res["available"])
        self.assertEqual(res["price"], 99.99, "Coupon should discount price from 109.99€ to 99.99€")
        self.assertIn("B0CF8R2P24", res["url"])

    async def test_amazon_fr_sonoff_4pack_vs_single_sensor(self):
        """
        Verify that searching for 'sonoff senseguard gen2 4' selects the 4-pack (Lot de 4 at 27.17€)
        and does NOT match the single sensor (14.08€) whose rating is '4,0 sur 5 étoiles'.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Amazon.fr : sonoff senseguard gen2 4</title></head>
        <body>
            <div id="nav-global-location-slot">Livrer à: 75001</div>
            <!-- Card 0: 4-Pack (27.17€) with 'Lot de 4 capteurs' -->
            <div data-component-type="s-search-result" data-asin="B0GKFB66JZ">
                <h2><a href="/dp/B0GKFB66JZ"><span>SONOFF SenseGuard DW Gen2 Zigbee Lot de 4 capteurs de fenêtre</span></a></h2>
                <div class="a-price"><span class="a-offscreen">27,17 €</span></div>
            </div>
            <!-- Card 1: Single sensor (14.08€) with star ratings '4,0 sur 5 étoiles (72)' -->
            <div data-component-type="s-search-result" data-asin="B0GKFB3XCL">
                <h2><a href="/dp/B0GKFB3XCL"><span>SONOFF SenseGuard DW Gen2 Zigbee Capteur de fenêtre avec alarme sabotage</span></a></h2>
                <div class="a-section a-spacing-none a-spacing-top-micro">
                    <span class="a-icon-alt">4,0 sur 5 étoiles</span>
                    <span>(72)</span>
                </div>
                <div class="a-price"><span class="a-offscreen">14,08 €</span></div>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = AmazonScraper("amazon.fr", "Amazon.fr")
        res = await scraper.scrape("sonoff senseguard gen2 4", self.page, target_price=28.0)

        self.assertTrue(res["available"], f"Scraper should find available item: {res}")
        self.assertEqual(res["price"], 27.17, "Should select the 4-pack at 27.17€, not the single sensor at 14.08€")
        self.assertIn("B0GKFB66JZ", res["url"])

    async def test_amazon_fr_samsung_a57(self):
        """
        Verify that Amazon.fr extracts Samsung Galaxy A57 5G (385.00€) in grid layout.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Amazon.fr : samsung a57</title></head>
        <body>
            <div id="nav-global-location-slot">Livrer à: 75001</div>
            <div data-component-type="s-search-result" data-asin="B0GY29PJ8F">
                <h2><a href="/dp/B0GY29PJ8F"><span>Samsung Galaxy A57 5G Gris 8 Go 128 Go AMZ</span></a></h2>
                <div class="a-price"><span class="a-offscreen">385,00 €</span></div>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = AmazonScraper("amazon.fr", "Amazon.fr")
        res = await scraper.scrape("samsung a57", self.page, target_price=450.0)

        self.assertTrue(res["available"], f"Scraper should find available item: {res}")
        self.assertEqual(res["price"], 385.00)
        self.assertIn("B0GY29PJ8F", res["url"])

    async def test_amazon_fr_google_pixel_11(self):
        """
        Verify that Amazon.fr extracts Google Pixel 11 256GB (648.99€).
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Amazon.fr : google pixel 11</title></head>
        <body>
            <div id="nav-global-location-slot">Livrer à: 75001</div>
            <div data-component-type="s-search-result" data-asin="B0H62LV77B">
                <h2><a href="/dp/B0H62LV77B"><span>Google Pixel 11 – Smartphone Android débloqué – Noir Volcanique, 256GB</span></a></h2>
                <div class="a-price"><span class="a-offscreen">648,99 €</span></div>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = AmazonScraper("amazon.fr", "Amazon.fr")
        res = await scraper.scrape("google pixel 11", self.page, target_price=700.0)

        self.assertTrue(res["available"], f"Scraper should find available item: {res}")
        self.assertEqual(res["price"], 648.99)
        self.assertIn("B0H62LV77B", res["url"])

    async def test_amazon_fr_iphone_18_pro_space_thousands_separator(self):
        """
        Verify that Amazon.fr extracts 'Apple iPhone 18 Pro 256 Go' priced with space thousands
        separator ('1 479,00 €' or '1\u202f479,00 €') accurately as 1479.00€.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Amazon.fr : iphone 18 pro 256</title></head>
        <body>
            <div id="nav-global-location-slot">Livrer à: 75001</div>
            <div data-component-type="s-search-result" data-asin="B0HJB51CT9">
                <h2><a href="/dp/B0HJB51CT9"><span>Apple iPhone 18 Pro 256 Go - Bourgogne</span></a></h2>
                <div class="a-price"><span class="a-offscreen">1 479,00 €</span></div>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = AmazonScraper("amazon.fr", "Amazon.fr")
        res = await scraper.scrape("iphone 18 pro 256", self.page, target_price=1200.0)

        self.assertTrue(res["available"], f"Should find iPhone 18 Pro: {res}")
        self.assertEqual(res["price"], 1479.00)
        self.assertIn("B0HJB51CT9", res["url"])

    async def test_amazon_de_iphone_18_pro_with_battery_feature(self):
        """
        Verify that Amazon.de extracts 'Apple iPhone 18 Pro (256 GB) - Schwarz' even when
        the subtitle mentions all-day battery life ('Batterie für den ganzen Tag').
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Amazon.de : iphone 18 pro 256</title></head>
        <body>
            <div id="nav-global-location-slot">Liefern nach: 10115</div>
            <div data-component-type="s-search-result" data-asin="B0HJBC3TDH">
                <h2><a href="/dp/B0HJBC3TDH"><span>Apple iPhone 18 Pro (256 GB) - Schwarz</span></a></h2>
                <div class="a-section a-spacing-none a-spacing-top-micro">
                    <span>6,3" Super Retina XDR Display mit ProMotion, Batterie für den ganzen Tag, 48 MP Fusion Hauptkamera mit variabler Blende</span>
                </div>
                <div class="a-price"><span class="a-offscreen">1.447,00 €</span></div>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = AmazonScraper("amazon.de", "Amazon.de")
        res = await scraper.scrape("iphone 18 pro 256", self.page, target_price=1200.0)

        self.assertTrue(res["available"], f"Should find iPhone 18 Pro on Amazon.de: {res}")
        self.assertEqual(res["price"], 1447.00)
        self.assertIn("B0HJBC3TDH", res["url"])

    async def test_amazon_captcha_handling(self):
        """
        Verify that AmazonScraper gracefully reports Captcha when Amazon returns Robot Check.
        """
        mock_html = "<html><head><meta charset='utf-8'><title>Robot Check</title></head><body>Enter characters below</body></html>"
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = AmazonScraper("amazon.it", "Amazon.it")
        res = await scraper.scrape("eufy s340", self.page)

        self.assertFalse(res["available"])
        self.assertIn("captcha", res["error_message"].lower())

    # --- Dealabs Integration Tests ---

    async def test_dealabs_s340_skips_expired_and_picks_active(self):
        """
        Verify that DealabsScraper strictly skips deals marked with 'Expiré'
        and selects the lowest active deal matching the query.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Résultats de recherche pour "eufy s340"</title></head>
        <body>
            <!-- 1. Expired deal at 95.90€ (from screenshot 3) -->
            <div class="threadListCard thread-clickRoot">
                <span class="badge--expired">Expiré le 5 sept.</span>
                <strong class="thread-title">
                    <a href="https://www.dealabs.com/bons-plans/eufy-s340-expired-deal">Caméra de Surveillance Solaire Eufy SoloCam S340 - 3K, 360°</a>
                </strong>
                <span class="thread-price">95,90€</span>
                <span class="text--color-greyShade">Dispo. chez Galaxus</span>
            </div>

            <!-- 2. Active deal at 109.00€ (from screenshot 4) -->
            <div class="threadListCard thread-clickRoot">
                <span class="size--all-s">Posté il y a 4 h.</span>
                <strong class="thread-title">
                    <a href="https://www.dealabs.com/bons-plans/eufy-s340-active-deal">Caméra surveillance wifi extérieure sans fil, 8Go intégrés eufy Cam S340 3K (Vendeurs Tiers)</a>
                </strong>
                <span class="thread-price">109€</span>
                <span class="text--color-greyShade">Dispo. chez Amazon</span>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = DealabsScraper()
        res = await scraper.scrape("eufy s340", self.page, target_price=120.0)

        self.assertTrue(res["available"], f"DealabsScraper should find active deal: {res}")
        self.assertEqual(res["price"], 109.0, "Should pick active 109€ deal and skip 95.90€ expired deal")
        self.assertIn("active-deal", res["url"])
        self.assertIn("Amazon", res["title"])

    async def test_dealabs_bundle_no_match(self):
        """
        Verify that searching for 'eufy s340 2+1' on Dealabs correctly reports no valid candidate
        when only single cameras or 4-packs are present.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Résultats de recherche pour "eufy s340 2+1"</title></head>
        <body>
            <!-- Single camera, not a 2+1 bundle -->
            <div class="threadListCard thread-clickRoot">
                <span class="size--all-s">Posté il y a 1 j.</span>
                <strong class="thread-title">
                    <a href="https://www.dealabs.com/bons-plans/eufy-single-cam">Camera de sécurité Eufy S340</a>
                </strong>
                <span class="thread-price">109€</span>
            </div>
            <!-- Pack of 4 cameras, not 2+1 -->
            <div class="threadListCard thread-clickRoot">
                <span class="size--all-s">Posté il y a 2 j.</span>
                <strong class="thread-title">
                    <a href="https://www.dealabs.com/bons-plans/eufy-pack-4">Pack de 4 caméras eufy SoloCam S340 + HomeBase S380</a>
                </strong>
                <span class="thread-price">545€</span>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = DealabsScraper()
        res = await scraper.scrape("eufy s340 2+1", self.page, target_price=350.0)

        self.assertFalse(res["available"])
        self.assertIn("nessun prodotto valido", res["error_message"].lower())

    async def test_dealabs_iphone_18_pro_space_thousands_separator(self):
        """
        Verify that Dealabs extracts '[Clients Red by SFR] Smartphone 6,3" Apple iPhone 18 Pro - 12/256 Go'
        priced with space separator ('1 279€') accurately as 1279.00€.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Résultats de recherche pour "iphone 18 pro 256"</title></head>
        <body>
            <div class="threadListCard thread-clickRoot">
                <span class="size--all-s">Posté il y a 2 j.</span>
                <strong class="thread-title">
                    <a href="https://www.dealabs.com/bons-plans/iphone-18-pro-256">[Clients Red by SFR] Smartphone 6,3" Apple iPhone 18 Pro - 12/256 Go, 3 Coloris (Via 200€ d'ODR sur Facture)</a>
                </strong>
                <span class="thread-price">1 279€</span>
                <span class="text--color-greyShade">Dispo. chez RED by SFR</span>
            </div>
            <!-- Pro Max deal that must be rejected for 'iphone 18 pro' -->
            <div class="threadListCard thread-clickRoot">
                <span class="size--all-s">Posté il y a 4 j.</span>
                <strong class="thread-title">
                    <a href="https://www.dealabs.com/bons-plans/iphone-18-pro-max">Smartphone 6.9" Apple iPhone 18 Pro Max - 5G, 12 Go RAM, 256 Go</a>
                </strong>
                <span class="thread-price">1 384,65€</span>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = DealabsScraper()
        res = await scraper.scrape("iphone 18 pro 256", self.page, target_price=1200.0)

        self.assertTrue(res["available"], f"Should find iPhone 18 Pro on Dealabs: {res}")
        self.assertEqual(res["price"], 1279.00)
        self.assertIn("iphone-18-pro-256", res["url"])

    async def test_dealabs_relative_url_normalized_to_absolute(self):
        """
        Verify that Dealabs relative href (/bons-plans/sample-deal-123) is converted to
        absolute URL (https://www.dealabs.com/bons-plans/sample-deal-123).
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Dealabs : samsung s26</title></head>
        <body>
            <div class="threadListCard thread-clickRoot">
                <strong class="thread-title">
                    <a href="/bons-plans/samsung-galaxy-s26-fe-128gb-3458466">Smartphone 6,7" Samsung Galaxy S26 FE 128Go</a>
                </strong>
                <span class="thread-price">299€</span>
                <span class="text--color-greyShade">Dispo. chez Boulanger</span>
            </div>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = DealabsScraper()
        res = await scraper.scrape("samsung s26", self.page, target_price=400.0)

        self.assertTrue(res["available"])
        self.assertEqual(res["price"], 299.0)
        self.assertEqual(res["url"], "https://www.dealabs.com/bons-plans/samsung-galaxy-s26-fe-128gb-3458466")
        self.assertTrue(res["url"].startswith("https://www.dealabs.com/"))

    async def test_dealabs_cloudflare_handling(self):
        """
        Verify that DealabsScraper gracefully handles Cloudflare verification challenge.
        """
        mock_html = "<html><head><meta charset='utf-8'><title>Just a moment... Cloudflare</title></head><body>Verify you are human</body></html>"
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = DealabsScraper()
        res = await scraper.scrape("eufy s340", self.page)

        self.assertFalse(res["available"])
        self.assertIn("cloudflare", res["error_message"].lower())

    # --- Boulanger Integration Tests ---

    async def test_boulanger_google_pixel_11(self):
        """
        Verify that BoulangerScraper accurately extracts the real discounted selling price
        (649,00 €) and ignores the reference / strike-through price (799,00 € -18%).
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Boulanger : google pixel 11</title></head>
        <body>
            <article class="product-list-item">
                <span class="brand">GOOGLE</span>
                <h2 class="product-title">
                    <a href="/ref/1243470">Smartphone GOOGLE Pixel 11 5G 256Go Noir Volcanique</a>
                </h2>
                <!-- Reference price container -->
                <div class="product-list__product-area-3">
                    <span class="oldPrice">799,00€</span>
                    <span class="discount">-18%</span>
                </div>
                <!-- Actual selling price container -->
                <div class="product-list__product-price-main">
                    <p class="price__amount">649,00€</p>
                </div>
            </article>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = BoulangerScraper()
        res = await scraper.scrape("google pixel 11", self.page, target_price=700.0)

        self.assertTrue(res["available"], f"BoulangerScraper should find available item: {res}")
        self.assertEqual(res["price"], 649.0, "Should extract discounted price 649.00€ instead of old reference price 799.00€")
        self.assertEqual(res["store"], "Boulanger")
        self.assertIn("1243470", res["url"])

    async def test_boulanger_reconditionne_exclusion(self):
        """
        Verify that BoulangerScraper excludes reconditioned items when allow_refurbished=False.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Boulanger : google pixel 11</title></head>
        <body>
            <article class="product-list-item">
                <span class="brand">GOOGLE</span>
                <h2 class="product-title">
                    <a href="/ref/recond123">Smartphone GOOGLE Pixel 11 5G 256Go</a>
                </h2>
                <div class="product-state">Reconditionné Très Bon État</div>
                <div class="product-list__product-price-main">
                    <p class="price__amount">499,00€</p>
                </div>
            </article>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = BoulangerScraper()
        res = await scraper.scrape("google pixel 11", self.page, target_price=700.0, allow_refurbished=False)

        self.assertFalse(res["available"], "Should reject reconditioned item when allow_refurbished=False")

    # --- Cdiscount Integration Tests ---

    async def test_cdiscount_samsung_s25_with_excluded_keywords(self):
        """
        Verify that CdiscountScraper extracts genuine Samsung S25 and respects excluded_keywords='fe'.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Samsung s25 - Cdiscount</title></head>
        <body>
            <!-- Card 1: S25 FE at 347.50€ (must be rejected when 'fe' is excluded) -->
            <a href="https://www.cdiscount.com/telephonie/samsung-galaxy-s25-fe-128go.html">
                <article class="offerWrapper" data-e2e="offer-item">
                    <h3 data-e2e="lplr-title">Version Internationale - SAMSUNG Galaxy S25 FE AI Smartphone 128Go</h3>
                    <div class="price">347,50 €</div>
                </article>
            </a>
            <!-- Card 2: genuine S25 at 386.98€ (must be chosen) -->
            <a href="/telephonie/samsung-galaxy-s25-ai-smartphone-128-go.html">
                <article class="offerWrapper" data-e2e="offer-item">
                    <h3 data-e2e="lplr-title">Version Internationale - SAMSUNG Galaxy S25 AI Smartphone 128 Go Bleu nuit</h3>
                    <div class="price">386,98 €</div>
                    <img src="//www.cdiscount.com/pdt2/img.jpg">
                </article>
            </a>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = CdiscountScraper()
        res = await scraper.scrape("samsung s25", self.page, target_price=600.0, excluded_keywords="fe")

        self.assertTrue(res["available"], f"CdiscountScraper should find available item: {res}")
        self.assertEqual(res["price"], 386.98)
        self.assertEqual(res["store"], "Cdiscount")
        self.assertEqual(res["url"], "https://www.cdiscount.com/telephonie/samsung-galaxy-s25-ai-smartphone-128-go.html")
        self.assertEqual(res["image_url"], "https://www.cdiscount.com/pdt2/img.jpg")
        self.assertNotIn("FE", res["title"])

    async def test_cdiscount_reconditionne_exclusion(self):
        """
        Verify that CdiscountScraper excludes reconditioned items when allow_refurbished=False.
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Samsung s25 - Cdiscount</title></head>
        <body>
            <a href="https://www.cdiscount.com/telephonie/samsung-galaxy-s25.html">
                <article class="offerWrapper" data-e2e="offer-item">
                    <h3 data-e2e="lplr-title">SAMSUNG Galaxy S25 128 Go Noir</h3>
                    <div class="prdtEtat">Reconditionné Excellent état</div>
                    <div class="price">299,00 €</div>
                </article>
            </a>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = CdiscountScraper()
        res = await scraper.scrape("samsung s25", self.page, target_price=500.0, allow_refurbished=False)

        self.assertFalse(res["available"], "Should reject reconditioned item when allow_refurbished=False")

    async def test_cdiscount_captcha_handling(self):
        """
        Verify that CdiscountScraper gracefully handles captcha / robot check.
        """
        mock_html = "<html><head><meta charset='utf-8'><title>Robot or human? Cdiscount</title></head><body>Vérification captcha</body></html>"
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = CdiscountScraper()
        res = await scraper.scrape("samsung s25", self.page)

        self.assertFalse(res["available"])
        self.assertIn("captcha", res["error_message"].lower())

    async def test_cdiscount_michelin_sos_grip_evolution(self):
        """
        Verify that CdiscountScraper correctly finds Michelin SOS Grip Evolution,
        matching 'S.O.S.' in title with 'SOS' in query, avoiding the strike-through
        comparison price (Prix de comparaison 77,90 €), stripping review star noise,
        and choosing the best available price (54.73 €).
        """
        mock_html = """
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Michelin SOS Grip Evolution - Cdiscount</title></head>
        <body>
            <!-- Card 0: Michelin SOS Grip Evolution 9 at 66.08€ with review stars -->
            <a href="//www.cdiscount.com/auto/equipement-auto/michelin-chaussettes-a-neige-s-o-s-grip-r-ev/f-133010206-mic3221320084199.html#mpos=1|mp">
                <article class="offerWrapper" data-e2e="offer-item">
                    <div class="titleReviews">
                        <h3 data-e2e="lplr-title" class="title">MICHELIN - Chaussettes à neige - S.O.S. GRIP® EVOLUTION 9</h3>
                        <div class="ratingStars"><span>5 / 5</span><span>5 avis</span></div>
                    </div>
                    <div class="priceAndAdd">
                        <div data-e2e="lplr-price" class="price"><span>66,08 €</span></div>
                    </div>
                    <img src="//www.cdiscount.com/pdt2/1/9/9/img9.jpg">
                </article>
            </a>
            <!-- Card 1: Michelin SOS Grip Evolution 3 at 54.73€ (best price) with comparison price 77.90€ -->
            <a href="//www.cdiscount.com/auto/equipement-auto/michelin-chaussettes-a-neige-s-o-s-grip-r-ev/f-133010206-mic3221320084137.html#mpos=2|mp">
                <article class="offerWrapper" data-e2e="offer-item">
                    <div class="titleReviews">
                        <h3 data-e2e="lplr-title" class="title">MICHELIN - Chaussettes à neige - S.O.S. GRIP® EVOLUTION 3</h3>
                        <div class="ratingStars"><span>4,6 / 5</span><span>12 avis</span></div>
                    </div>
                    <div class="priceAndAdd">
                        <div class="blockPrices">
                            <div class="SecondaryPrice-label">Prix de comparaison</div>
                            <div class="SecondaryPrice-price"><span>77,90 €</span></div>
                            <div data-e2e="lplr-price" class="price"><span>54,73 €</span></div>
                        </div>
                    </div>
                    <img src="//www.cdiscount.com/pdt2/1/3/7/img3.jpg">
                </article>
            </a>
            <!-- Card 2: Irrelevant brand (SNO-PRO) that should not be matched -->
            <a href="//www.cdiscount.com/auto/equipement-auto/sno-pro.html">
                <article class="offerWrapper" data-e2e="offer-item">
                    <h3 data-e2e="lplr-title">Chaussettes SNO-PRO essential XL</h3>
                    <div data-e2e="lplr-price" class="price"><span>49,90 €</span></div>
                </article>
            </a>
        </body>
        </html>
        """
        await self.page.route("**/*", self._mock_route(mock_html))

        scraper = CdiscountScraper()
        res = await scraper.scrape("Michelin SOS Grip Evolution", self.page)

        self.assertTrue(res["available"], f"Scraper should find available item: {res}")
        self.assertEqual(res["price"], 54.73, "Should select lowest valid price 54.73€ and not comparison price 77.90€")
        self.assertEqual(res["store"], "Cdiscount")
        self.assertEqual(res["title"], "MICHELIN - Chaussettes à neige - S.O.S. GRIP® EVOLUTION 3")
        self.assertEqual(res["image_url"], "https://www.cdiscount.com/pdt2/1/3/7/img3.jpg")
        self.assertEqual(res["url"], "https://www.cdiscount.com/auto/equipement-auto/michelin-chaussettes-a-neige-s-o-s-grip-r-ev/f-133010206-mic3221320084137.html")
        self.assertNotIn("#mpos", res["url"], "URL should strip anchor hash fragments")


if __name__ == "__main__":
    unittest.main()
