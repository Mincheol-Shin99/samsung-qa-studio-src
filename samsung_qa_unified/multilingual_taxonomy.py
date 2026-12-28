# -*- coding: utf-8 -*-
"""
Samsung Dotcom Global 90-Country Multilingual Filter Taxonomy & Spec Dictionary
(multilingual_taxonomy.py)

Covers all official languages across ~90 Samsung Dotcom subsidiaries:
- English (UK, US, CA, AU, NZ, SG, MY, PH, ZA, IN, IE, HK_EN, etc.)
- Russian & CIS (RU, KZ, UZ, AZ, GE, MN - Русский / Қазақ / O'zbek)
- Western & Central Europe (DE, AT, CH, FR, ES, PT, IT, NL, BE, PL, CZ, SK, HU, RO, BG, GR)
- Nordic & Baltic (SE, DK, NO, FI, EE, LT, LV)
- Balkans & Slavic (HR, RS, SI, BA, MK, AL, UA)
- Middle East & North Africa (SA, AE, EG, IQ, LEVANT, MA, DZ, TN, KW, QA - العربية, עברית, فارسی, کوردی)
- Asia Pacific (CN, HK, TW, JP, KR, VN, TH, ID, MY, IN, BD, TR)
"""

import re
from typing import List, Optional, Set, Dict, Any

# 1. Non-spec filter categories to exclude across all languages (Stock, Price, Delivery, Offer)
EXCLUDED_CATEGORY_KEYWORDS: List[str] = [
    # English
    "availability", "stock", "in stock", "ready to ship", "delivery", "price",
    "pre-order", "pre order", "exclusive", "store", "retailer", "offer", "discount", "promotions",
    # French
    "disponibilité", "en stock", "livraison", "prix", "précommande", "offre", "remise",
    # Spanish
    "disponibilidad", "en stock", "entrega", "precio", "precompra", "preventa", "oferta", "descuento",
    # German
    "verfügbarkeit", "auf lager", "vorrätig", "lieferung", "preis", "vorbestellen", "vorbestellung", "angebot", "rabatt",
    # Portuguese
    "disponibilidade", "em stock", "em estoque", "entrega", "preço", "pré-venda", "oferta", "desconto",
    # Italian
    "disponibilità", "in magazzino", "consegna", "prezzo", "preordine", "offerta", "sconto",
    # Dutch
    "beschikbaarheid", "op voorraad", "levering", "prijs", "pre-order", "aanbieding", "korting",
    # Polish
    "dostępność", "w magazynie", "dostawa", "cena", "przedsprzedaż", "oferta", "rabat",
    # Czech / Slovak
    "dostupnost", "skladem", "na sklade", "doručení", "cena", "předobjednávka", "predobjednávka", "nabídka", "ponuka",
    # Hungarian
    "elérhetőség", "készleten", "szállítás", "ár", "előrendelés", "ajánlat", "kedvezmény",
    # Romanian / Bulgarian
    "disponibilitate", "în stoc", "livrare", "preț", "precomandă", "ofertă", "наличност", "цена", "доставка",
    # Russian & CIS
    "наличие", "в наличии", "доступность", "доставка", "цена", "стоимость", "предзаказ", "скидка", "акция",
    # Turkish
    "stokta", "mevcutluk", "teslimat", "fiyat", "ön sipariş", "kampanya", "indirim",
    # Arabic
    "التوفر", "متوفر", "المخزون", "التوصيل", "السعر", "طلب مسبق", "الطلب المسبق", "العروض", "خصم",
    # Hebrew
    "זמינות", "במלאי", "משלוח", "מחיר", "הזמנה מוקדמת", "מבצע",
    # Chinese (Simplified & Traditional)
    "库存", "有货", "现货", "配送", "价格", "预购", "预定", "預購", "優惠", "促销",
    # Japanese
    "在庫", "在庫あり", "配送", "価格", "予約", "キャンペーン",
    # Korean
    "재고", "배송", "가격", "사전구매", "혜택", "프로모션",
    # Vietnamese
    "tình trạng", "còn hàng", "giao hàng", "giá", "đặt trước", "khuyến mãi",
    # Thai
    "สถานะสินค้า", "มีสินค้า", "การจัดส่ง", "ราคา", "สั่งซื้อล่วงหน้า", "โปรโมชั่น",
    # Indonesian / Malay
    "ketersediaan", "stok", "pengiriman", "harga", "pre-order", "penawaran", "diskon",
]

# 2. Positive / affirmative specification values across all ~90 countries
POSITIVE_SPEC_VALUES: Set[str] = {
    # English
    "yes", "included", "support", "supported", "built-in", "integrated", "true", "enabled",
    # Russian & CIS (RU, KZ, UZ, AZ, GE, MN)
    "да", "в комплекте", "встроен", "встроенный", "встроено", "есть", "поддерживается", "имеется",
    # German (DE, AT, CH)
    "ja", "vorhanden", "integriert", "unterstützt", "enthalten", "inklusive",
    # French (FR, BE, CH, CA, N_AFRICA)
    "oui", "inclus", "intégré", "compatible", "supporté", "avec",
    # Spanish (ES, MX, AR, CL, CO, PE, LATIN)
    "sí", "si", "incluido", "incorporado", "compatible", "soporta", "integrado",
    # Portuguese (PT, BR)
    "sim", "incluído", "integrada", "integrado", "suportado", "compatível",
    # Italian (IT)
    "sì", "si", "incluso", "integrato", "supportato", "compatibile",
    # Dutch (NL, BE)
    "ja", "inbegrepen", "geïntegreerd", "ondersteund", "aanwezig",
    # Polish (PL)
    "tak", "w zestawie", "wbudowany", "obsługiwany", "dołączony",
    # Czech / Slovak (CZ, SK)
    "ano", "áno", "součástí balení", "vstavaný", "podporovaný", "integrovaný",
    # Hungarian (HU)
    "igen", "tartozék", "beépített", "támogatott",
    # Romanian / Bulgarian (RO, BG)
    "da", "inclus", "integrat", "suportat", "да", "включен", "вграден",
    # Greek (GR)
    "ναι", "περιλαμβάνεται", "ενσωματωμένο", "υποστηρίζεται",
    # Nordic (SE, DK, NO, FI)
    "ja", "kyllä", "inkluderet", "inngår", "integrerad", "tuettu", "mukana",
    # Baltic (EE, LT, LV)
    "jah", "taip", "jā", "sisaldub", "įtraukta", "iekļauts",
    # Ukrainian (UA)
    "так", "в комплекті", "вбудований", "підтримується",
    # Turkish (TR)
    "evet", "dahil", "entegre", "destekler", "mevcut", "var",
    # Arabic (SA, AE, EG, IQ, LEVANT, etc.)
    "نعم", "مضمن", "مدمج", "مدعوم", "متضمن", "يوجد",
    # Hebrew (IL)
    "כן", "כלול", "מובנה", "נתמך",
    # Chinese (CN, HK, TW)
    "是", "包含", "内置", "標配", "标配", "支持", "有", "附赠", "附贈",
    # Japanese (JP)
    "あり", "対応", "付属", "内蔵", "はい",
    # Korean (KR)
    "지원", "기본 제공", "내장", "탑재", "포함", "예",
    # Vietnamese (VN)
    "có", "đi kèm", "tích hợp", "hỗ trợ",
    # Thai (TH)
    "ใช่", "มี", "รวมในกล่อง", "ในตัว", "รองรับ",
    # Indonesian / Malay (ID, MY)
    "ya", "termasuk", "terpasang", "didukung", "ada",
}

# 3. Canonical Filter Group Categories mapped to multilingual keywords
CATEGORY_HEADER_MAPPINGS: Dict[str, List[str]] = {
    "series": [
        "series", "product range", "brand", "lineup", "gama de produtos", "gamme de produits",
        "серия смартфонов", "серия устройств", "серия", "линейка", "serie", "produktreihe",
        "gamme", "gama", "seria", "seri", "سلسلة الهواتف الذكية", "سلسلة", "مجموعة المنتجات",
        "סדרה", "סדרת סמארטפונים", "系列", "手机系列", "产品系列", "シリーズ", "시리즈", "스마트폰 시리즈",
        "dòng sản phẩm", "ซีรีส์", "kategori seri"
    ],
    "screen_size": [
        "screen size", "display size", "screen", "display", "diagonal", "tamanho do ecrã", "tamanho da tela",
        "taille de l'écran", "tamaño de pantalla", "bildschirmgröße", "dimensione schermo", "schermgrootte",
        "размер экрана", "диагональ экрана", "ekran boyutu", "rozmiar ekranu", "przekątna",
        "حجم الشاشة", "الشاشة", "גודל מסך", "מסך", "屏幕尺寸", "画面サイズ", "화면 크기", "kích thước màn hình", "ขนาดหน้าจอ"
    ],
    "storage": [
        "storage", "internal storage", "memory size", "armazenamento", "stockage", "almacenamiento",
        "interner speicher", "spazio di archiviazione", "intern geheugen", "встроенная память",
        "объем накопителя", "pamięć wbudowana", "dahili hafıza", "depolama", "سعة التخزين", "التخزين",
        "אחסון", "נפח אחסון", "机身内存", "存储空间", "ストレージ", "내장 메모리", "저장용량", "bộ nhớ trong", "พื้นที่จัดเก็บข้อมูล"
    ],
    "ram": [
        "ram", "operating memory", "memory (ram)", "memória ram", "mémoire vive", "arbeitsspeicher",
        "оперативная память", "объем озу", "озу", "pamięć ram", "bellek (ram)", "ذاكرة الرام", "الرام",
        "זיכרון ram", "运行内存", "メモリ", "램", "dung lượng ram", "แรม"
    ],
    "key_features": [
        "key features", "key characteristics", "features", "special features", "características principales",
        "caractéristiques principales", "wichtigste funktionen", "kluczowe cechy", "temel özellikler",
        "ключевые характеристики", "основные характеристики", "особенности", "الميزات الرئيسية",
        "מאפיינים עיקריים", "主要特性", "核心特性", "主な機能", "주요 기능", "tính năng chính", "คุณสมบัติหลัก"
    ],
    "battery": [
        "battery", "battery capacity", "bateria", "batterie", "batería", "akku", "akkukapazität",
        "аккумулятор", "батарея", "емкость аккумулятора", "pojemność baterii", "pil", "batarya",
        "البطارية", "سعة البطارية", "סוללה", "קיבולת סוללה", "电池", "电池容量", "バッテリー", "배터리", "pin"
    ],
    "camera": [
        "camera", "camera features", "câmara", "câmera", "appareil photo", "kamera", "aparat",
        "камера", "الكاميرا", "מצלמה", "摄像头", "相机", "カメラ", "카메라", "máy ảnh"
    ],
    "release_year": [
        "year", "release year", "launch year", "model year", "ano de lançamento", "année de sortie",
        "año de lanzamiento", "erscheinungsjahr", "год выпуска", "rok premiery", "çıkış yılı",
        "سنة الإصدار", "שנת השקה", "上市年份", "発売年", "출시년도", "năm phát hành"
    ],
    "color": [
        "color", "colour", "cor", "couleur", "farbe", "colore", "kleur", "kolor", "цвет", "renk",
        "اللون", "צבע", "颜色", "カラー", "색상", "màu sắc", "สี"
    ]
}

# 4. Multilingual Hardware Spec Attribute Names for Samsung Spec API detail
MULTILINGUAL_SPEC_ATTRIBUTES: Dict[str, List[str]] = {
    "s_pen": [
        # English
        "s pen", "s-pen", "stylus", "s pen support", "embedded s pen", "s pen included",
        # Russian & CIS
        "поддержка s pen", "перо s pen", "стилус", "электронное перо", "встроенное перо", "перо",
        # German
        "s pen unterstützung", "s pen", "s-pen", "stift", "integrierter s pen",
        # French
        "support s pen", "compatibilité s pen", "s pen inclus", "s pen", "stylet",
        # Spanish
        "soporte para s pen", "compatibilidad con s pen", "s pen integrado", "s pen", "lápiz",
        # Portuguese
        "suporte para s pen", "caneta s pen", "s pen integrada", "s pen", "caneta",
        # Italian
        "supporto s pen", "s pen inclusa", "s pen", "pennino",
        # Dutch
        "s pen-ondersteuning", "s pen meegeleverd", "s pen",
        # Polish
        "obsługa rysika s pen", "rysik s pen", "wbudowany rysik", "s pen",
        # Turkish
        "s pen desteği", "dahili s pen", "s pen", "kalem",
        # Arabic
        "دعم قلم s pen", "قلم s pen المدمج", "قلم s pen", "قلم",
        # Hebrew
        "תמיכה ב-s pen", "עט s pen", "עט",
        # Chinese
        "s pen 支持", "内置 s pen", "手写笔支持", "s pen", "触控笔",
        # Japanese
        "sペン対応", "sペン内蔵", "sペン", "スタイラス",
        # Korean
        "s펜 지원", "s펜 기본 탑재", "s펜", "스타일러스",
        # Vietnamese
        "hỗ trợ s pen", "bút s pen đi kèm", "bút s pen",
        # Thai
        "การรองรับ s pen", "ปากกา s pen ในตัว", "ปากกา s pen",
        # Indonesian
        "dukungan s pen", "s pen terpasang", "s pen"
    ],
    "battery": [
        "battery capacity", "typical capacity", "bateria", "batterie", "batería", "akkukapazität",
        "емкость аккумулятора", "аккумулятор", "батарея", "pojemność baterii", "pil kapasitesi",
        "سعة البطارية", "קיבולת סוללה", "电池容量", "バッテリー容量", "배터리 용량", "dung lượng pin", "ความจุแบตเตอรี่"
    ],
    "storage": [
        "internal memory", "storage", "rom size", "internal storage", "armazenamento", "stockage",
        "almacenamiento", "interner speicher", "spazio di archiviazione", "встроенная память",
        "объем памяти", "pamięć wbudowana", "dahili hafıza", "سعة التخزين", "الذاكرة الداخلية",
        "אחסון פנימי", "机身内存", "存储空间", "内部ストレージ", "내장 메모리", "bộ nhớ trong"
    ],
    "ram": [
        "ram size", "ram", "memory", "memória ram", "mémoire vive", "arbeitsspeicher",
        "оперативная память", "объем озу", "озу", "pamięć ram", "ram boyutu", "ذاكرة الرام",
        "זיכרון ram", "运行内存", "メモリ容量", "ram 용량", "dung lượng ram", "ขนาด ram"
    ],
    "camera": [
        "main camera", "rear camera", "resolution", "camera", "câmara principal", "cámara trasera",
        "appareil photo principal", "hauptkamera", "fotocamera principale", "основная камера",
        "разрешение камеры", "aparat główny", "arka kamera", "الكاميرا الأساسية", "מצלמה ראשית",
        "后置摄像头", "主摄像头", "メインカメラ", "메인 카메라", "camera chính", "กล้องหลัก"
    ],
    "rear_camera_multi": [
        # English
        "rear camera - resolution (multiple)", "resolution (multiple)", "rear camera resolution (multiple)", "main camera - resolution (multiple)",
        # Russian & CIS
        "основная камера - разрешение (несколько значений)", "разрешение (несколько значений)", "основная камера - количество объективов",
        # German
        "hauptkamera - auflösung (mehrfach)", "auflösung (mehrfach)",
        # French
        "appareil photo arrière - résolution (multiple)", "résolution (multiple)",
        # Spanish
        "cámara principal - resolución (múltiple)", "resolución (múltiple)", "cámara trasera - resolución (múltiple)",
        # Portuguese
        "câmara traseira - resolução (múltipla)", "câmera traseira - resolução (múltipla)", "resolução (múltipla)",
        # Italian
        "fotocamera posteriore - risoluzione (multipla)", "risoluzione (multipla)",
        # Polish
        "aparat główny - rozdzielczość (wielokrotna)", "rozdzielczość (wielokrotna)",
        # Turkish
        "arka kamera - çözünürlük (çoklu)", "çözünürlük (çoklu)",
        # Arabic
        "الكاميرا الخلفية - الدقة (متعددة)", "الدقة (متعددة)",
        # Hebrew
        "מצלמה אחורית - רזולוציה (מרובה)",
        # Chinese
        "后置摄像头 - 分辨率（多画素）", "后置摄像头 - 分辨率 (多个)", "后置摄像头 - 分辨率",
        # Korean
        "후면 카메라 - 화소 (multiple)", "후면 카메라 - 화소", "후면 카메라 - 렌즈 수",
        # Vietnamese
        "camera sau - độ phân giải (đa khẩu độ)", "camera sau - độ phân giải"
    ],
    "screen_size": [
        "screen size", "display size", "diagonal", "size (main display)", "tamanho do ecrã",
        "taille de l'écran", "tamaño de pantalla", "bildschirmgröße", "dimensione schermo",
        "размер экрана", "диагональ", "przekątna ekranu", "ekran boyutu", "حجم الشاشة",
        "גודל מסך", "屏幕尺寸", "画面サイズ", "화면 크기", "kích thước màn hình", "ขนาดหน้าจอ"
    ],
    "connectivity": [
        "network/bearer", "infra", "network", "connectivity", "rede", "réseau", "redes",
        "netzwerk", "rete", "сеть", "стандарт связи", "sieć", "ağ", "الشبكة", "רשת",
        "网络", "ネットワーク", "네트워크", "kết nối mạng", "เครือข่าย"
    ]
}


def normalize_tech_units(text: str) -> str:
    """
    Normalize translated technical units across all ~90 countries to standard forms:
    - Cyrillic (RU, KZ, UZ, UA, BG): ГБ->gb, ТБ->tb, МБ->mb, мАч->mah, Гц->hz
    - French (FR, BE, CA, CH, N_AFRICA): Go->gb, To->tb, Mo->mb
    - Arabic (SA, AE, EG, IQ): جيجابايت->gb, تيرابايت->tb, هرتز->hz, مللي أمبير->mah
    - Hebrew (IL): ג'יגה->gb, הרץ->hz
    - Spanish / Portuguese: mAh, Hz, GB
    """
    if not text:
        return ""
    s = text.lower()
    # Cyrillic
    s = re.sub(r'(\d+(?:\.\d+)?)\s*гб\b', r'\1 gb', s)
    s = re.sub(r'(\d+(?:\.\d+)?)\s*тб\b', r'\1 tb', s)
    s = re.sub(r'(\d+(?:\.\d+)?)\s*мб\b', r'\1 mb', s)
    s = re.sub(r'(\d+)\s*(?:мач|ма·ч|ма\*ч)\b', r'\1 mah', s)
    s = re.sub(r'(\d+)\s*гц\b', r'\1 hz', s)
    # French
    s = re.sub(r'(\d+(?:\.\d+)?)\s*go\b', r'\1 gb', s)
    s = re.sub(r'(\d+(?:\.\d+)?)\s*to\b', r'\1 tb', s)
    s = re.sub(r'(\d+(?:\.\d+)?)\s*mo\b', r'\1 mb', s)
    # Arabic
    s = re.sub(r'(\d+(?:\.\d+)?)\s*جيجابايت\b', r'\1 gb', s)
    s = re.sub(r'(\d+(?:\.\d+)?)\s*تيرابايت\b', r'\1 tb', s)
    s = re.sub(r'(\d+)\s*هرتز\b', r'\1 hz', s)
    s = re.sub(r'(\d+)\s*(?:مللي\s*أمبير|ملي\s*أمبير)\b', r'\1 mah', s)
    # Hebrew
    s = re.sub(r'(\d+)\s*הרץ\b', r'\1 hz', s)
    return s


def is_excluded_category(cat_name: str) -> bool:
    """Check if the category should be skipped from specification testing."""
    if not cat_name:
        return False
    low = cat_name.lower().strip()
    return any(kw in low for kw in EXCLUDED_CATEGORY_KEYWORDS)


def is_positive_spec(val: Any) -> bool:
    """Return True if spec value indicates feature is supported / included."""
    if not val:
        return False
    s_clean = str(val).lower().strip()
    # Check direct words
    if any(p in s_clean for p in POSITIVE_SPEC_VALUES):
        return True
    return False


def is_spen_filter_option(filter_text: str, canonical_opt: str = "", an_la: str = "") -> bool:
    """
    Detect if a filter checkbox refers to S Pen / Stylus included across all languages.
    """
    combo = f"{filter_text} {canonical_opt} {an_la}".lower()
    spen_signals = [
        "s pen", "s-pen", "caneta", "стилус", "перо", "stylus", "s펜", "s-ペン", "sペン",
        "bút s pen", "ปากกา s pen", "قلم s pen", "עט s pen", "手写笔", "觸控筆", "stilus"
    ]
    return any(sig in combo for sig in spen_signals)


def is_ultra_spen_model(model_marketing_name: str) -> bool:
    """
    All Samsung Galaxy S Ultra models (S22 Ultra, S23 Ultra, S24 Ultra, S25 Ultra, S26 Ultra)
    and Galaxy Note series physically include a built-in embedded S Pen out of the box.
    """
    if not model_marketing_name:
        return False
    low = model_marketing_name.lower()
    if "ultra" in low and "galaxy s" in low:
        return True
    if "galaxy note" in low:
        return True
    return False


def is_slim_filter_option(filter_text: str, canonical_opt: str = "") -> bool:
    """Detect slim / thin design filters across languages."""
    combo = f"{filter_text} {canonical_opt}".lower()
    signals = [
        "slim", "thin", "тонкий", "incə", "ince", "얇은", "fino", "dünn", "mince", "sottile",
        "smal", "cienk", "نحيف", "דק", "超薄", "薄型", "슬림"
    ]
    return any(sig in combo for sig in signals)


def is_foldable_filter_option(filter_text: str, canonical_opt: str = "") -> bool:
    """Detect foldable phone filters across languages."""
    combo = f"{filter_text} {canonical_opt}".lower()
    signals = [
        "foldable", "fold", "flip", "dobráve", "plegable", "pliable", "faltbar", "pieghevole",
        "складной", "katlanabilir", "składany", "מתקפל", "قابل للطي", "折叠", "折りたたみ", "폴더블"
    ]
    return any(sig in combo for sig in signals)


def is_powershare_filter_option(filter_text: str, canonical_opt: str = "", an_la: str = "") -> bool:
    """Detect Wireless PowerShare / Reverse Wireless Charging filters across 90 countries."""
    combo = f"{filter_text} {canonical_opt} {an_la}".lower()
    signals = [
        "powershare", "power share", "обратная зарядка", "무선 배터리 공유", "무선배터리공유",
        "partage d'énergie", "partage d'energie", "compartilhamento de bateria", "carga inversa",
        "kabellose energiefreigabe", "odwrotne ładowanie", "sdílení bezdrátového napájení",
        "vezeték nélküli energiamegosztás", "ters kablosuz şarj", "مشاركة الطاقة", "שיתוף טעינה אלחוטית",
        "无线电源共享", "無線電力分享", "ワイヤレスパワーシェア", "reverse wireless"
    ]
    return any(sig in combo for sig in signals)


def supports_wireless_powershare(model_marketing_name: str) -> bool:
    """
    Wireless PowerShare (무선 배터리 공유 / 역충전) is an exclusive hardware feature of flagship devices:
    - Supported: Galaxy S series (S10 ~ S26 flagship & FE models), Galaxy Note series (Note10 ~ Note20),
      Galaxy Z Fold (Fold1 ~ Fold8), Galaxy Z Flip (Flip1 ~ Flip8)
    - NOT Supported: Galaxy A series (A0x ~ A7x 전 모델 미지원), Galaxy M series, Galaxy F series, Galaxy Tab
    """
    if not model_marketing_name:
        return False
    low = model_marketing_name.lower()
    # A, M, F series, and Tablets NEVER support Wireless PowerShare
    if any(k in low for k in ["galaxy a", "galaxy m", "galaxy f", "tab"]):
        return False
    # Flagship Galaxy S series
    if "galaxy s" in low:
        return True
    # Flagship Galaxy Z series (Fold & Flip)
    if any(k in low for k in ["galaxy z", "fold", "flip"]):
        return True
    # Flagship Galaxy Note series
    if "galaxy note" in low:
        return True
    return False


def is_wireless_charging_filter_option(filter_text: str, canonical_opt: str = "", an_la: str = "") -> bool:
    """Detect Qi Wireless Charging filters across 90 countries (excluding reverse PowerShare)."""
    combo = f"{filter_text} {canonical_opt} {an_la}".lower()
    if is_powershare_filter_option(filter_text, canonical_opt, an_la):
        return False
    signals = [
        "wireless charging", "wireless-charging", "беспроводная зарядка", "charge sans fil",
        "carga inalámbrica", "carga inalambrica", "kabelloses laden", "무선 충전", "무선충전",
        "carregamento sem fios", "carregamento sem fio", "simsiz şarj", "simsiz sarj",
        "bezprzewodowe ładowanie", "bezdrátové nabíjení", "bezdrôtové nabíjanie",
        "vezeték nélküli töltés", "kablosuz şarj", "شحن لاسلكي", "טעינה אלחוטית",
        "无线充电", "無線充電", "ワイヤレス充電"
    ]
    return any(sig in combo for sig in signals)


def supports_wireless_charging_device(model_marketing_name: str) -> bool:
    """
    Qi Wireless Charging reception:
    - Supported: Galaxy S series (S6 ~ S26), Galaxy Note series, Galaxy Z series (Fold / Flip)
    - NOT Supported: Galaxy A series (generally does not have wireless charging coils), Galaxy M/F
    """
    if not model_marketing_name:
        return False
    low = model_marketing_name.lower()
    if any(k in low for k in ["galaxy a", "galaxy m", "galaxy f", "tab"]):
        return False
    if "galaxy s" in low or any(k in low for k in ["galaxy z", "fold", "flip", "galaxy note"]):
        return True
    return False


def is_fast_charging_45w_filter_option(filter_text: str, canonical_opt: str = "", an_la: str = "") -> bool:
    """Detect 45W Super Fast Charging filters across 90 countries."""
    combo = f"{filter_text} {canonical_opt} {an_la}".lower()
    return any(sig in combo for sig in ["45w", "45 w", "45 вт", "45вт", "super fast charging 2.0", "супербыстрая зарядка 45"])


def supports_fast_charging_45w(model_marketing_name: str) -> bool:
    """
    45W Super Fast Charging (Super Fast Charging 2.0):
    - Supported: S Plus & Ultra models (S20 Ultra, S22+, S22 Ultra, S23+, S23 Ultra, S24+, S24 Ultra, S25+, S25 Ultra, S26+, S26 Ultra, Note10+, Note20 Ultra), A56 5G, A57 5G
    - NOT Supported: S22 base, S23 base, S24 base (25W), Z Flip4~Flip6 (25W), entry A-series (A0x~A3x, A54, A55 are 25W)
    """
    if not model_marketing_name:
        return False
    low = model_marketing_name.lower()
    if "ultra" in low:
        return True
    if any(k in low for k in ["s22+", "s23+", "s24+", "s25+", "s26+", "s22 plus", "s23 plus", "s24 plus", "s25 plus", "s26 plus"]):
        return True
    if any(k in low for k in ["a56", "a57", "note10+", "note20 ultra"]):
        return True
    return False
