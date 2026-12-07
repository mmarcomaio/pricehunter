import re
from typing import Optional, Dict, Any, List, Tuple

SYNONYMS = {
    "controller": {"controller", "manette", "mando", "gamepad", "joypad"},
    "dongle": {"dongle", "stick", "adapter", "adaptateur", "adaptador", "usb-dongle", "usb-stick", "zbdongle", "zb-dongle"},
    "cuffie": {"cuffie", "casque", "casques", "kopfhörer", "headphones", "headset", "auricolari", "écouteurs", "earbuds"},
    "socket": {"socket", "prise", "steckdose", "presa", "plug"},
    "ps5": {"ps5", "playstation 5", "playstation5"},
    "ps4": {"ps4", "playstation 4", "playstation4"},
    "switch": {"nintendo switch", "switch"},
}

UNWANTED_ACCESSORY_PATTERNS = [
    r"\b(c[aâ]ble|cavo|kabel)\b",
    r"\b(coque|cover|custodia|h[uü]lle|funda|case|etui|étui)\b",
    r"\b(chargeur|caricatore|ladeger[aä]t|charger|charging\s+dock|station\s+de\s+charge|ladestation)\b",
    r"\b(support|supporto|halterung|halter|handyhalter|stand|dock|mount|clip|grip)\b",
    r"\b(embouts?|gommini|ear\s*tips)\b",
    r"\b(pellicola|verre\s+tremp[eé]|panzerglas|screen\s+protector|film\s+(?:de\s+)?protection|protection\s+(?:d['’]?|pour\s+)?(?:[eé]cran|verre|lentille|display|cam[eé]ra)|vitre\s+(?:de\s+)?protection)\b",
    r"\b(steckdose|prise|presa|smart\s*plug|relais)\b",
    r"\b(skin|autocollant|adesivo|sticker)\b",
    r"\b(ersatzakku|batteria\s+di\s+ricambio|batterie\s+de\s+remplacement|replacement\s+battery)\b",
    r"\b(batteria\s+per|batterie\s+pour|battery\s+for|akku\s+f[uü]r)\s+(?!den\s+ganzen\b|la\s+giornata\b|la\s+journ[eé]e\b)",
]

# Multilingual Refurbished / Reconditioned / Used patterns
REFURBISHED_PATTERNS = [
    # Italian (ricondizionato, ricondizionata, rigenerato, usato)
    r"\b(ricondizionat[oaei]|rigenerat[oaei]|usat[oaei])\b",
    # French (reconditionné, reconditionne, d'occasion, occasion)
    r"\b(reconditionn[eé][eé]?s?|d'occasion|occasion)\b",
    # English (refurbished, renewed, pre-owned, open-box, reconditioned)
    r"\b(refurbished|renewed|pre-?owned|open[- ]box|reconditioned)\b",
    # German (generalüberholt, überholt, gebraucht, b-ware, erneuert)
    r"\b(general[uü]berholt|[uü]berholt|gebraucht|b-ware|erneuert)\b",
    # Spanish (reacondicionado, reacondicionada, segunda mano)
    r"\b(reacondicionad[oaei]|segunda\s+mano)\b",
]

def is_refurbished_text(text: str) -> bool:
    """
    Checks if a text or badge contains any multilingual refurbished/reconditioned/used term.
    """
    if not text:
        return False
    t_lower = text.lower()
    for pattern in REFURBISHED_PATTERNS:
        if re.search(pattern, t_lower):
            return True
    return False

def normalize_dotted_acronyms(text: str) -> str:
    """
    Normalizes dotted acronyms like 'S.O.S.', 's.o.s.', 'U.S.B.', 'T.V.'
    into 'SOS', 'sos', 'USB', 'TV' so that queries and product titles match
    regardless of whether periods are used between letters.
    Also handles attached words like 'S.O.S.GRIP' -> 'SOS GRIP'.
    """
    if not text:
        return text
    # First handle cases like S.O.S.GRIP where a word immediately follows the trailing dot of an acronym
    text = re.sub(r'\b((?:[a-zA-Z]\.){1,}[a-zA-Z])\.([a-zA-Z]{2,})\b', r'\1 \2', text)
    # Then normalize dotted acronyms like S.O.S. or s.o.s into SOS or sos
    return re.sub(r'\b(?:[a-zA-Z]\.){1,}[a-zA-Z]\.?(?=\s|[^\w.]|$)', lambda m: m.group(0).replace('.', ''), text)

def get_synonym_group(word: str) -> set:
    w = word.lower()
    for key, syns in SYNONYMS.items():
        if w in syns or w == key:
            return syns
    return {w}

def parse_price(raw_text: str) -> Optional[float]:
    if not raw_text:
        return None
        
    text = raw_text.replace("\xa0", " ").replace("\u202f", " ").replace("&nbsp;", " ").strip()
    if re.search(r"-\s*\d", text):
        return None

    # Support European thousands separators with space/narrow space (e.g. "1 479,00", "1 279€", "2 979,00 €")
    text = re.sub(r'(?<=\d)\s+(?=\d{3}(?:\b|[.,]))', '', text)

    pattern = r"(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
    match = re.search(pattern, text)
    if not match:
        return None
        
    num_str = match.group(1)
    
    if "." in num_str and "," in num_str:
        if num_str.rfind(",") > num_str.rfind("."):
            num_str = num_str.replace(".", "").replace(",", ".")
        else:
            num_str = num_str.replace(",", "")
    elif "," in num_str:
        parts = num_str.split(",")
        if len(parts) == 2 and len(parts[1]) <= 2:
            num_str = num_str.replace(",", ".")
        elif len(parts) == 2 and len(parts[1]) == 3:
            num_str = num_str.replace(",", "")
    elif "." in num_str:
        parts = num_str.split(".")
        if len(parts) == 2 and len(parts[1]) <= 2:
            pass
        elif len(parts) == 2 and len(parts[1]) == 3:
            num_str = num_str.replace(".", "")
            
    try:
        val = float(num_str)
        return val if val > 0 else None
    except ValueError:
        return None

def extract_coupon_discount(base_price: float, text: str) -> Tuple[float, Optional[str]]:
    """
    Checks if a search result card or product snippet contains a coupon or voucher discount.
    Supports:
    - Direct 'You pay €XX.XX with voucher' / 'Paga XX,XX € con coupon'
    - Fixed amount 'Applica coupon da XX €' / 'Risparmia XX € con coupon' / 'Apply XX € voucher'
    - Percentage 'Applica coupon del XX%' / 'Risparmia il XX% con coupon' / 'XX% coupon'
    Excludes multi-buy conditions (e.g. 'ogni 2 o più', 'acquistando 4').
    Returns: (discounted_price, coupon_label or None)
    """
    if not text or not base_price or base_price <= 0:
        return base_price, None

    # Exclude multi-buy promotions requiring purchasing multiple units
    clean_lines = []
    for line in text.split("\n"):
        line_clean = line.strip()
        if not line_clean:
            continue
        if re.search(r'(?:ogni\s+\d+|acquistand[oe]\s+\d+|\d+\s*o\s*più|su\s+\d+\s*articoli|buy\s+\d+|purchase\s+\d+)', line_clean, re.IGNORECASE):
            continue
        clean_lines.append(line_clean)

    filtered_text = " ".join(clean_lines)

    # 1. Direct final price: 'You pay €99.99 with voucher' / 'Paghi 99,99 € con coupon' / 'Payez 99,99 € avec coupon'
    m_direct = re.search(
        r'(?:you\s+pay|pag(?:a|hi|as?)|payez|(?:vous\s+)?payez|(?:sie\s+)?zahlen(?:\s+sie)?)\s*€?\s*([0-9]+(?:[.,][0-9]{1,2})?)\s*€?\s*(?:with\s+voucher|with\s+coupon|con\s+coupon|con\s+voucher|con\s+cup[oó]n|avec\s+(?:le\s+)?coupon|mit\s+coupon)',
        filtered_text,
        re.IGNORECASE
    )
    if m_direct:
        p_val = float(m_direct.group(1).replace(",", "."))
        if 0 < p_val < base_price:
            diff = round(base_price - p_val, 2)
            return round(p_val, 2), f"Coupon/Voucher -{diff:.2f}€ (Prezzo finale: {p_val:.2f}€)"

    # 2. Percentage discount: 'Applica coupon del 10%' / 'Risparmia il 10% con coupon' / 'Save 10% with coupon'
    m_pct = re.search(r'(?:coupon|voucher|cup[oó]n|risparmia|save|rabatt|ahorra).*?([0-9]{1,2})\s*%', filtered_text, re.IGNORECASE)
    if m_pct:
        pct = float(m_pct.group(1))
        if 0 < pct < 100:
            final_p = round(base_price * (1 - pct / 100), 2)
            return final_p, f"Coupon/Voucher -{pct:.0f}% (Prezzo finale: {final_p:.2f}€)"

    # 3. Fixed amount discount:
    # 'Applica coupon da 10 €' / 'Risparmia 10 € con coupon' / 'Save €10 with voucher' / 'Coupon: 10,00 €'
    m_fixed = re.search(
        r'(?:applica\s+(?:(?:il|un)\s+)?(?:coupon|voucher|cup[oó]n)\s+(?:da|di)|risparmia|save|rabatt\s*:\s*|coupon\s*:\s*|voucher\s*:\s*|cup[oó]n\s*:\s*|economisez|ahorra)\s*€?\s*([0-9]+(?:[.,][0-9]{1,2})?)(?!\s*%)\s*€?\s*(?:con\s+coupon|con\s+voucher|con\s+cup[oó]n|with\s+voucher|with\s+coupon|al\s+check-?out|au\s+panier)?',
        filtered_text,
        re.IGNORECASE
    )
    if m_fixed:
        discount = float(m_fixed.group(1).replace(",", "."))
        if 0 < discount < base_price:
            final_p = round(base_price - discount, 2)
            return final_p, f"Coupon/Voucher -{discount:.2f}€ (Prezzo finale: {final_p:.2f}€)"

    # 4. Fallback for 'coupon da 10 €' or 'voucher da 10 €'
    m_simple = re.search(r'(?:coupon|voucher|cup[oó]n)\s+(?:da|di|de)\s*€?\s*([0-9]+(?:[.,][0-9]{1,2})?)(?!\s*%)\s*€?', filtered_text, re.IGNORECASE)
    if m_simple:
        discount = float(m_simple.group(1).replace(",", "."))
        if 0 < discount < base_price:
            final_p = round(base_price - discount, 2)
            return final_p, f"Coupon/Voucher -{discount:.2f}€ (Prezzo finale: {final_p:.2f}€)"

    return base_price, None

def evaluate_candidate(
    query: str,
    title: str,
    price: float,
    target_price: Optional[float] = None,
    rank: int = 0,
    allow_refurbished: bool = False,
    extra_text: str = "",
    excluded_keywords: Optional[str] = None
) -> float:
    """
    Returns score > 0 if valid product match, or -1.0 if disqualified.
    Enforces user-defined keyword exclusions, strict token matching, model letter validation,
    accessory filtering, and excludes refurbished items if allow_refurbished is False.
    """
    if not title or price is None or price <= 0:
        return -1.0

    title_lower = normalize_dotted_acronyms(title.lower())
    query_lower = normalize_dotted_acronyms(query.lower())

    # 0. User-defined exclusion keywords check
    if excluded_keywords:
        ex_words = [w.strip().lower() for w in re.split(r'[\s,]+', str(excluded_keywords)) if w.strip()]
        for kw in ex_words:
            norm_kw = normalize_dotted_acronyms(kw)
            pattern = rf"\b{re.escape(norm_kw)}\b|(?<=\d){re.escape(norm_kw)}\b|\b{re.escape(norm_kw)}(?=\d)"
            if re.search(pattern, title_lower) or re.search(pattern, extra_text.lower()):
                return -1.0  # Disqualified: matches user excluded keyword!
    
    # 1. Refurbished / Reconditioned filter (Multilingual)
    if not allow_refurbished:
        full_text_to_check = f"{title_lower} {extra_text.lower()}"
        if is_refurbished_text(full_text_to_check):
            # If the user explicitly typed 'ricondizionato' or 'refurbished' in query, allow it
            if not is_refurbished_text(query_lower):
                return -1.0  # Disqualified: refurbished item not requested!
    
    # 2. Unwanted accessory / category check
    query_words = set(re.findall(r'[a-zA-Z0-9]+(?:\+[a-zA-Z0-9]+)*', query_lower))

    # Check if the title has a bundled inclusion clause (e.g. "... avec Vitre de Protection", "+ coque", "con cover", "with screen protector")
    # In bundled deals, the main device precedes the connector and must not be disqualified by the freebie accessory
    inclusion_match = re.search(
        r'(?:,\s*|\s+)(?:avec|\+|con|with|mit|et|and|e|und)\s+(?:une?\s+|un[’\']\s+|la\s+|il\s+|le\s+|del?l?[’\']?\s+)?(coque|cover|custodia|h[uü]lle|funda|case|etui|étui|chargeur|charger|caricatore|vitre|verre|pellicola|protection|screen\s*protector|c[aâ]ble|cavo).*$',
        title_lower
    )
    if inclusion_match:
        text_for_accessory_check = title_lower[:inclusion_match.start()].strip()
    else:
        text_for_accessory_check = title_lower

    for pattern in UNWANTED_ACCESSORY_PATTERNS:
        match = re.search(pattern, text_for_accessory_check)
        if match:
            matched_word = match.group(0).lower()
            if not any(matched_word in qw or qw in matched_word for qw in query_words):
                return -1.0  # Disqualified accessory!

    # 3. Strict keyword & synonym matching
    # CamelCase separation (e.g. SoloCamS340 -> SoloCam S340)
    norm_query = re.sub(r'([a-z])([A-Z])', r'\1 \2', query_lower)
    norm_title = re.sub(r'([a-z])([A-Z])', r'\1 \2', title_lower)

    # Separate common brand prefixes joined with model codes (e.g. solocams340 -> solocam s340, eufycam2c -> eufycam 2c)
    norm_query = re.sub(r'(solocam|eufycam|cams|cam)([a-zA-Z]?\d+)', r'\1 \2', norm_query)
    norm_title = re.sub(r'(solocam|eufycam|cams|cam)([a-zA-Z]?\d+)', r'\1 \2', norm_title)

    # Normalize bundle synonyms to '2+1' (e.g. '2+homebase', 'base + 2 pack', 'paquet de 2+homebase')
    bundle_pattern = r'\b2\s*\+\s*(?:home\s*base|base|hub)\b|\b(?:home\s*base|base|hub)\s*\+\s*2\b|\b2\s*(?:pack|cam[eé]ras?)\s*\+\s*(?:1\s*)?(?:home\s*base|base|hub)\b|\b(?:home\s*base|base|hub)\s*\+\s*2\s*(?:pack|cam[eé]ras?)\b'
    norm_title = re.sub(bundle_pattern, '2+1', norm_title)

    # Normalize plus signs between alphanumeric tokens (e.g. '2 + 1' -> '2+1')
    norm_query = re.sub(r'([a-zA-Z0-9])\s*\+\s*([a-zA-Z0-9])', r'\1+\2', norm_query)
    norm_title = re.sub(r'([a-zA-Z0-9])\s*\+\s*([a-zA-Z0-9])', r'\1+\2', norm_title)

    for key, syns in SYNONYMS.items():
        for s in syns:
            if s in norm_query:
                norm_query = norm_query.replace(s, key)
            if s in norm_title:
                norm_title = norm_title.replace(s, key)

    query_tokens = [w for w in re.findall(r'[a-zA-Z0-9]+(?:\+[a-zA-Z0-9]+)*', norm_query) if len(w) >= 1]

    # Model Tier Qualifiers (e.g. Pro vs Pro Max vs Base model)
    TIER_QUALIFIERS = {"pro", "max", "ultra"}
    q_tiers = {w for w in query_tokens if w in TIER_QUALIFIERS}
    for tier in TIER_QUALIFIERS:
        if tier not in q_tiers:
            # If title has this tier as a standalone word, it is a different model tier!
            if re.search(rf"\b{tier}\b", norm_title):
                return -1.0

    for token in query_tokens:
        if len(token) == 1:
            # Standalone single character token (like 'p' in 'dongle sonoff zigbee p', matches 'p', '-p', '/p', '(p)', chip suffix '2652p' or 'donglep')
            if not re.search(rf"\b{token}\b|[-_/(]{token}\b|\b{token}[-_/)]|\d+{token}\b|dongle{token}\b", norm_title):
                return -1.0
        elif token.isdigit():
            # Number or storage token (e.g. 256, 128, 512, 64) with optional unit (gb, go, to, tb, mb)
            if not re.search(rf"\b{token}\s*(?:gb|go|to|tb|mb)?\b", norm_title):
                return -1.0
        else:
            syns = get_synonym_group(token)
            found = False
            for s in syns:
                # Whole word match only to avoid matching 'pro' inside 'promotion', 'fit' inside 'outfit', etc.
                if re.search(rf"\b{re.escape(s)}\b", norm_title):
                    found = True
                    break
            if not found:
                return -1.0

    # 4. Target price sanity safeguard:
    # If price is < 40% of target price, it is almost certainly a misclassified accessory
    if target_price and target_price > 0:
        if price < (target_price * 0.40):
            return -1.0

    # Score: higher rank (top organic positions) gets preference
    score = 100.0 - (rank * 2.0)
    return score

class BaseScraper:
    def __init__(self, name: str, domain: str):
        self.name = name
        self.domain = domain

    async def scrape(
        self,
        query: str,
        page,
        target_price: Optional[float] = None,
        allow_refurbished: bool = False,
        excluded_keywords: Optional[str] = None
    ) -> Dict[str, Any]:
        raise NotImplementedError
