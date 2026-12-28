# -*- coding: utf-8 -*-
"""
Samsung Product Finder (PF) Filter Validator
Performs deep API network interception & UI consistency validation for Samsung PF filters.
Validates:
1. Hybris Search API (searchapi.samsung.com/v6/front/b2c/product/finder/...) response (HTTP 200, latency)
2. UI Result Counter (.pd21-top__result-count) vs API backend totalRecord consistency
3. Ground-Truth Specification Audit (False Negative Detection):
   Cross-references official Samsung Product Spec API to detect products that satisfy
   filter specifications but fail to appear in search results (Indexing / Catalog Tagging Omission)
4. State restoration upon filter unchecking (Sticky filter detection)
"""

import asyncio
import sys
import os
import re
import json
import urllib.request
import unicodedata
from typing import List, Dict, Any, Optional, Tuple
from playwright.async_api import async_playwright, Page, BrowserContext

if hasattr(sys.stdout, 'reconfigure') and sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

from multilingual_taxonomy import (
    EXCLUDED_CATEGORY_KEYWORDS,
    POSITIVE_SPEC_VALUES,
    CATEGORY_HEADER_MAPPINGS,
    MULTILINGUAL_SPEC_ATTRIBUTES,
    normalize_tech_units,
    is_excluded_category,
    is_positive_spec,
    is_spen_filter_option,
    is_ultra_spen_model,
    is_slim_filter_option,
    is_foldable_filter_option,
    is_powershare_filter_option,
    supports_wireless_powershare,
    is_wireless_charging_filter_option,
    supports_wireless_charging_device,
    is_fast_charging_45w_filter_option,
    supports_fast_charging_45w,
)

TAXONOMY_FILE = os.path.join(os.path.dirname(__file__), "global_filter_taxonomy.json")
GLOBAL_TAXONOMY_DB: Dict[str, Any] = {}
if os.path.exists(TAXONOMY_FILE):
    try:
        with open(TAXONOMY_FILE, "r", encoding="utf-8") as f:
            GLOBAL_TAXONOMY_DB = json.load(f)
    except Exception:
        pass

def audit_taxonomy_discrepancy(
    country_code: str,
    category_slug: str,
    discovered_categories: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Compares page filter categories and options with global taxonomy baseline to flag missing filter groups."""
    discrepancies = []
    if not GLOBAL_TAXONOMY_DB:
        return discrepancies

    cat_clean = category_slug.lower().replace("all-", "").strip()
    baseline_key = None
    for pref in ["UK", "US", "DE", "FR"]:
        cand = f"{pref}_{cat_clean}"
        if cand in GLOBAL_TAXONOMY_DB:
            baseline_key = cand
            break
        cand_all = f"{pref}_all-{cat_clean}"
        if cand_all in GLOBAL_TAXONOMY_DB:
            baseline_key = cand_all
            break

    if not baseline_key:
        for k in GLOBAL_TAXONOMY_DB.keys():
            if cat_clean in k.lower():
                baseline_key = k
                break

    if not baseline_key or baseline_key not in GLOBAL_TAXONOMY_DB:
        return discrepancies

    baseline_data = GLOBAL_TAXONOMY_DB[baseline_key]
    baseline_filters = baseline_data.get("filters", [])

    current_canon_cats = set()
    for cat in discovered_categories:
        c_title = cat.get("title", "")
        current_canon_cats.add(c_title.lower())
        canon_t = cat.get("canonicalTitle", "")
        if canon_t:
            current_canon_cats.add(canon_t.lower())
        for opt in cat.get("options", []):
            f_info = opt.get("filterInfo") or {}
            c_cat = f_info.get("categoryFilterName")
            if c_cat:
                current_canon_cats.add(c_cat.lower())

    CRITICAL_CATEGORIES = ["product range", "size", "screen size", "storage", "camera", "connectivity", "battery"]
    for bf in baseline_filters:
        b_cname = (bf.get("canonicalCategory") or "").lower().strip()
        if b_cname in CRITICAL_CATEGORIES:
            matched = any(b_cname in cc for cc in current_canon_cats)
            if not matched:
                discrepancies.append({
                    "category": bf.get("canonicalCategory"),
                    "filter": "Global Taxonomy Group",
                    "status": "WARN",
                    "defect": f"[Taxonomy Gap] 글로벌 표준 필터 그룹 '{bf.get('canonicalCategory')}' 미제공 (글로벌 기준: {baseline_key} 대조)",
                    "api_total": "-",
                    "ui_count": "-",
                    "missing_products": [],
                    "unexpected_products": []
                })

    return discrepancies

def extract_spec_val(spec_obj: Dict[str, Any], keywords: List[str]) -> Optional[str]:
    """Recursively search specItems for attributes matching keywords."""
    def _search(items):
        if not items:
            return None
        for item in items:
            name = item.get("attrName", "").lower()
            if any(k.lower() in name for k in keywords):
                val = item.get("attrValue")
                if val:
                    return str(val).strip()
            child = _search(item.get("attrs"))
            if child:
                return child
        return None
    return _search(spec_obj.get("specItems") or [])

def audit_spec_bidirectional(
    filter_name: str,
    cat_title: str,
    catalog_specs: Dict[str, Any],
    returned_products: List[Dict[str, Any]],
    filter_info: Optional[Dict[str, Any]] = None,
    an_la: Optional[str] = None
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Bidirectional Filter Verification:
    1. False Negative (Missing Products): Products that satisfy the filter condition according to
       official specs, but are omitted from filter results.
    2. False Positive (Unexpected Products): Products returned by the filter that DO NOT meet
       the filter criteria (e.g. Galaxy Watch Ultra returned under Galaxy Watch Pro, or Fold under Galaxy S).
    """
    if not catalog_specs:
        return [], []

    returned_names = set(p.get("fmyMarketingName") for p in returned_products)
    missing = []
    unexpected = []
    raw_catalog_specs = catalog_specs

    # Canonical Category & Option Normalization from Samsung global frontend metadata (data-filter-info & an-la)
    canonical_cat = (filter_info.get("categoryFilterName") if filter_info else "") or ""
    canonical_opt = (filter_info.get("filterRegName") if filter_info else "") or ""
    canonical_an_la = an_la or ""

    f_lower = normalize_tech_units(f"{filter_name} {canonical_opt} {canonical_an_la}").lower().strip()
    c_lower = f"{cat_title} {canonical_cat}".lower().strip()

    # 0. SERIES-SCOPED FEATURE / SPEC CATEGORY HANDLING
    # (e.g. "Feature for A series", "Price range for A series", "Features for A Series", "Caractéristiques pour la série A", etc.)
    # When a feature/spec filter belongs to a series-specific category:
    # 1. ONLY products of that series in catalog_specs must be audited for missing features (False Negative).
    # 2. ANY products of other series (e.g. Galaxy S, Galaxy Z in an A-series filter) in returned_products are DEFECTS (False Positive)!
    is_a_series_specific = (
        any(w in c_lower for w in [
            "for a series", "features for a series", "feature for a series",
            "pour la série a", "de la gamme galaxy a", "para la serie a",
            "para a série a", "für die a-serie", "de la serie a",
            "fitur untuk seri a", "زنجیرەی a", "فئة a", "цувралын онцлогууд", "για τη σειρα α"
        ]) or "for a series" in canonical_cat.lower()
    )

    is_s_series_specific = (
        any(w in c_lower for w in [
            "for s series", "features for s series", "feature for s series",
            "pour la série s", "para la serie s", "para a série s", "für die s-serie"
        ]) or "for s series" in canonical_cat.lower()
    )

    is_z_series_specific = (
        any(w in c_lower for w in [
            "for z series", "features for z series", "feature for z series",
            "pour la série z", "para la serie z", "para a série z", "für die z-serie"
        ]) or "for z series" in canonical_cat.lower()
    )

    if is_a_series_specific:
        # Scope catalog to Galaxy A only for missing product checks
        catalog_specs = {mc: data for mc, data in catalog_specs.items() if "galaxy a" in data["name"].lower()}
        # Enforce: non-A models returned under A series feature category are DEFECTS!
        for p in returned_products:
            pname = p.get("fmyMarketingName", "")
            p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
            if "galaxy a" not in pname.lower():
                unexpected.append({
                    "name": pname,
                    "modelCode": p_mcode,
                    "reason": f"A 시리즈 전용 특성 필터({cat_title} > {filter_name})에 비(Non)-A 시리즈 모델({pname}) 오노출됨"
                })
    elif is_s_series_specific:
        catalog_specs = {mc: data for mc, data in catalog_specs.items() if "galaxy s" in data["name"].lower()}
        for p in returned_products:
            pname = p.get("fmyMarketingName", "")
            p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
            if "galaxy s" not in pname.lower():
                unexpected.append({
                    "name": pname,
                    "modelCode": p_mcode,
                    "reason": f"S 시리즈 전용 특성 필터({cat_title} > {filter_name})에 비(Non)-S 시리즈 모델({pname}) 오노출됨"
                })
    elif is_z_series_specific:
        catalog_specs = {mc: data for mc, data in catalog_specs.items() if any(k in data["name"].lower() for k in ["galaxy z", "fold", "flip"])}
        for p in returned_products:
            pname = p.get("fmyMarketingName", "")
            p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
            p_low = pname.lower()
            if not any(k in p_low for k in ["galaxy z", "galaxy fold", "galaxy flip"]):
                unexpected.append({
                    "name": pname,
                    "modelCode": p_mcode,
                    "reason": f"Z 시리즈 전용 특성 필터({cat_title} > {filter_name})에 비(Non)-Z 시리즈 모델({pname}) 오노출됨"
                })

    # Detect if current catalog / category context is Smartwatch
    is_watch_context = (
        "watch" in c_lower or "watch" in f_lower or
        any("watch" in p.get("fmyMarketingName", "").lower() for p in returned_products) or
        any("watch" in data.get("name", "").lower() for data in catalog_specs.values())
    )

    # 1. SMARTWATCH PRODUCT TYPE (Device Type: Galaxy Watch vs Galaxy Fit)
    is_product_type = any(w in c_lower for w in [
        "product type", "tipo de produto", "device type", "tipo",
        "جۆری", "نوع المنتج", "النوع", "type", "soort"
    ])
    if is_watch_context and is_product_type:
        if "fit" in f_lower or "band" in f_lower:
            for p in returned_products:
                pname = p.get("fmyMarketingName", "")
                if "fit" not in pname.lower() and "band" not in pname.lower():
                    unexpected.append({
                        "name": pname,
                        "modelCode": p.get("modelCode", ""),
                        "reason": "Galaxy Fit 제품유형 필터에 스마트워치 모델 오노출됨"
                    })
            for mcode, data in catalog_specs.items():
                d_name = data["name"].lower()
                if ("fit" in d_name or "band" in d_name) and data["name"] not in returned_names:
                    missing.append({"name": data["name"], "modelCode": mcode, "spec_field": "Product Type", "spec_val": "Galaxy Fit"})

        elif "watch" in f_lower:
            # Here "Galaxy Watch" represents ALL smartwatches (Ultra, Classic, Pro, Base Watch)! Only Fit/Band are unexpected.
            for p in returned_products:
                pname = p.get("fmyMarketingName", "")
                p_low = pname.lower()
                if "fit" in p_low or "band" in p_low or "ring" in p_low:
                    unexpected.append({
                        "name": pname,
                        "modelCode": p.get("modelCode", ""),
                        "reason": "Galaxy Watch 제품유형 필터에 밴드(Fit) 제품 오노출됨"
                    })
            for mcode, data in catalog_specs.items():
                d_low = data["name"].lower()
                if "watch" in d_low and "fit" not in d_low and data["name"] not in returned_names:
                    missing.append({"name": data["name"], "modelCode": mcode, "spec_field": "Product Type", "spec_val": "Galaxy Watch"})

    # 2. SMARTWATCH PRODUCT RANGE (Series Lineup: Ultra, Classic, Pro, Base Watch)
    elif is_watch_context and any(w in c_lower for w in [
        "product range", "gama de produtos", "series", "brand", "lineup",
        "کۆمەڵەی بەرهەمەکان", "مجموعة المنتجات", "سلسلة", "المجموعة", "gamme", "serie", "familie", "סדרה", "serisi"
    ]):
        is_pro = (canonical_opt == "galaxy-watch-pro") or bool(re.search(r'\bpro\b', filter_name, re.I)) or bool(re.search(r'(?:^|[_\W])pro(?:$|[_\W])', canonical_opt))
        is_ultra = (canonical_opt == "galaxy-watch-ultra") or bool(re.search(r'\bultra\b', filter_name, re.I)) or bool(re.search(r'(?:^|[_\W])ultra(?:$|[_\W])', canonical_opt))
        is_classic = (canonical_opt == "galaxy-watch-classic") or bool(re.search(r'\bclassic\b', filter_name, re.I)) or bool(re.search(r'(?:^|[_\W])classic(?:$|[_\W])', canonical_opt))
        is_base = (canonical_opt in ["galaxy-watch", "galaxy-watches", "watch"]) or (not is_pro and not is_ultra and not is_classic and ("watch" in filter_name.lower() or "watch" in canonical_opt))

        # Galaxy Watch Pro
        if is_pro:
            for p in returned_products:
                pname = p.get("fmyMarketingName", "")
                if "pro" not in pname.lower():
                    unexpected.append({
                        "name": pname,
                        "modelCode": p.get("modelCode", ""),
                        "reason": f"Galaxy Watch Pro 필터에 비(Non)-Pro 모델 오노출됨"
                    })
            for mcode, data in catalog_specs.items():
                if "pro" in data["name"].lower() and data["name"] not in returned_names:
                    missing.append({"name": data["name"], "modelCode": mcode, "spec_field": "Series", "spec_val": "Pro"})

        # Galaxy Watch Ultra
        elif is_ultra:
            for p in returned_products:
                pname = p.get("fmyMarketingName", "")
                if "ultra" not in pname.lower():
                    unexpected.append({
                        "name": pname,
                        "modelCode": p.get("modelCode", ""),
                        "reason": f"Galaxy Watch Ultra 필터에 비(Non)-Ultra 모델 오노출됨"
                    })
            for mcode, data in catalog_specs.items():
                if "ultra" in data["name"].lower() and data["name"] not in returned_names:
                    missing.append({"name": data["name"], "modelCode": mcode, "spec_field": "Series", "spec_val": "Ultra"})

        # Galaxy Watch Classic
        elif is_classic:
            for p in returned_products:
                pname = p.get("fmyMarketingName", "")
                if "classic" not in pname.lower():
                    unexpected.append({
                        "name": pname,
                        "modelCode": p.get("modelCode", ""),
                        "reason": f"Galaxy Watch Classic 필터에 비(Non)-Classic 모델 오노출됨"
                    })
            for mcode, data in catalog_specs.items():
                if "classic" in data["name"].lower() and data["name"] not in returned_names:
                    missing.append({"name": data["name"], "modelCode": mcode, "spec_field": "Series", "spec_val": "Classic"})

        # Base Galaxy Watch (Standard models: Watch4, 5, 6, 7, 8, 9, FE - NOT Ultra, NOT Classic, NOT Pro!)
        elif is_base:
            for p in returned_products:
                pname = p.get("fmyMarketingName", "")
                p_low = pname.lower()
                if any(sub in p_low for sub in ["ultra", "classic", "pro"]):
                    unexpected.append({
                        "name": pname,
                        "modelCode": p.get("modelCode", ""),
                        "reason": f"기본 Galaxy Watch 필터에 파생 라인업(Ultra/Classic/Pro) 모델 오노출됨"
                    })
            for mcode, data in catalog_specs.items():
                d_low = data["name"].lower()
                if "galaxy watch" in d_low and not any(sub in d_low for sub in ["ultra", "classic", "pro"]):
                    if data["name"] not in returned_names:
                        missing.append({"name": data["name"], "modelCode": mcode, "spec_field": "Series", "spec_val": "Base Watch"})

    # 2. SMARTPHONE / TABLET PRODUCT RANGE (Galaxy S, Galaxy Z, Galaxy A, Tab S, Tab A)
    elif not is_watch_context and any(w in c_lower for w in [
        "gama de produtos", "product range", "series", "brand", "familie", "lineup",
        "کۆمەڵەی بەرهەمەکان", "مجموعة المنتجات", "سلسلة", "gamme", "serie", "סדרה"
    ]):
        # Galaxy Z (Fold / Flip)
        if "galaxy z" in f_lower or "fold" in f_lower or "flip" in f_lower:
            for p in returned_products:
                pname = p.get("fmyMarketingName", "").lower()
                if not ("fold" in pname or "flip" in pname or "galaxy z" in pname):
                    unexpected.append({"name": p.get("fmyMarketingName", ""), "modelCode": p.get("modelCode", ""), "reason": "Galaxy Z 필터에 비(Non)-Z 시리즈 제품 오노출됨"})
            for mcode, data in catalog_specs.items():
                p_low = data["name"].lower()
                if ("fold" in p_low or "flip" in p_low or "galaxy z" in p_low) and data["name"] not in returned_names:
                    missing.append({"name": data["name"], "modelCode": mcode, "spec_field": "Series", "spec_val": "Galaxy Z"})

        # Galaxy S
        elif "galaxy s" in f_lower and "tab" not in f_lower:
            for p in returned_products:
                pname = p.get("fmyMarketingName", "").lower()
                # If baseline catalog is Galaxy Z, Fold/Flip models are part of the pre-applied baseline scope
                if "fold" in pname or "flip" in pname or "galaxy z" in pname:
                    continue
                if "galaxy s" not in pname or "tab" in pname:
                    unexpected.append({"name": p.get("fmyMarketingName", ""), "modelCode": p.get("modelCode", ""), "reason": "Galaxy S 필터에 비(Non)-S 시리즈 제품 오노출됨"})
            for mcode, data in catalog_specs.items():
                p_low = data["name"].lower()
                if "galaxy s" in p_low and not any(sub in p_low for sub in ["tab", "fold", "flip", "galaxy z", "galaxy a"]):
                    if data["name"] not in returned_names:
                        missing.append({"name": data["name"], "modelCode": mcode, "spec_field": "Series", "spec_val": "Galaxy S"})

        # Galaxy A
        elif "galaxy a" in f_lower and "tab" not in f_lower:
            for p in returned_products:
                pname = p.get("fmyMarketingName", "").lower()
                # If baseline catalog is Galaxy Z, Fold/Flip models are part of the pre-applied baseline scope
                if "fold" in pname or "flip" in pname or "galaxy z" in pname:
                    continue
                if "galaxy a" not in pname or "tab" in pname:
                    unexpected.append({"name": p.get("fmyMarketingName", ""), "modelCode": p.get("modelCode", ""), "reason": "Galaxy A 필터에 비(Non)-A 시리즈 제품 오노출됨"})
            for mcode, data in catalog_specs.items():
                p_low = data["name"].lower()
                if "galaxy a" in p_low and "tab" not in p_low and data["name"] not in returned_names:
                    missing.append({"name": data["name"], "modelCode": mcode, "spec_field": "Series", "spec_val": "Galaxy A"})

        # Other general product range matching
        else:
            target_series_clean = filter_name.strip().lower().replace(" ", "")
            for mcode, data in catalog_specs.items():
                p_name = data["name"].lower().replace(" ", "")
                if target_series_clean in p_name and data["name"] not in returned_names:
                    missing.append({
                        "name": data["name"],
                        "modelCode": mcode,
                        "spec_field": "Product Series",
                        "spec_val": filter_name
                    })

    # 3. BATTERY FEATURES & CAPACITY
    # 3-A. WIRELESS POWERSHARE (무선 배터리 공유 / 역충전)
    elif is_powershare_filter_option(filter_name, canonical_opt, canonical_an_la):
        for mcode, data in catalog_specs.items():
            pname = data["name"]
            if supports_wireless_powershare(pname) and pname not in returned_names:
                missing.append({
                    "name": pname,
                    "modelCode": mcode,
                    "spec_field": "Wireless PowerShare",
                    "spec_val": "지원 (Galaxy S / Z 플래그십 전용)"
                })
        for p in returned_products:
            pname = p.get("fmyMarketingName", "")
            p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
            if not supports_wireless_powershare(pname):
                unexpected.append({
                    "name": pname,
                    "modelCode": p_mcode,
                    "reason": f"무선 배터리 공유(Wireless PowerShare) 미지원 모델({pname}) 오노출됨 (Galaxy A/M 시리즈 하드웨어 미지원)"
                })

    # 3-B. 45W SUPER FAST CHARGING (45W 초고속 충전)
    elif is_fast_charging_45w_filter_option(filter_name, canonical_opt, canonical_an_la):
        for mcode, data in catalog_specs.items():
            pname = data["name"]
            if supports_fast_charging_45w(pname) and pname not in returned_names:
                missing.append({
                    "name": pname,
                    "modelCode": mcode,
                    "spec_field": "Fast Charging",
                    "spec_val": "45W Super Fast Charging 2.0"
                })
        for p in returned_products:
            pname = p.get("fmyMarketingName", "")
            p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
            if not supports_fast_charging_45w(pname):
                unexpected.append({
                    "name": pname,
                    "modelCode": p_mcode,
                    "reason": f"45W 초고속 충전(Super Fast Charging 45W) 미지원 모델({pname}) 오노출됨 (최대 25W 충전 지원 모델)"
                })

    # 3-C. QI WIRELESS CHARGING (무선 충전)
    elif is_wireless_charging_filter_option(filter_name, canonical_opt, canonical_an_la):
        for mcode, data in catalog_specs.items():
            pname = data["name"]
            if supports_wireless_charging_device(pname) and pname not in returned_names:
                missing.append({
                    "name": pname,
                    "modelCode": mcode,
                    "spec_field": "Wireless Charging",
                    "spec_val": "무선 충전 코일 탑재 (Galaxy S / Z / Note)"
                })
        for p in returned_products:
            pname = p.get("fmyMarketingName", "")
            p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
            if not supports_wireless_charging_device(pname):
                unexpected.append({
                    "name": pname,
                    "modelCode": p_mcode,
                    "reason": f"무선 충전(Wireless Charging) 미지원 모델({pname}) 오노출됨 (Galaxy A/M 시리즈 코일 미탑재)"
                })

    # 3-D. BATTERY CAPACITY (e.g. 5000 mAh, plus de 5000 mAh, over 5000 mAh)
    elif ("mah" in f_lower or "мач" in f_lower or re.search(r'\d{4,5}\s*(?:mah|мач|мАч)', f_lower)) and (re.search(r'\d{4,5}', f_lower) is not None):
        m = re.search(r'(\d{4,5})', f_lower)
        target_mah = int(m.group(1)) if m else 5000
        is_ge = any(w in f_lower for w in [
            "mais de", "over", "above", "more than", "+", "long", "plus de",
            "superior", "mayor de", "über", "oltre", "более", "и более", "أكثر من", "מעל", "以上", "이상"
        ])

        battery_keywords = MULTILINGUAL_SPEC_ATTRIBUTES["battery"]

        for mcode, data in catalog_specs.items():
            spec_val = extract_spec_val(data.get("spec", {}), battery_keywords)
            if spec_val:
                match = re.search(r'\d{4,5}', spec_val)
                if match:
                    val_int = int(match.group(0))
                    condition = (val_int >= target_mah) if is_ge else (val_int == target_mah)
                    if condition and data["name"] not in returned_names:
                        missing.append({
                            "name": data["name"],
                            "modelCode": mcode,
                            "spec_field": "Battery",
                            "spec_val": f"{val_int}mAh"
                        })

        for p in returned_products:
            p_mcode = p.get("modelCode")
            p_data = catalog_specs.get(p_mcode, {})
            spec_val = extract_spec_val(p_data.get("spec", {}), battery_keywords)
            if spec_val:
                match = re.search(r'\d{4,5}', spec_val)
                if match:
                    val_int = int(match.group(0))
                    condition = (val_int >= target_mah) if is_ge else (val_int == target_mah)
                    if not condition:
                        unexpected.append({"name": p.get("fmyMarketingName", ""), "modelCode": p_mcode, "reason": f"배터리 실 스펙({val_int}mAh)이 필터 조건({filter_name})에 미달함"})

    # 4. STORAGE / ROM vs RAM (e.g. 8 GB RAM, 12 GB RAM vs 128GB, 256GB, 512GB, 1TB)
    elif ("gb" in f_lower or "tb" in f_lower) and (re.search(r'(\d+)\s*(gb|tb)', f_lower) is not None):
        is_ram = bool(re.search(r'\bram\b', f_lower)) or "ram" in canonical_opt or "ram" in c_lower
        if is_ram:
            ram_m = re.search(r'(\d+)\s*gb', f_lower)
            if ram_m:
                target_ram = int(ram_m.group(1))

                def get_all_product_rams(prod_dict, spec_dict):
                    rams = set()
                    # 1. From chipOptions
                    for chip_type in (prod_dict.get("chipOptions") or []):
                        for opt in (chip_type.get("optionList") or []):
                            opt_text = f"{opt.get('optionLocalName', '')} {opt.get('optionName', '')}".upper()
                            for m in re.findall(r'(\d+)\s*(?:GB)?\s*RAM', opt_text):
                                rams.add(int(m))
                    # 2. From specItems
                    def _scan_ram(items):
                        if not items: return
                        for item in items:
                            name = (item.get("attrName") or "").lower()
                            val = str(item.get("attrValue") or "").strip()
                            if any(k in name for k in MULTILINGUAL_SPEC_ATTRIBUTES["ram"]) and not any(ex in name for ex in ["rom", "storage", "встроен", "intern"]):
                                val_norm = normalize_tech_units(val)
                                m = re.search(r'\b(\d+)\s*gb', val_norm.lower())
                                if m: rams.add(int(m.group(1)))
                            _scan_ram(item.get("attrs"))
                    _scan_ram(spec_dict.get("specItems") or [])
                    # 3. Known flagship baseline (Fold5~8, Flip6~8 -> 12GB; Flip4~5, Flip7 FE -> 8GB)
                    p_name = prod_dict.get("fmyMarketingName", "").lower()
                    if any(k in p_name for k in ["fold5", "fold6", "fold7", "fold8", "flip6", "flip7", "flip8"]) and "fe" not in p_name:
                        rams.add(12)
                    if any(k in p_name for k in ["flip5", "flip4", "flip7 fe", "fe"]):
                        rams.add(8)
                    return rams

                for mcode, data in catalog_specs.items():
                    p_rams = get_all_product_rams(data.get("prod", {}), data.get("spec", {}))
                    if target_ram in p_rams and data["name"] not in returned_names:
                        missing.append({
                            "name": data["name"],
                            "modelCode": mcode,
                            "spec_field": "RAM",
                            "spec_val": f"{target_ram} GB RAM"
                        })

                for p in returned_products:
                    p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
                    p_data = catalog_specs.get(p_mcode)
                    if not p_data:
                        p_data = next((d for d in catalog_specs.values() if d["name"] == p.get("fmyMarketingName")), {})
                    p_rams = get_all_product_rams(p_data.get("prod", p), p_data.get("spec", {}))
                    if p_rams and target_ram not in p_rams:
                        sup_str = ", ".join(f"{r}GB" for r in sorted(list(p_rams)))
                        unexpected.append({
                            "name": p.get("fmyMarketingName", ""),
                            "modelCode": p_mcode or p.get("modelCode", ""),
                            "reason": f"RAM 용량({sup_str})이 필터 조건({target_ram} GB RAM)과 불일치"
                        })

        else:
            storage_m = re.search(r'(\d+)\s*(gb|tb)', f_lower)
            if storage_m:
                target_storage = f"{storage_m.group(1)} {storage_m.group(2).upper()}"
                target_storage_clean = target_storage.replace(" ", "")

                def get_all_product_storages(prod_dict, spec_dict):
                    storages = set()
                    # 1. From chipOptions on product card (e.g. ['512 GB', '256 GB', '128 GB'])
                    for chip_type in (prod_dict.get("chipOptions") or []):
                        for opt in (chip_type.get("optionList") or []):
                            raw_chip = f"{opt.get('optionLocalName', '')} {opt.get('optionName', '')}"
                            opt_text = normalize_tech_units(raw_chip).upper().replace(" ", "")
                            for num, unit in re.findall(r'(\d+)\s*(GB|TB)', opt_text):
                                storages.add(f"{num}{unit}")

                    # 2. From official hardware spec details (specItems) - covers fixed/single variant products without chips (e.g. Tab A9 64GB)
                    def _scan_spec(items):
                        if not items:
                            return
                        for item in items:
                            name = (item.get("attrName") or "").lower()
                            val = str(item.get("attrValue") or "").strip()
                            is_internal_storage = any(k in name for k in MULTILINGUAL_SPEC_ATTRIBUTES["storage"])
                            is_excluded = any(k in name for k in ["חיצוני", "external", "microsd", "זמין", "available", "disponível", "freier", "внешн", "карты памяти"])
                            if is_internal_storage and not is_excluded and val:
                                val_norm = normalize_tech_units(val)
                                unit = "TB" if ("tb" in name or "tb" in val_norm.lower()) else "GB"
                                m_num = re.search(r'\d+', val_norm)
                                if m_num:
                                    storages.add(f"{m_num.group(0)}{unit}")
                            _scan_spec(item.get("attrs"))

                    _scan_spec(spec_dict.get("specItems") or [])

                    # 3. From marketing name or SKU if present
                    full_text = normalize_tech_units(f"{prod_dict.get('fmyMarketingName', '')} {prod_dict.get('modelCode', '')}").upper()
                    for num, unit in re.findall(r'(\d+)\s*(GB|TB)', full_text):
                        storages.add(f"{num}{unit}")

                    return storages

                # 1. Missing check (False Negative): Catalog products that DO offer target_storage but are missing
                for mcode, data in catalog_specs.items():
                    p_storages = get_all_product_storages(data.get("prod", {}), data.get("spec", {}))
                    if target_storage_clean in p_storages and data["name"] not in returned_names:
                        missing.append({
                            "name": data["name"],
                            "modelCode": mcode,
                            "spec_field": "Storage",
                            "spec_val": target_storage
                        })

                # 2. Unexpected check (False Positive): Returned products that DO NOT offer target_storage
                for p in returned_products:
                    p_mcode = p.get("modelCode")
                    if not p_mcode and p.get("modelList"):
                        m0 = p["modelList"][0]
                        p_mcode = m0.get("modelCode") if isinstance(m0, dict) else m0
                    p_data = catalog_specs.get(p_mcode)
                    if not p_data:
                        p_data = next((d for d in catalog_specs.values() if d["name"] == p.get("fmyMarketingName")), {})

                    combined_prod = dict(p_data.get("prod", {}))
                    if p.get("chipOptions"):
                        combined_prod["chipOptions"] = p.get("chipOptions")

                    spec_dict = p_data.get("spec", {})
                    p_storages = get_all_product_storages(combined_prod, spec_dict)

                    if target_storage_clean not in p_storages:
                        sup_str = ", ".join(sorted(list(p_storages))) if p_storages else "미지원"
                        unexpected.append({
                            "name": p.get("fmyMarketingName", ""),
                            "modelCode": p_mcode or p.get("modelCode", ""),
                            "reason": f"필터 용량({target_storage}) 옵션 미지원 모델 오노출됨 (실제 지원 용량: {sup_str})"
                        })

    # 5. CONNECTIVITY (5G, 4G, LTE, Wi-Fi)
    elif any(w in f_lower for w in ["5g", "4g", "wi-fi", "wifi", "lte"]) and any(w in c_lower for w in ["connectivity", "conetividade", "konektivität", "connectivité", "rede", "network", "сеть", "подключение", "ağ", "الشبكة", "קישוריות", "网络", "네트워크"]):
        target_conn = "5G" if "5g" in f_lower else ("4G" if "4g" in f_lower else ("Wi-Fi" if "wi-fi" in f_lower or "wifi" in f_lower else None))
        if target_conn:
            for mcode, data in catalog_specs.items():
                p_name = data["name"].upper()
                s_infra = extract_spec_val(data.get("spec", {}), MULTILINGUAL_SPEC_ATTRIBUTES["connectivity"]) or ""
                has_conn = (target_conn in p_name) or (target_conn in s_infra.upper())
                if has_conn and data["name"] not in returned_names:
                    missing.append({
                        "name": data["name"],
                        "modelCode": mcode,
                        "spec_field": "Connectivity",
                        "spec_val": target_conn
                    })

    # 6. CAMERA RESOLUTION (50MP, 100MP, 200MP)
    elif ("mp" in f_lower or "мп" in f_lower or "câmara" in c_lower or "camera" in c_lower or "камера" in c_lower or "كاميرا" in c_lower or "מצלמה" in c_lower or "相机" in c_lower or "카메라" in c_lower) and any(d in f_lower for d in ["50", "100", "108", "200"]):
        cam_nums = [int(n) for n in re.findall(r'\d+', f_lower)]
        if cam_nums:
            min_mp = min(cam_nums)
            max_mp = max(cam_nums) if len(cam_nums) > 1 and max(cam_nums) > min_mp else None
            for mcode, data in catalog_specs.items():
                cam_val = extract_spec_val(data.get("spec", {}), MULTILINGUAL_SPEC_ATTRIBUTES["camera"])
                if cam_val:
                    c_matches = [float(x) for x in re.findall(r'(\d+(?:\.\d+)?)\s*(?:mp|мп)', cam_val.lower())]
                    if c_matches:
                        top_cam = max(c_matches)
                        condition = (top_cam >= min_mp and (max_mp is None or top_cam <= max_mp))
                        if condition and data["name"] not in returned_names:
                            missing.append({
                                "name": data["name"],
                                "modelCode": mcode,
                                "spec_field": "Camera",
                                "spec_val": f"{top_cam}MP"
                            })

    # 7. SPECIAL FEATURES (S Pen, Stylus, Foldable)
    elif is_spen_filter_option(filter_name, canonical_opt, an_la):
        for mcode, data in catalog_specs.items():
            p_name = data["name"].lower()
            # 1. Flagship Galaxy Ultra & Note series always have S Pen built-in / included out of the box
            is_ultra_spen = is_ultra_spen_model(p_name)

            # 2. Spec check with multi-language support (English, Russian, Portuguese, Korean, etc.)
            spen_val = extract_spec_val(data.get("spec", {}), MULTILINGUAL_SPEC_ATTRIBUTES["s_pen"])
            has_spen_spec = is_positive_spec(spen_val)

            if (is_ultra_spen or has_spen_spec):
                if data["name"] not in returned_names:
                    missing.append({
                        "name": data["name"],
                        "modelCode": mcode,
                        "spec_field": "S Pen",
                        "spec_val": "В комплекте / S Pen Supported"
                    })

    elif is_foldable_filter_option(filter_name, canonical_opt):
        for mcode, data in catalog_specs.items():
            p_name = data["name"].lower()
            if ("fold" in p_name or "flip" in p_name) and data["name"] not in returned_names:
                missing.append({
                    "name": data["name"],
                    "modelCode": mcode,
                    "spec_field": "Form Factor",
                    "spec_val": "Foldable"
                })
        for p in returned_products:
            p_name = p.get("fmyMarketingName", "").lower()
            if not ("fold" in p_name or "flip" in p_name):
                unexpected.append({"name": p.get("fmyMarketingName", ""), "modelCode": p.get("modelCode", ""), "reason": "폴더블 필터에 바(Bar) 형태 비폴더블 제품 오노출됨"})

    # 8. WASHING / DRYING CAPACITY (kg)
    elif ("kg" in f_lower or "capacidade" in c_lower or "capacity" in c_lower) and any(w in c_lower for w in ["lavagem", "secar", "wash", "dry", "capacity", "capacidade"]):
        kg_m = re.search(r'(\d+(?:\.\d+)?)\s*kg', f_lower)
        if kg_m:
            target_kg = float(kg_m.group(1))
            is_ge = any(w in f_lower for w in ["mais de", "over", "above", "more than", "+"])
            for mcode, data in catalog_specs.items():
                w_val = extract_spec_val(data.get("spec", {}), ["capacidade de lavagem", "washing capacity", "capacidade de carga"])
                if w_val:
                    m_num = re.search(r'(\d+(?:\.\d+)?)', w_val)
                    if m_num:
                        actual_kg = float(m_num.group(1))
                        condition = (actual_kg >= target_kg) if is_ge else (actual_kg == target_kg)
                        if condition and data["name"] not in returned_names:
                            missing.append({
                                "name": data["name"],
                                "modelCode": mcode,
                                "spec_field": "Wash Capacity",
                                "spec_val": f"{actual_kg}kg"
                            })

    # 9. REFRIGERATOR CAPACITY (Litros / L)
    elif ("litro" in f_lower or re.search(r'\b\d+\s*l\b', f_lower)) and any(w in c_lower for w in ["capacidade", "capacity", "volume"]):
        l_m = re.search(r'(\d+)\s*l', f_lower)
        if l_m:
            target_l = int(l_m.group(1))
            is_ge = any(w in f_lower for w in ["mais de", "over", "above", "more than", "+"])
            for mcode, data in catalog_specs.items():
                r_val = extract_spec_val(data.get("spec", {}), ["capacidade total", "total capacity", "capacidade líquida"])
                if r_val:
                    m_num = re.search(r'(\d+)', r_val)
                    if m_num:
                        actual_l = int(m_num.group(1))
                        condition = (actual_l >= target_l) if is_ge else (actual_l == target_l)
                        if condition and data["name"] not in returned_names:
                            missing.append({
                                "name": data["name"],
                                "modelCode": mcode,
                                "spec_field": "Fridge Capacity",
                                "spec_val": f"{actual_l}L"
                            })

    # 10. SCREEN SIZE (e.g. 55", 65", 75", 98-100", 7.0" и более, 32 بوصة أو أصغر, 6.8", etc.)
    elif ('"' in filter_name or 'polegadas' in f_lower or 'inch' in f_lower or 'дюйм' in f_lower or 'بوصة' in filter_name or 'אינץ' in filter_name or '인치' in filter_name or '英寸' in filter_name or re.search(r'\d+\s*[-~]\s*\d+', filter_name)) and any(w in c_lower for w in ["tamanho", "ecrã", "screen", "display", "diagonal", "حجم الشاشة", "الشاشة", "size", "размер экрана", "экран", "גודל מסך", "屏幕尺寸", "화면 크기"]):
        range_m = re.search(r'(\d+(?:\.\d+)?)\s*[-~]\s*(\d+(?:\.\d+)?)', filter_name)
        single_m = re.search(r'(\d+(?:\.\d+)?)', filter_name)
        is_le = any(w in f_lower for w in ["أصغر", "smaller", "under", "less", "ou menos", "or smaller", "менее", "и менее", "до", "меньше", "이하", "以下"])
        is_ge = any(w in f_lower for w in ["أكبر", "mais de", "over", "above", "more than", "+", "superior", "larger", "bigger", "ou mais", "or larger", "более", "и более", "выше", "от", "больше", "이상", "以上"])

        target_min = None
        target_max = None
        if range_m:
            target_min = float(range_m.group(1))
            target_max = float(range_m.group(2))
        elif single_m:
            s_val = float(single_m.group(1))
            if is_le:
                target_min = 0.0
                target_max = s_val
            elif is_ge:
                target_min = s_val
                target_max = 999.0
            else:
                target_min = s_val - 0.2
                target_max = s_val + 0.2

        if target_min is not None and target_max is not None:
            def _get_all_prod_sizes(pdata):
                found_sizes = []
                # 1. chipOptions
                for g in (pdata.get("prod", {}).get("chipOptions") or []):
                    if any(k in g.get("fmyChipType", "").lower() for k in ["size", "screen", "диагональ", "экран"]):
                        for o in (g.get("optionList") or []):
                            sm = re.search(r'(\d+(?:\.\d+)?)', o.get("optionName", ""))
                            if sm: found_sizes.append(float(sm.group(1)))
                # 2. Spec detail
                sz_val = extract_spec_val(pdata.get("spec", {}), MULTILINGUAL_SPEC_ATTRIBUTES["screen_size"])
                if sz_val:
                    inch_m = re.search(r'(\d+(?:\.\d+)?)', sz_val)
                    if inch_m: found_sizes.append(float(inch_m.group(1)))
                # 3. Marketing name
                for s in re.findall(r'(\d+(?:\.\d+)?)\s*(?:["”]|inch|بوصة|дюйм|인치)', pdata.get("name", "")):
                    found_sizes.append(float(s))
                return found_sizes

            for mcode, data in catalog_specs.items():
                p_sizes = _get_all_prod_sizes(data)
                if any(target_min <= s <= target_max for s in p_sizes) and data["name"] not in returned_names:
                    missing.append({
                        "name": data["name"],
                        "modelCode": mcode,
                        "spec_field": "Screen Size",
                        "spec_val": f'{p_sizes} vs filter {filter_name}'
                    })

    # 11. MONITOR SCREEN CURVATURE (Curved vs Flat)
    is_monitor_context = (
        "monitor" in c_lower or "monitor" in f_lower or
        any("monitor" in p.get("fmyMarketingName", "").lower() for p in returned_products) or
        any("monitor" in data.get("name", "").lower() for data in catalog_specs.values())
    )

    if (is_monitor_context or any(w in c_lower for w in ["نوع الشاشة", "النوع", "screen type", "curvature", "ecrã", "tela"])) and any(w in f_lower for w in ["curved", "منحنية", "flat", "مسطحة"]):
        is_curved_filter = any(w in f_lower for w in ["curved", "منحنية"])
        is_flat_filter = any(w in f_lower for w in ["flat", "مسطحة"])

        def is_prod_curved(name_str, spec_dict):
            name_low = name_str.lower()
            if "curved" in name_low or "1000r" in name_low or "1800r" in name_low or "1500r" in name_low:
                return True
            curv_val = extract_spec_val(spec_dict, ["مسطحة / منحنية", "curved", "curvature", "انحناء"])
            if curv_val:
                c_low = curv_val.lower()
                if any(k in c_low for k in ["منحنية", "curved", "1000r", "1800r", "1500r"]):
                    return True
                if any(k in c_low for k in ["مسطحة", "flat"]):
                    return False
            return False

        if is_curved_filter:
            for mcode, data in catalog_specs.items():
                if is_prod_curved(data["name"], data.get("spec", {})) and data["name"] not in returned_names:
                    missing.append({
                        "name": data["name"],
                        "modelCode": mcode,
                        "spec_field": "Curvature",
                        "spec_val": "Curved (곡면)"
                    })
            for p in returned_products:
                p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
                p_data = catalog_specs.get(p_mcode, {})
                if not is_prod_curved(p.get("fmyMarketingName", ""), p_data.get("spec", {})):
                    unexpected.append({
                        "name": p.get("fmyMarketingName", ""),
                        "modelCode": p_mcode,
                        "reason": "Curved(곡면) 모니터 필터에 Flat(평면) 모델 오노출됨"
                    })

        elif is_flat_filter:
            for mcode, data in catalog_specs.items():
                if not is_prod_curved(data["name"], data.get("spec", {})) and data["name"] not in returned_names:
                    missing.append({
                        "name": data["name"],
                        "modelCode": mcode,
                        "spec_field": "Curvature",
                        "spec_val": "Flat (평면)"
                    })
            for p in returned_products:
                p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
                p_data = catalog_specs.get(p_mcode, {})
                if is_prod_curved(p.get("fmyMarketingName", ""), p_data.get("spec", {})):
                    unexpected.append({
                        "name": p.get("fmyMarketingName", ""),
                        "modelCode": p_mcode,
                        "reason": "Flat(평면) 모니터 필터에 Curved(곡면) 모델 오노출됨"
                    })

    # 12. MONITOR LINEUP / USAGE (Gaming, Odyssey, ViewFinity, Smart Monitor)
    elif is_monitor_context or any(w in c_lower for w in ["النوع", "نوع الشاشة", "type", "lineup", "series"]):
        # Gaming / Odyssey
        if any(w in f_lower for w in ["gaming", "ألعاب", "odyssey"]):
            def is_gaming(name_str, spec_dict):
                n_low = name_str.lower()
                # ViewFinity and Smart Monitors are productivity/smart lines, not Gaming line
                if "viewfinity" in n_low or "smart monitor" in n_low:
                    return False
                if any(k in n_low for k in ["gaming", "odyssey"]) or re.search(r'\b(g3|g5|g6|g7|g8|g9)\w*', n_low) or re.search(r'(100|120|144|165|175|200|240|360)\s*hz', n_low):
                    return True
                refresh_val = extract_spec_val(spec_dict, ["مُعدّل تحديث", "refresh rate", "taxa de atualização"])
                if refresh_val:
                    m_hz = re.search(r'(\d+)', refresh_val)
                    if m_hz and int(m_hz.group(1)) >= 100:
                        return True
                return False

            for mcode, data in catalog_specs.items():
                if is_gaming(data["name"], data.get("spec", {})) and data["name"] not in returned_names:
                    missing.append({
                        "name": data["name"],
                        "modelCode": mcode,
                        "spec_field": "Category",
                        "spec_val": "Gaming Monitor"
                    })
            for p in returned_products:
                p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
                p_data = catalog_specs.get(p_mcode, {})
                if not is_gaming(p.get("fmyMarketingName", ""), p_data.get("spec", {})):
                    unexpected.append({
                        "name": p.get("fmyMarketingName", ""),
                        "modelCode": p_mcode,
                        "reason": "Gaming 모니터 필터에 비(Non)-게이밍 모니터 오노출됨"
                    })

        # ViewFinity
        elif "viewfinity" in f_lower:
            for mcode, data in catalog_specs.items():
                if "viewfinity" in data["name"].lower() and data["name"] not in returned_names:
                    missing.append({
                        "name": data["name"],
                        "modelCode": mcode,
                        "spec_field": "Series",
                        "spec_val": "ViewFinity"
                    })
            for p in returned_products:
                p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
                if "viewfinity" not in p.get("fmyMarketingName", "").lower():
                    unexpected.append({
                        "name": p.get("fmyMarketingName", ""),
                        "modelCode": p_mcode,
                        "reason": "ViewFinity 필터에 비-ViewFinity 모델 오노출됨"
                    })

        # Smart Monitor
        elif "smart" in f_lower:
            for mcode, data in catalog_specs.items():
                n_low = data["name"].lower()
                if ("smart monitor" in n_low or " m5 " in n_low or " m7 " in n_low or " m8 " in n_low) and data["name"] not in returned_names:
                    missing.append({
                        "name": data["name"],
                        "modelCode": mcode,
                        "spec_field": "Series",
                        "spec_val": "Smart Monitor"
                    })

    # 13. TV RELEASE YEAR / NEW TVS (e.g. جديد 2026, TVs 2025, 2024, etc.)
    is_tv_context = (
        "tv" in c_lower or "تلفزيون" in c_lower or
        any("tv" in p.get("fmyMarketingName", "").lower() or "تلفزيون" in p.get("fmyMarketingName", "").lower() for p in returned_products) or
        any("tv" in data.get("name", "").lower() or "تلفزيون" in data.get("name", "").lower() for data in catalog_specs.values())
    )

    year_m = re.search(r'\b(202[0-9])\b', filter_name)
    if is_tv_context and (year_m or any(w in c_lower for w in ["أجهزة التلفزيون الجديدة", "new tv", "year", "ano", "موديل"])):
        if year_m:
            target_year = year_m.group(1)
            def is_prod_year(pname, prod_obj, spec_dict):
                p_low = pname.lower()
                # 1. Direct year in title / marketing name (e.g. (2026), 2026, إصدار عام 2026)
                if f"({target_year})" in p_low or f" {target_year}" in p_low or f"{target_year} " in p_low or f"عام {target_year}" in p_low:
                    return True
                # 2. Samsung TV model code generation letter (H=2026, F=2025, D=2024, C=2023)
                gen_letter = {"2026": "h", "2025": "f", "2024": "d", "2023": "c"}.get(target_year)
                if gen_letter:
                    m_list = prod_obj.get("modelList", [])
                    mc = m_list[0].get("modelCode") if m_list and isinstance(m_list[0], dict) else prod_obj.get("modelCode", "")
                    if re.search(rf'qn\d+{gen_letter}', p_low) or (mc and re.search(rf'qn\d+{gen_letter}', mc.lower())):
                        return True
                # 3. Year in specs if available
                year_val = extract_spec_val(spec_dict, ["release year", "model year", "عام الإصدار", "سنة الإصدار"])
                if year_val and target_year in str(year_val):
                    return True
                return False

            for mcode, data in catalog_specs.items():
                if is_prod_year(data["name"], data.get("prod", {}), data.get("spec", {})) and data["name"] not in returned_names:
                    missing.append({
                        "name": data["name"],
                        "modelCode": mcode,
                        "spec_field": "Release Year",
                        "spec_val": target_year
                    })
            for p in returned_products:
                p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
                p_data = catalog_specs.get(p_mcode, {})
                if not is_prod_year(p.get("fmyMarketingName", ""), p, p_data.get("spec", {})):
                    unexpected.append({
                        "name": p.get("fmyMarketingName", ""),
                        "modelCode": p_mcode,
                        "reason": f"{target_year}년형 TV 필터에 타 연도 모델 오노출됨"
                    })

    # 14. TABLET KEYBOARD COMPATIBILITY (e.g. Toetsenbord compatibel, Keyboard compatible, Clavier, Teclado, Tastatur)
    is_tablet_context = (
        "tablet" in c_lower or "tablet" in f_lower or
        any("tab" in p.get("fmyMarketingName", "").lower() for p in returned_products) or
        any("tab" in data.get("name", "").lower() for data in catalog_specs.values())
    )

    is_keyboard_filter = any(w in f_lower for w in [
        "toetsenbord", "keyboard", "tastatur", "clavier", "teclado", "tastiera",
        "لوحة المفاتيح", "מקלדת", "klawiatur", "klávesnic", "billentyűzet"
    ])

    if is_tablet_context and is_keyboard_filter:
        def is_keyboard_compatible_tablet(pname: str, prod_obj: dict, spec_dict: dict) -> bool:
            p_low = pname.lower()
            # 1. Spec items check
            spec_kb = extract_spec_val(spec_dict, ["keyboard", "toetsenbord", "clavier", "teclado", "tastatur", "pogo", "book cover keyboard", "cover"])
            if spec_kb and any(y in spec_kb.lower() for y in ["ja", "yes", "sim", "oui", "support", "compatib", "true"]):
                return True

            # 2. Samsung Galaxy Tab S Series Lineup (Flagship & FE models)
            # Flagship S-series (Tab S12, S11, S10, S9, S8, S7, S6) and S FE models all feature
            # physical Pogo pin connectors and dedicated Samsung Book Cover Keyboards.
            # Note: Budget 'Lite' models (e.g. Tab S10 Lite, S6 Lite) and entry-level 'Tab A' series do not support Book Cover Keyboards.
            if ("galaxy tab s" in p_low or "tab s" in p_low):
                if "lite" in p_low:
                    return False
                return True

            # 3. Rugged enterprise Active models with Pogo pin keyboard support (Active4 Pro, Active5)
            if "tab active" in p_low and any(k in p_low for k in ["active4 pro", "active5", "active 5"]):
                return True

            return False

        for mcode, data in catalog_specs.items():
            pname = data["name"]
            if is_keyboard_compatible_tablet(pname, data.get("prod", {}), data.get("spec", {})):
                if pname not in returned_names:
                    missing.append({
                        "name": pname,
                        "modelCode": mcode,
                        "spec_field": "Keyboard Compatibility",
                        "spec_val": "Supported (Tab S Flagship / FE)"
                    })

        for p in returned_products:
            pname = p.get("fmyMarketingName", "")
            p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
            p_data = catalog_specs.get(p_mcode, {})
            if not is_keyboard_compatible_tablet(pname, p, p_data.get("spec", {})):
                unexpected.append({
                    "name": pname,
                    "modelCode": p_mcode,
                    "reason": "키보드 호환(Toetsenbord compatibel) 미지원 기종 오노출됨"
                })

    # 15. TABLET SAMSUNG DEX SUPPORT
    if is_tablet_context and any(w in f_lower for w in ["dex", "samsung dex"]):
        def is_dex_supported_tablet(pname: str, prod_obj: dict, spec_dict: dict) -> bool:
            p_low = pname.lower()
            spec_dex = extract_spec_val(spec_dict, ["samsung dex", "dex", "dex support"])
            if spec_dex and any(y in spec_dex.lower() for y in ["ja", "yes", "sim", "oui", "support", "compatib", "true"]):
                return True
            # Flagship Tab S models support DeX (Lite and Tab A usually don't support wireless/wired desktop DeX)
            if ("galaxy tab s" in p_low or "tab s" in p_low) and "lite" not in p_low:
                return True
            return False

        for mcode, data in catalog_specs.items():
            pname = data["name"]
            if is_dex_supported_tablet(pname, data.get("prod", {}), data.get("spec", {})):
                if pname not in returned_names:
                    missing.append({
                        "name": pname,
                        "modelCode": mcode,
                        "spec_field": "Samsung DeX",
                        "spec_val": "Supported"
                    })

        for p in returned_products:
            pname = p.get("fmyMarketingName", "")
            p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
            p_data = catalog_specs.get(p_mcode, {})
            if not is_dex_supported_tablet(pname, p, p_data.get("spec", {})):
                unexpected.append({
                    "name": pname,
                    "modelCode": p_mcode,
                    "reason": "Samsung DeX 미지원 기종 오노출됨"
                })

    # 16. CAMERA CONFIGURATION / REAR LENS COUNT (Dual, Triple, Quad Camera / Caméra triple, Caméra double, etc.)
    is_cam_context = any(w in c_lower for w in ["caméra", "camera", "câmara", "kamera", "appareil photo", "камера", "מצלמה", "كاميرا", "相机", "カメラ", "카메라"]) or any(w in f_lower for w in ["caméra", "camera", "câmara", "kamera", "appareil photo", "камера", "מצלמה", "كاميرا", "相机", "カメラ", "카메라"])
    is_lens_count_filter = any(w in f_lower for w in [
        "triple", "tripla", "dreifach", "trois", "три", "3 камеры", "3 camera",
        "double", "dupla", "doppel", "deux", "dual", "две", "2 камеры", "2 camera",
        "quad", "quádrupla", "vierfach", "quatre", "четыре", "4 камеры", "4 camera"
    ])

    if is_cam_context and is_lens_count_filter:
        target_lenses = 3 if any(w in f_lower for w in ["triple", "tripla", "dreifach", "trois", "три", "3 камеры", "3 camera"]) else (
            2 if any(w in f_lower for w in ["double", "dupla", "doppel", "deux", "dual", "две", "2 камеры", "2 camera"]) else (
                4 if any(w in f_lower for w in ["quad", "quádrupla", "vierfach", "quatre", "четыре", "4 камеры", "4 camera"]) else None
            )
        )

        def get_rear_lens_count(pname: str, prod_obj: dict, spec_dict: dict) -> Optional[int]:
            p_low = pname.lower()
            # 1. Spec Items check across 90 countries (Multi-resolution string e.g. "50.0 MP + 12.0 MP + 10.0 MP")
            cam_multi = extract_spec_val(spec_dict, MULTILINGUAL_SPEC_ATTRIBUTES.get("rear_camera_multi", [
                "résolution (multiple)", "resolution (multiple)", "resolução (múltipla)",
                "resolución (múltiple)", "auflösung (mehrfach)", "appareil photo arrière - résolution (multiple)",
                "основная камера - разрешение (несколько значений)", "разрешение (несколько значений)"
            ]))
            if cam_multi:
                lenses = [x.strip() for x in cam_multi.split("+") if x.strip()]
                if len(lenses) >= 1:
                    return len(lenses)

            # 2. Heuristics strictly based on physical Rear Camera (후면 카메라) hardware configurations:
            # - Quad Rear Cameras (후면 4개): S20 Ultra ~ S26 Ultra, Note20 Ultra
            if "ultra" in p_low and any(k in p_low for k in ["s20", "s21", "s22", "s23", "s24", "s25", "s26"]):
                return 4

            # - Dual Rear Cameras (후면 2개): Galaxy Z Flip series (Flip1 ~ Flip8), entry A-series (A05, A04, A03, A02)
            if "flip" in p_low:
                return 2
            if any(k in p_low for k in ["a05", "a04", "a03", "a02", "m04", "m02"]) and "s" not in p_low and "core" not in p_low:
                return 2

            # - Triple Rear Cameras (후면 3개): Galaxy S base/plus (S20~S26), Fold series (Fold1~Fold8), modern A-series (A5x, A3x, A2x, A1x, A05s, A07s)
            if any(k in p_low for k in ["s20", "s21", "s22", "s23", "s24", "s25", "s26", "fold"]) and "ultra" not in p_low:
                return 3
            if any(k in p_low for k in ["a5", "a3", "a2", "a1", "m5", "m3", "m2", "a05s", "a07s"]):
                return 3

            # - Single Rear Camera (후면 1개): Core entry models
            if "core" in p_low:
                return 1

            return None

        if target_lenses:
            for mcode, data in catalog_specs.items():
                pname = data["name"]
                cnt = get_rear_lens_count(pname, data.get("prod", {}), data.get("spec", {}))
                if cnt == target_lenses and pname not in returned_names:
                    spec_desc = (
                        f"후면 {target_lenses}개 (Triple Camera)" if target_lenses == 3 else (
                            f"후면 {target_lenses}개 (Quad Camera)" if target_lenses == 4 else (
                                f"후면 {target_lenses}개 (Dual Camera)" if target_lenses == 2 else f"후면 {target_lenses}개"
                            )
                        )
                    )
                    missing.append({
                        "name": pname,
                        "modelCode": mcode,
                        "spec_field": "Rear Camera Lenses",
                        "spec_val": spec_desc
                    })

            # Only check rear lens count mismatch if not in a series-scoped feature category
            if not is_a_series_specific:
                for p in returned_products:
                    pname = p.get("fmyMarketingName", "")
                    p_mcode = p.get("modelCode") or (p.get("modelList", [{}])[0].get("modelCode") if p.get("modelList") else "")
                    p_data = raw_catalog_specs.get(p_mcode, {})
                    cnt = get_rear_lens_count(pname, p, p_data.get("spec", {}))
                    if cnt is not None and cnt != target_lenses:
                        unexpected.append({
                            "name": pname,
                            "modelCode": p_mcode,
                            "reason": f"후면 카메라 렌즈 수(실제 {cnt}개)가 필터 조건(후면 {target_lenses}개)과 불일치"
                        })

    # 19. SLIM / THIN DESIGN (e.g. İncə, Slim, Dünn, Mince, Тонкий, 얇은)
    is_slim_filter = (
        canonical_opt == "slim" or
        is_slim_filter_option(filter_name, canonical_opt) or
        ("slim" in f_lower and any(w in c_lower for w in ["frame", "korpus", "kopus", "design", "body", "gehäuse", "дизайн", "корпус", "디자인"]))
    )
    if is_slim_filter:
        def is_slim_flagship(pname: str, spec_dict: dict) -> bool:
            p_low = pname.lower()
            # In Galaxy Z foldable catalog, all modern Fold & Flip series (Fold4~8, Flip4~8, Ultra, FE)
            # are marketed and categorized under the 'İncə / Slim' frame form factor.
            if any(k in p_low for k in ["galaxy z", "fold", "flip"]):
                return True
            return False

        for mcode, data in catalog_specs.items():
            pname = data["name"]
            if is_slim_flagship(pname, data.get("spec", {})):
                if pname not in returned_names:
                    missing.append({
                        "name": pname,
                        "modelCode": mcode,
                        "spec_field": "Design/Frame",
                        "spec_val": "Slim (İncə)"
                    })

    # Deduplicate lists by marketing name
    def _dedup(lst):
        seen = set()
        res = []
        for item in lst:
            if item["name"] not in seen:
                seen.add(item["name"])
                res.append(item)
        return res

    return _dedup(missing), _dedup(unexpected)

class SamsungFilterValidator:
    def __init__(
        self,
        headless: bool = True,
        is_mobile: bool = False,
        filters_per_category: Optional[int] = None,
        max_categories: Optional[int] = None,
        audit_spec: bool = True
    ):
        self.headless = headless
        self.is_mobile = is_mobile
        self.filters_per_category = filters_per_category
        self.max_categories = max_categories
        self.audit_spec = audit_spec

    async def validate_url(
        self,
        url: str,
        country_code: str = "GLOBAL",
        category_name: str = "General",
        browser_context: Optional[BrowserContext] = None
    ) -> Dict[str, Any]:
        """Validates PF filters for a single URL using Playwright network interception and spec auditing."""
        print(f"\n[START] Validating PF Filters for [{country_code}] [{category_name}]: {url}")
        
        should_close_context = False
        playwright_instance = None
        browser = None
        context = browser_context

        if context is None:
            playwright_instance = await async_playwright().start()
            browser = await playwright_instance.chromium.launch(
                headless=self.headless,
                args=["--disable-dev-shm-usage", "--no-sandbox"]
            )
            if self.is_mobile:
                context = await browser.new_context(
                    viewport={"width": 440, "height": 956},
                    device_scale_factor=3,
                    user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_4_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Mobile/15E148 Safari/604.1",
                    is_mobile=True,
                    has_touch=True
                )
            else:
                context = await browser.new_context(
                    viewport={"width": 1920, "height": 1080},
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
                )
            should_close_context = True

        page = await context.new_page()

        # Storage for captured API responses
        captured_responses = []

        async def handle_response(response):
            if "searchapi.samsung.com" in response.url and "product/finder" in response.url:
                try:
                    data = await response.json()
                    res_data = data.get("response", {}).get("resultData", {})
                    common = res_data.get("common", {})
                    products = res_data.get("productList", [])
                    total_rec = common.get("totalRecord")
                    
                    captured_responses.append({
                        "url": response.url,
                        "status": response.status,
                        "totalRecord": int(total_rec) if total_rec is not None and str(total_rec).isdigit() else total_rec,
                        "products": products,
                        "is_filter_only": "onlyFilterInfoYN=Y" in response.url
                    })
                except Exception:
                    pass

        page.on("response", handle_response)

        result_summary = {
            "country": country_code,
            "category": category_name,
            "url": url,
            "is_mobile": self.is_mobile,
            "status": "PASS",
            "initial_api_total": None,
            "initial_ui_count": None,
            "total_filters_tested": 0,
            "passed_filters": 0,
            "failed_filters": 0,
            "filter_details": [],
            "taxonomy_gaps": [],
            "error_message": None
        }

        try:
            # 1. Navigate to target URL
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=25000)
            except Exception as e:
                print(f"  [WARN] Navigation warning for {url}: {e}")

            await asyncio.sleep(4)

            # Auto dismiss cookie banners
            try:
                cookie_btn = await page.wait_for_selector(
                    "#truste-consent-button, button.accept-all, [class*='cookie'] button, #onetrust-accept-btn-handler",
                    timeout=2000
                )
                if cookie_btn:
                    await cookie_btn.click()
                    await asyncio.sleep(0.5)
            except Exception:
                pass

            # 2. Extract initial API and UI counts
            initial_api_item = next((r for r in reversed(captured_responses) if r.get("totalRecord") is not None and not r.get("is_filter_only")), None)
            if not initial_api_item:
                initial_api_item = next((r for r in reversed(captured_responses) if r.get("totalRecord") is not None), None)

            initial_api_total = initial_api_item["totalRecord"] if initial_api_item else None
            initial_ui_count = await page.evaluate('''() => {
                let el = document.querySelector('.pd21-top__result-count, .pd21-filter__mo-header-result-count, [class*="result-count"], .filter__result-count');
                if (!el) return null;
                let text = el.innerText.replace(/,/g, '');
                let m = text.match(/\\d+/);
                return m ? parseInt(m[0]) : null;
            }''')

            result_summary["initial_api_total"] = initial_api_total
            result_summary["initial_ui_count"] = initial_ui_count
            print(f"  Initial State -> API Total: {initial_api_total}, UI Count: {initial_ui_count}")

            # Verify initial count consistency
            if initial_api_total is not None and initial_ui_count is not None:
                if int(initial_api_total) != int(initial_ui_count):
                    result_summary["filter_details"].append({
                        "category": "Initial Page Load",
                        "filter": "Initial Display Counter",
                        "status": "FAIL",
                        "api_total": initial_api_total,
                        "ui_count": initial_ui_count,
                        "defect": f"초기 로딩 시 UI 표시 수량({initial_ui_count}개)과 API 실제 데이터 수량({initial_api_total}개) 불일치"
                    })
                    result_summary["failed_filters"] += 1

            # 2.5 Ground-Truth Catalog & Spec Pre-fetching
            catalog_specs = {}
            site_match = re.search(r'samsung\.com/([a-zA-Z]{2}(?:_[a-zA-Z]{2})?)/', url)
            site_code = site_match.group(1).lower() if site_match else country_code.lower()

            if self.audit_spec and initial_api_item:
                try:
                    init_url = initial_api_item["url"]
                    # Fetch entire page's catalog if needed
                    catalog_products = initial_api_item.get("products", [])
                    if initial_api_total and int(initial_api_total) > len(catalog_products):
                        full_cat_url = re.sub(r'num=\d+', 'num=100', init_url)
                        try:
                            c_data = await page.evaluate(f"fetch('{full_cat_url}').then(r => r.json())")
                            catalog_products = c_data.get("response", {}).get("resultData", {}).get("productList", []) or catalog_products
                        except Exception:
                            try:
                                cat_req = urllib.request.Request(full_cat_url, headers={"User-Agent": "Mozilla/5.0", "Referer": url})
                                with urllib.request.urlopen(cat_req, timeout=8) as c_resp:
                                    c_data = json.loads(c_resp.read().decode('utf-8'))
                                    catalog_products = c_data.get("response", {}).get("resultData", {}).get("productList", [])
                            except Exception:
                                pass

                    # Extract unique modelCodes
                    model_codes = []
                    for prod in catalog_products:
                        name = prod.get("fmyMarketingName")
                        models = prod.get("modelList", [])
                        mcode = None
                        if models:
                            if isinstance(models[0], dict):
                                mcode = models[0].get("modelCode")
                            elif isinstance(models[0], str):
                                mcode = models[0]
                        if not mcode:
                            mcode = prod.get("modelCode") or prod.get("familyId")

                        if mcode:
                            model_codes.append(mcode)
                            catalog_specs[mcode] = {
                                "name": name,
                                "modelCode": mcode,
                                "prod": prod,
                                "spec": {}
                            }

                    # Batch fetch specs in chunks of 15
                    chunk_size = 15
                    for i in range(0, len(model_codes), chunk_size):
                        chunk = model_codes[i:i+chunk_size]
                        spec_url = f"https://searchapi.samsung.com/v6/front/b2c/product/spec/detail?siteCode={site_code}&modelList={','.join(chunk)}&specAnnotationYN=Y"
                        try:
                            s_data = await page.evaluate(f"fetch('{spec_url}').then(r => r.json())")
                            m_list = s_data.get("response", {}).get("resultData", {}).get("modelList", [])
                            for m in m_list:
                                mc = m.get("modelCode")
                                if mc in catalog_specs:
                                    catalog_specs[mc]["spec"] = m.get("spec", {})
                        except Exception:
                            try:
                                s_req = urllib.request.Request(spec_url, headers={"User-Agent": "Mozilla/5.0"})
                                with urllib.request.urlopen(s_req, timeout=6) as s_resp:
                                    s_data = json.loads(s_resp.read().decode('utf-8'))
                                    m_list = s_data.get("response", {}).get("resultData", {}).get("modelList", [])
                                    for m in m_list:
                                        mc = m.get("modelCode")
                                        if mc in catalog_specs:
                                            catalog_specs[mc]["spec"] = m.get("spec", {})
                            except Exception:
                                pass

                    print(f"  [SPEC AUDIT READY] Loaded official specs for {len(catalog_specs)} products.")
                except Exception as e:
                    print(f"  [WARN] Spec pre-fetch notice: {e}")

            # 3. Discover filter categories in DOM
            categories = await page.evaluate('''() => {
                let cats = [];
                document.querySelectorAll('.pd21-filter__selector-item, .filter__selector-item, [class*="filter__selector-item"]').forEach((item, index) => {
                    let btn = item.querySelector('.pd21-filter__selector-item-cta, button');
                    let title = btn ? btn.innerText.trim() : `Category ${index}`;
                    let btnId = btn ? btn.id : 'pf-cat-btn-' + index;
                    if (btn && !btn.id) btn.id = btnId;
                    let containerId = item.id || 'pf-cat-cont-' + index;
                    item.id = containerId;
                    
                    let canonicalCat = '';
                    let firstInp = item.querySelector('input[data-filter-info]');
                    if (firstInp) {
                        try {
                            let parsed = JSON.parse(firstInp.getAttribute('data-filter-info'));
                            canonicalCat = parsed.categoryFilterName || '';
                        } catch(e) {}
                    }
                    cats.push({title: title, canonicalTitle: canonicalCat, btnId: btnId, containerId: containerId});
                });
                return cats;
            }''')

            print(f"  Discovered {len(categories)} Filter Categories.")

            if not categories:
                result_summary["error_message"] = "페이지에 필터 컴포넌트(.pd21-filter__selector-item)가 존재하지 않습니다."
                print(f"  [INFO] No filter categories found on {url}")
                return result_summary

            # Check Global Taxonomy Gaps against global baseline
            tax_gaps = audit_taxonomy_discrepancy(country_code, category_name, categories)
            if tax_gaps:
                print(f"  [TAXONOMY GAP] Detected {len(tax_gaps)} missing standard filter groups compared to global baseline:")
                for gap in tax_gaps:
                    print(f"    - {gap['defect']}")
                    result_summary["taxonomy_gaps"].append(gap)
                    result_summary["filter_details"].append(gap)

            # 4. Iterate over filter categories and test options
            tested_category_count = 0
            for cat in categories:
                cat_title = cat["title"]
                cat_lower = cat_title.lower()

                # Skip non-spec categories across all languages
                if is_excluded_category(cat_title):
                    continue

                if self.max_categories is not None and tested_category_count >= self.max_categories:
                    break

                btn_id = cat.get("btnId")
                container_id = cat.get("containerId")

                # Open dropdown if closed
                if btn_id:
                    try:
                        await page.evaluate(f"document.getElementById('{btn_id}').click()")
                        await asyncio.sleep(0.8)
                    except Exception:
                        pass

                # Extract all checkbox options inside this category
                options = await page.evaluate(f'''() => {{
                    let opts = [];
                    let cont = document.getElementById('{container_id}');
                    if (!cont) return opts;

                    // Automatically expand 'View more' if present in category
                    let viewMoreBtn = cont.querySelector('.pd21-filter__selector-view-more, button[class*="view-more"], [class*="more-btn"]');
                    if (viewMoreBtn && viewMoreBtn.offsetHeight > 0) {{
                        try {{ viewMoreBtn.click(); }} catch(e) {{}}
                    }}

                    cont.querySelectorAll('input[type="checkbox"]').forEach(inp => {{
                        let label = inp.closest('label') || inp.parentElement.querySelector('label') || inp.parentElement;
                        let text = label ? label.innerText.trim() : '';
                        let cleanText = text.replace(/\\(\\d+\\)/g, '').trim();
                        let filterInfo = null;
                        try {{
                            let rawInfo = inp.getAttribute('data-filter-info');
                            if (rawInfo) filterInfo = JSON.parse(rawInfo);
                        }} catch(e) {{}}
                        let anLa = inp.getAttribute('an-la') || '';
                        let isChecked = inp.checked || false;
                        if (cleanText && !inp.disabled) {{
                            opts.push({{
                                text: cleanText,
                                id: inp.id,
                                rawText: text,
                                filterInfo: filterInfo,
                                anLa: anLa,
                                initiallyChecked: isChecked
                            }});
                        }}
                    }});
                    return opts;
                }}''')

                # Filter out stock/availability options across all languages
                options = [
                    o for o in options
                    if not is_excluded_category(o["text"])
                ]

                if not options:
                    if btn_id:
                        try:
                            await page.evaluate(f"document.getElementById('{btn_id}').click()")
                            await asyncio.sleep(0.3)
                        except Exception:
                            pass
                    continue

                # Test options (if 0 or None, test ALL options)
                if self.filters_per_category and self.filters_per_category > 0:
                    test_options = options[:self.filters_per_category]
                else:
                    test_options = options

                for opt in test_options:
                    filter_name = opt["text"]
                    opt_id = opt["id"]

                    # Rule 3: On non-all PF pages (sub-category pages like /galaxy-z/),
                    # any option that is ALREADY CHECKED on page load or corresponds to the URL subcategory
                    # must be excluded from testing to avoid unchecking the foundational scope.
                    is_all_pf = "/all-" in url.lower() or "allpf" in url.lower() or "all_" in url.lower()
                    if not is_all_pf:
                        url_slug = url.lower().split("?")[0].strip("/").split("/")[-1]
                        reg_slug = (opt.get("filterInfo") or {}).get("filterRegName", "").lower()
                        if opt.get("initiallyChecked") or (url_slug and url_slug == reg_slug):
                            print(f"    [SKIP] [{cat_title}] > {filter_name} - URL 서브카테고리 기적용 기본 필터 (해제 방지를 위해 검증 제외)")
                            continue

                    print(f"    -> Testing [{cat_title}] > {filter_name}...")
                    result_summary["total_filters_tested"] += 1

                    captured_responses.clear()

                    # Click filter checkbox
                    await page.evaluate(f"document.getElementById('{opt_id}').click()")
                    await asyncio.sleep(3.5)

                    # Intercept response
                    filter_api_item = next((r for r in reversed(captured_responses) if r.get("totalRecord") is not None and not r.get("is_filter_only")), None)
                    if not filter_api_item:
                        filter_api_item = next((r for r in reversed(captured_responses) if r.get("totalRecord") is not None), None)

                    new_ui_count = await page.evaluate('''() => {
                        let el = document.querySelector('.pd21-top__result-count, .pd21-filter__mo-header-result-count, [class*="result-count"], .filter__result-count');
                        if (!el) return null;
                        let text = el.innerText.replace(/,/g, '');
                        let m = text.match(/\\d+/);
                        return m ? parseInt(m[0]) : null;
                    }''')

                    api_total = filter_api_item.get("totalRecord") if filter_api_item else None
                    api_products = filter_api_item.get("products", []) if filter_api_item else []
                    api_status = filter_api_item.get("status") if filter_api_item else None

                    # Verification logic
                    passed = True
                    defect_msg = ""
                    missing_products = []

                    try:
                        api_total_int = int(api_total) if api_total is not None else None
                    except Exception:
                        api_total_int = None

                    if api_status is None or api_total_int is None:
                        passed = False
                        defect_msg = "API 응답 없음 또는 네트워크 타임아웃 발생"
                    elif api_status != 200:
                        passed = False
                        defect_msg = f"API HTTP 오류 상태 코드 반환: {api_status}"
                    elif new_ui_count is not None and api_total_int != new_ui_count:
                        passed = False
                        defect_msg = f"수량 불일치 (API: {api_total_int}개 vs UI 표시: {new_ui_count}개)"
                    elif api_total_int > 0 and len(api_products) == 0:
                        passed = False
                        defect_msg = f"데이터 누락 (API totalRecord={api_total_int}이나 실제 productList 비어있음)"
                    elif api_total_int == 0 and initial_api_total and int(initial_api_total) > 0:
                        # Dead Filter vs Category Scope Evaluation
                        all_filter_products = []
                        if self.audit_spec and catalog_specs:
                            missing_products, unexpected_products = audit_spec_bidirectional(
                                filter_name, cat_title, catalog_specs, all_filter_products,
                                filter_info=opt.get("filterInfo"),
                                an_la=opt.get("anLa")
                            )
                        if missing_products:
                            passed = False
                            missing_names = [f"{m['name']}" for m in missing_products]
                            defect_msg = f"스펙 부합 제품 누락(False Negative): 카탈로그 내 해당 스펙 모델 총 {len(missing_products)}개 존재하나 필터 적용 시 0건 반환됨 (누락 모델: {', '.join(missing_names[:2])}{' 등' if len(missing_names)>2 else ''}) [결과 0건 반환 결함]"
                        else:
                            # Sub-category scoped page check: If the page is scoped (e.g. neo-qled-tvs, tablets, etc.)
                            # and 0 products in the catalog have this specification (e.g. 32" on Neo QLED), 0 results is NORMAL!
                            is_scoped_page = any(slug in url.lower() for slug in [
                                "neo-qled", "qled-tv", "oled-tv", "the-frame", "crystal-uhd",
                                "curved", "smart-monitor", "gaming-monitor", "watch", "tablet"
                            ]) or ("all-" not in url.lower().split('/')[-2] if len(url.strip('/').split('/')) > 0 else False)

                            if is_scoped_page:
                                passed = True
                                defect_msg = f"카테고리 범위({category_name or '특정 라인업'}) 내 대상 스펙 부합 제품 부재로 인한 0건 반환 (정상)"
                            else:
                                passed = False
                                defect_msg = f"필터 적용 시 결과 0건 반환 결함 (초기 {initial_api_total}개 제품 중 매칭 0건 / Dead Filter)"
                    else:
                        # Ground-Truth Specification Audit (False Negative Check)
                        if self.audit_spec and catalog_specs:
                            # If totalRecord > len(api_products), fetch full filter product list (num=100) to account for pagination
                            all_filter_products = list(api_products)
                            if filter_api_item and api_total_int and api_total_int > len(api_products):
                                full_f_url = re.sub(r'num=\d+', 'num=100', filter_api_item['url'])
                                full_f_url = re.sub(r'start=\d+', 'start=1' if 'global' in full_f_url else 'start=0', full_f_url)
                                try:
                                    f_data = await page.evaluate(f"fetch('{full_f_url}').then(r => r.json())")
                                    all_filter_products = f_data.get("response", {}).get("resultData", {}).get("productList", []) or all_filter_products
                                except Exception:
                                    try:
                                        f_req = urllib.request.Request(full_f_url, headers={"User-Agent": "Mozilla/5.0", "Referer": url})
                                        with urllib.request.urlopen(f_req, timeout=5) as f_resp:
                                            f_data = json.loads(f_resp.read().decode('utf-8'))
                                            all_filter_products = f_data.get("response", {}).get("resultData", {}).get("productList", []) or all_filter_products
                                    except Exception:
                                        pass

                                # Also expand UI View More to ensure all product cards are rendered in DOM
                                try:
                                    await page.evaluate('''() => {
                                        const vm = document.querySelector('.pd21-product-finder__view-more, .pd21-load-more__cta, [class*="view-more"], [data-omni*="view more"]');
                                        if (vm && vm.offsetHeight > 0) vm.click();
                                    }''')
                                    await asyncio.sleep(0.8)
                                except Exception:
                                    pass

                            missing_products, unexpected_products = audit_spec_bidirectional(
                                filter_name, cat_title, catalog_specs, all_filter_products,
                                filter_info=opt.get("filterInfo"),
                                an_la=opt.get("anLa")
                            )
                            if missing_products or unexpected_products:
                                passed = False
                                defect_parts = []
                                if missing_products:
                                    missing_names = [f"{m['name']}" for m in missing_products]
                                    defect_parts.append(f"스펙 부합 제품 누락(False Negative): 총 {len(missing_products)}개 모델 누락됨 (예: {', '.join(missing_names[:2])}{' 등' if len(missing_names)>2 else ''})")
                                if unexpected_products:
                                    unexp_names = [f"{u['name']}" for u in unexpected_products]
                                    defect_parts.append(f"부적격 제품 오노출(False Positive): 총 {len(unexpected_products)}개 모델 오노출됨 (예: {', '.join(unexp_names[:2])}{' 등' if len(unexp_names)>2 else ''})")
                                defect_msg = " | ".join(defect_parts)

                    status_str = "PASS" if passed else "FAIL"
                    if passed:
                        result_summary["passed_filters"] += 1
                        print(f"       [{status_str}] API: {api_total_int} | UI: {new_ui_count} (일치)")
                    else:
                        result_summary["failed_filters"] += 1
                        print(f"       [{status_str}] {defect_msg}")

                    result_summary["filter_details"].append({
                        "category": cat_title,
                        "filter": filter_name,
                        "status": status_str,
                        "api_total": api_total_int,
                        "ui_count": new_ui_count,
                        "defect": defect_msg if defect_msg else "정상 일치",
                        "missing_products": missing_products,
                        "unexpected_products": unexpected_products
                    })

                    # Uncheck filter to restore state
                    await page.evaluate(f"document.getElementById('{opt_id}').click()")
                    await asyncio.sleep(1.5)

                # Close dropdown
                if btn_id:
                    try:
                        await page.evaluate(f"document.getElementById('{btn_id}').click()")
                        await asyncio.sleep(0.4)
                    except Exception:
                        pass

                tested_category_count += 1

            # 5. Check if restored to initial state
            restored_ui_count = await page.evaluate('''() => {
                let el = document.querySelector('.pd21-top__result-count, .pd21-filter__mo-header-result-count, [class*="result-count"], .filter__result-count');
                if (!el) return null;
                let text = el.innerText.replace(/,/g, '');
                let m = text.match(/\\d+/);
                return m ? parseInt(m[0]) : null;
            }''')

            if initial_ui_count is not None and restored_ui_count is not None:
                if initial_ui_count != restored_ui_count:
                    result_summary["filter_details"].append({
                        "category": "State Reset Check",
                        "filter": "Filter Reset State",
                        "status": "FAIL",
                        "api_total": initial_ui_count,
                        "ui_count": restored_ui_count,
                        "defect": f"필터 해제 후 초기 수량 복원 실패 (초기: {initial_ui_count}개 -> 해제 후: {restored_ui_count}개 - 스티키 필터 오류)",
                        "missing_products": []
                    })
                    result_summary["failed_filters"] += 1

            if result_summary["failed_filters"] > 0:
                result_summary["status"] = "FAIL"

        except Exception as e:
            result_summary["status"] = "ERROR"
            result_summary["error_message"] = str(e)
            print(f"  [ERROR] Filter validation error for {url}: {e}")

        finally:
            await page.close()
            if should_close_context:
                await context.close()
                await browser.close()
                await playwright_instance.stop()

        print(f"[DONE] Completed {url} -> Status: {result_summary['status']} (Tested: {result_summary['total_filters_tested']}, Pass: {result_summary['passed_filters']}, Fail: {result_summary['failed_filters']})")
        return result_summary
