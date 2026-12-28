# -*- coding: utf-8 -*-
"""
Samsung Dotcom Unified QA Engine (unified_validator.py)
Combines:
- Stage 1: Fast UI / CTA / Broken Link / Media / Duplicated Content Validation (from validator.py)
- Stage 2: Deep PF Filter & Official Catalog Specification Audit (from filter_validator.py)
- Stage 3: Verification Guide (Category Definition ver.3.3) Classification, False-Positive Filtering & Jira Formatting
"""

import re
import asyncio
from datetime import datetime
from urllib.parse import urlparse
from typing import Dict, Any, List, Optional

from validator import SamsungValidator
from filter_validator import SamsungFilterValidator
from page_type_auditor import is_all_pf_redirect_url
from guide_rules import (
    GUIDE_CATEGORIES,
    SEVERITY_ORDER,
    infer_gbm_from_url,
    is_excluded_by_guide,
    format_jira_ticket
)


def extract_country_from_url(url: str) -> str:
    """Extract Samsung siteCode / country code from URL path."""
    try:
        parsed = urlparse(url)
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if parts:
            return parts[0].upper()
    except Exception:
        pass
    return "GLOBAL"


def extract_category_from_url(url: str) -> str:
    """Extract category path from URL."""
    try:
        parsed = urlparse(url)
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) >= 3:
            return f"{parts[1]}/{parts[2]}"
        elif len(parts) == 2:
            return parts[1]
    except Exception:
        pass
    return "General"


def is_likely_pf_url(url: str, detected_page_type: str = "") -> bool:
    """Determine if a URL is a Product Finder (PF) page."""
    if detected_page_type and detected_page_type.upper() == "PF":
        return True
    u_low = url.lower().split("?")[0].rstrip("/")
    if "/all-" in u_low or "allpf" in u_low:
        return True
    # Exclude explicit PDP (/buy/ or SKU-like ending such as ls27cg510euxen, sm-s928b, qe65qn90)
    last_slug = u_low.split("/")[-1] if "/" in u_low else ""
    if last_slug in ["buy", "spec", "support", "reviews"]:
        return False
    if re.search(r'-[a-z]{2}\d{2}[a-z0-9]{5,}$', last_slug):
        # Product SKU at the end of URL -> PDP (PD)
        return False
    return False


class SamsungUnifiedValidator:
    def __init__(
        self,
        mode: str = "auto",           # 'auto', 'fast', 'filter', 'cart_only'
        headless: bool = True,
        is_mobile: bool = False,
        no_image: bool = False,
        image_only: bool = False,
        cart_only: bool = False,
        no_cart: bool = False,
        scenario: str = "ALL",
        filters_per_category: int = 0, # 0 = all options
        max_categories: Optional[int] = None,
        audit_spec: bool = True
    ):
        import os as _os
        self.scenario = (scenario or "ALL").upper()
        if self.scenario == "QA-CART-ONLY" or mode.lower() == "cart_only":
            cart_only = True
        elif self.scenario in ("QA-VISUAL-BLANK", "QA-VISUAL-OVERLAP"):
            image_only = True
            mode = "fast"
        elif self.scenario == "QA-LINK-CTA":
            no_image = True
            mode = "fast"
        elif self.scenario == "QA-PFS-FILTER":
            mode = "filter"
        elif self.scenario in ("QA-PD-ALL", "QA-OFFER-PROMO"):
            mode = "fast"
        self.cart_only = bool(cart_only)
        self.no_cart = bool(no_cart) and not self.cart_only
        _os.environ["SSQ_NO_CART"] = "1" if self.no_cart else "0"
        self.mode = "cart_only" if self.cart_only else mode.lower()
        self.image_only = image_only
        self.headless = headless
        self.is_mobile = is_mobile
        self.no_image = no_image
        self.filters_per_category = filters_per_category
        self.max_categories = max_categories
        self.audit_spec = audit_spec

        self.fast_validator = SamsungValidator(
            headless=headless,
            is_mobile=is_mobile,
            no_image=no_image,
            image_only=image_only
        )
        self.filter_validator = SamsungFilterValidator(
            headless=headless,
            is_mobile=is_mobile,
            filters_per_category=filters_per_category,
            max_categories=max_categories,
            audit_spec=audit_spec
        )

    async def validate_target(
        self,
        url: str,
        country_code: Optional[str] = None,
        category_name: Optional[str] = None
    ) -> Dict[str, Any]:
        country = (country_code if country_code and country_code != "DIRECT" else extract_country_from_url(url))
        category = (category_name if category_name and category_name != "Direct URL" else extract_category_from_url(url))
        gbm = infer_gbm_from_url(url)

        unified_res = {
            "url": url,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "country_code": country,
            "category": category,
            "gbm": gbm,
            "qa_page_type": "PF" if self.mode == "filter" else "ETC",
            "mode_executed": self.mode,
            "ran_fast_qa": False,
            "ran_filter_qa": False,
            "fast_result": None,
            "filter_result": None,
            "guide_defects": [],
            "severity_counts": {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
        }

        # STAGE 0 (FAST PATH): Dedicated Cart-Only Verification (~10-15s per URL)
        if getattr(self, "cart_only", False):
            print(f"\n[CART-ONLY QA] 장바구니 담기 및 카트 가격 단독 검증 시작 -> {url}")
            from playwright.async_api import async_playwright
            from page_type_auditor import PageTypeAuditor
            auditor = PageTypeAuditor(is_mobile=self.is_mobile)
            vp = {"width": 440, "height": 956} if self.is_mobile else {"width": 1920, "height": 1080}
            ua = (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
                if self.is_mobile
                else "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
            async with async_playwright() as pw:
                browser = await pw.chromium.launch(headless=self.headless)
                try:
                    ctx = await browser.new_context(viewport=vp, user_agent=ua, ignore_https_errors=True)
                    blank_page = await ctx.new_page()
                    c_issues, c_steps = await auditor._audit_first_screen_add_to_cart(blank_page, ctx, url)
                    await ctx.close()
                finally:
                    await browser.close()

            step_summary = c_steps[0].get("detail", "") if c_steps else "확인 완료"
            print(f"[CART-ONLY DONE] {step_summary} (결함: {len(c_issues)}건)")
            fast_res = {
                "url": url,
                "country_code": country,
                "qa_page_type": "PD",
                "ctas": [],
                "anchors": [],
                "videos": [],
                "images": [],
                "carousels": [],
                "duplicate_products": [],
                "page_type_findings": c_issues,
                "page_type_steps": c_steps,
                "summary": {"cta_failed": len(c_issues)},
            }
            unified_res["fast_result"] = fast_res
            unified_res["ran_fast_qa"] = True
            unified_res["qa_page_type"] = "PD"
            unified_res["page_type_steps"] = c_steps

        # STAGE 1: Fast UI / CTA / Broken Link / Media / Duplicated Content QA
        elif self.mode in ["auto", "fast"]:
            print(f"\n[STAGE 1: UI/CTA/Link QA] Starting on {url}...")
            fast_res = await self.fast_validator.validate_page(url)
            if not fast_res.get("country_code") or fast_res.get("country_code") == "N/A":
                fast_res["country_code"] = country
            if getattr(self, "scenario", "ALL") == "QA-VISUAL-BLANK":
                fast_res["images"] = [
                    img for img in fast_res.get("images", [])
                    if img.get("status") == "성공" or ("겹침" not in (img.get("issue_summary") or img.get("message") or "") and "overlap" not in (img.get("issue_summary") or img.get("message") or "").lower())
                ]
                fast_res["duplicate_products"] = []
                fast_res["carousels"] = []
            elif getattr(self, "scenario", "ALL") == "QA-VISUAL-OVERLAP":
                fast_res["images"] = [
                    img for img in fast_res.get("images", [])
                    if img.get("status") != "성공" and ("겹침" in (img.get("issue_summary") or img.get("message") or "") or "overlap" in (img.get("issue_summary") or img.get("message") or "").lower() or "잘림" in (img.get("issue_summary") or img.get("message") or "") or "가독성" in (img.get("issue_summary") or img.get("message") or ""))
                ]
                fast_res["videos"] = []
                fast_res["duplicate_products"] = []
                fast_res["carousels"] = []
            elif getattr(self, "scenario", "ALL") == "QA-LINK-CTA":
                fast_res["images"] = []
                fast_res["videos"] = []
                fast_res["duplicate_products"] = []
                fast_res["carousels"] = []
            unified_res["fast_result"] = fast_res
            unified_res["ran_fast_qa"] = True
            detected_pt = fast_res.get("qa_page_type", "ETC")
            unified_res["qa_page_type"] = detected_pt
            unified_res["page_type_steps"] = fast_res.get("page_type_steps", [])
            unified_res["skipped_by_ruleset"] = bool(fast_res.get("skipped_by_ruleset", False))
            unified_res["skip_reason"] = fast_res.get("skip_reason", "")
            if unified_res["skipped_by_ruleset"]:
                print(f"[STAGE 1 SKIPPED] {unified_res['skip_reason']}")
                return unified_res
            print(f"[STAGE 1 DONE] Detected Page Type: {detected_pt} | CTAs Failed: {fast_res['summary'].get('cta_failed', 0)} | Duplicates: {len(fast_res.get('duplicate_products', []))}")

        # STAGE 2: Deep PF Filter & Official Catalog Specification Audit
        should_run_filter = False
        if self.mode == "filter":
            should_run_filter = True
        elif self.mode == "auto":
            if is_likely_pf_url(url, unified_res["qa_page_type"]):
                should_run_filter = True

        if should_run_filter:
            print(f"\n[STAGE 2: Deep PF Filter & Spec QA] Starting on {url}...")
            filter_res = await self.filter_validator.validate_url(
                url=url,
                country_code=country,
                category_name=category
            )
            # Only mark ran_filter_qa if filter categories were actually discovered on the page
            if filter_res.get("total_filters_tested", 0) > 0 or filter_res.get("filter_details"):
                unified_res["filter_result"] = filter_res
                unified_res["ran_filter_qa"] = True
                unified_res["qa_page_type"] = "PF"
            elif self.mode == "filter":
                unified_res["filter_result"] = filter_res
                unified_res["ran_filter_qa"] = True

        # STAGE 3: Apply Verification Guide (Category Definition ver.3.3) Rules & Jira Ticket Generation
        guide_defects = self._compile_guide_defects(unified_res)
        unified_res["guide_defects"] = guide_defects
        unified_res["defects"] = guide_defects
        for d in guide_defects:
            sev = d.get("severity", "Medium")
            if sev in unified_res["severity_counts"]:
                unified_res["severity_counts"][sev] += 1

        return unified_res

    def _compile_guide_defects(self, unified_res: Dict[str, Any]) -> List[Dict[str, Any]]:
        defects = []
        url = unified_res["url"]
        country = unified_res["country_code"]
        pt = unified_res["qa_page_type"]

        fast_res = unified_res.get("fast_result")
        if fast_res:
            # 1. Broken Links & CTA Errors
            for cta in fast_res.get("ctas", []):
                if cta.get("status") == "실패":
                    msg = cta.get("message", "")
                    raw_text = re.sub(r"\s+", " ", (cta.get("text") or "CTA")).strip() or "Unnamed CTA"
                    short_label = (raw_text[:65] + "...") if len(raw_text) > 65 else raw_text
                    start_url = cta.get("start_url") or cta.get("href") or ""
                    final_url = cta.get("final_url") or ""
                    area = cta.get("area", "Body")
                    ctx = cta.get("context", "")
                    pid = cta.get("parentId", "")
                    comp = cta.get("component", "")
                    rect = cta.get("rect", {"x": 0, "y": 0, "w": 0, "h": 0})

                    if is_excluded_by_guide("BROKEN_LINK", msg, url):
                        continue

                    # Official PD/MKTPD/PCD Rule: If product is unlisted and redirects cleanly to 'all PF', NOT an error!
                    is_404_err = ("404" in msg or "연결 실패" in msg or "찾을 수 없" in msg or "Not Found" in msg)
                    if not is_404_err and pt in ("PD", "MKTPD", "PCD") and is_all_pf_redirect_url(final_url):
                        continue

                    loc_desc_en = f" in section '{ctx}'" if ctx else (f" (#{pid})" if pid else f" in {area}")
                    if "404" in msg or "연결 실패" in msg or "찾을 수 없" in msg or "Not Found" in msg:
                        cat_key = "BROKEN_LINK"
                        en_sum = f"Broken Link (404/Error) on '{short_label[:35]}'{loc_desc_en}"
                    elif "클릭" in msg or "작동" in msg or "누락" in msg or "비어있" in msg or not start_url or "없음" in start_url or start_url.startswith("javascript"):
                        cat_key = "CTA_ACTION"
                        en_sum = f"CTA does not work properly ('{short_label[:35]}'){loc_desc_en}"
                    else:
                        cat_key = "CTA_LANDING"
                        en_sum = f"CTA landing issue on '{short_label[:35]}'{loc_desc_en}"

                    if "GNB" in area.upper():
                        cat_key = "GNB"
                    elif "푸터" in area or "FOOTER" in area.upper():
                        cat_key = "FOOTER"

                    step_loc = f"Scroll to '{ctx}'" if ctx else f"Locate the '{area}' area"
                    if pid:
                        step_loc += f" (Section ID: #{pid})"

                    jira = format_jira_ticket(
                        country_code=country,
                        page_type=pt,
                        url=url,
                        category_key=cat_key,
                        summary_en=en_sum,
                        detail_kr=f"[{area}] '{short_label}' -> {msg}" + (f" (섹션: {ctx})" if ctx else ""),
                        steps_override=[
                            f"1. Go to {url}",
                            f"2. {step_loc} and check the CTA '{short_label[:45]}'",
                        ],
                    )
                    defects.append({
                        "source": "UI / Link QA",
                        "area": area,
                        "target": short_label,
                        "full_target": raw_text if len(raw_text) > 65 else "",
                        "detail_kr": msg,
                        "location_info": {
                            "context": ctx,
                            "parentId": pid,
                            "component": comp,
                            "rect": rect,
                            "start_url": start_url,
                            "final_url": final_url,
                            "isCarouselCta": cta.get("isCarouselCta", False),
                            "textPrefix": cta.get("textPrefix", ""), 
                            "area": area,
                        },
                        **jira,
                        "extra_items": []
                    })


            # 6. Price Discrepancy Errors (Buy page price > Advertised price)
            for pe in fast_res.get("price_errors", []):
                prod_name = pe.get("product", "Product")
                adv_str = pe.get("advertised_price", "")
                buy_str = pe.get("actual_price", "")
                diff = pe.get("diff", 0.0)
                sec = pe.get("context", "Showcase")
                buy_url = pe.get("href", "")
                rect = pe.get("rect", {"x": 0, "y": 0, "w": 0, "h": 0})

                jira = format_jira_ticket(
                    country_code=country,
                    page_type=pt,
                    url=url,
                    category_key="PRICE",
                    summary_en=f"Price Discrepancy: '{prod_name[:35]}' advertised at {adv_str} but buy page is {buy_str}",
                    detail_kr=f"페이지 내 표기 가격({adv_str})보다 실제 구매 페이지 가격({buy_str})이 더 높음 (+{diff:.2f})",
                    steps_override=[
                        f"1. Go to {url}",
                        f"2. Locate the product '{prod_name}' with advertised price '{adv_str}'" + (f" in section '{sec}'" if sec else ""),
                        f"3. Click through to the product purchase page ({buy_url})",
                        f"4. Check the purchase price next to 'Add to cart'"
                    ]
                )
                defects.append({
                    "source": "UI / Price QA",
                    "area": "메인 본문",
                    "target": f"{prod_name} ({adv_str} ➔ {buy_str})",
                    "full_target": f"{prod_name} [Advertised: {adv_str} -> Buy: {buy_str}]",
                    "detail_kr": f"페이지 내 표기 가격({adv_str})보다 실제 구매 페이지 가격({buy_str})이 더 높음 (차액: +${diff:.2f})",
                    "location_info": {
                        "context": sec,
                        "parentId": pe.get("parentId", ""),
                        "component": pe.get("component", "product-card"),
                        "rect": rect,
                        "start_url": url,
                        "final_url": buy_url,
                        "isCarouselCta": False
                    },
                    **jira,
                    "extra_items": []
                })

            # 7. PF Filter Range Consistency Errors (Spec-range CTA missing matching PF filter option)
            for pfr in fast_res.get("pf_filter_range_issues", []):
                rng_label = pfr.get("range_label") or pfr.get("context") or "Spec Range"
                cta_lbl = pfr.get("cta_text") or "Shop now"
                grp_name = pfr.get("filter_group") or "Filter"
                missing_opts = pfr.get("missing_options", [])
                checked_opts = pfr.get("checked_options", [])
                wrong_opts = pfr.get("wrong_checked_options", [])
                start_url = pfr.get("start_url", "")
                final_url = pfr.get("final_url", "")

                missing_str = ", ".join(missing_opts) if missing_opts else "None"
                checked_str = ", ".join(checked_opts) if checked_opts else "None"
                if missing_opts and wrong_opts:
                    en_sum = f"PF filter mismatch on '{rng_label}' CTA (missing: {missing_str}; out-of-range checked: {', '.join(wrong_opts)})"
                    detail_kr = f"'{rng_label}' 범위 CTA('{cta_lbl}') 랜딩 PF '{grp_name}' 필터에서 누락된 옵션 [{missing_str}] 및 범위 외 선택 [{', '.join(wrong_opts)}] 감지 (현재 선택: {checked_str})"
                elif missing_opts:
                    en_sum = f"Missing PF filter option(s) ({missing_str}) for '{rng_label}' CTA"
                    detail_kr = f"'{rng_label}' 범위 CTA('{cta_lbl}') 랜딩 후 '{grp_name}' 필터에서 범위에 포함되는 옵션 [{missing_str}]이 체크되지 않고 누락됨 (현재 적용된 필터: {checked_str})"
                else:
                    en_sum = f"Out-of-range PF filter option(s) ({', '.join(wrong_opts)}) checked for '{rng_label}' CTA"
                    detail_kr = f"'{rng_label}' 범위 CTA('{cta_lbl}') 랜딩 후 '{grp_name}' 필터에 범위를 벗어난 옵션 [{', '.join(wrong_opts)}]이 잘못 적용됨"

                jira = format_jira_ticket(
                    country_code=country,
                    page_type=pt,
                    url=url,
                    category_key="FILTER_FUNCTION",
                    summary_en=en_sum,
                    detail_kr=detail_kr,
                    extra_items=(
                        [f"Filter Group: {grp_name}", f"Checked Options: {checked_str}"]
                        + ([f"Missing In-Range Options: {missing_str}"] if missing_opts else [])
                        + ([f"Out-of-Range Checked: {', '.join(wrong_opts)}"] if wrong_opts else [])
                        + [f"PF Landing URL: {final_url}"]
                    ),
                    steps_override=[
                        f"1. Go to {url}",
                        f"2. Locate the '{rng_label}' card/section and click CTA '{cta_lbl}' ({start_url})",
                        f"3. On the landed PF page ({final_url}), open the '{grp_name}' filter",
                        f"4. Verify checked options ({checked_str}) vs expected range '{rng_label}' -> missing: {missing_str}"
                    ],
                )
                defects.append({
                    "source": "UI / PF Filter QA",
                    "area": pfr.get("area", "메인 본문"),
                    "target": f"{rng_label} -> {cta_lbl} (누락: {missing_str})" if missing_opts else f"{rng_label} -> {cta_lbl}",
                    "full_target": f"{pfr.get('card_text', rng_label)} | Filter: {grp_name} | Checked: {checked_str} | Missing: {missing_str}",
                    "detail_kr": detail_kr,
                    "location_info": {
                        "context": pfr.get("context", rng_label),
                        "parentId": pfr.get("parentId", ""),
                        "component": pfr.get("component", ""),
                        "rect": pfr.get("rect", {"x": 0, "y": 0, "w": 0, "h": 0}),
                        "start_url": start_url,
                        "final_url": final_url,
                        "isCarouselCta": False,
                        "area": pfr.get("area", "메인 본문"),
                    },
                    **jira,
                    "extra_items": []
                })

            # 2. Anchor Errors
            for anc in fast_res.get("anchors", []):
                if anc.get("status") == "실패":
                    raw_text = re.sub(r"\s+", " ", (anc.get("text") or "Anchor")).strip()
                    short_label = (raw_text[:65] + "...") if len(raw_text) > 65 else raw_text
                    msg = anc.get("message", "앵커 이동 실패")
                    jira = format_jira_ticket(
                        country_code=country,
                        page_type=pt,
                        url=url,
                        category_key="ANCHOR",
                        summary_en=f"Anchor navigation does not move to target area ('{short_label[:35]}')",
                        detail_kr=f"앵커 '{short_label}' ({anc.get('href', '')}): {msg}"
                    )
                    defects.append({
                        "source": "UI / Anchor QA",
                        "area": anc.get("area", "Anchor"),
                        "target": short_label,
                        "full_target": raw_text if len(raw_text) > 65 else "",
                        "detail_kr": msg,
                        "location_info": {
                            "context": anc.get("context", ""),
                            "component": anc.get("component", ""),
                            "parentId": anc.get("parentId", ""),
                            "rect": anc.get("rect", {"x": 0, "y": 0, "w": 0, "h": 0}),
                            "start_url": anc.get("href", ""),
                            "final_url": anc.get("href", ""),
                        },
                        **jira,
                        "extra_items": []
                    })

            # 3. Video Errors
            for vid in fast_res.get("videos", []):
                if vid.get("status") == "실패":
                    v_src = vid.get("src", "")
                    if "bazaarvoice" in v_src.lower() or "review" in v_src.lower():
                        continue
                    msg = vid.get("message", "비디오 재생 오류")
                    v_src = vid.get("src", "Video")
                    ctx = vid.get("context", "")
                    sec = vid.get("section", "")
                    area_name = vid.get("area", "")
                    if "썸네일" in msg and ctx and ctx not in ("비디오 썸네일", "동영상 컴포넌트"):
                        best_title = ctx
                    else:
                        best_title = sec if (sec and sec not in ("팝업 비디오", "동영상 컴포넌트", "비디오 썸네일")) else ctx
                    if (not best_title or best_title in ("Video Player", "비디오 컴포넌트", "동영상 컴포넌트")) and area_name and ("섹션:" in area_name or "Section:" in area_name):
                        clean_area = re.sub(r'^(섹션|Section|Area)\s*:\s*', '', area_name, flags=re.I).rstrip('.').strip().split('...')[0].strip()
                        if '.' in clean_area and len(clean_area.split('.')[0]) >= 10:
                            clean_area = clean_area.split('.')[0].strip()
                        if clean_area:
                            best_title = clean_area
                    if vid.get("is_parallax"):
                        sec_name = best_title or "watch-thinnest"
                        summary_en = f"Parallax video does not progress upon scrolling in section '{sec_name}'"
                        detail_kr = msg
                        jira = format_jira_ticket(
                            country_code=country,
                            page_type=pt,
                            url=url,
                            category_key="VIDEO",
                            summary_en=summary_en,
                            detail_kr=detail_kr,
                            steps_override=[
                                f"1. Go to {url}",
                                f"2. Scroll down to '{sec_name}' section",
                                f"3. Verify if parallax video progresses and transitions smoothly as user scrolls"
                            ]
                        )
                    else:
                        if "썸네일" in msg and best_title:
                            sum_en = f"Popup video thumbnail fails to load ('{best_title[:35]}')"
                        elif "썸네일" in msg:
                            sum_en = "Popup video thumbnail fails to load"
                        else:
                            sum_en = "Video content cannot play or fails to load"
                        jira = format_jira_ticket(
                            country_code=country,
                            page_type=pt,
                            url=url,
                            category_key="VIDEO",
                            summary_en=sum_en,
                            detail_kr=msg if "썸네일" in msg else f"비디오 재생 오류: {msg} ({v_src[:60]})"
                        )
                    defects.append({
                        "source": "UI / Media QA",
                        "area": vid.get("area", "Video"),
                        "target": best_title or "Video Player",
                        "detail_kr": msg,
                        "location_info": {
                            "context": best_title or ctx,
                            "component": sec or best_title,
                            "start_url": v_src,
                            "evidence_img": vid.get("evidence_img", ""),
                        },
                        **jira,
                        "extra_items": []
                    })

            # 4. Carousel Errors
            for car in fast_res.get("carousels", []):
                if car.get("status") == "실패":
                    msg = car.get("message", "캐러셀 동작 오류")
                    if is_excluded_by_guide("CAROUSEL", msg, url):
                        continue
                    heading = car.get("heading") or car.get("name") or "Carousel"
                    short_h = (heading[:65] + "...") if len(heading) > 65 else heading
                    jira = format_jira_ticket(
                        country_code=country,
                        page_type=pt,
                        url=url,
                        category_key="CAROUSEL",
                        summary_en=f"Carousel function or UI error in '{short_h[:35]}'",
                        detail_kr=msg
                    )
                    defects.append({
                        "source": "UI / Carousel QA",
                        "area": car.get("section") or car.get("area") or "Carousel",
                        "target": short_h,
                        "detail_kr": msg,
                        "location_info": {
                            "context": heading,
                            "component": car.get("section", ""),
                        },
                        **jira,
                        "extra_items": []
                    })

            # 5. Image / Text Overlap / Text Cutoff Errors
            for img in fast_res.get("images", []):
                if img.get("status") != "성공":
                    img_src_low = (img.get("src") or "").lower()
                    if "bazaarvoice" in img_src_low or "review" in img_src_low:
                        continue
                    msg = img.get("issue_summary") or img.get("message") or "이미지/텍스트 렌더링 결함"
                    is_overlap = "겹침" in msg or "overlap" in msg.lower()
                    # Official PD Rule: Severe overlap is an error, mild contrast/legibility alone passes on PD
                    if pt == "PD" and ("가독성" in msg or "명암" in msg or "contrast" in msg.lower()) and not is_overlap and "잘림" not in msg:
                        continue
                    if not is_overlap and is_excluded_by_guide("TEXT", msg, url):
                        continue
                    alt_txt = re.sub(r"\s+", " ", (img.get("alt") or "Image")).strip()
                    sec_txt = re.sub(r"\s+", " ", (img.get("section") or "")).strip()
                    if alt_txt in ("Collapsed UI Component", "Alt 없음", "Image") and sec_txt and sec_txt not in ("CSS BG Section", "Main Body Component"):
                        alt_txt = f"동영상 영역 ({sec_txt})" if ("동영상" in msg or "video" in (img.get("src") or "").lower()) else f"미디어 영역 ({sec_txt})"
                    short_alt = (alt_txt[:65] + "...") if len(alt_txt) > 65 else alt_txt
                    target_display = short_alt
                    full_target_display = alt_txt if len(alt_txt) > 65 else ""
                    loc_context = sec_txt if sec_txt not in ("CSS BG Section", "Main Body Component") else ""
                    loc_rect = {
                        "x": img.get("ix", 0),
                        "y": img.get("iy", 0),
                        "w": img.get("iw", 0),
                        "h": img.get("ih", 0),
                    }

                    if "겹침" in msg or "overlap" in msg.lower():
                        cat_key = "OVERLAP"
                        overlap_txt = img.get("overlap_text") or ""
                        if not overlap_txt:
                            m_txt = re.search(r'\[텍스트:\s*"([^"]+)"\]', msg)
                            if m_txt:
                                overlap_txt = m_txt.group(1)
                        if overlap_txt:
                            target_display = (overlap_txt[:65] + "...") if len(overlap_txt) > 65 else overlap_txt
                            full_target_display = img.get("overlap_full_text") or overlap_txt
                            sec_heading = img.get("overlap_section") or loc_context
                            if "Double Gradient" in msg or "background-clip" in msg:
                                en_sum = f"Double text rendering collision: '{target_display[:28]}' in '{sec_heading[:18]}'" if sec_heading else f"Double text rendering collision on '{target_display[:35]}'"
                            elif "(Obscured)" in msg:
                                en_sum = f"Text obscured by UI component toggle on '{target_display[:35]}'"
                            elif sec_heading:
                                en_sum = f"Text/Image overlap: '{target_display[:28]}' in '{sec_heading[:18]}'"
                            else:
                                en_sum = f"Text/Image overlap: Text '{target_display[:35]}' covers product image"
                        else:
                            en_sum = f"Text/Image overlap detected on '{short_alt[:35]}'"
                        
                        if img.get("overlap_section"):
                            loc_context = img.get("overlap_section")
                        if img.get("overlap_rect"):
                            loc_rect = img.get("overlap_rect")
                        elif img.get("ix") or img.get("iy") or img.get("iw") or img.get("ih"):
                            loc_rect = {
                                "x": img.get("ix", 0),
                                "y": img.get("iy", 0),
                                "w": img.get("iw", 0),
                                "h": img.get("ih", 0),
                            }
                    elif "잘림" in msg or "cut" in msg.lower():
                        cat_key = "TEXT"
                        en_sum = f"Text cutoff or legibility issue on '{short_alt[:35]}'"
                    elif "동영상" in msg or "비디오" in msg or "video" in msg.lower() or "동영상" in alt_txt or "video" in (img.get("src") or "").lower():
                        cat_key = "VIDEO"
                        en_sum = f"Abnormally tiny video display size / layout collapsed on '{short_alt[:35]}'"
                    elif "축소" in msg or "작게" in msg or "collapsed" in msg.lower():
                        cat_key = "IMAGE"
                        en_sum = f"Abnormally tiny media display size / layout collapsed on '{short_alt[:35]}'"
                    else:
                        cat_key = "IMAGE"
                        if loc_context and short_alt and short_alt not in ("Alt 없음", "Image"):
                            clean_sec = loc_context.split(" > ")[0][:20].strip()
                            en_sum = f"Broken or unexposed image on '{short_alt[:32]}' in '{clean_sec}'"
                        elif short_alt and short_alt not in ("Alt 없음", "Image"):
                            en_sum = f"Broken or unexposed image on '{short_alt[:35]}'"
                        elif loc_context:
                            clean_sec = loc_context.split(" > ")[0][:25].strip()
                            en_sum = f"Broken or unexposed image in section '{clean_sec}'"
                        else:
                            en_sum = f"Broken or unexposed image ('{short_alt[:35]}')"

                    jira = format_jira_ticket(
                        country_code=country,
                        page_type=pt,
                        url=url,
                        category_key=cat_key,
                        summary_en=en_sum,
                        detail_kr=msg
                    )
                    defects.append({
                        "source": "UI / Visual QA",
                        "area": img.get("area", "Content"),
                        "target": target_display,
                        "full_target": full_target_display,
                        "detail_kr": msg,
                        "location_info": {
                            "context": loc_context,
                            "component": img.get("className", "") or ("feature-benefit-full-bleed" if is_overlap else ""),
                            "start_url": img.get("src", ""),
                            "evidence_img": img.get("evidence_img", ""),
                            "rect": loc_rect,
                        },
                        **jira,
                        "extra_items": []
                    })

            # 6. Duplicated Content / Sections / Products (Category 29: 컨텐츠 Duplicated)
            for dup in fast_res.get("duplicate_products", []):
                prod_title = re.sub(r"\s+", " ", (dup.get("product") or "Content")).strip()
                short_prod = (prod_title[:65] + "...") if len(prod_title) > 65 else prod_title
                err_type = dup.get("error_type", "동일 컨텐츠 중복 노출")
                full_dup_text = f"{prod_title} {err_type}".lower()
                if any(kw in full_dup_text for kw in ['image simulée', 'images simulées', 'simulated image', 'screen images simulated', 'active noise canceling', 'disclaimer', 'mentions légales']):
                    continue
                asset_or_color = dup.get("color", "")
                comp_name = dup.get("component", "")
                if "[섹션 중복]" in prod_title:
                    clean_heading = prod_title.replace("[섹션 중복]", "").strip()
                    en_sum = f'Duplicated feature content exposed ("{clean_heading[:40]}")'
                else:
                    en_sum = f'Duplicated product/option exposed on page ("{short_prod[:40]}")'

                jira = format_jira_ticket(
                    country_code=country,
                    page_type=pt,
                    url=url,
                    category_key="DUPLICATED",
                    summary_en=en_sum,
                    detail_kr=f"{short_prod} - {err_type} ({asset_or_color})"
                )
                dup_snippet = ""
                m = re.search(r'\[텍스트 미리보기\]:.*?<span[^>]*>([\s\S]*?)</span>', err_type)
                if m:
                    lines = [l.strip() for l in m.group(1).strip().split('\n') if l.strip()]
                    if lines:
                        first_clean = re.sub(r'[\.\d\*\‡\†]+$', '', lines[0]).strip()
                        if '.' in first_clean and len(first_clean.split('.')[0]) >= 10:
                            first_clean = first_clean.split('.')[0].strip()
                        if len(first_clean) >= 4:
                            dup_snippet = first_clean[:50]
                m_id = re.search(r'\(([a-zA-Z0-9_\-]+)\)', err_type)
                sec_id = m_id.group(1) if m_id else ""
                clean_ctx = dup_snippet or short_prod.replace("[섹션 중복]", "").strip()

                defects.append({
                    "source": "UI / Duplicated QA",
                    "area": f"섹션: {dup_snippet}" if dup_snippet else "Page Content",
                    "target": dup_snippet or short_prod,
                    "full_target": prod_title if len(prod_title) > 65 else "",
                    "detail_kr": f"{err_type} [{asset_or_color}]",
                    "location_info": {
                        "context": clean_ctx,
                        "component": comp_name,
                        "parentId": sec_id,
                    },
                    **jira,
                    "extra_items": []
                })

            # 8. Official 7-Page-Type Specialized Ruleset Findings (PCD, PFS, MKTPD, Offer, PF, Explore, PD)
            for ptf in fast_res.get("page_type_findings", []):
                cat_k = ptf.get("category_key", "CTA_ACTION")
                comp_k = ptf.get("component", pt)
                sec_k = ptf.get("section", comp_k)
                sum_en = ptf.get("summary_en", f"{pt} {comp_k} verification issue")
                det_kr = ptf.get("detail_kr", "")
                ev_img = ptf.get("evidence_img", "")
                jira = format_jira_ticket(
                    country_code=country,
                    page_type=pt,
                    url=url,
                    category_key=cat_k,
                    summary_en=sum_en,
                    detail_kr=det_kr,
                )
                defects.append({
                    "source": f"{pt} 룰셋 · {comp_k}",
                    "area": sec_k,
                    "target": comp_k,
                    "detail_kr": det_kr,
                    "location_info": {
                        "context": sec_k,
                        "component": comp_k,
                        "rect": ptf.get("rect", {"x": 0, "y": 0, "w": 0, "h": 0}),
                        "start_url": ptf.get("start_url", ""),
                        "final_url": ptf.get("final_url", ""),
                        "evidence_img": ev_img,
                    },
                    **jira,
                    "extra_items": [],
                })

        # STAGE 2 DEFECTS: PF Filter & Specification Audit
        filter_res = unified_res.get("filter_result")
        if filter_res:
            for fd in filter_res.get("filter_details", []):
                if fd.get("status") != "PASS":
                    cat_title = fd.get("category", "Filter")
                    f_name = fd.get("filter", "Option")
                    defect_msg = fd.get("defect", "필터 결함")
                    missing_p = fd.get("missing_products", [])
                    unexp_p = fd.get("unexpected_products", [])

                    extra_list = []
                    for m in missing_p:
                        extra_list.append(f"[누락] {m.get('name')} ({m.get('modelCode', '')}) - {m.get('spec_val', '')}")
                    for u in unexp_p:
                        extra_list.append(f"[오노출] {u.get('name')} ({u.get('modelCode', '')}) - {u.get('reason', '')}")

                    if "수량 불일치" in defect_msg and not missing_p and not unexp_p:
                        cat_key = "FILTER_RESULT"
                        en_sum = f"Filter result count mismatch on [{cat_title} > {f_name}]"
                    else:
                        cat_key = "FILTER_FUNCTION"
                        if missing_p:
                            sample_m = ", ".join(m.get("name", "") for m in missing_p[:2])
                            en_sum = f"Missing eligible models ({sample_m}) when filter [{cat_title} > {f_name}] applied"
                        elif unexp_p:
                            sample_u = ", ".join(u.get("name", "") for u in unexp_p[:2])
                            en_sum = f"Unexpected models ({sample_u}) exposed when filter [{cat_title} > {f_name}] applied"
                        else:
                            en_sum = f"Filter function error on [{cat_title} > {f_name}]"

                    jira = format_jira_ticket(
                        country_code=country,
                        page_type="PF",
                        url=url,
                        category_key=cat_key,
                        summary_en=en_sum,
                        detail_kr=f"[{cat_title} > {f_name}] {defect_msg}",
                        extra_items=extra_list
                    )
                    defects.append({
                        "source": "PF Filter / Spec QA",
                        "area": cat_title,
                        "target": f_name,
                        "detail_kr": defect_msg,
                        **jira,
                        "extra_items": extra_list
                    })

        # Filter defects if a specific QA verification scenario/criterion was selected
        if getattr(self, "scenario", "ALL") == "QA-VISUAL-BLANK":
            defects = [
                d for d in defects
                if d.get("source") == "UI / Media QA"
                or (d.get("source") == "UI / Visual QA" and "겹침" not in (d.get("detail_kr") or "") and "overlap" not in (d.get("detail_kr") or "").lower())
            ]
        elif getattr(self, "scenario", "ALL") == "QA-VISUAL-OVERLAP":
            defects = [
                d for d in defects
                if d.get("source") == "UI / Visual QA"
                and ("겹침" in (d.get("detail_kr") or "") or "overlap" in (d.get("detail_kr") or "").lower() or "잘림" in (d.get("detail_kr") or "") or "가독성" in (d.get("detail_kr") or ""))
            ]
        elif getattr(self, "scenario", "ALL") == "QA-LINK-CTA":
            defects = [
                d for d in defects
                if d.get("source") in ("UI / Link QA", "UI / Anchor QA")
            ]
        elif getattr(self, "scenario", "ALL") == "QA-PFS-FILTER":
            defects = [
                d for d in defects
                if d.get("source") == "PF Filter / Spec QA"
            ]

        # Sort defects by official severity order: Critical -> High -> Medium -> Low
        defects.sort(key=lambda x: SEVERITY_ORDER.get(x.get("severity", "Low"), 99))
        return defects
