# -*- coding: utf-8 -*-
"""
Samsung Dotcom Official QA Verification Guide Rules (Category Definition ver.3.3)
- Excludes: Broken Canonical, Above the fold, Social meta tag, URL structure error (per user instruction)
- Provides:
  1. Official Defect Category & Severity Classification (Critical / High / Medium / Low)
  2. GBM (MX / VD / DA / ETC) & PageType Inference
  3. Official False-Positive Exclusion Rules (Explore/FAQ language mix, Carousel infinity rolling, Empty margin)
  4. Feature Section Duplication Audit (detects duplicated CMS/PIM feature blocks like LT Odyssey G5)
  5. Standard Jira Ticket Naming & Description Formatter ([SiteCode][PageType][GBM] Summary)
"""

import asyncio
import re
from typing import Dict, Any, List, Optional
from urllib.parse import urlparse

# 1. Official Category Definition ver.3.3 Mapping (Excluding the 4 omitted rules)
GUIDE_CATEGORIES = {
    "BROKEN_LINK": {
        "code": "Broken Link",
        "name_kr": "Broken Link (404/연결 오류)",
        "severity": "Critical",
        "guide_desc": "모든 페이지의 링크는 정상 페이지로 연결되어야 함 (404 Not Found 에러 발생 시 결함)"
    },
    "CTA_ACTION": {
        "code": "CTA",
        "name_kr": "CTA 동작 오류 (CTA)",
        "severity": "Critical",
        "guide_desc": "CTA는 사용자가 클릭(선택)했을 때 정상 작동해야 함"
    },
    "CTA_LANDING": {
        "code": "CTA landing",
        "name_kr": "CTA 랜딩 오류 (CTA landing)",
        "severity": "Low",
        "guide_desc": "CTA 클릭 시 문맥에 맞는 관련 페이지로 연결되어야 함"
    },
    "PRICE": {
        "code": "Price",
        "name_kr": "가격 정보 오류 (Price)",
        "severity": "Critical",
        "guide_desc": "상품의 가격은 관련 컨텐츠 및 장바구니(Cart)와 일치해야 함"
    },
    "KV": {
        "code": "KV",
        "name_kr": "KV 적용 오류 (KV)",
        "severity": "Critical",
        "guide_desc": "KV 텍스트 잘림/겹침이 없어야 하며 이미지 깨짐 및 비디오 멈춤이 없어야 함"
    },
    "GNB": {
        "code": "GNB",
        "name_kr": "GNB 동작 오류 (GNB)",
        "severity": "Critical",
        "guide_desc": "GNB는 상단에 존재해야 하며 가이드에 명시된 필수 메뉴가 정상 동작해야 함"
    },
    "FOOTER": {
        "code": "Footer",
        "name_kr": "Footer 동작 오류 (Footer)",
        "severity": "Critical",
        "guide_desc": "Footer는 하단에 존재해야 하며 필수 메뉴가 정상 연결되어야 함"
    },
    "FILTER_FUNCTION": {
        "code": "Filter",
        "name_kr": "Filter 동작 오류 (Filter)",
        "severity": "High",
        "guide_desc": "필터 기능은 올바르게 작동해야 함 (스펙 부합 모델 누락, 부적격 모델 오노출, API 응답 실패 등)"
    },
    "FILTER_RESULT": {
        "code": "Filter result",
        "name_kr": "Filter 결과 오류 (Filter result)",
        "severity": "Low",
        "guide_desc": "필터링 후 필터 결과 및 수량이 정상적으로 표시되어야 함"
    },
    "OPTION": {
        "code": "Option",
        "name_kr": "Option 기능 오류 (Option)",
        "severity": "High",
        "guide_desc": "제품 카드의 옵션, 컬러칩 등이 올바르게 작동해야 함"
    },
    "IMAGE": {
        "code": "Image",
        "name_kr": "Image 관련 오류 (Image)",
        "severity": "High",
        "guide_desc": "표시되지 않는 이미지(엑박), 잘림(Cropped), 제품 미매칭, 화질 저하가 없어야 함"
    },
    "TEXT": {
        "code": "Text",
        "name_kr": "Text 오류 (Text)",
        "severity": "High",
        "guide_desc": "텍스트 잘림이 없어야 하며 배경과의 명도 대비(가독성)가 확보되어야 함"
    },
    "OVERLAP": {
        "code": "Overlap",
        "name_kr": "Overlap 오류 (Overlap)",
        "severity": "High",
        "guide_desc": "텍스트와 이미지/콘텐츠가 과도하게 겹쳐 맥락 파악을 방해하지 않아야 함"
    },
    "NAVIGATION": {
        "code": "Navigation",
        "name_kr": "Navigation 적용 오류 (Navigation)",
        "severity": "High",
        "guide_desc": "LNB(Sticky Navigation, Visual LNB)가 가이드에 맞게 정상 노출 및 동작해야 함"
    },
    "ANCHOR": {
        "code": "Anchor",
        "name_kr": "Anchor 기능 오류 (Anchor)",
        "severity": "High",
        "guide_desc": "앵커 메뉴 클릭 시 페이지 내 올바른 영역으로 스크롤 이동되어야 함"
    },
    "TAB": {
        "code": "Tab",
        "name_kr": "Tab 기능 오류 (Tab)",
        "severity": "High",
        "guide_desc": "탭 선택 시 정상 전환되어야 하며 하이라이트 언더바가 현재 탭과 일치해야 함"
    },
    "VIDEO": {
        "code": "Video",
        "name_kr": "Video 동작 오류 (Video)",
        "severity": "High",
        "guide_desc": "동영상 콘텐츠(MP4 등)가 정상 재생되어야 하며 화면/썸네일이 올바른 크기로 표시되어야 함"
    },
    "DUPLICATED": {
        "code": "Duplicated",
        "name_kr": "컨텐츠 Duplicated (Duplicated)",
        "severity": "Medium",
        "guide_desc": "현재 페이지에 동일한 콘텐츠(중복 섹션, 중복 배너, 중복 제품 카드)가 중복 적용되지 않아야 함"
    },
    "CAROUSEL": {
        "code": "Carousel",
        "name_kr": "Carousel 기능 오류 (Carousel)",
        "severity": "Medium",
        "guide_desc": "캐러셀 메뉴 및 화살표/CTA가 정상 작동해야 하며 타이틀 적용 여부가 통일되어야 함"
    }
}

SEVERITY_ORDER = {"Critical": 1, "High": 2, "Medium": 3, "Low": 4}


def infer_gbm_from_url(url: str) -> str:
    """Infer Samsung Business Unit (MX, VD, DA, ETC) from URL path."""
    u = url.lower()
    mx_keywords = [
        "smartphones", "galaxy-s", "galaxy-z", "galaxy-a", "galaxy-m",
        "tablets", "galaxy-tab", "watches", "galaxy-watch", "galaxy-fit",
        "galaxy-buds", "audio", "computers", "galaxy-book", "laptops",
        "mobile-accessories", "accessories", "galaxy-ring", "wearables"
    ]
    vd_keywords = [
        "tvs", "qled", "neo-qled", "oled", "crystal-uhd", "the-frame",
        "the-serif", "the-sero", "the-terrace", "the-premiere", "projectors",
        "monitors", "odyssey", "viewfinity", "smart-monitor", "audio-devices",
        "soundbars", "lifestyle-tvs", "micro-led", "gaming-monitor"
    ]
    da_keywords = [
        "refrigerators", "washing-machines", "washers-and-dryers", "laundry",
        "vacuum-cleaners", "dishwashers", "cooking-appliances", "ovens",
        "microwaves", "microwave-ovens", "air-conditioners", "air-care",
        "air-purifiers", "airdresser", "bespoke", "home-appliances"
    ]
    if any(k in u for k in vd_keywords):
        return "VD"
    if any(k in u for k in da_keywords):
        return "DA"
    if any(k in u for k in mx_keywords):
        return "MX"
    return "ETC"


def is_excluded_by_guide(defect_type: str, context_text: str = "", url: str = "") -> bool:
    """
    Official False-Positive Exclusion Rules from Category Definition ver.3.3:
    1. Explore Headline, Support > FAQ local language & English mix -> Excluded
    2. Carousel infinity rolling presence/absence -> Excluded
    3. Simple Empty margin (unless visually broken) -> Excluded
    4. Visitor-location based redirect pages -> Excluded from Broken Link
    """
    ctx_low = (context_text or "").lower()
    url_low = (url or "").lower()

    # Rule: Explore Headline or Support FAQ language mix exclusion
    if defect_type in ["TEXT", "LANGUAGE_MIX"]:
        if "/explore/" in url_low or "/support/" in url_low or "faq" in ctx_low or "explore" in ctx_low:
            return True

    # Rule: Carousel infinity rolling is not an issue judgment target
    if defect_type == "CAROUSEL":
        if "infinity" in ctx_low or "무한" in ctx_low or "loop" in ctx_low:
            return True

    # Rule: Empty margin is not checked by default
    if "empty margin" in ctx_low or "단순 여백" in ctx_low:
        return True

    return False


def format_jira_ticket(
    country_code: str,
    page_type: str,
    url: str,
    category_key: str,
    summary_en: str,
    detail_kr: str,
    extra_items: Optional[List[str]] = None,
    steps_override: Optional[List[str]] = None,
) -> Dict[str, str]:
    """
    Creates standardized Jira Ticket Title & Body matching WSC project convention:
    Title format: [SiteCode][PageType][GBM] Summary
    """
    cat_info = GUIDE_CATEGORIES.get(category_key, GUIDE_CATEGORIES["FILTER_FUNCTION"])
    gbm = infer_gbm_from_url(url)
    site_tag = (country_code or "GLOBAL").upper()
    pt_tag = (page_type or "PF").upper()

    # Strict Jira Title Format per user convention: [SiteCode][PageType] Summary
    title = f"[{site_tag}][{pt_tag}] {summary_en}"

    steps_list = steps_override or [f"1. Go to {url}", f"2. Verify {cat_info['code']}"]
    steps_str = "\n".join(steps_list)

    items_block = ""
    if extra_items:
        joined = "\n".join(f"  - {item}" for item in extra_items[:15])
        if len(extra_items) > 15:
            joined += f"\n  - ...외 {len(extra_items) - 15}건"
        items_block = f"\n{joined}"

    body = (
        f"[Test Environment]\nAll Device (Browser)\n\n"
        f"[Step to Reproduce]\n{steps_str}\n\n"
        f"[Expected Result]\n{cat_info['guide_desc']}\n\n"
        f"[Actual Result]\n{summary_en} ({detail_kr}){items_block}\n"
    )

    return {
        "title": title,
        "body": body,
        "severity": cat_info["severity"],
        "category_key": category_key,
        "category_code": cat_info["code"],
        "category_kr": cat_info["name_kr"],
        "gbm": gbm
    }


async def detect_duplicated_feature_sections(page) -> List[Dict[str, Any]]:
    """
    Detects duplicated content blocks on a page (Category 29: 컨텐츠 Duplicated - Medium).
    Specifically catches cases where two distinct feature/benefit sections on the same page
    have identical text AND identical image asset IDs (e.g., LT Odyssey G5 monitor Section 6 & 7).
    """
    try:
        dup_sections = await page.evaluate('''() => {
            let findings = [];
            let seen = new Map();
            
            // Select standard Samsung feature/benefit blocks on PD, MKTPD, PCD, Offer pages
            let selectors = '.feature-benefit-full-bleed, .feature-benefit, .pd-g-feature-benefit, [class*="feature-benefit--"]';
            let rawNodes = Array.from(document.querySelectorAll(selectors));
            
            // Filter out nested matches: keep only top-level feature blocks
            let topNodes = rawNodes.filter(node => {
                return !rawNodes.some(other => other !== node && other.contains(node));
            });

            topNodes.forEach((sec, idx) => {
                let rect = sec.getBoundingClientRect();
                if (rect.width < 100 || rect.height < 80) return;
                
                let style = window.getComputedStyle(sec);
                if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return;

                let headingEl = sec.querySelector('h1, h2, h3, h4, [class*="headline"], [class*="title"]');
                let heading = headingEl ? headingEl.innerText.trim().replace(/\\s+/g, ' ') : '';
                let fullText = sec.innerText ? sec.innerText.trim().replace(/\\s+/g, ' ') : '';
                if (!fullText || fullText.length < 20) return;

                // Extract primary image asset path (strip query params like ?$LazyLoad_Home_PNG$ vs ?$FB_TYPE_K_JPG$)
                let assetUrls = [];
                sec.querySelectorAll('img').forEach(img => {
                    let rawSrc = img.currentSrc || img.src || img.getAttribute('data-src-pc') || '';
                    if (rawSrc && !rawSrc.startsWith('data:')) {
                        let baseAsset = rawSrc.split('?')[0].trim();
                        if (baseAsset && !assetUrls.includes(baseAsset)) {
                            assetUrls.push(baseAsset);
                        }
                    }
                });

                let primaryAsset = assetUrls.length > 0 ? assetUrls[0] : '';
                // Key by normalized text + primary asset URL
                let sig = `${fullText.toLowerCase()}||${primaryAsset.toLowerCase()}`;

                if (seen.has(sig)) {
                    let prev = seen.get(sig);
                    findings.push({
                        firstIdx: prev.idx,
                        secondIdx: idx,
                        heading: heading || fullText.substring(0, 60),
                        textSnippet: fullText.substring(0, 140),
                        assetUrl: primaryAsset,
                        firstTop: prev.top,
                        secondTop: Math.round(rect.top + window.scrollY)
                    });
                } else {
                    seen.set(sig, {
                        idx: idx,
                        top: Math.round(rect.top + window.scrollY)
                    });
                }
            });
            return findings;
        }''')
        return dup_sections or []
    except Exception:
        return []


# =====================================================================
# Universal Spec Range CTA -> PF Filter Consistency Verification
# =====================================================================

_UNIT_PATTERNS = [
    ("storage_gb", r"(?:tb|테라바이트|тб)", 1000.0),
    ("storage_gb", r"(?:gb|기가바이트|гб)", 1.0),
    ("storage_gb", r"(?:mb|메가байт|мб)", 0.001),
    ("cuft", r"(?:cu\.?\s*ft\.?|cu\.?\s*feet|pies\s*c[uú]bicos?|pi[eè]s?\s*cu\.?)", 1.0),
    ("inch", r"(?:''|\"\"|″|”|“|\"|inches|inch|in\.|zoll|pouces?|pulgadas?|pollici?|polegadas|cal[ei]?|palc[ůe]?|дюйм(?:ов|а)?|인치|インチ|型|吋|นิ้ว)", 1.0),
    ("cm", r"(?:cm|센티미터|см)", 1.0),
    ("kg", r"(?:kgs?|킬로그램|кг)", 1.0),
    ("liter", r"(?:liters?|litres?|litros?|litri|리터|л|ℓ|(?<=[\d\s])l(?![a-zA-Z]))", 1.0),
    ("hz", r"(?:hz|hertz|헤르츠|гц)", 1.0),
    ("btu", r"(?:btu(?:/h|hr)?)", 1.0),
]

_ALL_UNIT_REGEX = "|".join(f"(?:{pat})" for _, pat, _ in _UNIT_PATTERNS)
_NUM_RE = r"(?P<num>\d+(?:[.,]\d+)?)"

_RANGE_BOUNDED_RE = re.compile(
    rf"(?P<n1>\d+(?:\.\d+)?)\s*(?P<u1>{_ALL_UNIT_REGEX})?\s*"
    rf"(?:-|–|—|~|to|bis|à|a|do|до|에서|부터)\s*"
    rf"(?P<n2>\d+(?:\.\d+)?)\s*(?P<u2>{_ALL_UNIT_REGEX})?",
    re.IGNORECASE,
)

_LOWER_PREFIX_INC = re.compile(
    rf"(?:at\s+least|from|ab|от|mindestens)\s+(?P<n>\d+(?:\.\d+)?)\s*(?P<u>{_ALL_UNIT_REGEX})",
    re.IGNORECASE,
)
_LOWER_PREFIX_EXC = re.compile(
    rf"(?:more\s+than|over|above|greater\s+than|larger\s+than|higher\s+than|plus\s+de|más\s+de|più\s+di|มากกว่า)\s+(?P<n>\d+(?:\.\d+)?)\s*(?P<u>{_ALL_UNIT_REGEX})",
    re.IGNORECASE,
)
_LOWER_SUFFIX_RE = re.compile(
    rf"(?P<n>\d+(?:\.\d+)?)\s*(?P<u>{_ALL_UNIT_REGEX})\s*(?:\+|or\s+(?:larger|bigger|more|greater|higher|above|up)|and\s+(?:above|up|over|more|larger|higher)|et\s+plus|o\s+(?:más|più|maior)|oder\s+(?:größer|mehr|höher)|이상|以上|及以上|ขึ้นไป)",
    re.IGNORECASE,
)

_UPPER_PREFIX_INC = re.compile(
    rf"(?:up\s+to|jusqu['’]?[àa]|hasta|fino\s+a|최대)\s+(?P<n>\d+(?:\.\d+)?)\s*(?P<u>{_ALL_UNIT_REGEX})",
    re.IGNORECASE,
)
_UPPER_PREFIX_EXC = re.compile(
    rf"(?:under|below|less\s+than|smaller\s+than|lower\s+than|unter|moins\s+de|menos\s+de|inferiore\s+a|미만|น้อยกว่า)\s+(?P<n>\d+(?:\.\d+)?)\s*(?P<u>{_ALL_UNIT_REGEX})",
    re.IGNORECASE,
)
_UPPER_SUFFIX_INC = re.compile(
    rf"(?P<n>\d+(?:\.\d+)?)\s*(?P<u>{_ALL_UNIT_REGEX})\s*(?:or\s+(?:smaller|less|lower|under|below)|and\s+(?:below|under|smaller|less)|et\s+moins|o\s+(?:menos|meno|menor)|oder\s+(?:kleiner|weniger)|이하|以下|หรือน้อยกว่า)",
    re.IGNORECASE,
)
_UPPER_SUFFIX_EXC = re.compile(
    rf"(?P<n>\d+(?:\.\d+)?)\s*(?P<u>{_ALL_UNIT_REGEX})\s*(?:미만)",
    re.IGNORECASE,
)


def _identify_unit(unit_str: Optional[str]) -> Optional[tuple]:
    """Return (unit_family, multiplier) for a matched unit token, or None."""
    if not unit_str:
        return None
    s = unit_str.strip()
    for fam, pat, mult in _UNIT_PATTERNS:
        # Handle liter lookbehind safely on isolated unit strings by prefixing a dummy digit
        probe = ("1" + s) if fam == "liter" else s
        m = re.fullmatch(pat, probe if fam == "liter" else s, re.IGNORECASE)
        if fam == "liter" and not m and len(s) == 1 and s.lower() == "l":
            return (fam, mult)
        if m:
            return (fam, mult)
    return None


def _unit_match_from_groupdict(gd: dict, prefix: str = "u") -> Optional[tuple]:
    for i, (fam, _, mult) in enumerate(_UNIT_PATTERNS):
        if gd.get(f"{prefix}_{i}") is not None:
            return (fam, mult)
    # Fallback regex check if named group collided
    raw = gd.get(prefix)
    return _identify_unit(raw)


def parse_spec_range(text: str) -> Optional[Dict[str, Any]]:
    """
    Parse a universal numerical product spec range from CTA card/context text.
    Supports bounded ranges (30"-39", 8kg-10kg, 300L-400L, 512GB-1TB),
    lower-bounded (50" or larger, 11kg+, 240Hz+), and upper-bounded (Under 30", Up to 8kg).
    Returns None if ambiguous (multiple distinct ranges of same unit) or no spec unit exists.
    """
    if not text or not isinstance(text, str):
        return None
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean or len(clean) > 250:
        return None

    candidates: List[Dict[str, Any]] = []
    used_spans: List[tuple] = []

    def _overlaps(s: int, e: int) -> bool:
        return any(not (e <= us or s >= ue) for us, ue in used_spans)

    # 1. Bounded range first (highest specificity)
    for m in _RANGE_BOUNDED_RE.finditer(clean):
        u1 = _identify_unit(m.group("u1"))
        u2 = _identify_unit(m.group("u2"))
        if not u1 and not u2:
            continue
        if u1 and u2 and u1[0] != u2[0]:
            continue
        fam, mult2 = u2 if u2 else u1
        mult1 = u1[1] if u1 else mult2
        v1 = float(m.group("n1")) * mult1
        v2 = float(m.group("n2")) * mult2
        if v1 >= v2:
            continue
        used_spans.append(m.span())
        candidates.append({
            "unit": fam,
            "min": v1,
            "max": v2,
            "inc_min": True,
            "inc_max": True,
            "raw_label": m.group(0).strip(),
        })

    # 2. Lower-bounded & Upper-bounded checks (ignoring spans already claimed by bounded)
    bound_specs = [
        (_LOWER_SUFFIX_RE, True, True),
        (_LOWER_PREFIX_INC, True, True),
        (_LOWER_PREFIX_EXC, True, False),
        (_UPPER_SUFFIX_INC, False, True),
        (_UPPER_PREFIX_INC, False, True),
        (_UPPER_SUFFIX_EXC, False, False),
        (_UPPER_PREFIX_EXC, False, False),
    ]
    for regex, is_lower, inclusive in bound_specs:
        for m in regex.finditer(clean):
            if _overlaps(*m.span()):
                continue
            unit_info = _identify_unit(m.group("u"))
            if not unit_info:
                continue
            fam, mult = unit_info
            val = float(m.group("n")) * mult
            used_spans.append(m.span())
            candidates.append({
                "unit": fam,
                "min": val if is_lower else None,
                "max": None if is_lower else val,
                "inc_min": inclusive if is_lower else True,
                "inc_max": True if is_lower else inclusive,
                "raw_label": m.group(0).strip(),
            })

    if not candidates:
        return None

    # Guard against multi-card text leaking multiple ranges of the same unit
    if len(candidates) > 1:
        units_seen = [c["unit"] for c in candidates]
        if len(units_seen) != len(set(units_seen)):
            return None
        # Prefer first candidate when distinct units appear (e.g., '30"-39" 144Hz+')
    return candidates[0]


def _value_in_spec_range(val: float, spec: Dict[str, Any]) -> bool:
    min_v = spec.get("min")
    max_v = spec.get("max")
    eps = 1e-6
    if min_v is not None:
        if spec.get("inc_min", True):
            if val < min_v - eps:
                return False
        else:
            if val <= min_v + eps:
                return False
    if max_v is not None:
        if spec.get("inc_max", True):
            if val > max_v + eps:
                return False
        else:
            if val >= max_v - eps:
                return False
    return True


def parse_filter_option_numbers(opt_text: str, expected_unit: str) -> List[float]:
    """
    Extract normalized numeric values from a PF filter option label matching `expected_unit`.
    Handles variants like `37''`, `34"`, `27"/28"`, `8.5 kg`, `500L (3)`, `512GB / 1TB`.
    """
    if not opt_text or not isinstance(opt_text, str):
        return []
    # Strip trailing result count like '(12)' or '[3]'
    cleaned = re.sub(r"\s*[\(\[]\d+[\)\]]\s*$", "", opt_text.strip())
    # Ignore open-ended filter buckets unless matching an open-ended CTA cleanly
    if re.search(r"(?:\+|or\s+(?:larger|smaller|more|less)|이상|이하|미만|under|below|over|above)\b", cleaned, re.IGNORECASE):
        return []

    values: List[float] = []
    # Build pattern specific to the expected unit family so bare counts don't mix in
    unit_pats = [f"(?:{pat})" for fam, pat, _ in _UNIT_PATTERNS if fam == expected_unit]
    if not unit_pats:
        return []
    combined_pat = "|".join(unit_pats)

    # First handle slash-joined numbers sharing a trailing unit: '27 / 28 inches'
    slash_re = re.compile(rf"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*({combined_pat})", re.IGNORECASE)
    matched_spans = []
    for m in slash_re.finditer(cleaned):
        u_info = _identify_unit(m.group(3))
        if u_info and u_info[0] == expected_unit:
            values.append(float(m.group(1)) * u_info[1])
            values.append(float(m.group(2)) * u_info[1])
            matched_spans.append(m.span())

    token_re = re.compile(rf"(\d+(?:\.\d+)?)\s*({combined_pat})", re.IGNORECASE)
    for m in token_re.finditer(cleaned):
        s, e = m.span()
        if any(not (e <= ms or s >= me) for ms, me in matched_spans):
            continue
        u_info = _identify_unit(m.group(2))
        if u_info and u_info[0] == expected_unit:
            values.append(float(m.group(1)) * u_info[1])
    return values


def is_pf_filter_candidate_url(url: str) -> bool:
    """
    Return True if URL points to a Samsung PF/listing page with filter query params
    (excluding pure analytics/tracking parameters).
    """
    if not url or not isinstance(url, str):
        return False
    low = url.lower()
    if "samsung.com" not in low or "#" in low.split("?")[0] and "?" not in url:
        return False
    parsed = urlparse(url)
    if not parsed.query:
        return False
    if any(seg in parsed.path.lower() for seg in ["/buy", "/cart", "/checkout", ".pdf"]):
        return False
    tracking_prefixes = ("cid", "utm_", "gclid", "fbclid", "msclkid", "cmpid", "referrer", "s_kwcid", "origin", "from")
    parts = [p for p in parsed.query.split("&") if p]
    non_tracking = []
    for p in parts:
        key = p.split("=")[0].lower()
        if not any(key == tp or key.startswith(tp) for tp in tracking_prefixes):
            non_tracking.append(p)
    return len(non_tracking) > 0


def evaluate_pf_group_options(spec: Dict[str, Any], options: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Given a parsed `spec` range and extracted PF filter `options` (`[{label, checked, disabled}]`),
    compute matching unit options, active checked options, missing in-range options, and out-of-range checked options.
    """
    unit = spec["unit"]
    unit_opts = []
    for opt in options:
        lbl = (opt.get("label") or "").strip()
        if re.search(r"\(\s*0\s*\)\s*$", lbl):
            continue
        vals = parse_filter_option_numbers(lbl, unit)
        if not vals:
            continue
        in_range_all = all(_value_in_spec_range(v, spec) for v in vals)
        in_range_any = any(_value_in_spec_range(v, spec) for v in vals)
        unit_opts.append({
            "label": lbl,
            "values": vals,
            "checked": bool(opt.get("checked")),
            "disabled": bool(opt.get("disabled")),
            "in_range_all": in_range_all,
            "in_range_any": in_range_any,
        })

    checked_opts = [o for o in unit_opts if o["checked"]]
    missing_opts = [o for o in unit_opts if (not o["checked"]) and (not o["disabled"]) and o["in_range_all"]]
    wrong_checked = [o for o in checked_opts if not o["in_range_any"]]

    return {
        "unit_option_count": len(unit_opts),
        "checked_labels": [o["label"] for o in checked_opts],
        "missing_labels": [o["label"] for o in missing_opts],
        "wrong_checked_labels": [o["label"] for o in wrong_checked],
    }


async def check_pf_range_filter_consistency(
    cta_items: List[Dict[str, Any]],
    cta_results: List[Dict[str, Any]],
    context_val,
    is_mobile: bool = False,
) -> List[Dict[str, Any]]:
    """
    Inspect landed Samsung PF pages for CTAs carrying numeric spec ranges (all product categories/locales)
    and detect missing PF filter checkboxes that fall inside the advertised CTA spec range.
    """
    from urllib.parse import urljoin

    candidates = []
    seen_pairs = set()
    for raw, res in zip(cta_items, cta_results):
        if raw.get("area") in ("GNB (헤더)", "푸터") or raw.get("skip"):
            continue
        if res.get("status") != "성공":
            continue
        start_url = res.get("start_url") or urljoin("https://www.samsung.com", raw.get("href", ""))
        final_url = res.get("final_url") or start_url
        if not is_pf_filter_candidate_url(final_url) and not is_pf_filter_candidate_url(start_url):
            continue

        # Prefer tight single-card text, fallback to heading context or CTA text
        spec = None
        for txt_source in (raw.get("cardText", ""), raw.get("context", ""), raw.get("text", "")):
            spec = parse_spec_range(txt_source)
            if spec:
                break
        if not spec:
            continue

        pair_key = (spec.get("raw_label"), final_url)
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)
        candidates.append({
            "raw": raw,
            "res": res,
            "spec": spec,
            "start_url": start_url,
            "final_url": final_url,
        })

    if not candidates:
        return []

    print(f"    Checking {len(candidates)} Spec-Range CTA(s) against PF filter options...")
    issues: List[Dict[str, Any]] = []
    sem = asyncio.Semaphore(2)

    async def _inspect_one(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        async with sem:
            pf_page = await context_val.new_page()
            try:
                target_url = item["final_url"]
                await pf_page.goto(target_url, wait_until="domcontentloaded", timeout=35000)
                try:
                    await pf_page.wait_for_load_state("networkidle", timeout=6000)
                except Exception:
                    pass
                await pf_page.wait_for_timeout(1500)

                # Dismiss cookie/consent overlays if present
                try:
                    for sel in ["#truste-consent-button", "#onetrust-accept-btn-handler", "button.truste-button1"]:
                        btn = pf_page.locator(sel).first
                        if await btn.count() > 0 and await btn.is_visible():
                            await btn.click(timeout=2000)
                            await pf_page.wait_for_timeout(300)
                            break
                except Exception:
                    pass

                # Wait briefly for filter checkboxes or filter bar buttons to attach to DOM
                try:
                    await pf_page.wait_for_selector(
                        'input[type="checkbox"], [role="checkbox"], [class*="filter"] button',
                        state="attached",
                        timeout=6000,
                    )
                except Exception:
                    return None

                if is_mobile:
                    try:
                        drawer_btn = pf_page.locator('button:has-text("Filter"), button:has-text("Filters"), [class*="filter"] button[class*="open"]').first
                        if await drawer_btn.count() > 0 and await drawer_btn.is_visible():
                            await drawer_btn.click(timeout=2500)
                            await pf_page.wait_for_timeout(500)
                    except Exception:
                        pass

                # Extract currently rendered filter groups from DOM
                async def _read_groups():
                    return await pf_page.evaluate('''() => {
                        const groups = [];
                        const inputs = Array.from(document.querySelectorAll('input[type="checkbox"], [role="checkbox"]'));
                        const seenGroups = new Map();
                        for (const inp of inputs) {
                            if (inp.closest('[class*="product-card"], [class*="prd-card"], [class*="compare"]')) continue;
                            const groupEl = inp.closest('fieldset, [class*="filter-group"], [class*="filter-item"], [class*="filter-list"], [class*="accordion"], li[class*="filter"], div[class*="dropdown"], div[class*="menu"]') || inp.parentElement?.parentElement?.parentElement;
                            if (!groupEl) continue;
                            if (!seenGroups.has(groupEl)) {
                                const headerEl = groupEl.querySelector('button, legend, summary, h3, h4, [class*="title"], [class*="heading"]');
                                const groupName = headerEl ? (headerEl.innerText || '').trim().split('\\n')[0] : 'Filter';
                                seenGroups.set(groupEl, { name: groupName, options: [] });
                            }
                            let labelEl = null;
                            if (inp.id) {
                                labelEl = document.querySelector(`label[for="${CSS.escape(inp.id)}"]`);
                            }
                            if (!labelEl) labelEl = inp.closest('label') || inp.parentElement;
                            const lblText = (labelEl ? labelEl.innerText : (inp.getAttribute('aria-label') || '')).replace(/\\s+/g, ' ').trim();
                            if (!lblText) continue;
                            const cls = ((inp.className || '') + ' ' + (labelEl ? (labelEl.className || '') : '') + ' ' + (inp.parentElement ? (inp.parentElement.className || '') : '')).toLowerCase();
                            const lblStyle = labelEl ? window.getComputedStyle(labelEl) : null;
                            const isDisabled = Boolean(
                                inp.disabled ||
                                inp.getAttribute('aria-disabled') === 'true' ||
                                cls.includes('disabled') ||
                                cls.includes('dimmed') ||
                                (lblStyle && (lblStyle.pointerEvents === 'none' || parseFloat(lblStyle.opacity || '1') < 0.45))
                            );
                            const isChecked = Boolean(inp.checked || inp.getAttribute('aria-checked') === 'true');
                            seenGroups.get(groupEl).options.push({
                                label: lblText,
                                checked: isChecked,
                                disabled: isDisabled,
                            });
                        }
                        return Array.from(seenGroups.values());
                    }''')

                def _pick_best_group(raw_groups):
                    scored = []
                    for g in raw_groups:
                        ev = evaluate_pf_group_options(item["spec"], g["options"])
                        if ev["unit_option_count"] == 0:
                            continue
                        # Priority: has checked matching unit > unit option count >= 2
                        score = (100 if ev["checked_labels"] else 0) + ev["unit_option_count"]
                        scored.append((score, g, ev))
                    if not scored:
                        return None, None
                    scored.sort(key=lambda x: x[0], reverse=True)
                    return scored[0][1], scored[0][2]

                all_collected_groups = await _read_groups()
                best_group, best_eval = _pick_best_group(all_collected_groups)

                # If no checked target-unit group yet, click filter trigger buttons (for lazy-rendered dropdowns)
                if not best_eval or not best_eval["checked_labels"]:
                    btn_handles = await pf_page.evaluate_handle('''() => {
                        const btns = Array.from(document.querySelectorAll('button, [role="button"]'));
                        const excludeWords = ['clear', 'reset', 'sort', 'apply', 'close', 'shop now', 'buy now', 'learn more', 'compare', 'cookie', 'accept', 'decline', 'search', 'login', 'cart', 'menu'];
                        return btns.filter(b => {
                            const rect = b.getBoundingClientRect();
                            if (rect.width < 20 || rect.height < 16 || rect.height > 80) return false;
                            if (b.closest('header, footer, nav, [class*="product-card"], [class*="prd-card"], [class*="gnb"]')) return false;
                            const txt = (b.innerText || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                            if (!txt || txt.length > 50) return false;
                            if (excludeWords.some(w => txt === w || txt.startsWith(w + ' '))) return false;
                            if (b.getAttribute('aria-expanded') === 'true') return false;
                            const hasFilterParent = Boolean(b.closest('[class*="filter"], [class*="facet"], [data-an-tr*="filter"], .pf-finder, [class*="finder"]'));
                            const hasAria = b.hasAttribute('aria-expanded') || b.hasAttribute('aria-controls');
                            return hasFilterParent || hasAria;
                        });
                    }''')
                    btn_list = await btn_handles.get_properties()
                    for prop in list(btn_list.values())[:14]:
                        el = prop.as_element()
                        if not el:
                            continue
                        try:
                            btn_text = (await el.inner_text()).strip().split("\n")[0]
                            await el.click(timeout=2000)
                            await pf_page.wait_for_timeout(300)
                            cur_groups = await _read_groups()
                            for cg in cur_groups:
                                if cg["name"] == "Filter" and btn_text:
                                    cg["name"] = btn_text
                            all_collected_groups.extend(cur_groups)
                            cand_g, cand_ev = _pick_best_group(all_collected_groups)
                            if cand_ev and cand_ev["checked_labels"]:
                                best_group, best_eval = cand_g, cand_ev
                                break
                        except Exception:
                            continue

                if not best_eval:
                    best_group, best_eval = _pick_best_group(all_collected_groups)

                if not best_group or not best_eval or best_eval["unit_option_count"] == 0:
                    return None

                missing = best_eval["missing_labels"]
                wrong_checked = best_eval["wrong_checked_labels"]
                # Only report if missing in-range options exist (or checked options mismatch CTA range completely)
                if not missing and not wrong_checked:
                    return None

                raw = item["raw"]
                spec = item["spec"]
                return {
                    "cta_text": raw.get("text", ""),
                    "range_label": spec.get("raw_label", ""),
                    "card_text": raw.get("cardText") or raw.get("context") or spec.get("raw_label", ""),
                    "unit": spec["unit"],
                    "filter_group": best_group.get("name", "Filter"),
                    "checked_options": best_eval["checked_labels"],
                    "missing_options": missing,
                    "wrong_checked_options": wrong_checked,
                    "start_url": item["start_url"],
                    "final_url": item["final_url"],
                    "context": raw.get("context") or spec.get("raw_label", ""),
                    "component": raw.get("component", ""),
                    "parentId": raw.get("parentId", ""),
                    "rect": raw.get("rect", {"x": 0, "y": 0, "w": 0, "h": 0}),
                    "area": raw.get("area", "메인 본문"),
                }
            except Exception as exc:
                print(f"    [PF Range Check] Skip error for {item.get('final_url', '')}: {exc}")
                return None
            finally:
                try:
                    await pf_page.close()
                except Exception:
                    pass

    results = await asyncio.gather(*(_inspect_one(c) for c in candidates))
    issues = [r for r in results if r is not None]
    return issues

