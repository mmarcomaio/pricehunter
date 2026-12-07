import unittest
from scrapers.base import evaluate_candidate, is_refurbished_text


class TestCandidateEvaluation(unittest.TestCase):
    """
    Test suite for product candidate evaluation logic in scrapers/base.py.
    """

    # --- Sonoff Zigbee Dongle Tests ---

    def test_sonoff_dongle_p_valid_variants(self):
        query = "sonoff zigbee dongle p"
        valid_titles = [
            "SONOFF Universal Zigbee 3.0 USB Dongle Plus (ZBDongle-P)",
            "SONOFF Zigbee 3.0 USB Dongle Plus, TI CC2652P Coordinatore",
            "SONOFF ZBDongle-P Zigbee 3.0 USB Dongle Plus Gateway",
            "SONOFF Zigbee 3.0 USB Dongle Plus Gateway ZBDongle-P",
            "SONOFF ZBDongle-P Zigbee 3.0 USB Gateway",
            "SONOFF ZBDongleP Zigbee 3.0 USB Dongle Plus",
            "SONOFF Dongle P Zigbee 3.0 USB Plus",
        ]
        for title in valid_titles:
            with self.subTest(title=title):
                score = evaluate_candidate(query, title, price=21.14)
                self.assertGreater(score, 0, f"Expected '{title}' to match query '{query}'")

    def test_sonoff_dongle_p_word_order_insensitivity(self):
        queries = [
            "sonoff zigbee dongle p",
            "dongle sonoff zigbee p",
            "sonoff dongle zigbee p",
            "zigbee dongle sonoff p",
        ]
        title = "SONOFF Universal Zigbee 3.0 USB Dongle Plus (ZBDongle-P)"
        for q in queries:
            with self.subTest(query=q):
                score = evaluate_candidate(q, title, price=21.14)
                self.assertGreater(score, 0, f"Expected '{title}' to match query '{q}'")

    def test_sonoff_dongle_e_and_max_rejection(self):
        query = "sonoff zigbee dongle p"
        invalid_titles = [
            "SONOFF Zigbee USB Dongle Plus (ZBDongle-E)",
            "SONOFF Zigbee/Thread PoE Dongle Max (Dongle-M)",
            "SONOFF Zigbee 3.0 & Thread USB Dongle (Dongle-LMG21)",
        ]
        for title in invalid_titles:
            with self.subTest(title=title):
                score = evaluate_candidate(query, title, price=18.0)
                self.assertEqual(score, -1.0, f"Expected '{title}' to be disqualified for query '{query}'")

    def test_sonoff_accessory_rejection(self):
        query = "sonoff zigbee dongle p"
        accessories = [
            ("Cavo prolunga USB per Sonoff Dongle Plus", 5.99),
            ("Custodia protettiva per Sonoff USB Dongle", 4.50),
            ("Supporto da parete per Sonoff Zigbee Dongle Plus", 7.20),
        ]
        for title, price in accessories:
            with self.subTest(title=title):
                score = evaluate_candidate(query, title, price=price)
                self.assertEqual(score, -1.0, f"Expected accessory '{title}' to be rejected")

    # --- Tier Qualifier Tests (iPhone Pro vs Base vs Pro Max) ---

    def test_iphone_pro_rejection_of_substring_promotion(self):
        query = "iphone 17 pro 256"
        # 'Promotion' must NOT match 'pro'
        bad_title = "Apple iPhone 17 de 256 GB: Pantalla de 6,3 Pulgadas con Promotion, Chip A19"
        score = evaluate_candidate(query, bad_title, price=1029.0)
        self.assertEqual(score, -1.0, "Title with 'Promotion' must not satisfy 'pro'")

    def test_iphone_pro_exact_match(self):
        query = "iphone 17 pro 256"
        good_title = "Apple iPhone 17 Pro de 256 GB: Titanio Negro, Chip A19 Pro"
        score = evaluate_candidate(query, good_title, price=1200.0)
        self.assertGreater(score, 0, "iPhone 17 Pro title must match iPhone 17 Pro query")

    def test_iphone_pro_rejects_pro_max(self):
        query = "iphone 17 pro 256"
        max_title = "Apple iPhone 17 Pro Max de 256 GB: Titanio Desierto"
        score = evaluate_candidate(query, max_title, price=1450.0)
        self.assertEqual(score, -1.0, "Pro Max must be rejected when query specifies Pro without Max")

    def test_iphone_base_model_matching(self):
        query = "iphone 17 256"
        base_title = "Apple iPhone 17 de 256 GB: Pantalla de 6,3 Pulgadas con Promotion, Chip A19"
        pro_title = "Apple iPhone 17 Pro de 256 GB: Titanio Negro, Chip A19 Pro"

        score_base = evaluate_candidate(query, base_title, price=1029.0)
        self.assertGreater(score_base, 0, "Base iPhone 17 should match base query")

        score_pro = evaluate_candidate(query, pro_title, price=1200.0)
        self.assertEqual(score_pro, -1.0, "Pro model must not match base query")

    # --- Gaming and Consoles ---

    def test_playstation_and_dualsense(self):
        q_controller = "dualsense controller ps5"
        valid_controller = "SONY Manette sans fil DualSense PlayStation 5 Noire"
        score = evaluate_candidate(q_controller, valid_controller, price=59.99)
        self.assertGreater(score, 0, "DualSense PS5 controller must match")

        cable_accessory = "PHONILLICO Câble de charge type C pour manette PS5 DualSense"
        score_cable = evaluate_candidate(q_controller, cable_accessory, price=7.99)
        self.assertEqual(score_cable, -1.0, "Charging cable must be rejected as an accessory")

    def test_ps5_slim_not_rejected(self):
        query = "playstation 5"
        title = "Sony PlayStation 5 Slim Standard Edition"
        score = evaluate_candidate(query, title, price=499.0)
        self.assertGreater(score, 0, "PS5 Slim must be accepted for PlayStation 5 query")

    # --- Bundle & Multi-piece Matching Tests ---

    def test_eufy_s340_bundle_matching(self):
        query = "eufy s340 2+1"
        valid_bundle = "eufy by Anker SoloCam S340 2+1, Telecamera Wi-Fi Esterno Energia Solare"
        score_valid = evaluate_candidate(query, valid_bundle, price=329.99, target_price=350.0)
        self.assertGreater(score_valid, 0, "Bundle S340 2+1 must match query 'eufy s340 2+1'")

        # Bundle with spaces '2 + 1' must also match cleanly thanks to '+' normalization
        valid_bundle_spaced = "eufy by Anker SoloCam S340 2 + 1 Telecamera Esterno"
        score_spaced = evaluate_candidate(query, valid_bundle_spaced, price=329.99, target_price=350.0)
        self.assertGreater(score_spaced, 0, "Bundle with '2 + 1' must match query 'eufy s340 2+1'")

        # Query with spaces 'eufy s340 2 + 1' must match '2+1' title
        query_spaced = "eufy s340 2 + 1"
        score_q_spaced = evaluate_candidate(query_spaced, valid_bundle, price=329.99, target_price=350.0)
        self.assertGreater(score_q_spaced, 0, "Query with '2 + 1' must match title with '2+1'")

        # Single camera must be rejected because it lacks '2+1'
        single_cam = "eufy by Anker S340 Doppio Obiettivo Telecamera Wi-Fi Esterno con Solare"
        score_single = evaluate_candidate(query, single_cam, price=109.99, target_price=350.0)
        self.assertEqual(score_single, -1.0, "Single S340 camera must not match bundle 'eufy s340 2+1'")

        # 2-pack without hub must be rejected because it lacks '2+1'
        two_pack = "eufy Security SoloCam S340 Confezione da 2, Telecamera Wi-Fi Esterno"
        score_two = evaluate_candidate(query, two_pack, price=250.0, target_price=350.0)
        self.assertEqual(score_two, -1.0, "2-pack without +1 must not match bundle 'eufy s340 2+1'")

    def test_eufy_s340_french_bundle_and_camelcase(self):
        query = "eufy s340 2+1"

        # French Amazon card with SoloCamS340 CamelCase and 'paquet de 2+HomeBase 3'
        french_bundle = (
            "eufy SoloCamS340 3K Caméra surveillance wifi extérieur sans fil "
            "Caméras solaire, 360° PTZ,sans frais,suivi auto,détection IA, vision nocturne,paquet de 2+HomeBase 3,stockage"
        )
        score_fr = evaluate_candidate(query, french_bundle, price=319.99, target_price=350.0)
        self.assertGreater(score_fr, 0, "French bundle with 'paquet de 2+HomeBase' must match query 'eufy s340 2+1'")

        # French 2-pack without HomeBase must be rejected
        french_2pack_no_hub = (
            "eufy SoloCamS340 3K Caméra surveillance wifi extérieur sans fil "
            "Caméras solaire,360° PTZ, sans frais, suivi auto, détection IA vision nocturne couleurs, paquet de 2"
        )
        score_fr_2pack = evaluate_candidate(query, french_2pack_no_hub, price=214.99, target_price=350.0)
        self.assertEqual(score_fr_2pack, -1.0, "French 2-pack without HomeBase must be rejected for '2+1'")

        # DP variation format 'Base + 2 Pack'
        dp_variation = "eufy SoloCamS340 3K Caméra surveillance wifi extérieur sans fil - Taille: Base + 2 Pack"
        score_dp = evaluate_candidate(query, dp_variation, price=319.99, target_price=350.0)
        self.assertGreater(score_dp, 0, "'Base + 2 Pack' variation must match query 'eufy s340 2+1'")

    def test_eufy_s340_italian_bundle_with_compatibile_clause(self):
        query = "eufy s340 2+1"

        # Italian Amazon bundle mentioning ecosystem compatibility ("Compatibile con HomeBase 3")
        it_title = (
            "eufy by Anker SoloCam S340 2+1, Telecamera Wi-Fi Esterno Energia Solare | "
            "Nessun Punto Cieco, Wi-Fi 2,4 GHz, Senza Costi, Compatibile con HomeBase 3, Sorveglianza Esterna."
        )
        score_it = evaluate_candidate(query, it_title, price=303.99, target_price=350.0)
        self.assertGreater(score_it, 0, "Italian bundle with 'Compatibile con HomeBase 3' must be accepted!")

    # --- Refurbished Items Filter ---

    def test_refurbished_filter_multilingual(self):
        query = "iphone 18 pro 256"
        refurb_titles = [
            "Apple iPhone 18 Pro, 256GB - Sbloccato (Ricondizionato)",
            "Apple iPhone 18 Pro 256Go Reconditionné",
            "Apple iPhone 18 Pro, 256GB - Unlocked (Refurbished)",
            "Apple iPhone 18 Pro, 256GB - Generalüberholt",
            "Apple iPhone 18 Pro, 256GB - Reacondicionado",
        ]
        for title in refurb_titles:
            with self.subTest(title=title):
                # When allow_refurbished=False, must reject
                score_no_refurb = evaluate_candidate(query, title, price=1100.0, allow_refurbished=False)
                self.assertEqual(score_no_refurb, -1.0, f"Expected '{title}' to be rejected when refurbished is not allowed")

                # When allow_refurbished=True, must accept
                score_allow = evaluate_candidate(query, title, price=1100.0, allow_refurbished=True)
                self.assertGreater(score_allow, 0, f"Expected '{title}' to be accepted when allow_refurbished=True")

    # --- Target Price Sanity Filter ---

    def test_battery_features_vs_replacement_batteries(self):
        query = "iphone 18 pro 256"

        # German Amazon snippet mentioning all-day battery life ("Batterie für den ganzen Tag")
        de_title = (
            'Apple iPhone 18 Pro (256 GB) - Schwarz 6,3" Super Retina XDR Display mit ProMotion, '
            'Batterie für den ganzen Tag, 48 MP Fusion Hauptkamera mit variabler Blende'
        )
        score_phone = evaluate_candidate(query, de_title, price=1447.0, target_price=1200.0)
        self.assertGreater(score_phone, 0, "Phone mentioning 'Batterie für den ganzen Tag' must be accepted!")

        # Replacement battery accessory must be rejected
        battery_acc = "Batteria per iPhone 18 Pro 3500mAh ricambio"
        score_acc = evaluate_candidate(query, battery_acc, price=30.0, target_price=1200.0)
        self.assertEqual(score_acc, -1.0, "Replacement battery accessory must be rejected")

    def test_target_price_sanity_safeguard(self):
        query = "iphone 18 pro 256"
        title = "Apple iPhone 18 Pro de 256 GB: Titanio"
        target_price = 1200.0

        # Item priced at 100€ (less than 40% of 1200€ = 480€) is almost certainly a misclassified accessory
        score_too_low = evaluate_candidate(query, title, price=100.0, target_price=target_price)
        self.assertEqual(score_too_low, -1.0, "Items priced below 40% of target price must be disqualified")

        # Reasonable price (e.g. 1150€)
        score_normal = evaluate_candidate(query, title, price=1150.0, target_price=target_price)
        self.assertGreater(score_normal, 0, "Item priced reasonably must be accepted")

    def test_user_excluded_keywords_filter(self):
        query = "samsung s25"

        # Candidate with FE (standalone or suffix) must be disqualified when 'fe' is excluded
        s25_fe = "Samsung Galaxy S25 FE 128GB Smartphone Android 5G"
        self.assertEqual(
            evaluate_candidate(query, s25_fe, price=529.0, excluded_keywords="fe"),
            -1.0,
            "S25 FE must be rejected when 'fe' is in excluded_keywords"
        )

        s25_fe_joined = "Samsung Galaxy S25FE 128GB JetBlack"
        self.assertEqual(
            evaluate_candidate(query, s25_fe_joined, price=529.0, excluded_keywords="fe"),
            -1.0,
            "S25FE joined must be rejected when 'fe' is in excluded_keywords"
        )

        s25_fe_dash = "Samsung Galaxy S25-FE 128GB JetBlack"
        self.assertEqual(
            evaluate_candidate(query, s25_fe_dash, price=529.0, excluded_keywords="fe"),
            -1.0,
            "S25-FE dashed must be rejected when 'fe' is in excluded_keywords"
        )

        # Standard S25 must be accepted
        s25_standard = "Samsung Galaxy S25 128GB Blueblack"
        self.assertGreater(
            evaluate_candidate(query, s25_standard, price=595.0, excluded_keywords="fe"),
            0,
            "Standard S25 without 'fe' must be accepted"
        )

        # Multiple exclusions: 'fe plus ultra'
        s25_plus = "Samsung Galaxy S25 Plus 256GB"
        self.assertEqual(
            evaluate_candidate(query, s25_plus, price=799.0, excluded_keywords="fe plus ultra"),
            -1.0,
            "S25 Plus must be rejected when 'plus' is in excluded_keywords"
        )

    def test_device_bundled_with_accessory_clause(self):
        query = "samsung a56"

        # Device bundled with screen protector or case must be accepted
        bundle_deal = 'Smartphone 6,7" Samsung A56 5G - RAM 8 Go, 128 Go, Noir, avec Vitre de Protection'
        score = evaluate_candidate(query, bundle_deal, price=299.0, target_price=400.0)
        self.assertGreater(score, 0, "Samsung A56 with bundled Vitre de Protection must be accepted!")

        bundle_plus = 'Samsung Galaxy A56 5G 128 Go + Coque transparente'
        score_plus = evaluate_candidate(query, bundle_plus, price=299.0, target_price=400.0)
        self.assertGreater(score_plus, 0, "Samsung A56 with bundled Coque must be accepted!")

        # Standalone screen protector or case must still be rejected
        standalone_acc = 'Vitre de protection pour Samsung A56 5G'
        score_acc = evaluate_candidate(query, standalone_acc, price=15.0, target_price=400.0)
        self.assertEqual(score_acc, -1.0, "Standalone Vitre de protection must be rejected!")

    # --- Dotted Acronyms Normalization Tests (SOS vs S.O.S., USB vs U.S.B., TV vs T.V.) ---

    def test_dotted_acronyms_matching(self):
        # Query without dots, Title with dots (S.O.S.)
        query = "Michelin SOS Grip Evolution"
        title_with_dots = "MICHELIN - Chaussettes à neige - S.O.S. GRIP® EVOLUTION 9"
        score = evaluate_candidate(query, title_with_dots, price=66.08)
        self.assertGreater(score, 0, "Title with 'S.O.S.' must match query with 'SOS'")

        # Query with dots, Title without dots
        query_dots = "Michelin S.O.S. Grip Evolution"
        title_no_dots = "MICHELIN - Chaussettes à neige - SOS GRIP EVOLUTION 9"
        score_q_dots = evaluate_candidate(query_dots, title_no_dots, price=66.08)
        self.assertGreater(score_q_dots, 0, "Query with 'S.O.S.' must match title with 'SOS'")

        # Query with both dots
        score_both_dots = evaluate_candidate(query_dots, title_with_dots, price=66.08)
        self.assertGreater(score_both_dots, 0, "Query with 'S.O.S.' must match title with 'S.O.S.'")

        # Query specifying size 9 must match size 9 and reject size 1
        query_size_9 = "Michelin SOS Grip Evolution 9"
        title_size_1 = "MICHELIN - Chaussettes à neige - S.O.S. GRIP® EVOLUTION 1"
        self.assertGreater(evaluate_candidate(query_size_9, title_with_dots, price=66.08), 0)
        self.assertEqual(evaluate_candidate(query_size_9, title_size_1, price=65.44), -1.0)

        # U.S.B. and T.V. acronyms
        query_usb = "dongle usb zigbee"
        title_usb = "SONOFF Zigbee 3.0 U.S.B. Dongle Plus"
        self.assertGreater(evaluate_candidate(query_usb, title_usb, price=20.0), 0)

        query_tv = "smart tv 55"
        title_tv = "Samsung Smart T.V. 55 pouces 4K"
        self.assertGreater(evaluate_candidate(query_tv, title_tv, price=450.0), 0)


if __name__ == "__main__":
    unittest.main()
