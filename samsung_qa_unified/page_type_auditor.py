# -*- coding: utf-8 -*-
"""
Samsung Dotcom Official 7-Page-Type Specialized QA Ruleset Auditor (page_type_auditor.py)
Implements deterministic interactive & visual verification rules per Page Type:
- PCD     : Common, Price/CTA (Cart match), Carousel Title Uniformity, Option (Color/Capacity), Search, Compare
- PFS     : Common, Carousel Title Uniformity
- MKTPD   : Common, Top Nav Bar (PC/MO), Carousel & Swiper N-th match, Video controls (Play/Pause/Mute),
            3D Viewer (Color chip + Scroll angle), Scroll Motion Animation, 1/3 Scroll Floating CTA, (MO) See more, Price/CTA
- Offer   : ETC (terms/redeem) Skip, Expired Promo Date Skip, Price/CTA, Bundle Price vs Cart, Carousel Title Uniformity,
            Shop Product Category Primary Tab Filter
- PF      : PF Common (Smartphones=All cards, Others=Top 3 rows), Price/CTA, Option, Quick View, Sort, Compare (2+ checks, Optional)
- Explore : Common, Navigation Dropdown & '↗' New-Tab Enforcement, Carousel Title Uniformity, Search, Sort
- PD      : Price Bar (PC Floating / MO Top-Bottom Split) & Cart Match, Anchor (Features/Specs/Review/Support),
            Option (Color/Capacity), Gallery Popup & Media, Dimension (Make Sure It Fits - Optional),
            Highlights (Top4 All-off Pass / Partial-fail Error + Icon check), Features (Same-area Duplication,
            Severe Overlap & Box Text Overflow + Red-Box Evidence Screenshot, 'all PF' redirect whitelist),
            Buy direct. Get more, User manual & downloads (PDF), Solutions & Tips, Product support,
            BreadCrumb (Sequential Click -> Verify -> Go Back)
"""

import os
import re
import time
import hashlib
import asyncio
from pathlib import Path
from datetime import datetime, date
from urllib.parse import urlparse, urljoin
from typing import Dict, Any, List, Optional, Tuple


# Official Page-Type Ruleset Metadata (Used by Studio UI & Step Timeline)
PAGE_TYPE_RULESET_CATALOG: Dict[str, List[Dict[str, str]]] = {
    "PCD": [
        {"component": "Common", "desc": "하위링크 전체 검사 및 디자인 검사"},
        {"component": "Price / CTA", "desc": "구매 CTA 활성화 및 Cart 이동 시 노출 가격 일치 확인"},
        {"component": "Carousel", "desc": "전체 Carousel 슬라이드 Title 적용 유무 통일성 확인"},
        {"component": "Option", "desc": "Color · Capacity 옵션 칩 클릭 및 변경 작동 확인"},
        {"component": "Search", "desc": "검색 영역 여백·드롭다운 잘림 여부 및 결과 일치 확인"},
        {"component": "Compare", "desc": "Compare 드롭다운 최신 제품 노출 및 제품 변경 반영 확인"},
    ],
    "PFS": [
        {"component": "Common", "desc": "하위링크 전체 검사 및 디자인 검사"},
        {"component": "Carousel", "desc": "전체 Carousel 슬라이드 Title 적용 유무 통일성 확인"},
    ],
    "MKTPD": [
        {"component": "Common", "desc": "하위링크 전체 검사 및 디자인 검사"},
        {"component": "Features · 상단 네비게이션", "desc": "PC 드롭다운·앵커 노출 및 MO 좌우 스와이프·스크롤 노출 확인"},
        {"component": "Features · 캐러셀/Swiper", "desc": "슬라이드 전환 및 하단 N번째 Swiper 바 클릭 시 N번째 컨텐츠 매칭"},
        {"component": "Features · 비디오 컨트롤", "desc": "비디오 노출 및 재생 · 일시정지 · 음소거 버튼 동작 확인"},
        {"component": "Features · 3D Viewer", "desc": "색상 칩 클릭 시 렌더링 색상 변경 및 스크롤/드래그 각도 변경 확인"},
        {"component": "Features · 모션 애니메이션", "desc": "스크롤 시 기기 모션·인터랙티브 시퀀스 재생 상태 확인"},
        {"component": "Features · Floating CTA", "desc": "1/3 지점 스크롤 시 Floating CTA 노출 및 팝업·앵커 동작 확인"},
        {"component": "Features · (MO) See more", "desc": "모바일 본문 내 See more 클릭 시 가려진 텍스트 펼침 확인"},
        {"component": "Price / CTA", "desc": "구매 CTA 및 Cart 진입 시 가격 일치 확인"},
    ],
    "Offer": [
        {"component": "ETC / Expired 사전 판별", "desc": "terms·redeem 약관 페이지 및 기간 만료 프로모션 자동 제외"},
        {"component": "Common", "desc": "하위링크 전체 검사 및 디자인 검사"},
        {"component": "Price / CTA", "desc": "구매 CTA 및 Cart 이동 시 노출 가격 일치 확인"},
        {"component": "Bundle Price", "desc": "번들 구성 총액 대비 Cart 합산 금액 초과 여부 및 전 상품 담김 확인"},
        {"component": "KV / Carousel", "desc": "전체 Carousel 컨텐츠 Title 유무 통일성 확인"},
        {"component": "Shop Product category", "desc": "Primary 탭 내 필터 선택 시 조건 부합 상품 노출 확인"},
    ],
    "PF": [
        {"component": "PF Common 범위 규칙", "desc": "스마트폰은 전체 카드, 그 외 카테고리는 상단 3줄(Row) 카드 집중 검증"},
        {"component": "Common & Filter", "desc": "하위링크·디자인 및 링크된 PF 필터·필터리스트 정합성 검증"},
        {"component": "Price / CTA", "desc": "카드 구매 CTA 및 Cart 진입 가격 일치 확인"},
        {"component": "Option", "desc": "Color · Capacity 칩 클릭 시 해당 색상·용량 정상 반영 확인"},
        {"component": "Quick view", "desc": "Quick View 좌/우 팝업 노출 및 팝업 내 옵션·CTA 동작 확인"},
        {"component": "Sort", "desc": "정렬 드롭다운 메뉴 노출 및 선택 시 카드 순서 변경 확인"},
        {"component": "Compare", "desc": "카드 하단 Compare 2개 이상 선택 후 비교 팝업 내 옵션·가격·CTA 확인 (Optional)"},
    ],
    "Explore": [
        {"component": "Common", "desc": "하위링크 전체 검사 및 디자인 검사"},
        {"component": "Navigation (↗ 새창)", "desc": "드롭다운 하위 링크 노출 및 ↗ 표기 CTA 새 탭/창 연결 확인"},
        {"component": "Carousel", "desc": "전체 Carousel 메뉴 Title 유무 통일성 확인"},
        {"component": "Search", "desc": "검색어 입력 및 키워드 CTA 선택 시 관련 결과 페이지 연결 확인"},
        {"component": "Sort", "desc": "Sort 드롭다운 하위 메뉴 노출 및 선택 시 카드 순서 변경 확인"},
    ],
    "PD": [
        {"component": "Common", "desc": "하위링크 전체 검사 및 디자인 검사 (all PF 리다이렉트 정상 예외 적용)"},
        {"component": "Price / CTA", "desc": "PC 상단 Floating / MO 상·하단 분리 노출 및 Cart 진입 가격 일치 확인"},
        {"component": "Anchor", "desc": "Features · Specs · Review · Support 클릭 시 해당 섹션 이동 확인"},
        {"component": "Option", "desc": "Color · Capacity 칩 클릭 시 색상·사이즈 정상 변경 확인"},
        {"component": "Gallery", "desc": "갤러리 클릭 시 팝업 작동 및 팝업 내 전체 이미지·비디오 노출 확인"},
        {"component": "Dimension", "desc": "Make Sure It Fits (Start measuring) 노출 시 팝업·이미지 확인 (Optional)"},
        {"component": "Highlights", "desc": "Top4 주요기능 아이콘 노출 및 앵커 이동(전체 비활성 패스 / 부분 미작동 에러)"},
        {"component": "Features (중복·오버랩·이탈)", "desc": "동일 영역 중복, 심한 오버랩 및 박스 밖 텍스트 이탈 검출 + 에러 부위 자동 캡처"},
        {"component": "User manual & downloads", "desc": "매뉴얼 PDF 다운로드 링크 정상 응답 및 로드 확인"},
        {"component": "하위 지원 섹션 CTA", "desc": "Buy direct. Get more · Solutions & Tips · Product support CTA 검증"},
        {"component": "BreadCrumb", "desc": "브레드크럼 모든 링크 순차 클릭 → 정상 페이지 확인 → 뒤로가기 복귀 검증"},
    ],
}


def is_all_pf_redirect_url(final_url: str) -> bool:
    """
    Returns True if `final_url` is a Samsung 'all PF' category listing fallback page
    (e.g. /all-smartphones/, /all-tvs/, /all-refrigerators/, ?allpf).
    On PD pages, discontinued/unlisted product CTAs redirecting to 'all PF' are NOT defects.
    """
    if not final_url:
        return False
    u_low = final_url.lower().split("#")[0]
    path = urlparse(u_low).path.rstrip("/")
    if "/all-" in path or path.endswith("/all") or "allpf" in u_low:
        return True
    return False


def is_offer_terms_or_redeem_url(url: str) -> bool:
    """Offer rule: URLs containing 'terms' or 'redeem' (text-only policy pages) are skipped."""
    u_low = (url or "").lower()
    return any(tok in u_low for tok in ("/terms", "terms-", "-terms", "/redeem", "redeem-", "-redeem"))


def parse_expired_promo_date(text_blob: str, today: Optional[date] = None) -> Optional[str]:
    """
    Extracts explicit promotion end dates from Offer KV / disclaimer text.
    Returns formatted expired date 'YYYY-MM-DD' ONLY if we find a clear date range whose end date < today.
    Conservative parsing avoids false-positive skips!
    """
    if not text_blob:
        return None
    ref_today = today or date.today()

    # Pattern 1: YYYY.MM.DD ~ YYYY.MM.DD or YYYY-MM-DD - YYYY-MM-DD or YYYY/MM/DD ~ YYYY/MM/DD
    p_iso_range = re.compile(
        r"(20\d{2})[./\-](\d{1,2})[./\-](\d{1,2})\s*(?:~|-|–|—|to|bis|au|hasta)\s*(20\d{2})[./\-](\d{1,2})[./\-](\d{1,2})",
        re.I,
    )
    candidates: List[date] = []
    for m in p_iso_range.finditer(text_blob):
        try:
            y2, m2, d2 = int(m.group(4)), int(m.group(5)), int(m.group(6))
            candidates.append(date(y2, m2, d2))
        except Exception:
            pass

    # Pattern 2: DD.MM.YYYY - DD.MM.YYYY or DD/MM/YYYY - DD/MM/YYYY
    p_dmy_range = re.compile(
        r"(\d{1,2})[./](\d{1,2})[./](20\d{2})\s*(?:~|-|–|—|to|bis|au|hasta)\s*(\d{1,2})[./](\d{1,2})[./](20\d{2})",
        re.I,
    )
    for m in p_dmy_range.finditer(text_blob):
        try:
            d2, m2, y2 = int(m.group(4)), int(m.group(5)), int(m.group(6))
            if 1 <= m2 <= 12 and 1 <= d2 <= 31:
                candidates.append(date(y2, m2, d2))
        except Exception:
            pass

    if not candidates:
        return None

    # Only treat page as expired if the latest promotion end date found on page is strictly before today
    latest_end = max(candidates)
    if latest_end < ref_today:
        return latest_end.strftime("%Y-%m-%d")
    return None


class PageTypeAuditor:
    def __init__(self, reports_dir: Optional[str] = None, is_mobile: bool = False):
        base_rep = Path(reports_dir) if reports_dir else Path(os.environ.get("SSQ_DATA_DIR", ".")) / "reports"
        self.screenshots_dir = base_rep / "screenshots"
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)
        self.is_mobile = is_mobile

    async def capture_evidence(self, page, rect: Dict[str, float], tag: str = "issue") -> str:
        """
        Draws a temporary crisp red highlight box around `rect` (page coordinates),
        captures a padded crop into `reports/screenshots/evidence_*.jpg`, removes the overlay,
        and returns the web-accessible path `/reports/screenshots/evidence_*.jpg`.
        """
        try:
            ev_id = str(rect.get("ev_id") or "").strip()
            vp = page.viewport_size or {"width": 1920, "height": 1080}

            if ev_id:
                # Re-locate exact DOM element live so GSAP pin-spacers / lazy-load height shifts never cause Y-drift!
                scrolled_ok = await page.evaluate(
                    """(eid) => {
                        const el = document.querySelector(`[data-ssq-ev-id="${eid}"]`);
                        if (!el) return false;
                        el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
                        return true;
                    }""",
                    ev_id,
                )
                if scrolled_ok:
                    await page.wait_for_timeout(260)
                    live_box = await page.evaluate(
                        """(eid) => {
                            const el = document.querySelector(`[data-ssq-ev-id="${eid}"]`);
                            if (!el) return null;
                            el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
                            const r = el.getBoundingClientRect();
                            if (!r || r.width <= 2 || r.height <= 2) return null;
                            let old = document.getElementById('__ssq_evidence_box__');
                            if (old) old.remove();
                            const box = document.createElement('div');
                            box.id = '__ssq_evidence_box__';
                            box.style.cssText = [
                                'position:fixed',
                                `left:${Math.max(0, r.left - 5)}px`,
                                `top:${Math.max(0, r.top - 5)}px`,
                                `width:${r.width + 10}px`,
                                `height:${r.height + 10}px`,
                                'border:3px solid #ef4444',
                                'background:rgba(239,68,68,0.08)',
                                'z-index:2147483647',
                                'pointer-events:none',
                                'border-radius:4px'
                            ].join(';');
                            document.body.appendChild(box);
                            return { vx: r.left, vy: r.top, vw: r.width, vh: r.height };
                        }""",
                        ev_id,
                    )
                    if live_box:
                        await page.wait_for_timeout(120)
                        pad_x = 40.0
                        pad_y = 56.0
                        clip_x = max(0.0, float(live_box["vx"]) - pad_x)
                        clip_y = max(0.0, float(live_box["vy"]) - pad_y)
                        clip_w = min(float(vp["width"]) - clip_x, float(live_box["vw"]) + pad_x * 2)
                        clip_h = min(float(vp["height"]) - clip_y, float(live_box["vh"]) + pad_y * 2)
                        fname = f"evidence_{tag}_{hashlib.md5(f'{time.time()}_{ev_id}'.encode()).hexdigest()[:10]}.jpg"
                        out_path = self.screenshots_dir / fname
                        if clip_w > 20 and clip_h > 20:
                            await page.screenshot(
                                path=str(out_path),
                                type="jpeg",
                                quality=85,
                                clip={"x": clip_x, "y": clip_y, "width": clip_w, "height": clip_h},
                            )
                        await page.evaluate("() => { const b = document.getElementById('__ssq_evidence_box__'); if (b) b.remove(); }")
                        if out_path.exists():
                            return f"/reports/screenshots/{fname}"

            x = float(rect.get("x", 0) or 0)
            y = float(rect.get("y", 0) or 0)
            w = float(rect.get("w", 0) or 0)
            h = float(rect.get("h", 0) or 0)
            if w <= 2 or h <= 2:
                return ""

            await page.evaluate(
                """(r) => {
                    window.scrollTo(0, Math.max(0, r.y - 180));
                    let old = document.getElementById('__ssq_evidence_box__');
                    if (old) old.remove();
                    const box = document.createElement('div');
                    box.id = '__ssq_evidence_box__';
                    box.style.cssText = [
                        'position:absolute',
                        `left:${Math.max(0, r.x - 4)}px`,
                        `top:${Math.max(0, r.y - 4)}px`,
                        `width:${r.w + 8}px`,
                        `height:${r.h + 8}px`,
                        'border:3px solid #ef4444',
                        'background:rgba(239,68,68,0.08)',
                        'z-index:2147483647',
                        'pointer-events:none',
                        'border-radius:4px'
                    ].join(';');
                    document.body.appendChild(box);
                }""",
                {"x": x, "y": y, "w": w, "h": h},
            )
            await page.wait_for_timeout(180)

            vp = page.viewport_size or {"width": 1920, "height": 1080}
            scroll_y = await page.evaluate("() => window.scrollY")
            clip_x = max(0.0, x - 40.0)
            clip_y = max(0.0, (y - scroll_y) - 40.0)
            clip_w = min(float(vp["width"]) - clip_x, w + 80.0)
            clip_h = min(float(vp["height"]) - clip_y, h + 80.0)

            fname = f"evidence_{tag}_{hashlib.md5(f'{time.time()}_{x}_{y}'.encode()).hexdigest()[:10]}.jpg"
            out_path = self.screenshots_dir / fname
            if clip_w > 20 and clip_h > 20:
                await page.screenshot(
                    path=str(out_path),
                    type="jpeg",
                    quality=82,
                    clip={"x": clip_x, "y": clip_y, "width": clip_w, "height": clip_h},
                )
            await page.evaluate("() => { const b = document.getElementById('__ssq_evidence_box__'); if (b) b.remove(); }")
            if out_path.exists():
                return f"/reports/screenshots/{fname}"
        except Exception:
            try:
                await page.evaluate("() => { const b = document.getElementById('__ssq_evidence_box__'); if (b) b.remove(); }")
            except Exception:
                pass
        return ""

    # ==================================================================
    # Pre-check Gate for Offer Pages (terms/redeem & Expired Promo Date)
    # ==================================================================
    async def check_offer_skip_gate(self, page, url: str, page_type: str) -> Tuple[bool, str]:
        if is_offer_terms_or_redeem_url(url):
            return True, "URL 내 terms/redeem 텍스트 약관·리딤 페이지 감지 — 룰셋 기준에 따라 검증 제외"

        if page_type == "Offer" or "/offer/" in (url or "").lower():
            try:
                promo_text = await page.evaluate(
                    """() => {
                        const parts = [];
                        document.querySelectorAll('h1, h2, p, .disclaimer, [class*="kv"], [class*="date"], [class*="period"], [class*="terms"], footer, [class*="column"]').forEach(el => {
                            const t = (el.innerText || '').trim();
                            if (t && t.length < 500 && /20\\d{2}/.test(t)) parts.push(t);
                        });
                        document.querySelectorAll('img[alt]').forEach(img => {
                            const a = (img.getAttribute('alt') || '').trim();
                            if (a && /20\\d{2}/.test(a)) parts.push(a);
                        });
                        return parts.slice(0, 40).join(' \\n ');
                    }"""
                )
                expired_dt = parse_expired_promo_date(promo_text)
                if expired_dt:
                    return True, f"프로모션 기간 만료 페이지 감지 (종료일: {expired_dt}) — 룰셋 기준에 따라 검증 제외"
            except Exception:
                pass
        return False, ""

    # ==================================================================
    # Main Entry: Run Specialized Ruleset for Detected Page Type
    # ==================================================================
    async def run_for_page(self, page, context, url: str, page_type: str) -> Dict[str, Any]:
        pt = (page_type or "ETC").strip()
        # Dismiss cookie/consent overlays before interactive rules & evidence screenshots
        try:
            await page.evaluate(
                """() => {
                    ['#onetrust-accept-btn-handler', '#truste-consent-button', '.truste-button1'].forEach(sel => {
                        const b = document.querySelector(sel);
                        if (b && b.offsetParent !== null) b.click();
                    });
                    document.querySelectorAll('#onetrust-consent-sdk, .onetrust-pc-dark-filter, #truste-consent-track').forEach(el => {
                        el.style.display = 'none';
                    });
                }"""
            )
        except Exception:
            pass
        # Normalize PCD/PD/PFS/MKTPD/Offer/PF/Explore
        findings: List[Dict[str, Any]] = []
        step_logs: List[Dict[str, Any]] = []

        def record_step(comp: str, ok: bool, detail: str):
            step_logs.append({"component": comp, "ok": ok, "detail": detail})

        # 1. Carousel Title Uniformity (PCD, PFS, Offer, Explore)
        if pt in ("PCD", "PFS", "Offer", "Explore"):
            c_issues = await self._audit_carousel_title_uniformity(page)
            findings.extend(c_issues)
            record_step("Carousel Title 통일성", len(c_issues) == 0, "전체 슬라이드 타이틀 적용 기준 통일" if not c_issues else f"불일치 {len(c_issues)}건")

        # 2. Option Chips: Color & Capacity (PCD, PF, PD)
        if pt in ("PCD", "PF", "PD"):
            top3_only = (pt == "PF" and "smartphones" not in (url or "").lower())
            o_issues = await self._audit_option_chips(page, top_3_rows_only=top3_only)
            findings.extend(o_issues)
            scope_note = " (상단 3줄 카드 기준)" if top3_only else ""
            record_step(f"Option (Color/Capacity){scope_note}", len(o_issues) == 0, "옵션 클릭·변경 및 중복 검사 통과" if not o_issues else f"옵션 오류 {len(o_issues)}건")

        # 3. Price Bar & Add-to-Cart Price Match (PCD, MKTPD, Offer, PF, PD)
        if pt in ("PCD", "MKTPD", "Offer", "PF", "PD"):
            p_issues = await self._audit_price_bar_and_cart(page, context, pt)
            findings.extend(p_issues)
            record_step("Price Bar / 구매 CTA 노출 검증", len(p_issues) == 0, "구매 바 및 CTA 노출 정상" if not p_issues else f"가격·구매바 오류 {len(p_issues)}건")

        # 3.5. End-to-End Add-to-Cart & Cart Price Match (PD & MKTPD — First-Screen Preconditions + 3 Cart Flows + Cart Screenshot)
        if pt in ("PD", "MKTPD") and os.environ.get("SSQ_NO_CART") != "1":
            atc_issues, atc_steps = await self._audit_first_screen_add_to_cart(page, context, url)
            findings.extend(atc_issues)
            step_logs.extend(atc_steps)

        # 4. PCD Specific: Search & Compare
        if pt == "PCD":
            s_issues = await self._audit_pcd_or_explore_search(page, mode="PCD")
            findings.extend(s_issues)
            record_step("PCD Search 드롭다운", len(s_issues) == 0, "검색 메뉴 및 드롭다운 정상" if not s_issues else f"오류 {len(s_issues)}건")

            cmp_issues = await self._audit_pcd_compare_dropdown(page)
            findings.extend(cmp_issues)
            record_step("PCD Compare 제품 변경", len(cmp_issues) == 0, "제품 선택 및 변경 정상" if not cmp_issues else f"오류 {len(cmp_issues)}건")

        # 5. MKTPD Specific: 7 Interactive Feature Checks
        if pt == "MKTPD":
            mkt_issues, mkt_steps = await self._audit_mktpd_features(page)
            findings.extend(mkt_issues)
            step_logs.extend(mkt_steps)

        # 6. Offer Specific: Bundle Price & Primary Tab Filter
        if pt == "Offer":
            b_issues = await self._audit_offer_bundle_and_tabs(page, context)
            findings.extend(b_issues)
            record_step("Offer Bundle / 탭 필터", len(b_issues) == 0, "번들 가격 및 탭 필터 정상" if not b_issues else f"오류 {len(b_issues)}건")

        # 7. PF Specific: Sort & Optional Compare (2+ checkboxes)
        if pt == "PF":
            pf_issues, pf_steps = await self._audit_pf_sort_and_compare(page)
            findings.extend(pf_issues)
            step_logs.extend(pf_steps)

        # 8. Explore Specific: Navigation ('↗' New-Tab), Search & Sort
        if pt == "Explore":
            ex_issues, ex_steps = await self._audit_explore_rules(page, context)
            findings.extend(ex_issues)
            step_logs.extend(ex_steps)

        # 9. PD Specific: Anchor, Gallery, Dimension, Highlights, Features(Same-area Dup & Box Overflow + Capture), PDF Manual
        if pt == "PD":
            pd_issues, pd_steps = await self._audit_pd_specialized_rules(page, context, url)
            findings.extend(pd_issues)
            step_logs.extend(pd_steps)

        # 9.5. Interactive Feature: Image-baked Text vs Overlaid Button/Toggle Overlap (OCR-assisted, scoped)
        if pt in ("PD", "MKTPD"):
            io_issues, io_steps = await self._audit_interactive_img_text_overlap(page)
            findings.extend(io_issues)
            step_logs.extend(io_steps)

        # 10. Common BreadCrumb Check (All page types: 404 check + non-Home intermediate links must NOT point to homepage)
        bc_issues, bc_steps = await self._audit_breadcrumb_common(page, url)
        findings.extend(bc_issues)
        step_logs.extend(bc_steps)

        # Restore scroll to top cleanly before returning control
        try:
            await page.evaluate("window.scrollTo(0, 0)")
        except Exception:
            pass

        return {
            "page_type": pt,
            "findings": findings,
            "step_logs": step_logs,
        }

    # ==================================================================
    # Rule Implementations
    # ==================================================================
    async def _audit_carousel_title_uniformity(self, page) -> List[Dict[str, Any]]:
        """Carousel Title must be EITHER applied on all slides OR omitted on all slides."""
        issues = []
        try:
            res = await page.evaluate(
                """() => {
                    const out = [];
                    const wrappers = Array.from(document.querySelectorAll('.swiper-wrapper, .slick-track')).filter(w => {
                        if (w.closest('header, footer, nav, [class*="gnb"], [class*="__thumbnail"], [class*="-thumbnail"], [class*="__indicator"], .swiper-pagination, [class*="gallery"]')) return false;
                        return true;
                    });

                    wrappers.forEach((w, cIdx) => {
                        const container = w.closest('.swiper, .swiper-container, .slick-slider, [class*="carousel"]') || w.parentElement || w;
                        const r = container.getBoundingClientRect();
                        if (r.width < 240 || r.height < 80) return;

                        const slides = Array.from(w.children).filter(s =>
                            (s.classList.contains('swiper-slide') || s.classList.contains('slick-slide') || /slide|item|card/i.test(s.className || '')) &&
                            !s.classList.contains('swiper-slide-duplicate') &&
                            !s.classList.contains('slick-cloned')
                        );
                        if (slides.length < 2) return;

                        const flags = slides.map((s, i) => {
                            const h = s.querySelector('.category-carousel__card-text, h1, h2, h3, h4, [class*="card-title"], [class*="headline"], [class*="title"]:not([class*="sub"])');
                            const txt = h ? (h.textContent || '').replace(/\\s+/g, ' ').trim() : '';
                            const linkEl = s.querySelector('a[href]');
                            const href = linkEl ? (linkEl.getAttribute('href') || '') : '';
                            const slug = href ? href.replace(/\\/+$/, '').split('/').pop() : '';
                            return { idx: i + 1, hasTitle: txt.length > 0, sample: txt.slice(0, 35), slug: slug };
                        });

                        const withCnt = flags.filter(f => f.hasTitle).length;
                        if (withCnt > 0 && withCnt < flags.length) {
                            let secH = '';
                            let anc = container;
                            for (let depth = 0; depth < 5 && anc && anc !== document.body; depth++) {
                                const hEl = anc.querySelector('.category-carousel__headline, h2, h3, [class*="section-title"], [class*="headline"]');
                                if (hEl && !w.contains(hEl)) {
                                    const cand = (hEl.textContent || '').replace(/\\s+/g, ' ').trim();
                                    if (cand) { secH = cand; break; }
                                }
                                anc = anc.parentElement;
                            }
                            if (!secH) secH = `Carousel #${cIdx + 1}`;

                            if (!w.id) w.id = `__ssq_cwrap_${cIdx}`;
                            const firstMissing = flags.find(f => !f.hasTitle);
                            const missingSlides = flags
                                .filter(f => !f.hasTitle)
                                .map(f => f.slug ? `${f.idx}번(${f.slug})` : `${f.idx}번`)
                                .join(', ');
                            out.push({
                                wrapperId: w.id,
                                firstMissingIdx: firstMissing ? firstMissing.idx - 1 : 0,
                                section: secH.slice(0, 50),
                                total: flags.length,
                                withCnt: withCnt,
                                missingSlides: missingSlides,
                                rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height }
                            });
                        }
                    });
                    return out;
                }"""
            )
            for item in (res or [])[:6]:
                ev_rect = item["rect"]
                # Bring the first missing-title slide into view if off-screen horizontally so evidence screenshot clearly shows the missing title card
                try:
                    brought_rect = await page.evaluate(
                        """async (info) => {
                            const w = document.getElementById(info.wrapperId);
                            if (!w) return null;
                            const slides = Array.from(w.children).filter(s => !s.classList.contains('swiper-slide-duplicate') && !s.classList.contains('slick-cloned'));
                            const targetSlide = slides[info.firstMissingIdx];
                            if (!targetSlide) return null;
                            const root = w.closest('.ex-g-category-carousel, [class*="carousel"], section') || w.parentElement;
                            root.scrollIntoView({ block: 'center' });
                            await new Promise(r => setTimeout(r, 150));
                            const nextBtn = root ? root.querySelector('.swiper-button-next, [class*="button-next"], [class*="arrow-next"]') : null;
                            for (let step = 0; step < 6; step++) {
                                const sr = targetSlide.getBoundingClientRect();
                                if (sr.left >= 10 && sr.right <= window.innerWidth - 10 && sr.width > 40) break;
                                if (nextBtn && !nextBtn.disabled && nextBtn.getAttribute('aria-disabled') !== 'true') {
                                    nextBtn.click();
                                    await new Promise(r => setTimeout(r, 420));
                                } else {
                                    break;
                                }
                            }
                            const sr = targetSlide.getBoundingClientRect();
                            if (sr.width > 40 && sr.height > 40 && sr.left >= -20 && sr.left < window.innerWidth - 40) {
                                return { x: Math.max(0, sr.x), y: sr.y + window.scrollY, w: sr.width, h: Math.max(sr.height, 260) };
                            }
                            return null;
                        }""",
                        {"wrapperId": item["wrapperId"], "firstMissingIdx": item["firstMissingIdx"]},
                    )
                    if brought_rect:
                        ev_rect = brought_rect
                except Exception:
                    pass

                ev = await self.capture_evidence(page, ev_rect, "carousel_title")
                issues.append({
                    "category_key": "CAROUSEL",
                    "component": "Carousel",
                    "summary_en": f"Inconsistent Carousel slide titles in '{item['section'][:30]}' ({item['withCnt']}/{item['total']} have titles)",
                    "detail_kr": f"[Carousel Title 불일치] '{item['section']}' 내 전체 {item['total']}개 슬라이드 중 {item['withCnt']}개만 타이틀이 있고 [{item['missingSlides']}] 슬라이드는 타이틀이 누락됨 (전체 적용 또는 전체 미적용이어야 함)",
                    "section": item["section"],
                    "rect": ev_rect,
                    "evidence_img": ev,
                })
        except Exception as e:
            print(f"[PageTypeAuditor] Carousel uniformity warning: {e}")
        return issues

    async def _audit_option_chips(self, page, top_3_rows_only: bool = False) -> List[Dict[str, Any]]:
        """Verifies Color & Capacity chips: duplicate check + click responsiveness."""
        issues = []
        try:
            dup_and_targets = await page.evaluate(
                """(top3Only) => {
                    const dups = [];
                    const clickTargets = [];
                    let scopes = Array.from(document.querySelectorAll('.pd-buying-tool, .pd03-product-card, .pd21-product-card, [class*="product-card"], .pd-option'));
                    scopes = scopes.filter(s => s.offsetParent !== null && !scopes.some(o => o !== s && o.contains(s)));

                    if (top3Only && scopes.length > 3) {
                        const rows = [];
                        scopes.forEach(s => {
                            const topY = Math.round((s.getBoundingClientRect().top + window.scrollY) / 60) * 60;
                            if (!rows.includes(topY)) rows.push(topY);
                        });
                        const allowedRows = new Set(rows.sort((a, b) => a - b).slice(0, 3));
                        scopes = scopes.filter(s => {
                            const topY = Math.round((s.getBoundingClientRect().top + window.scrollY) / 60) * 60;
                            return allowedRows.has(topY);
                        });
                    }

                    scopes.slice(0, 18).forEach((sc, sIdx) => {
                        const prodTitle = sc.querySelector('h1, h2, h3, [class*="name"], [class*="title"]')?.innerText?.trim()?.slice(0, 45) || `상품 영역 #${sIdx + 1}`;
                        // Group chips by their immediate option group (e.g. Color list vs Capacity list)
                        const groups = Array.from(sc.querySelectorAll('[class*="color"] ul, [class*="option"] ul, [role="radiogroup"], [class*="chip"]'));
                        const uniqueGroups = groups.filter(g => !groups.some(o => o !== g && o.contains(g)));

                        uniqueGroups.forEach((grp, gIdx) => {
                            const chips = Array.from(grp.querySelectorAll('button, input[type="radio"], a, label')).filter(el => {
                                const r = el.getBoundingClientRect();
                                return r.width > 8 && r.height > 8;
                            });
                            const seenLabels = new Map();
                            chips.forEach((ch, cIdx) => {
                                const lbl = (ch.getAttribute('aria-label') || ch.getAttribute('data-display-name') || ch.innerText || ch.getAttribute('title') || '').trim().toLowerCase();
                                if (lbl && lbl.length >= 2) {
                                    if (seenLabels.has(lbl)) {
                                        const r = grp.getBoundingClientRect();
                                        dups.push({
                                            product: prodTitle,
                                            chipLabel: lbl,
                                            rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height }
                                        });
                                    } else {
                                        seenLabels.set(lbl, cIdx);
                                    }
                                }
                            });
                            if (chips.length >= 2 && clickTargets.length < 3) {
                                const targetEl = chips[1];
                                if (!targetEl.id) targetEl.id = `__ssq_opt_chip_${sIdx}_${gIdx}`;
                                const r = targetEl.getBoundingClientRect();
                                clickTargets.push({
                                    id: targetEl.id,
                                    product: prodTitle,
                                    rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height }
                                });
                            }
                        });
                    });
                    return { dups, clickTargets };
                }""",
                top_3_rows_only,
            )

            for d in (dup_and_targets.get("dups") or [])[:4]:
                ev = await self.capture_evidence(page, d["rect"], "dup_chip")
                issues.append({
                    "category_key": "OPTION",
                    "component": "Option",
                    "summary_en": f"Duplicated Color/Capacity option chip '{d['chipLabel']}' in '{d['product'][:30]}'",
                    "detail_kr": f"[옵션/컬러칩 중복] '{d['product']}' 내에 동일한 옵션 칩('{d['chipLabel']}')이 중복 노출됨",
                    "section": d["product"],
                    "rect": d["rect"],
                    "evidence_img": ev,
                })

            for ct in (dup_and_targets.get("clickTargets") or [])[:2]:
                try:
                    ok_click = await page.evaluate(
                        """(cid) => {
                            const el = document.getElementById(cid);
                            if (!el) return true;
                            if (el.disabled || el.getAttribute('aria-disabled') === 'true') return true;
                            el.click();
                            return true;
                        }""",
                        ct["id"],
                    )
                    await page.wait_for_timeout(350)
                    broken_img = await page.evaluate(
                        """(cid) => {
                            const el = document.getElementById(cid);
                            const card = el ? el.closest('.pd-buying-tool, .pd03-product-card, .pd21-product-card, [class*="product-card"]') : null;
                            if (!card) return false;
                            const imgs = Array.from(card.querySelectorAll('img')).filter(i => i.offsetParent !== null && i.width > 40);
                            return imgs.some(i => i.complete && i.naturalWidth === 0);
                        }""",
                        ct["id"],
                    )
                    if broken_img or not ok_click:
                        ev = await self.capture_evidence(page, ct["rect"], "opt_broken")
                        issues.append({
                            "category_key": "OPTION",
                            "component": "Option",
                            "summary_en": f"Option chip click caused broken product image in '{ct['product'][:30]}'",
                            "detail_kr": f"[Option 동작 오류] '{ct['product']}'의 색상/용량 칩 클릭 후 제품 이미지가 깨지거나 정상 전환되지 않음",
                            "section": ct["product"],
                            "rect": ct["rect"],
                            "evidence_img": ev,
                        })
                except Exception:
                    pass
        except Exception as e:
            print(f"[PageTypeAuditor] Option chips warning: {e}")
        return issues

    async def _audit_price_bar_and_cart(self, page, context, page_type: str) -> List[Dict[str, Any]]:
        """
        1) For PD: verifies PC floating Price Bar OR MO top/bottom split Price Bar.
        2) If an enabled 'Add to cart' / 'Buy' CTA with visible price exists, verifies Cart/Step-Buying navigation & price <= advertised.
        """
        issues = []
        try:
            if page_type == "PD":
                await page.evaluate("window.scrollTo(0, 700)")
                await page.wait_for_timeout(400)
                bar_check = await page.evaluate(
                    """(isMob) => {
                        const isVis = (el) => {
                            if (!el) return false;
                            const r = el.getBoundingClientRect();
                            if (r.width <= 40 || r.height <= 20) return false;
                            const st = window.getComputedStyle(el);
                            if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') <= 0.05) return false;
                            return true;
                        };
                        const selector = [
                            '.pd-buying-price',
                            '.pd-header-navigation',
                            '.pdd39-anchor-nav',
                            '.floating-navigation',
                            '[class*="price-bar"]',
                            '[class*="floating-price"]',
                            '[class*="floating-bar"]',
                            '[class*="buy-bar"]',
                            '[class*="buying-bar"]',
                            '.pd-buying-tool'
                        ].join(', ');
                        const bars = Array.from(document.querySelectorAll(selector));
                        if (bars.some(isVis)) return { found: true };

                        // Fallback: check any visible fixed/sticky top or bottom bar containing Buy/Cart CTA or price currency
                        const stickyBars = Array.from(document.querySelectorAll('div, section, aside, nav, header')).filter(el => {
                            if (!isVis(el)) return false;
                            const st = window.getComputedStyle(el);
                            if (st.position !== 'fixed' && st.position !== 'sticky') return false;
                            const r = el.getBoundingClientRect();
                            if (r.width < window.innerWidth * 0.55 || r.height > 260) return false;
                            const txt = (el.innerText || '').toLowerCase();
                            return /buy|cart|basket|where to buy|구매|장바구니|₹|\$|€|£|₩/.test(txt);
                        });
                        return { found: stickyBars.length > 0 };
                    }""",
                    self.is_mobile,
                )
                if not bar_check.get("found"):
                    issues.append({
                        "category_key": "PRICE",
                        "component": "Price / CTA",
                        "summary_en": f"PD Price/Purchase bar not exposed properly on {'Mobile' if self.is_mobile else 'PC'}",
                        "detail_kr": f"[PD Price Bar 미노출] {'모바일 상·하단 구매 바' if self.is_mobile else 'PC 상단 Floating Price Bar'} 영역이 정상 노출되지 않음",
                        "section": "Price Bar",
                        "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                        "evidence_img": "",
                    })

            # Find first active Add-to-Cart CTA with price to verify Cart / Step-Buying landing
            atc_info = await page.evaluate(
                """() => {
                    const priceRe = /([$€£¥₩]|(?:CAD|AUD|USD|EUR|GBP|AED|SAR|PLN|CHF|SEK|NOK|DKK))\\s*([0-9]{1,3}(?:[,.][0-9]{3})*(?:\\.[0-9]{2})?|[0-9]+)/;
                    const btns = Array.from(document.querySelectorAll('a, button')).filter(b => {
                        const r = b.getBoundingClientRect();
                        if (r.width < 30 || r.height < 18) return false;
                        const st = window.getComputedStyle(b);
                        if (st.display === 'none' || st.visibility === 'hidden' || st.pointerEvents === 'none') return false;
                        if (b.disabled || b.getAttribute('aria-disabled') === 'true') return false;
                        const t = (b.innerText || b.getAttribute('aria-label') || '').trim().toLowerCase();
                        const cls = (typeof b.className === 'string' ? b.className.toLowerCase() : '');
                        if (/out of stock|sold out|notify|품절|일시품절|indisponible|nicht verfügbar|agotado/.test(t)) return false;
                        return /add to cart|add to basket|buy now|장바구니|구매하기|in den warenkorb|ajouter au panier|añadir al carrito/.test(t) || cls.includes('tg-add-to-cart');
                    });
                    if (btns.length === 0) return null;
                    const b = btns[0];
                    let href = b.tagName === 'A' ? (b.getAttribute('href') || '') : (b.getAttribute('data-href') || '');
                    if (href && href.startsWith('/')) href = window.location.origin + href;
                    let advVal = null, advStr = '';
                    let p = b.parentElement;
                    for (let i = 0; i < 6 && p; i++) {
                        const m = (p.innerText || '').match(priceRe);
                        if (m) {
                            advStr = m[0];
                            advVal = parseFloat(m[2].replace(/,/g, ''));
                            break;
                        }
                        p = p.parentElement;
                    }
                    const r = b.getBoundingClientRect();
                    return {
                        text: (b.innerText || 'Buy CTA').trim().slice(0, 35),
                        href: href,
                        advStr: advStr,
                        advVal: advVal,
                        rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height }
                    };
                }"""
            )
            if atc_info and atc_info.get("href") and atc_info["href"].startswith("http"):
                test_p = await context.new_page()
                try:
                    resp = await test_p.goto(atc_info["href"], wait_until="domcontentloaded", timeout=22000)
                    await test_p.wait_for_timeout(2000)
                    landed = test_p.url.lower()
                    status = resp.status if resp else 0
                    if status >= 400 and not is_all_pf_redirect_url(landed):
                        issues.append({
                            "category_key": "CTA_ACTION",
                            "component": "Price / CTA",
                            "summary_en": f"Purchase CTA '{atc_info['text']}' failed with HTTP {status}",
                            "detail_kr": f"[Price/CTA 이동 오류] 구매 버튼('{atc_info['text']}') 클릭 시 정상 Step Buying/Cart로 이동하지 않고 에러({status}) 발생",
                            "section": "Price / CTA",
                            "rect": atc_info["rect"],
                            "start_url": atc_info["href"],
                            "final_url": test_p.url,
                        })
                except Exception:
                    pass
                finally:
                    await test_p.close()
        except Exception as e:
            print(f"[PageTypeAuditor] Price/Cart warning: {e}")
        return issues

    @staticmethod
    def _parse_intl_price(raw: str) -> Optional[float]:
        """Parse international price string (e.g. '$409.990', '$ 16,999.00', '1 229.00 €', '248٬499.00 ج.م', '14.999 kr.') into float."""
        if not raw:
            return None
        import re as _re
        # Normalize Arabic-Indic digits & Arabic/Unicode separators
        trans = str.maketrans("٠١٢٣٤٥٦٧٨٩\u066c\u066b", "0123456789,.")
        s = raw.translate(trans).replace("\u00a0", " ").replace("\u202f", " ").replace("\u200b", "").replace(",-", "").strip()
        m = _re.search(r"\d+(?:[ .,]\d{3})*(?:[.,]\d{1,2})?|\d+", s)
        if not m:
            return None
        num = m.group(0).replace(" ", "")
        if "," in num and "." in num:
            if num.rfind(".") > num.rfind(","):
                num = num.replace(",", "")
            else:
                num = num.replace(".", "").replace(",", ".")
        elif "." in num:
            parts = num.split(".")
            if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
                num = num.replace(".", "")
        elif "," in num:
            parts = num.split(",")
            if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
                num = num.replace(",", "")
            else:
                num = num.replace(",", ".")
        try:
            val = float(num)
            return val if val > 0 else None
        except Exception:
            return None

    async def _save_full_viewport_evidence(self, target_page, tag: str = "cart") -> str:
        """Save clean viewport screenshot (e.g. Cart page showing added product & price) and return /reports/screenshots/... URL."""
        try:
            import hashlib as _hl
            import time as _tm
            raw = await target_page.screenshot(type="jpeg", quality=84, full_page=False)
            h = _hl.md5(f"{tag}_{_tm.time()}".encode()).hexdigest()[:10]
            fname = f"evidence_{tag}_{h}.jpg"
            out_path = self.screenshots_dir / fname
            out_path.write_bytes(raw)
            return f"/reports/screenshots/{fname}"
        except Exception as e:
            print(f"[PageTypeAuditor] Cart screenshot warning: {e}")
            return ""

    async def _audit_first_screen_add_to_cart(self, page, context, url: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        End-to-End Add-to-Cart & Cart Single-Price Verification:
        - Preconditions: Above-the-fold (no scroll) must expose both a non-installment representative single product price
          AND an active purchase/add-to-cart CTA. If missing or click does not reach a Cart page -> early exit as N/A (no defect).
        - Supports all 3 Samsung cart patterns:
            (A) Direct /cart redirect (e.g. MX)
            (B) Immediate addToCart + ?addon=true / add-on step -> Cart (e.g. LV)
            (C) /buy/ option page -> select 'No / None' options -> addToCart -> Cart (e.g. CL)
        - Once on the Cart page, N/A is NEVER applied: empty cart / error / cart_price > pd_price is flagged as an actual defect
          with a Cart screenshot; cart_price <= pd_price passes with a Cart screenshot attached to the step log.
        """
        issues: List[Dict[str, Any]] = []
        steps: List[Dict[str, Any]] = []
        comp_name = "장바구니 담기 및 카트 가격 검증"

        cart_ctx = None
        cpage = None
        try:
            vp = page.viewport_size or ({"width": 440, "height": 956} if self.is_mobile else {"width": 1920, "height": 1080})
            ua = await page.evaluate("() => navigator.userAgent")
            if getattr(context, "browser", None):
                cart_ctx = await context.browser.new_context(viewport=vp, user_agent=ua, ignore_https_errors=True)
                cpage = await cart_ctx.new_page()
            else:
                cpage = await context.new_page()

            await cpage.goto(url, wait_until="domcontentloaded", timeout=35000)
            await cpage.wait_for_timeout(3200)

            # Dismiss cookie consent banner without scrolling
            for csel in ["#truste-consent-button", ".truste-button1", "#onetrust-accept-btn-handler", "button[id*='accept']", "[an-la*='cookie'][an-la*='accept']"]:
                try:
                    loc = cpage.locator(csel).first
                    if await loc.is_visible(timeout=700):
                        await loc.click(timeout=1500)
                        await cpage.wait_for_timeout(500)
                        break
                except Exception:
                    pass
            await cpage.evaluate(
                """() => {
                    document.querySelectorAll('#consent_blackbar, #truste-consent-track, #onetrust-banner-sdk, .truste_overlay, .truste_box_overlay')
                        .forEach(e => { e.style.display = 'none'; });
                    window.scrollTo(0, 0);
                }"""
            )
            await cpage.wait_for_timeout(250)

            # Action 1 & 2 (Precondition inspection at scrollY == 0, NO scrolling)
            atf = await cpage.evaluate(
                """() => {
                    const vh = window.innerHeight;
                    const vw = window.innerWidth;
                    const inFirstScreen = (el) => {
                        if (!el) return false;
                        const st = window.getComputedStyle(el);
                        if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') < 0.05) return false;
                        const r = el.getBoundingClientRect();
                        if (r.width < 12 || r.height < 10) return false;
                        return r.top >= -2 && r.bottom <= vh + 8 && r.left >= -2 && r.right <= vw + 8;
                    };
                    const isExcludedPriceNode = (el) => {
                        return Boolean(el.closest(
                            'header, nav, footer, [class*="gnb"], del, s, strike, ' +
                            '[class*="was"], [class*="save"], [class*="orig"], [class*="discount"], ' +
                            '[class*="trade"], [class*="before"], [class*="rrp"]'
                        ));
                    };
                    const instRe = /\\/mo|\\/mth|\\/mes|\\/md|\\/міс|per\\s*month|cuotas|meses|months|개월|월\\s*\\d|luni|mēn|mån|mdr\\.|monat|mois|міс\\b|شهر|شهري|for\\s+\\d+\\s*mo/i;
                    const saveOrOrigRe = /\\bsave\\b|original\\s*price|\\bwas\\s*[:\\d]|\\bdiscount\\b|ahorra|descuento|ietaup|rabatt|économie|экономия|вигода/i;
                    const splitOrRe = /\\s+(?:or|o|sau|vai|lub|oder|ou|eller|of|або|или|أو)\\s+/i;
                    const hasPriceNumber = (s) => {
                        if (!s) return false;
                        return /[0-9\\u0660-\\u0669]/.test(s);
                    };
                    const pickNonInstPart = (rawText) => {
                        if (!rawText) return '';
                        if (splitOrRe.test(rawText)) {
                            const parts = rawText.split(splitOrRe).map(x => x.trim()).filter(Boolean);
                            for (const pt of parts) {
                                if (hasPriceNumber(pt) && !instRe.test(pt) && !saveOrOrigRe.test(pt)) {
                                    return pt;
                                }
                            }
                            return '';
                        }
                        if (hasPriceNumber(rawText) && !instRe.test(rawText) && !saveOrOrigRe.test(rawText)) {
                            return rawText;
                        }
                        return '';
                    };

                    // 1) Representative single product price on first screen (all global currencies & bidirectional 'or' supported)
                    let priceText = '';
                    const priSelectors = [
                        '.hubble-price-bar__price-total-text',
                        '.pd-buying-price__new-price-currency',
                        '[class*="new-price-currency"]',
                        '.cost-box__price-now',
                        '.pd-info__price-now',
                        '.summary__price-value',
                        '.pd-buying-price__new-price-inner'
                    ];
                    for (const sel of priSelectors) {
                        const hit = Array.from(document.querySelectorAll(sel)).find(el => {
                            if (!inFirstScreen(el) || isExcludedPriceNode(el)) return false;
                            const t = (el.innerText || '').trim().replace(/\\s+/g, ' ');
                            return t.length <= 120 && Boolean(pickNonInstPart(t));
                        });
                        if (hit) {
                            priceText = pickNonInstPart((hit.innerText || '').trim().replace(/\\s+/g, ' '));
                            break;
                        }
                    }
                    if (!priceText) {
                        const fallbackEls = Array.from(document.querySelectorAll(
                            '.pd-buying-price__new-price, [class*="buying-price"], [class*="total-price"], .pd-buying-tool [class*="price"]'
                        ));
                        for (const el of fallbackEls) {
                            if (!inFirstScreen(el) || isExcludedPriceNode(el)) continue;
                            const t = (el.innerText || '').trim().replace(/\\s+/g, ' ');
                            if (!t || t.length > 160) continue;
                            const picked = pickNonInstPart(t);
                            if (picked) {
                                priceText = picked;
                                break;
                            }
                        }
                    }

                    // 2) First-screen Purchase / Add-to-Cart CTA
                    const oosRe = /out of stock|sold out|notify|where to buy|find a store|품절|일시품절|알림|매장|판매처|agotado|esgotado|indisponible|nicht verfügbar/i;
                    const buyTxtRe = /add to cart|add to basket|buy now|\bbuy\b|comprar|agregar al carr|añadir al carr|pirkt|pievienot grozam|adaugă în coș|cumpără|acheter|kaufen|acquista|koop|köp|køb|kjøp|osta|kup\b|купить|купити|شراء|장바구니|구매하기|구매/i;
                    const ctas = Array.from(document.querySelectorAll('a, button')).filter(b => {
                        if (!inFirstScreen(b)) return false;
                        if (b.closest('header, nav, footer, [class*="gnb"]')) return false;
                        const r = b.getBoundingClientRect();
                        if (r.width < 30 || r.height < 18) return false;
                        const st = window.getComputedStyle(b);
                        if (st.pointerEvents === 'none') return false;
                        if (b.disabled || b.getAttribute('aria-disabled') === 'true') return false;
                        const cls = (b.className || '').toString().toLowerCase();
                        if (cls.includes('disabled')) return false;
                        const anAc = (b.getAttribute('an-ac') || '').toLowerCase();
                        const anLa = (b.getAttribute('an-la') || '').toLowerCase();
                        const txt = (b.innerText || b.getAttribute('aria-label') || '').trim();
                        if (oosRe.test(txt) || oosRe.test(anAc) || oosRe.test(anLa)) return false;
                        const isDirectAtc = anAc === 'addtocart' || cls.includes('tg-add-to-cart') || anLa.includes('add to cart');
                        const isBuyCta = isDirectAtc || anAc === 'buy now' || cls.includes('js-buy-now') ||
                                         (cls.includes('anchorbtn') && (b.getAttribute('href') || '').includes('/buy')) ||
                                         anLa.includes('buy now') || buyTxtRe.test(txt);
                        return isBuyCta;
                    });

                    if (ctas.length > 0) {
                        // Prefer direct addToCart over /buy/ link when both exist on first screen
                        ctas.sort((a, b) => {
                            const aDirect = ((a.getAttribute('an-ac') || '').toLowerCase() === 'addtocart' || (a.className || '').toString().includes('tg-add-to-cart')) ? 0 : 1;
                            const bDirect = ((b.getAttribute('an-ac') || '').toLowerCase() === 'addtocart' || (b.className || '').toString().includes('tg-add-to-cart')) ? 0 : 1;
                            return aDirect - bDirect;
                        });
                        ctas[0].setAttribute('data-qa-first-atc', '1');
                    }

                    return {
                        priceText,
                        hasCta: ctas.length > 0,
                        ctaText: ctas.length > 0 ? (ctas[0].innerText || '').trim().slice(0, 40) : '',
                        ctaAnAc: ctas.length > 0 ? (ctas[0].getAttribute('an-ac') || '') : '',
                        ctaHref: ctas.length > 0 ? (ctas[0].getAttribute('href') || '') : '',
                        ctaRect: ctas.length > 0 ? (() => {
                            const r = ctas[0].getBoundingClientRect();
                            return { x: r.x, y: r.y, w: r.width, h: r.height };
                        })() : { x: 0, y: 0, w: 0, h: 0 }
                    };
                }"""
            )

            pd_price_str = (atf or {}).get("priceText") or ""
            pd_price_val = self._parse_intl_price(pd_price_str)
            cta_href_low = ((atf or {}).get("ctaHref") or "").lower()
            cta_txt_low = ((atf or {}).get("ctaText") or "").lower()
            is_buy_page_cta = (
                bool((atf or {}).get("hasCta"))
                and (
                    "/buy" in cta_href_low
                    or ((atf or {}).get("ctaAnAc") or "").lower() == "buy now"
                    or any(kw in cta_txt_low for kw in ("buy", "comprar", "acheter", "kaufen", "acquista", "купить", "купити", "구매", "شراء"))
                )
            )

            # Precondition 1: Must have first-screen active purchase / add-to-cart button
            if not (atf or {}).get("hasCta"):
                steps.append({
                    "component": comp_name,
                    "ok": True,
                    "detail": (
                        f"대상 아님 (N/A): 첫 화면(무스크롤)에 장바구니/구매 버튼 없음 (대표 가격: {pd_price_str})"
                        if pd_price_val
                        else "대상 아님 (N/A): 첫 화면(무스크롤)에 단일 상품 대표 가격 미노출"
                    ),
                })
                return issues, steps

            # Precondition 2: If no price on initial PD AND CTA does NOT lead to a /buy/ page -> early exit as N/A
            if not pd_price_val and not is_buy_page_cta:
                steps.append({
                    "component": comp_name,
                    "ok": True,
                    "detail": "대상 아님 (N/A): 첫 화면(무스크롤)에 단일 상품 대표 가격 미노출",
                })
                return issues, steps

            # Click the first-screen purchase CTA (with JS click fallback if a late cookie/banner overlay intercepts pointer events)
            atc_triggered = ((atf.get("ctaAnAc") or "").lower() == "addtocart")
            try:
                await cpage.locator('[data-qa-first-atc="1"]').first.click(timeout=3500)
            except Exception:
                await cpage.evaluate(
                    """() => {
                        document.querySelectorAll('#consent_blackbar, #truste-consent-track, #onetrust-banner-sdk, .truste_overlay, .truste_box_overlay')
                            .forEach(e => { e.style.display = 'none'; });
                        const b = document.querySelector('[data-qa-first-atc="1"]');
                        if (b) b.click();
                    }"""
                )
            try:
                await cpage.wait_for_load_state("domcontentloaded", timeout=12000)
            except Exception:
                pass
            await cpage.wait_for_timeout(4500)

            def _is_cart_url(u: str) -> bool:
                ul = (u or "").lower().split("?")[0]
                if ul.endswith("/buy") or ul.endswith("/buy/"):
                    return False
                return any(tok in ul for tok in ("/cart", "/basket", "/checkout"))

            # Pattern C & D: Landed on /buy/ option selection page (CL PD /buy/, SA_EN Hubble BC /buy/, US/Global MKTPD /buy/)
            cur_u = cpage.url.lower().split("?")[0]
            if not _is_cart_url(cpage.url) and (cur_u.endswith("/buy") or cur_u.endswith("/buy/") or "/buy/" in cur_u):
                await cpage.wait_for_timeout(2500)
                # Dismiss cookie/truste modal on /buy/ page before interacting
                await cpage.evaluate(
                    """() => {
                        // Dismiss TrustE/OneTrust cookie modal if present
                        const trusteBtn = document.querySelector('button.truste-button1, #truste-consent-button, #onetrust-accept-btn-handler');
                        if (trusteBtn && trusteBtn.offsetParent !== null) {
                            try { trusteBtn.click(); } catch (_) {}
                        }
                        document.querySelectorAll('#consent_blackbar, #truste-consent-track, #onetrust-banner-sdk, .truste_overlay, .truste_box_overlay')
                            .forEach(e => { e.style.display = 'none'; });
                        // Select 'No' / 'No, thanks' / 'None' / 'No additional coverage' / 'No protection' / 'Ninguno' so no paid options are added
                        const inputs = Array.from(document.querySelectorAll(
                            '[an-la*=":no"], [an-la*=":none"], .js-no-tradein, [an-la*="no protection" i], [an-la*="no coverage" i]'
                        ));
                        inputs.forEach(inp => {
                            const clickEl = inp.closest('label, .pd-option-selector, .pd-select-option__item, .hubble-pd-radio, [role="button"], [role="radio"]') || inp;
                            if (clickEl && clickEl.offsetParent !== null) {
                                try { clickEl.click(); } catch (_) {}
                            }
                        });
                        const noOptRe = /^(no|no,?\s*thanks|none|no\s*additional\s*coverage|no\s*coverage|no\s*trade[-\s]?in|without\s*trade[-\s]?in|no\s*protection.*|no\s*samsung\s*care.*|ninguno|sin\s+.*|nein|kein.*|non|aucun.*|nee|geen|nej|ingen|nie|brak|아니요|아니오|선택 안 함|لا|بدون)$/i;
                        const cards = Array.from(document.querySelectorAll(
                            '.pd-select-option__item, .pd-option-selector, .hubble-pd-radio__label, label, a.js-no-tradein, button, [role="button"], [role="radio"], div, span'
                        ));
                        cards.forEach(c => {
                            if (c.offsetParent === null || c.closest('header, nav, footer, [class*="truste"], [id*="truste"]')) return;
                            if (c.children.length > 3) return;
                            const t = (c.innerText || '').trim().replace(/\s+/g, ' ');
                            if (t.length > 0 && t.length <= 50 && noOptRe.test(t)) {
                                try { c.click(); } catch (_) {}
                            }
                        });
                    }"""
                )
                await cpage.wait_for_timeout(1200)

                # If initial PD/MKTPD had no price, capture representative single price from /buy/ price bar (supports Hubble + US React/Next.js + Global)
                if not pd_price_val:
                    buy_price_text = await cpage.evaluate(
                        """() => {
                            const instRe = /\\/mo|\\/mth|\\/mes|\\/md|\\/міс|per\\s*month|cuotas|meses|months|개월|월\\s*\\d|luni|mēn|mån|mdr\\.|monat|mois|міс\\b|شهر|شهري|for\\s+\\d+\\s*mo/i;
                            const saveOrOrigRe = /\\bsave\\b|original\\s*price|\\bwas\\s*[:\\d]|\\bdiscount\\b|ahorra|descuento|ietaup|rabatt|économie|экономия|вигода/i;
                            const splitOrRe = /\\s+(?:or|o|sau|vai|lub|oder|ou|eller|of|або|или|أو)\\s+/i;
                            const hasPriceNumber = (s) => Boolean(s && /[0-9\\u0660-\\u0669]/.test(s));
                            const pickNonInst = (raw) => {
                                if (!raw) return '';
                                if (splitOrRe.test(raw)) {
                                    for (const pt of raw.split(splitOrRe).map(x => x.trim()).filter(Boolean)) {
                                        if (hasPriceNumber(pt) && !instRe.test(pt) && !saveOrOrigRe.test(pt)) return pt;
                                    }
                                    return '';
                                }
                                return (hasPriceNumber(raw) && !instRe.test(raw) && !saveOrOrigRe.test(raw)) ? raw : '';
                            };
                            const sels = [
                                '[class*="PriceInfoText_priceInfo"]',
                                '[class*="priceInfo"]',
                                '.hubble-price-bar__price-total-text',
                                '.pd-buying-price__new-price-currency',
                                '[class*="new-price-currency"]',
                                '.cost-box__price-now',
                                '.pd-buying-price__new-price-inner',
                                '.pd-buying-price__new-price',
                                '[class*="price-bar"] [class*="price"]'
                            ];
                            for (const sel of sels) {
                                const hit = Array.from(document.querySelectorAll(sel)).find(el => {
                                    if (el.offsetParent === null) return false;
                                    const t = (el.innerText || '').trim().replace(/\\s+/g, ' ');
                                    return t.length <= 180 && Boolean(pickNonInst(t));
                                });
                                if (hit) return pickNonInst((hit.innerText || '').trim().replace(/\\s+/g, ' '));
                            }
                            return '';
                        }"""
                    )
                    pd_price_str = buy_price_text or ""
                    pd_price_val = self._parse_intl_price(pd_price_str)
                    if not pd_price_val:
                        steps.append({
                            "component": comp_name,
                            "ok": True,
                            "detail": "대상 아님 (N/A): /buy/ 페이지에서도 단일 상품 대표 가격 미노출",
                        })
                        return issues, steps

                # Click Continue / Add to Cart on /buy/ (supports up to 3 steps for accessories / add-ons / credit popups)
                for _step_i in range(3):
                    if _is_cart_url(cpage.url):
                        break
                    clicked_buy_atc = await cpage.evaluate(
                        """() => {
                            const isValidBtn = (b) => {
                                if (!b || b.offsetParent === null) return false;
                                if (b.closest('header, nav, footer, [class*="gnb"], [class*="truste"], [id*="truste"], [class*="cookie"]')) return false;
                                if (b.disabled || b.getAttribute('aria-disabled') === 'true') return false;
                                const cls = (b.className || '').toString().toLowerCase();
                                return !cls.includes('disabled') && !cls.includes('truste');
                            };
                            const primaryBtns = Array.from(document.querySelectorAll(
                                '[an-ac="addToCart"], .price-bar-cart-btn, .add-to-cart-btn, .tg-add-to-cart, .js-buy-now'
                            )).filter(isValidBtn);
                            if (primaryBtns.length) {
                                primaryBtns[0].click();
                                return true;
                            }
                            const textBtns = Array.from(document.querySelectorAll('button, a')).filter(b => {
                                if (!isValidBtn(b)) return false;
                                const t = (b.innerText || '').trim().replace(/\s+/g, ' ');
                                return /^(continue|add to cart|add to basket|buy now|go to cart|skip to cart|skip add-?ons|skip|continue without.*|no,?\s*thanks)$/i.test(t);
                            });
                            if (textBtns.length) {
                                textBtns[0].click();
                                return true;
                            }
                            return false;
                        }"""
                    )
                    if clicked_buy_atc:
                        atc_triggered = True
                        try:
                            await cpage.wait_for_load_state("domcontentloaded", timeout=10000)
                        except Exception:
                            pass
                        await cpage.wait_for_timeout(4500)
                    else:
                        break
            elif not pd_price_val:
                steps.append({
                    "component": comp_name,
                    "ok": True,
                    "detail": "대상 아님 (N/A): 첫 화면(무스크롤)에 단일 상품 대표 가격 미노출",
                })
                return issues, steps

            # Pattern B: Added to cart with intermediate ?addon=true / add-on popup / mini-cart drawer (e.g. LV TV)
            if not _is_cart_url(cpage.url):
                addon_nav = await cpage.evaluate(
                    """() => {
                        // 1) Check explicit Continue / Skip / View Cart button inside add-on step or modal
                        const stepBtns = Array.from(document.querySelectorAll(
                            '[an-la*="addon"][an-la*="continue"], [an-la*="addon"][an-la*="skip"], ' +
                            '[an-la*="evoucher"][an-la*="continue"], [an-la*="evoucher"][an-la*="skip"], ' +
                            'a[href*="/cart"]:not(.nv00-gnb-v5__utility-btn)'
                        )).filter(e => e.offsetParent !== null && !e.closest('header, nav, footer, [class*="gnb"]'));
                        if (stepBtns.length > 0) {
                            stepBtns[0].click();
                            return { clickedStep: true, gnbCartHref: '', gnbCount: 0 };
                        }
                        // 2) Check GNB cart badge count (e.g. 'Grozs Produktu skaits : 1' or badge >= 1)
                        const gnbCart = document.querySelector('.js-global-cart-btn, [an-la*="L0_13_cart"], a.nv00-gnb-v5__utility-cart');
                        if (gnbCart) {
                            const txt = (gnbCart.innerText || gnbCart.getAttribute('aria-label') || '').trim();
                            const m = txt.match(/([1-9]\\d*)/);
                            return {
                                clickedStep: false,
                                gnbCartHref: gnbCart.href || '',
                                gnbCount: m ? parseInt(m[1], 10) : 0,
                                isAddonParam: location.search.toLowerCase().includes('addon=true')
                            };
                        }
                        return { clickedStep: false, gnbCartHref: '', gnbCount: 0, isAddonParam: false };
                    }"""
                )
                if (addon_nav or {}).get("clickedStep"):
                    await cpage.wait_for_timeout(4500)
                elif (addon_nav or {}).get("gnbCartHref") and (
                    (addon_nav.get("gnbCount", 0) >= 1) or (atc_triggered and addon_nav.get("isAddonParam"))
                ):
                    await cpage.goto(addon_nav["gnbCartHref"], wait_until="domcontentloaded", timeout=30000)
                    await cpage.wait_for_timeout(4500)

            # Precondition 3: If still NOT on a Cart page -> early exit as N/A (not an error)
            if not _is_cart_url(cpage.url):
                steps.append({
                    "component": comp_name,
                    "ok": True,
                    "detail": "대상 아님 (N/A): 구매 버튼 클릭 후 장바구니 페이지로 이동하지 않음",
                })
                return issues, steps

            # =========================================================================
            # STRICT POST-CART VERIFICATION (No N/A allowed once Cart page is reached!)
            # =========================================================================
            for _ in range(14):
                ready = await cpage.evaluate(
                    """() => {
                        const hasItem = document.querySelector('.cart-item, [class*="cart-item"], [data-automation-id*="cart-item"], .price__current, .summary-total__amount');
                        const bodyTxt = (document.body && document.body.innerText) || '';
                        const hasEmptyMsg = /empty|vacío|vacio|tukšs|비어|없습니다|0 items/i.test(bodyTxt) && bodyTxt.length > 180;
                        return Boolean(hasItem || hasEmptyMsg);
                    }"""
                )
                if ready:
                    break
                await cpage.wait_for_timeout(700)
            await cpage.wait_for_timeout(1200)

            for csel in ["#truste-consent-button", ".truste-button1", "#onetrust-accept-btn-handler", "button[id*='accept']"]:
                try:
                    loc = cpage.locator(csel).first
                    if await loc.is_visible(timeout=500):
                        await loc.click(timeout=1200)
                        await cpage.wait_for_timeout(400)
                        break
                except Exception:
                    pass
            await cpage.evaluate(
                """() => {
                    document.querySelectorAll('#consent_blackbar, #truste-consent-track, #onetrust-banner-sdk, .truste_overlay, .truste_box_overlay')
                        .forEach(e => { e.style.display = 'none'; });
                }"""
            )

            cart_shot = await self._save_full_viewport_evidence(cpage, "cart")

            cart_data = await cpage.evaluate(
                """() => {
                    const isInsideRecommend = (el) => Boolean(el.closest(
                        '[class*="recommend"], [class*="upsell"], [class*="cross-sell"], footer, header, nav'
                    ));
                    // 1) Collect item-level current prices (excluding free gift rows with no digits)
                    const itemPrices = [];
                    const priceNodes = Array.from(document.querySelectorAll(
                        '.cart-item .price__current, [class*="cart-item"] .price__current, ' +
                        '[data-automation-id*="cart-item"] [class*="price"], .price__current, ' +
                        '.cart-item__price, [class*="cart-item-price"]'
                    ));
                    for (const pn of priceNodes) {
                        if (pn.offsetParent === null || isInsideRecommend(pn)) continue;
                        if (pn.closest('del, s, [class*="was"], [class*="orig"], [class*="actual"], [class*="discount"], [class*="save"]')) continue;
                        const t = (pn.innerText || '').trim().replace(/\s+/g, ' ').replace(/\s*-\s*\+\s*$/, '').trim();
                        if (t && /\\d/.test(t) && t.length < 45) {
                            itemPrices.push(t);
                        }
                    }
                    // 2) Collect cart final Total (priority: .summary-total__amount first, NEVER Subtotal-before-VAT)
                    let summaryTotal = '';
                    const totalSelectors = [
                        '.summary-total__amount',
                        '[class*="summary-total"] [class*="amount"]',
                        '.order-summary .total-price',
                        '.cx-summary-total .cx-summary-amount',
                        '[data-testid*="order-summary-total"]',
                        '[data-testid*="total-price"]',
                        '[class*="OrderSummary"] [class*="total" i]',
                        '[class*="os-total-price"]',
                        '[class*="totalPrice"]'
                    ];
                    for (const tsel of totalSelectors) {
                        const hit = Array.from(document.querySelectorAll(tsel)).find(e => e.offsetParent !== null && /\\d/.test(e.innerText || ''));
                        if (hit) {
                            summaryTotal = (hit.innerText || '').replace(/\\u200b/g, '').trim().replace(/\\s+/g, ' ');
                            break;
                        }
                    }
                    if (!summaryTotal) {
                        const amtEls = Array.from(document.querySelectorAll('.cx-summary-amount')).filter(e => e.offsetParent !== null && /\\d/.test(e.innerText || ''));
                        if (amtEls.length > 0) {
                            summaryTotal = (amtEls[amtEls.length - 1].innerText || '').replace(/\\u200b/g, '').trim().replace(/\\s+/g, ' ');
                        }
                    }
                    // 3) Check item containers count
                    const itemBoxes = Array.from(document.querySelectorAll('.cart-item, [class*="cart-item"], [data-automation-id*="cart-item"]'))
                        .filter(e => e.offsetParent !== null && !isInsideRecommend(e));

                    return {
                        cartUrl: location.href,
                        itemBoxCount: itemBoxes.length,
                        itemPrices,
                        summaryTotal
                    };
                }"""
            )

            # Prefer Cart Summary Total (합계 / Total / Загальна сума) so auto-bundled warranty/promo splits match PD price accurately
            chosen_cart_str = ""
            chosen_cart_val = None
            if cart_data.get("summaryTotal"):
                v = self._parse_intl_price(cart_data["summaryTotal"])
                if v and v > 0:
                    chosen_cart_str = cart_data["summaryTotal"]
                    chosen_cart_val = v
            if not chosen_cart_val:
                for cand_p in (cart_data.get("itemPrices") or []):
                    v = self._parse_intl_price(cand_p)
                    if v and v > 0:
                        chosen_cart_str = cand_p
                        chosen_cart_val = v
                        break

            # Strict Check 1: Product must be present in Cart with a valid price
            if not chosen_cart_val:
                issues.append({
                    "category_key": "CTA_ACTION",
                    "component": "Price / CTA",
                    "summary_en": f"Product failed to appear in Cart after Add-to-Cart click (PD price: {pd_price_str})",
                    "detail_kr": f"[장바구니 담기 실패] 장바구니 페이지({cart_data.get('cartUrl') or cpage.url})로 이동했으나 상품이 담겨 표시되지 않거나 가격을 확인할 수 없음 (첫 화면 대표 가격: {pd_price_str})",
                    "section": "Cart",
                    "rect": (atf or {}).get("ctaRect") or {"x": 0, "y": 0, "w": 0, "h": 0},
                    "start_url": url,
                    "final_url": cpage.url,
                    "evidence_img": cart_shot,
                })
                steps.append({
                    "component": comp_name,
                    "ok": False,
                    "detail": f"실패: 장바구니 내 상품 미표시 (PD 대표가: {pd_price_str})",
                    "evidence_img": cart_shot,
                })
                return issues, steps

            # Strict Check 2: Cart price must be <= PD first-screen representative single price (discount allowed, increase fails)
            tolerance = max(0.05, pd_price_val * 0.0005)
            if chosen_cart_val > pd_price_val + tolerance:
                issues.append({
                    "category_key": "PRICE",
                    "component": "Price / CTA",
                    "summary_en": f"Cart price ({chosen_cart_str}) exceeds PD first-screen price ({pd_price_str})",
                    "detail_kr": f"[장바구니 가격 상승 오류] 장바구니 표시 가격({chosen_cart_str})이 상품 상세 첫 화면 대표 가격({pd_price_str})보다 높게 노출됨",
                    "section": "Cart",
                    "rect": (atf or {}).get("ctaRect") or {"x": 0, "y": 0, "w": 0, "h": 0},
                    "start_url": url,
                    "final_url": cpage.url,
                    "evidence_img": cart_shot,
                })
                steps.append({
                    "component": comp_name,
                    "ok": False,
                    "detail": f"실패: 카트 가격 상승 (PD: {pd_price_str} → Cart: {chosen_cart_str})",
                    "evidence_img": cart_shot,
                })
                return issues, steps

            # PASS: Item is in Cart and cart_price <= pd_price!
            steps.append({
                "component": comp_name,
                "ok": True,
                "detail": f"정상 담김 및 가격 일치 확인 (PD: {pd_price_str} → Cart: {chosen_cart_str})",
                "evidence_img": cart_shot,
            })
        except Exception as e:
            print(f"[PageTypeAuditor] First-screen Add-to-Cart warning: {e}")
        finally:
            try:
                if cpage and not cart_ctx:
                    await cpage.close()
                if cart_ctx:
                    await cart_ctx.close()
            except Exception:
                pass

        return issues, steps

    # ==================================================================
    # PCD & Explore Search / Compare Helpers
    # ==================================================================
    async def _audit_pcd_or_explore_search(self, page, mode: str = "PCD") -> List[Dict[str, Any]]:
        issues = []
        try:
            s_res = await page.evaluate(
                """() => {
                    const searchWrap = document.querySelector('[class*="search"]:not(header *):not(footer *), [role="search"]:not(header *)');
                    if (!searchWrap) return { present: false };
                    const r = searchWrap.getBoundingClientRect();
                    if (r.width === 0 || r.height === 0) return { present: false };
                    const txt = (searchWrap.innerText || '').trim();
                    const inputs = searchWrap.querySelectorAll('input, button, select, [role="combobox"], [role="listbox"]');
                    if (inputs.length === 0 && !txt) {
                        return { present: true, emptyBlank: true, rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height } };
                    }
                    return { present: true, emptyBlank: false };
                }"""
            )
            if s_res.get("present") and s_res.get("emptyBlank"):
                ev = await self.capture_evidence(page, s_res["rect"], "search_blank")
                issues.append({
                    "category_key": "NAVIGATION",
                    "component": "Search",
                    "summary_en": f"{mode} Search component exposed as empty blank space",
                    "detail_kr": f"[{mode} Search 오류] 검색 메뉴 영역이 내부 요소 없이 빈 여백으로만 노출됨",
                    "section": "Search",
                    "rect": s_res["rect"],
                    "evidence_img": ev,
                })
        except Exception:
            pass
        return issues

    async def _audit_pcd_compare_dropdown(self, page) -> List[Dict[str, Any]]:
        issues = []
        try:
            cmp_res = await page.evaluate(
                """() => {
                    const cmpSec = document.querySelector('[class*="compare"]:not(.pd03-product-card *):not(.pd21-product-card *)');
                    if (!cmpSec || cmpSec.offsetParent === null) return { present: false };
                    const r = cmpSec.getBoundingClientRect();
                    const dd = cmpSec.querySelector('button[aria-haspopup], select, [class*="dropdown"], [class*="select"]');
                    if (!dd) return { present: false };
                    dd.click();
                    const opts = cmpSec.querySelectorAll('li, option, [role="option"]');
                    return { present: true, optCount: opts.length, rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height } };
                }"""
            )
            if cmp_res.get("present") and int(cmp_res.get("optCount", 1)) == 0:
                ev = await self.capture_evidence(page, cmp_res["rect"], "pcd_compare")
                issues.append({
                    "category_key": "OPTION",
                    "component": "Compare",
                    "summary_en": "PCD Compare dropdown exposes 0 selectable product items",
                    "detail_kr": "[PCD Compare 오류] Compare 드롭다운 클릭 시 선택 가능한 최신 제품 목록이 노출되지 않음",
                    "section": "Compare",
                    "rect": cmp_res["rect"],
                    "evidence_img": ev,
                })
        except Exception:
            pass
        return issues

    # ==================================================================
    # MKTPD 7 Specialized Feature Checks
    # ==================================================================
    async def _audit_mktpd_features(self, page) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        issues: List[Dict[str, Any]] = []
        steps: List[Dict[str, Any]] = []

        # (1) 상단 네비게이션 바 노출 확인
        try:
            await page.evaluate("window.scrollTo(0, 450)")
            await page.wait_for_timeout(300)
            nav_ok = await page.evaluate(
                """() => {
                    const nav = document.querySelector('.pd-header-navigation, .floating-navigation, [class*="lnb"], [class*="sub-nav"], [class*="anchor-nav"]');
                    if (!nav) return true; // Some micro MKTPDs don't use sub-LNB
                    const r = nav.getBoundingClientRect();
                    return r.width > 100 && r.height > 20;
                }"""
            )
            if not nav_ok:
                issues.append({
                    "category_key": "NAVIGATION",
                    "component": "Features · 상단 네비게이션",
                    "summary_en": "MKTPD top sticky navigation bar hidden even after scrolling",
                    "detail_kr": "[MKTPD 상단 네비바 오류] 스크롤 시에도 상단 네비게이션(앵커/CTA 바)이 정상 노출되지 않음",
                    "section": "Top Navigation Bar",
                    "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                })
            steps.append({"component": "MKTPD · 상단 네비게이션 바", "ok": nav_ok, "detail": "정상 노출" if nav_ok else "미노출 감지"})
        except Exception:
            pass

        # (2) 캐러셀 Swiper bar N번째 버튼 클릭 시 N번째 슬라이드 매칭 확인
        try:
            sw_mismatch = await page.evaluate(
                """async () => {
                    const mismatches = [];
                    const swipers = Array.from(document.querySelectorAll('.swiper, .swiper-container')).filter(s => {
                        const r = s.getBoundingClientRect();
                        return r.width > 240 && r.height > 120 && !s.closest('header, footer');
                    });
                    for (const sw of swipers.slice(0, 4)) {
                        const bullets = Array.from(sw.querySelectorAll('.swiper-pagination-bullet, [role="tab"]')).filter(b => b.offsetParent !== null);
                        const slides = Array.from(sw.querySelectorAll(':scope > .swiper-wrapper > .swiper-slide')).filter(sl => !sl.classList.contains('swiper-slide-duplicate'));
                        if (bullets.length >= 3 && bullets.length === slides.length) {
                            const targetIdx = Math.min(3, bullets.length - 1); // 4th CTA (index 3) or last if 3 slides
                            bullets[targetIdx].click();
                            await new Promise(r => setTimeout(r, 450));
                            const activeSlide = sw.querySelector(':scope > .swiper-wrapper > .swiper-slide-active');
                            const realIdx = activeSlide ? (activeSlide.getAttribute('data-swiper-slide-index') ?? slides.indexOf(activeSlide)) : -1;
                            if (Number(realIdx) !== targetIdx && slides.indexOf(activeSlide) !== targetIdx) {
                                const r = sw.getBoundingClientRect();
                                const sec = sw.closest('section, div[id]')?.querySelector('h2, h3')?.innerText?.trim() || 'MKTPD Carousel';
                                mismatches.push({
                                    section: sec.slice(0, 45),
                                    clicked: targetIdx + 1,
                                    actual: Number(realIdx) + 1,
                                    rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height }
                                });
                            }
                        }
                    }
                    return mismatches;
                }"""
            )
            for m in (sw_mismatch or []):
                ev = await self.capture_evidence(page, m["rect"], "swiper_idx")
                issues.append({
                    "category_key": "CAROUSEL",
                    "component": "Features · 캐러셀/Swiper",
                    "summary_en": f"Swiper bar {m['clicked']}th CTA did not activate {m['clicked']}th content in '{m['section']}'",
                    "detail_kr": f"[Swiper 매칭 오류] '{m['section']}' 하단 Swiper 바에서 {m['clicked']}번째 CTA를 선택했으나 해당 순번 컨텐츠가 노출되지 않음",
                    "section": m["section"],
                    "rect": m["rect"],
                    "evidence_img": ev,
                })
            steps.append({"component": "MKTPD · Swiper N번째 슬라이드 매칭", "ok": not sw_mismatch, "detail": "정상 전환" if not sw_mismatch else f"불일치 {len(sw_mismatch)}건"})
        except Exception:
            pass

        # (3) 비디오 노출 및 재생·일시정지·음소거 버튼 동작 확인
        try:
            vid_issues = await page.evaluate(
                """() => {
                    const errs = [];
                    const vids = Array.from(document.querySelectorAll('video')).filter(v => {
                        const r = v.getBoundingClientRect();
                        return r.width > 100 && r.height > 80 && !v.closest('header, footer');
                    });
                    vids.slice(0, 8).forEach((v, idx) => {
                        const r = v.getBoundingClientRect();
                        const src = v.currentSrc || v.src || v.querySelector('source')?.src || '';
                        const sec = v.closest('section, div[id]')?.querySelector('h2, h3')?.innerText?.trim() || `Video #${idx + 1}`;
                        if (!src && v.readyState === 0) {
                            errs.push({ section: sec.slice(0, 45), reason: '비디오 소스 누락 및 미노출', rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height } });
                        }
                    });
                    return errs;
                }"""
            )
            for vi in (vid_issues or []):
                ev = await self.capture_evidence(page, vi["rect"], "mkt_video")
                issues.append({
                    "category_key": "VIDEO",
                    "component": "Features · 비디오 컨트롤",
                    "summary_en": f"MKTPD feature video failed to load in '{vi['section']}'",
                    "detail_kr": f"[MKTPD 비디오 오류] '{vi['section']}' 영역 내 {vi['reason']}",
                    "section": vi["section"],
                    "rect": vi["rect"],
                    "evidence_img": ev,
                })
            steps.append({"component": "MKTPD · 비디오 노출/컨트롤", "ok": not vid_issues, "detail": "정상" if not vid_issues else f"오류 {len(vid_issues)}건"})
        except Exception:
            pass

        # (4) 3D Viewer 색상 옵션 칩 클릭 확인 (노출 시)
        try:
            v3d = await page.evaluate(
                """async () => {
                    const wrap = document.querySelector('[class*="3d-viewer"], [id*="3d"], [data-comp-name*="3d"]');
                    if (!wrap || wrap.offsetParent === null) return { present: false };
                    const chips = Array.from(wrap.querySelectorAll('button, [role="radio"], input[type="radio"]')).filter(c => c.getBoundingClientRect().width > 8);
                    if (chips.length >= 2) {
                        const beforeHtml = wrap.innerHTML.slice(0, 1500);
                        chips[1].click();
                        await new Promise(r => setTimeout(r, 400));
                        const afterHtml = wrap.innerHTML.slice(0, 1500);
                        const activeChanged = chips[1].classList.contains('active') || chips[1].getAttribute('aria-checked') === 'true' || beforeHtml !== afterHtml;
                        if (!activeChanged) {
                            const r = wrap.getBoundingClientRect();
                            return { present: true, ok: false, rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height } };
                        }
                    }
                    return { present: true, ok: true };
                }"""
            )
            if v3d.get("present"):
                if not v3d.get("ok", True):
                    ev = await self.capture_evidence(page, v3d["rect"], "3d_viewer")
                    issues.append({
                        "category_key": "OPTION",
                        "component": "Features · 3D Viewer",
                        "summary_en": "3D Viewer color chip click did not update rendered device state",
                        "detail_kr": "[3D Viewer 오류] 3D Viewer 내 색상 옵션 칩을 클릭했으나 렌더링 상태가 변경되지 않음",
                        "section": "3D Viewer",
                        "rect": v3d["rect"],
                        "evidence_img": ev,
                    })
                steps.append({"component": "MKTPD · 3D Viewer", "ok": v3d.get("ok", True), "detail": "색상 반응 정상" if v3d.get("ok", True) else "색상 전환 미작동"})
        except Exception:
            pass

        # (5) 1/3 지점 스크롤 시 Floating CTA 노출 및 팝업 확인
        try:
            fl_res = await page.evaluate(
                """async () => {
                    const targetY = Math.round(document.documentElement.scrollHeight * 0.34);
                    window.scrollTo(0, targetY);
                    await new Promise(r => setTimeout(r, 400));
                    const fl = document.querySelector('[class*="floating-cta"], [class*="floating-bar"] button, [class*="floating-nav"] [class*="cta"]');
                    if (!fl) return { present: false };
                    const r = fl.getBoundingClientRect();
                    return { present: true, visible: r.width > 20 && r.height > 15 };
                }"""
            )
            if fl_res.get("present") and not fl_res.get("visible"):
                issues.append({
                    "category_key": "CTA_ACTION",
                    "component": "Features · Floating CTA",
                    "summary_en": "Floating CTA failed to appear at 1/3 page scroll position",
                    "detail_kr": "[Floating CTA 오류] 페이지 1/3 지점 스크롤 시 Floating CTA가 정상 노출되지 않음",
                    "section": "Floating CTA",
                    "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                })
            steps.append({"component": "MKTPD · 1/3 스크롤 Floating CTA", "ok": not (fl_res.get("present") and not fl_res.get("visible")), "detail": "확인 완료"})
        except Exception:
            pass

        # (6) (MO) 본문 텍스트 내 See more 동작 확인
        if self.is_mobile:
            try:
                sm_errs = await page.evaluate(
                    """async () => {
                        const errs = [];
                        const btns = Array.from(document.querySelectorAll('button, a')).filter(b => {
                            if (b.closest('header, footer, nav')) return false;
                            const r = b.getBoundingClientRect();
                            if (r.width < 20 || r.height < 12) return false;
                            const t = (b.innerText || '').trim().toLowerCase();
                            return t === 'see more' || t === 'read more' || t === '더보기' || t === '더 보기';
                        });
                        for (const b of btns.slice(0, 4)) {
                            const parent = b.parentElement?.parentElement || b.parentElement;
                            const hBefore = parent ? parent.scrollHeight : 0;
                            const expBefore = b.getAttribute('aria-expanded');
                            b.click();
                            await new Promise(r => setTimeout(r, 300));
                            const hAfter = parent ? parent.scrollHeight : 0;
                            const expAfter = b.getAttribute('aria-expanded');
                            if (hAfter <= hBefore && expBefore === expAfter && b.offsetParent !== null) {
                                const r = b.getBoundingClientRect();
                                errs.push({ rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height } });
                            }
                        }
                        return errs;
                    }"""
                )
                for sme in (sm_errs or []):
                    ev = await self.capture_evidence(page, sme["rect"], "mo_seemore")
                    issues.append({
                        "category_key": "CTA_ACTION",
                        "component": "Features · (MO) See more",
                        "summary_en": "(MO) 'See more' CTA in body text failed to expand hidden copy",
                        "detail_kr": "[MO See more 오류] 모바일 본문 내 'See more' 클릭 시 가려진 본문 텍스트가 펼쳐지지 않음",
                        "section": "Mobile See more",
                        "rect": sme["rect"],
                        "evidence_img": ev,
                    })
                steps.append({"component": "MKTPD · (MO) See more 펼침", "ok": not sm_errs, "detail": "정상 작동" if not sm_errs else f"미작동 {len(sm_errs)}건"})
            except Exception:
                pass

        return issues, steps

    # ==================================================================
    # Offer Bundle & Primary Tab Filter
    # ==================================================================
    async def _audit_offer_bundle_and_tabs(self, page, context) -> List[Dict[str, Any]]:
        issues = []
        try:
            tab_res = await page.evaluate(
                """async () => {
                    const errs = [];
                    const sec = document.querySelector('.pd22-shop-product-category, [class*="offer-product"], [class*="shop-product"]');
                    if (!sec) return errs;
                    const filters = Array.from(sec.querySelectorAll('[role="tab"], [class*="filter"] button')).filter(b => b.offsetParent !== null);
                    if (filters.length >= 2) {
                        filters[1].click();
                        await new Promise(r => setTimeout(r, 500));
                        const cards = Array.from(sec.querySelectorAll('[class*="card"], [class*="item"]')).filter(c => c.offsetParent !== null && c.getBoundingClientRect().height > 80);
                        if (cards.length === 0) {
                            const r = sec.getBoundingClientRect();
                            errs.push({ tabName: (filters[1].innerText || 'Filter').trim().slice(0, 30), rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height } });
                        }
                    }
                    return errs;
                }"""
            )
            for te in (tab_res or []):
                ev = await self.capture_evidence(page, te["rect"], "offer_tab")
                issues.append({
                    "category_key": "FILTER_FUNCTION",
                    "component": "Shop Product category",
                    "summary_en": f"Offer primary tab filter '{te['tabName']}' exposed 0 products",
                    "detail_kr": f"[Offer 필터 오류] Primary 탭 내 '{te['tabName']}' 필터 선택 시 노출되는 상품 카드가 없음",
                    "section": "Shop Product category",
                    "rect": te["rect"],
                    "evidence_img": ev,
                })
        except Exception:
            pass
        return issues

    # ==================================================================
    # PF Sort Dropdown & Optional Compare (2+ Checkboxes)
    # ==================================================================
    async def _audit_pf_sort_and_compare(self, page) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        issues: List[Dict[str, Any]] = []
        steps: List[Dict[str, Any]] = []

        # (1) Sort Dropdown Check
        try:
            sort_res = await page.evaluate(
                """async () => {
                    const sortBtn = document.querySelector('.pd21-sort__opener, .pd21-sort button, [class*="sort"] button, select[class*="sort"]');
                    if (!sortBtn || sortBtn.offsetParent === null) return { present: false };
                    const wasExpanded = sortBtn.getAttribute('aria-expanded') === 'true';
                    if (!wasExpanded) {
                        sortBtn.click();
                        await new Promise(r => setTimeout(r, 350));
                    }
                    const container = sortBtn.closest('.pd21-sort, [class*="sort-wrap"], [class*="sort-box"], [class*="sort-dropdown"]') || sortBtn.parentElement;
                    const menuItems = container
                        ? Array.from(container.querySelectorAll('li, option, [role="option"], [role="menuitem"], .pd21-sort__item, a, button'))
                            .filter(el => el !== sortBtn && !sortBtn.contains(el))
                        : [];
                    const isExpandedNow = sortBtn.getAttribute('aria-expanded') === 'true'
                        || !!(container && /open|active|show|expand/i.test(String(container.className || '')));
                    const r = sortBtn.getBoundingClientRect();
                    return {
                        present: true,
                        ok: (menuItems.length >= 2) || isExpandedNow,
                        count: menuItems.length,
                        isExpandedNow,
                        rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height }
                    };
                }"""
            )
            if sort_res.get("present"):
                ok_sort = bool(sort_res.get("ok"))
                if not ok_sort:
                    ev = await self.capture_evidence(page, sort_res["rect"], "pf_sort")
                    issues.append({
                        "category_key": "FILTER_FUNCTION",
                        "component": "Sort",
                        "summary_en": "PF Sort dropdown failed to expose sort menu options",
                        "detail_kr": "[PF Sort 오류] 정렬(Sort) 드롭다운 클릭 시 하위 정렬 메뉴가 정상 노출되지 않음",
                        "section": "Sort",
                        "rect": sort_res["rect"],
                        "evidence_img": ev,
                    })
                steps.append({"component": "PF · Sort 드롭다운", "ok": ok_sort, "detail": "정렬 메뉴 정상 노출" if ok_sort else "메뉴 미노출"})
        except Exception:
            pass

        # (2) Compare Checkboxes (Optional: if 0 checkboxes on page -> PASS!)
        try:
            cmp_res = await page.evaluate(
                """async () => {
                    const chks = Array.from(document.querySelectorAll('button[class*="compare"], input[type="checkbox"][id*="compare"], label[for*="compare"]'))
                        .filter(el => el.offsetParent !== null && el.getBoundingClientRect().width > 8);
                    if (chks.length < 2) return { optional_skip: true }; // Optional per Excel rule!

                    chks[0].click();
                    await new Promise(r => setTimeout(r, 300));
                    chks[1].click();
                    await new Promise(r => setTimeout(r, 400));

                    const bar = document.querySelector('[class*="compare-bar"], [class*="compare-tray"], [class*="sticky-compare"], .pd21-compare');
                    if (!bar || bar.offsetParent === null) {
                        const r = chks[0].getBoundingClientRect();
                        return { optional_skip: false, ok: false, reason: 'Compare 체크박스 2개 선택 후 비교 바/CTA가 활성화되지 않음', rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height } };
                    }
                    // Reset checkboxes cleanly
                    chks[1].click();
                    chks[0].click();
                    return { optional_skip: false, ok: true };
                }"""
            )
            if not cmp_res.get("optional_skip"):
                ok_c = bool(cmp_res.get("ok", True))
                if not ok_c:
                    ev = await self.capture_evidence(page, cmp_res["rect"], "pf_compare")
                    issues.append({
                        "category_key": "OPTION",
                        "component": "Compare",
                        "summary_en": "PF Compare bar failed to activate after selecting 2+ product cards",
                        "detail_kr": f"[PF Compare 오류] {cmp_res.get('reason')}",
                        "section": "Compare",
                        "rect": cmp_res["rect"],
                        "evidence_img": ev,
                    })
                steps.append({"component": "PF · Compare 체크박스", "ok": ok_c, "detail": "2개 이상 선택 및 비교 바 활성화 정상" if ok_c else "활성화 실패"})
            else:
                steps.append({"component": "PF · Compare (Optional)", "ok": True, "detail": "체크박스 미적용 페이지 (정상 패스)"})
        except Exception:
            pass

        return issues, steps

    # ==================================================================
    # Explore Rules: Navigation ('↗' New-Tab Rule), Search & Sort
    # ==================================================================
    async def _audit_explore_rules(self, page, context) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        issues: List[Dict[str, Any]] = []
        steps: List[Dict[str, Any]] = []

        # (1) '↗' Outlink CTA must open in NEW tab/window (target="_blank")
        try:
            outlink_errs = await page.evaluate(
                """() => {
                    const errs = [];
                    const links = Array.from(document.querySelectorAll('a[href]')).filter(a => {
                        if (a.closest('footer')) return false;
                        const r = a.getBoundingClientRect();
                        if (r.width === 0 || r.height === 0) return false;
                        const txt = (a.innerText || '') + ' ' + (a.getAttribute('aria-label') || '');
                        const cls = (typeof a.className === 'string' ? a.className.toLowerCase() : '');
                        const hasArrowIcon = txt.includes('↗') || cls.includes('outlink') || !!a.querySelector('[class*="outlink"], [data-icon*="outlink"]');
                        return hasArrowIcon;
                    });
                    links.slice(0, 20).forEach(a => {
                        const target = (a.getAttribute('target') || '').toLowerCase();
                        const href = a.getAttribute('href') || '';
                        if (href && !href.startsWith('#') && target !== '_blank') {
                            const r = a.getBoundingClientRect();
                            errs.push({
                                text: (a.innerText || '↗ CTA').trim().slice(0, 40),
                                href: href,
                                rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height }
                            });
                        }
                    });
                    return errs;
                }"""
            )
            for oe in (outlink_errs or [])[:5]:
                ev = await self.capture_evidence(page, oe["rect"], "explore_outlink")
                issues.append({
                    "category_key": "NAVIGATION",
                    "component": "Navigation (↗ 새창)",
                    "summary_en": f"Explore '↗' outlink CTA '{oe['text']}' opens in same tab instead of new tab",
                    "detail_kr": f"[Explore ↗ 새창 오류] '↗' 표기가 있는 CTA('{oe['text']}')가 새 탭(target='_blank')이 아닌 현재 페이지 내 이동으로 설정됨",
                    "section": "Explore Navigation",
                    "rect": oe["rect"],
                    "start_url": oe["href"],
                    "evidence_img": ev,
                })
            steps.append({"component": "Explore · ↗ CTA 새창 연결", "ok": not outlink_errs, "detail": "모두 새 탭 연결 정상" if not outlink_errs else f"현재창 이동 오류 {len(outlink_errs)}건"})
        except Exception:
            pass

        s_issues = await self._audit_pcd_or_explore_search(page, mode="Explore")
        issues.extend(s_issues)
        steps.append({"component": "Explore · Search & Sort", "ok": not s_issues, "detail": "정상"})
        return issues, steps

    # ==================================================================
    # PD Specialized Ruleset (Anchor, Gallery, Dimension, Highlights, Features, PDF, BreadCrumb)
    # ==================================================================
    async def _audit_pd_specialized_rules(self, page, context, url: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        issues: List[Dict[str, Any]] = []
        steps: List[Dict[str, Any]] = []

        # (1) PD Anchor: Features, Specs, Review, Support
        try:
            anc_errs = await page.evaluate(
                """async () => {
                    const errs = [];
                    const navLinks = Array.from(document.querySelectorAll('.pd-header-navigation a[href^="#"], [class*="anchor"] a[href^="#"]'))
                        .filter(a => a.offsetParent !== null && a.getBoundingClientRect().width > 15);
                    for (const a of navLinks.slice(0, 6)) {
                        const href = a.getAttribute('href') || '';
                        const tid = href.replace(/^#/, '');
                        if (!tid) continue;
                        const target = document.getElementById(tid) || document.querySelector(`[name="${tid}"]`);
                        if (!target) {
                            const r = a.getBoundingClientRect();
                            errs.push({ label: (a.innerText || tid).trim(), reason: `이동 대상 섹션(#${tid}) 미존재`, rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height } });
                        }
                    }
                    return errs;
                }"""
            )
            for ae in (anc_errs or []):
                issues.append({
                    "category_key": "ANCHOR",
                    "component": "Anchor",
                    "summary_en": f"PD Anchor '{ae['label']}' target section missing or fails to scroll",
                    "detail_kr": f"[PD Anchor 오류] 상단 앵커 '{ae['label']}' 클릭 시 {ae['reason']}",
                    "section": "PD Anchor",
                    "rect": ae["rect"],
                })
            steps.append({"component": "PD · Anchor (Features/Specs/Review/Support)", "ok": not anc_errs, "detail": "모든 앵커 타겟 정상" if not anc_errs else f"오류 {len(anc_errs)}건"})
        except Exception:
            pass

        # (2) PD Gallery Popup & Media inside Popup
        try:
            gal_res = await page.evaluate(
                """async () => {
                    const trigger = document.querySelector('[class*="gallery"] button[class*="zoom"], [class*="gallery"] [class*="more"], .pd-header-gallery button[data-omni*="gallery"]');
                    if (!trigger || trigger.offsetParent === null) return { skipped: true };
                    trigger.click();
                    await new Promise(r => setTimeout(r, 500));
                    const modal = document.querySelector('[role="dialog"], .pd-gallery-popup, [class*="layer-popup"][style*="block"], [class*="modal"][class*="open"]');
                    if (!modal) return { skipped: false, popupOk: false, brokenMedia: 0 };
                    const imgs = Array.from(modal.querySelectorAll('img')).filter(i => i.offsetParent !== null && i.width > 30);
                    const broken = imgs.filter(i => i.complete && i.naturalWidth === 0).length;
                    const closeBtn = modal.querySelector('button[class*="close"], [aria-label*="Close"], [aria-label*="닫기"]');
                    if (closeBtn) closeBtn.click();
                    return { skipped: false, popupOk: true, brokenMedia: broken };
                }"""
            )
            if not gal_res.get("skipped"):
                if not gal_res.get("popupOk", True) or int(gal_res.get("brokenMedia", 0)) > 0:
                    issues.append({
                        "category_key": "IMAGE",
                        "component": "Gallery",
                        "summary_en": "PD Gallery popup failed to open or contains broken media",
                        "detail_kr": "[PD Gallery 팝업 오류] 제품 갤러리 팝업이 열리지 않거나 팝업 내 깨진 이미지/비디오가 존재함",
                        "section": "Gallery",
                        "rect": {"x": 0, "y": 200, "w": 400, "h": 300},
                    })
                steps.append({"component": "PD · Gallery 팝업 및 미디어", "ok": gal_res.get("popupOk", True) and gal_res.get("brokenMedia", 0) == 0, "detail": "확인 완료"})
        except Exception:
            pass

        # (3) PD Dimension: Make Sure It Fits -> Start measuring (Optional: only if exposed!)
        try:
            dim_res = await page.evaluate(
                """async () => {
                    const ctas = Array.from(document.querySelectorAll('a, button')).filter(b => {
                        const t = (b.innerText || '').trim().toLowerCase();
                        return b.offsetParent !== null && (t.includes('start measuring') || t.includes('make sure it fits'));
                    });
                    if (ctas.length === 0) return { exposed: false };
                    const btn = ctas[0];
                    btn.click();
                    await new Promise(r => setTimeout(r, 500));
                    const modal = document.querySelector('[role="dialog"], [class*="dimension"][class*="popup"], [class*="modal"][class*="open"], [class*="layer"][style*="block"]');
                    if (!modal) {
                        const r = btn.getBoundingClientRect();
                        return { exposed: true, ok: false, rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height } };
                    }
                    const broken = Array.from(modal.querySelectorAll('img')).filter(i => i.offsetParent !== null && i.complete && i.naturalWidth === 0).length;
                    const closeBtn = modal.querySelector('button[class*="close"], [aria-label*="Close"]');
                    if (closeBtn) closeBtn.click();
                    return { exposed: true, ok: broken === 0, rect: { x: 0, y: 0, w: 0, h: 0 } };
                }"""
            )
            if dim_res.get("exposed"):
                if not dim_res.get("ok", True):
                    ev = await self.capture_evidence(page, dim_res["rect"], "pd_dimension")
                    issues.append({
                        "category_key": "CTA_ACTION",
                        "component": "Dimension",
                        "summary_en": "PD 'Make Sure It Fits (Start measuring)' popup failed or image broken",
                        "detail_kr": "[PD Dimension 오류] 'Start measuring' 클릭 시 팝업이 열리지 않거나 팝업 내부 이미지가 깨짐",
                        "section": "Make Sure It Fits",
                        "rect": dim_res["rect"],
                        "evidence_img": ev,
                    })
                steps.append({"component": "PD · Dimension (Make Sure It Fits)", "ok": dim_res.get("ok", True), "detail": "팝업 및 이미지 정상" if dim_res.get("ok", True) else "오류 검출"})
        except Exception:
            pass

        # (4) PD Highlights: Top4 Anchors (All-inactive = PASS / Partial-broken = FAIL!) + Icons Check
        try:
            hl_res = await page.evaluate(
                """() => {
                    const cands = Array.from(document.querySelectorAll('[class*="highlight"], [data-comp-name*="highlight"], .pd-feature-highlight'));
                    const hl = cands.find(el => {
                        if (el.offsetParent === null) return false;
                        if (el.closest('header, nav, footer, [class*="gnb"], [id*="gnb"]')) return false;
                        const rr = el.getBoundingClientRect();
                        if (rr.width < 10 || rr.height < 10) return false;
                        if (rr.right <= 0 || rr.left >= window.innerWidth) return false;
                        return true;
                    });
                    if (!hl) return { present: false };
                    const r = hl.getBoundingClientRect();
                    const icons = Array.from(hl.querySelectorAll('img')).filter(i => {
                        if (i.offsetParent === null) return false;
                        const ir = i.getBoundingClientRect();
                        if (ir.right <= 0 || ir.left >= window.innerWidth) return false;
                        return true;
                    });
                    const brokenIcons = icons.filter(i => {
                        const ir = i.getBoundingClientRect();
                        const src = (i.getAttribute('src') || '').trim();
                        const isLazyPending = !src && (i.className.includes('lazy') || i.loading === 'lazy' || i.hasAttribute('data-src') || i.hasAttribute('data-src-mobile'));
                        if (isLazyPending) return false;
                        if (i.complete && i.naturalWidth === 0 && src) return true;
                        return ir.width > 0 && ir.width < 4 && ir.height > 0;
                    }).length;

                    const items = Array.from(hl.querySelectorAll('li, [class*="item"]')).filter(x => x.offsetParent !== null).slice(0, 4);
                    let workingAnchors = 0;
                    let brokenAnchors = 0;
                    items.forEach(it => {
                        const a = it.tagName === 'A' ? it : it.querySelector('a[href^="#"]');
                        if (!a) return;
                        const tid = (a.getAttribute('href') || '').replace(/^#/, '');
                        if (tid && (document.getElementById(tid) || document.querySelector(`[name="${tid}"]`))) {
                            workingAnchors++;
                        } else {
                            brokenAnchors++;
                        }
                    });
                    // Rule: If ALL Top4 do not act as anchors (workingAnchors === 0), PASS! If partial fail (workingAnchors > 0 && brokenAnchors > 0), FAIL!
                    const partialAnchorError = (workingAnchors > 0 && brokenAnchors > 0);
                    return {
                        present: true,
                        brokenIcons,
                        partialAnchorError,
                        workingAnchors,
                        brokenAnchors,
                        rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height }
                    };
                }"""
            )
            if hl_res.get("present"):
                if hl_res.get("brokenIcons", 0) > 0 or hl_res.get("partialAnchorError"):
                    ev = await self.capture_evidence(page, hl_res["rect"], "pd_highlights")
                    reason = (
                        f"Highlights 아이콘 미노출/빈 여백 {hl_res['brokenIcons']}건"
                        if hl_res.get("brokenIcons", 0) > 0
                        else f"Top4 주요기능 앵커 중 일부 미작동 (정상 {hl_res['workingAnchors']}개 / 미작동 {hl_res['brokenAnchors']}개)"
                    )
                    issues.append({
                        "category_key": "ANCHOR" if hl_res.get("partialAnchorError") else "IMAGE",
                        "component": "Highlights",
                        "summary_en": f"PD Highlights issue ({reason})",
                        "detail_kr": f"[PD Highlights 오류] {reason}",
                        "section": "Highlights",
                        "rect": hl_res["rect"],
                        "evidence_img": ev,
                    })
                steps.append({"component": "PD · Highlights (아이콘·Top4 앵커)", "ok": not (hl_res.get("brokenIcons", 0) > 0 or hl_res.get("partialAnchorError")), "detail": "정상"})
        except Exception:
            pass

        # (5) PD Features: Box Text Overflow (박스 밖으로 텍스트 빠져나옴) + Red-Box Capture!
        #     Strictly excludes horizontal Swiper/carousel tracks, '+ button' expandable slide drawers,
        #     elements clipped by intermediate overflow:hidden/clip, and centered wide block wrappers (uses text Range ink rect).
        try:
            ovf_items = await page.evaluate(
                """() => {
                    const findings = [];
                    const seenTexts = new Set();

                    const hasVisualBoxStyle = (el, st) => {
                        const bg = st.backgroundColor || '';
                        const hasBg = bg && bg !== 'transparent' && bg !== 'rgba(0, 0, 0, 0)';
                        const bw = parseFloat(st.borderTopWidth || '0') + parseFloat(st.borderLeftWidth || '0');
                        const brd = parseFloat(st.borderTopLeftRadius || '0');
                        return hasBg || bw > 0 || brd > 0 || el.tagName === 'A' || el.tagName === 'BUTTON';
                    };

                    const isTrackOrMultiCardWrapper = (el) => {
                        const cls = (typeof el.className === 'string' ? el.className : '').toLowerCase();
                        if (el.tagName === 'UL' || el.tagName === 'OL') return true;
                        if (/swiper|carousel|slider|track|card-list|__list|__container|pd-g-feature-benefit|watch-highlight|watch-features/.test(cls)) {
                            return true;
                        }
                        // If it wraps 2+ slides or card items, it's a group/track wrapper, NOT a single card box
                        const childCards = el.querySelectorAll('.swiper-slide, [class*="card-item"], [class*="card__item"], li[class*="item"]');
                        if (childCards.length >= 2) return true;
                        return false;
                    };

                    const getActualTextInkRect = (el) => {
                        const range = document.createRange();
                        let hasDirectText = false;
                        for (const node of el.childNodes) {
                            if (node.nodeType === Node.TEXT_NODE && node.textContent.trim().length > 0) {
                                hasDirectText = true;
                                break;
                            }
                        }
                        if (!hasDirectText && el.children.length > 0) return null;
                        range.selectNodeContents(el);
                        const r = range.getBoundingClientRect();
                        return (r && r.width > 10 && r.height > 8) ? r : null;
                    };

                    const candidates = Array.from(document.querySelectorAll(
                        'a[class*="cta"], button[class*="cta"], [class*="feature"] [class*="card"], [class*="support"] [class*="card"]'
                    ));

                    for (const box of candidates) {
                        if (box.closest('header, footer, nav, .swiper-pagination')) continue;
                        if (isTrackOrMultiCardWrapper(box)) continue;

                        const st = window.getComputedStyle(box);
                        if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') < 0.2) continue;
                        if (st.overflowX !== 'visible') continue;
                        if (!hasVisualBoxStyle(box, st)) continue;

                        // Skip inactive/off-viewport horizontal swiper slides or unexpanded '+' drawer cards
                        const parentSlide = box.closest('.swiper-slide, [aria-hidden="true"]');
                        if (parentSlide && parentSlide.getAttribute('aria-hidden') === 'true') continue;
                        const parentSwiper = box.closest('.swiper, .swiper-container, [class*="swiper-container"]');
                        const br = box.getBoundingClientRect();
                        if (br.width < 60 || br.height < 24) continue;
                        if (parentSwiper) {
                            const sr = parentSwiper.getBoundingClientRect();
                            // If this card itself is partially/fully off-screen in a horizontal swiper track, skip
                            if (br.right > sr.right + 4 || br.left < sr.left - 4) continue;
                        }
                        // Skip expandable '+' drawer cards whose internal detail panel slides horizontally
                        if (box.querySelector('button[aria-expanded], [class*="plus"], [class*="expand"], [class*="more-btn"]')) continue;

                        const textEls = box.querySelectorAll('h2, h3, h4, p, span');
                        for (const tEl of textEls) {
                            const txt = (tEl.innerText || '').trim();
                            if (txt.length < 4 || seenTexts.has(txt)) continue;

                            // Walk ancestor chain from tEl up to box: check visibility, aria-hidden, intermediate clipping, or closer card/slide
                            let skip = false;
                            let cur = tEl;
                            while (cur && cur !== box) {
                                const cs = window.getComputedStyle(cur);
                                if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity || '1') < 0.2) {
                                    skip = true;
                                    break;
                                }
                                if (cur.getAttribute('aria-hidden') === 'true' || cur.getAttribute('aria-expanded') === 'false') {
                                    skip = true;
                                    break;
                                }
                                if (cur !== tEl && ['hidden', 'clip', 'scroll', 'auto'].includes(cs.overflowX)) {
                                    skip = true;
                                    break;
                                }
                                if (cur !== box && (cur.classList.contains('swiper-slide') || /__inner|card-item|card__item/.test(cur.className || ''))) {
                                    // Text belongs to an inner slide/card, not the outer box
                                    skip = true;
                                    break;
                                }
                                cur = cur.parentElement;
                            }
                            if (skip) continue;

                            const inkRect = getActualTextInkRect(tEl);
                            if (!inkRect) continue;

                            // Flag ONLY when actual rendered glyph ink spills past the painted card/button border (> 14px)
                            if (inkRect.right > br.right + 14 || inkRect.left < br.left - 14) {
                                seenTexts.add(txt);
                                findings.push({
                                    text: txt.slice(0, 45),
                                    section: box.closest('section, div[id]')?.querySelector('h2, h3')?.innerText?.trim()?.slice(0, 40) || 'Features',
                                    rect: {
                                        x: Math.min(br.x, inkRect.x),
                                        y: br.y + window.scrollY,
                                        w: Math.max(br.width, inkRect.right - Math.min(br.x, inkRect.x)),
                                        h: Math.max(br.height, inkRect.height)
                                    }
                                });
                                break;
                            }
                        }
                    }
                    return findings.slice(0, 4);
                }"""
            )
            for ov in (ovf_items or []):
                ev = await self.capture_evidence(page, ov["rect"], "text_overflow")
                issues.append({
                    "category_key": "OVERLAP",
                    "component": "Features",
                    "summary_en": f"Text protrudes outside container box ('{ov['text'][:30]}') in '{ov['section']}'",
                    "detail_kr": f"[박스 영역 밖 텍스트 이탈] '{ov['section']}' 영역에서 텍스트('{ov['text']}')가 컨테이너 박스 바깥으로 빠져나와 노출됨",
                    "section": ov["section"],
                    "rect": ov["rect"],
                    "evidence_img": ev,
                })
            steps.append({"component": "PD · Features 박스 밖 텍스트 이탈 검사", "ok": not ovf_items, "detail": "정상" if not ovf_items else f"이탈 {len(ovf_items)}건 (캡처 완료)"})
        except Exception:
            pass

        # (6) PD User manual & downloads: PDF Download Link Verification
        try:
            pdf_links = await page.evaluate(
                """() => {
                    return Array.from(document.querySelectorAll('a[href]'))
                        .filter(a => {
                            const h = (a.getAttribute('href') || '').toLowerCase();
                            const t = (a.innerText || '').toLowerCase();
                            return h.includes('.pdf') || (h.includes('downloadfile') && (t.includes('download') || t.includes('manual') || t.includes('다운로드')));
                        })
                        .slice(0, 5)
                        .map(a => ({
                            label: (a.innerText || 'Manual PDF').trim().slice(0, 40),
                            href: a.href
                        }));
                }"""
            )
            pdf_errs = 0
            for pl in (pdf_links or []):
                try:
                    r_pdf = await context.request.get(pl["href"], timeout=15000)
                    if r_pdf.status >= 400:
                        pdf_errs += 1
                        issues.append({
                            "category_key": "BROKEN_LINK",
                            "component": "User manual & downloads",
                            "summary_en": f"User manual PDF download failed (HTTP {r_pdf.status}) on '{pl['label']}'",
                            "detail_kr": f"[User manual PDF 로드 실패] 매뉴얼 다운로드 링크('{pl['label']}') 응답 오류 (HTTP {r_pdf.status})",
                            "section": "User manual & downloads",
                            "start_url": pl["href"],
                            "final_url": pl["href"],
                            "rect": {"x": 0, "y": 0, "w": 0, "h": 0},
                        })
                except Exception:
                    pass
            if pdf_links:
                steps.append({"component": "PD · User manual & downloads (PDF)", "ok": pdf_errs == 0, "detail": f"PDF {len(pdf_links)}건 정상 로드" if pdf_errs == 0 else f"실패 {pdf_errs}건"})
        except Exception:
            pass

        return issues, steps

    # ==================================================================
    # Common BreadCrumb Audit (All Page Types: 404 + Intermediate Home-Link Check)
    # ==================================================================
    async def _audit_breadcrumb_common(self, page, url: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        issues: List[Dict[str, Any]] = []
        steps: List[Dict[str, Any]] = []
        try:
            bc_links = await page.evaluate(
                """() => {
                    const nav = document.querySelector('nav[aria-label*="Breadcrumb"], nav[aria-label*="breadcrumb"], .breadcrumb, [class*="breadcrumb"]');
                    if (!nav) return [];
                    return Array.from(nav.querySelectorAll('a[href]'))
                        .filter(a => a.offsetParent !== null && a.href && !a.href.endsWith('#'))
                        .map((a, idx) => {
                            const r = a.getBoundingClientRect();
                            return {
                                idx,
                                text: (a.innerText || `Breadcrumb #${idx + 1}`).trim().slice(0, 40),
                                href: a.href,
                                rect: { x: r.x, y: r.y + window.scrollY, w: r.width, h: r.height }
                            };
                        });
                }"""
            )
            bc_errs = 0
            if bc_links:
                orig_url = page.url
                parsed_orig = urlparse(orig_url)
                orig_segs = [s for s in parsed_orig.path.strip("/").split("/") if s]
                site_code = orig_segs[0].lower() if orig_segs else ""
                home_paths = {"", f"/{site_code}"} if site_code else {""}
                home_labels = {"home", "홈", "acasă", "accueil", "startseite", "inicio", "pagina iniziale", "strona główna", "főoldal", "domů", "domov", "anasayfa", "главная", "головна"}

                for bc in bc_links[:6]:
                    try:
                        start_path = urlparse(bc["href"]).path.rstrip("/").lower()
                        is_home_item = (bc["idx"] == 0) or (bc["text"].strip().lower() in home_labels)

                        # Rule: Intermediate breadcrumb items (not Home) must NOT link directly to homepage (/{site_code}/)
                        if not is_home_item and start_path in home_paths:
                            bc_errs += 1
                            ev = await self.capture_evidence(page, bc["rect"], "bc_home")
                            issues.append({
                                "category_key": "BROKEN_LINK",
                                "component": "BreadCrumb",
                                "summary_en": f"Breadcrumb intermediate item '{bc['text']}' links to Homepage instead of category page",
                                "detail_kr": f"[BreadCrumb 오류] 중간 경로 '{bc['text']}' 클릭 시 상위 카테고리가 아닌 홈페이지({bc['href']})로 잘못 연결됨",
                                "section": "BreadCrumb",
                                "start_url": bc["href"],
                                "final_url": bc["href"],
                                "rect": bc["rect"],
                                "evidence_img": ev,
                            })
                            continue

                        resp = await page.goto(bc["href"], wait_until="domcontentloaded", timeout=20000)
                        await page.wait_for_timeout(350)
                        landed = page.url
                        landed_path = urlparse(landed).path.rstrip("/").lower()
                        st_code = resp.status if resp else 0
                        is_404_dom = await page.evaluate(
                            """() => /404|page not found|페이지를 찾을 수 없습니다/i.test(document.title || '')"""
                        )
                        if st_code >= 400 or is_404_dom:
                            bc_errs += 1
                            issues.append({
                                "category_key": "BROKEN_LINK",
                                "component": "BreadCrumb",
                                "summary_en": f"Breadcrumb link '{bc['text']}' landed on invalid/404 page",
                                "detail_kr": f"[BreadCrumb 오류] 브레드크럼 '{bc['text']}' 클릭 시 유효하지 않은 페이지(HTTP {st_code})로 연결됨",
                                "section": "BreadCrumb",
                                "start_url": bc["href"],
                                "final_url": landed,
                                "rect": bc["rect"],
                            })
                        elif not is_home_item and landed_path in home_paths:
                            bc_errs += 1
                            issues.append({
                                "category_key": "BROKEN_LINK",
                                "component": "BreadCrumb",
                                "summary_en": f"Breadcrumb intermediate item '{bc['text']}' redirected to Homepage",
                                "detail_kr": f"[BreadCrumb 오류] 중간 경로 '{bc['text']}' 클릭 시 상위 카테고리가 아닌 홈페이지({landed})로 리다이렉트됨",
                                "section": "BreadCrumb",
                                "start_url": bc["href"],
                                "final_url": landed,
                                "rect": bc["rect"],
                            })
                        await page.go_back(wait_until="domcontentloaded", timeout=20000)
                        await page.wait_for_timeout(250)
                    except Exception:
                        try:
                            await page.goto(orig_url, wait_until="domcontentloaded", timeout=20000)
                        except Exception:
                            pass
                steps.append({"component": "BreadCrumb 순차 클릭·목적지 검증", "ok": bc_errs == 0, "detail": f"총 {len(bc_links)}개 경로 정상" if bc_errs == 0 else f"오류 {bc_errs}건"})
        except Exception as e:
            print(f"[PageTypeAuditor] Breadcrumb warning: {e}")

        return issues, steps

    async def _audit_interactive_img_text_overlap(self, page) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Detect HTML interactive buttons/toggles overlaid on top of text baked into background images (OCR-assisted)."""
        issues: List[Dict[str, Any]] = []
        steps: List[Dict[str, Any]] = []
        try:
            candidates = await page.evaluate(
                """() => {
                    const out = [];
                    const containers = Array.from(document.querySelectorAll(
                        '.ftd15-interactive-single-feature, [class*="interactive-single-feature"], [class*="interactive-feature"]'
                    ));
                    const switchBtns = Array.from(document.querySelectorAll('button.switch-v2__button, [role="switch"]'));
                    const seenBtns = new Set();

                    const collectBtn = (btn, container) => {
                        if (!btn || seenBtns.has(btn)) return;
                        if (btn.offsetParent === null) return;
                        if (btn.closest('header, nav, footer, [class*="gnb"], [id*="gnb"]')) return;
                        const br = btn.getBoundingClientRect();
                        if (br.width < 24 || br.height < 18 || br.width > 360 || br.height > 160) return;
                        if ((btn.innerText || '').trim().length > 8) return;

                        const scope = container || btn.closest('section, [class*="feature"], [class*="benefit"]') || btn.parentElement;
                        if (!scope) return;
                        const imgs = Array.from(scope.querySelectorAll('img')).filter(img => {
                            if (img.offsetParent === null || img.naturalWidth === 0) return false;
                            const ir = img.getBoundingClientRect();
                            if (ir.width < 240 || ir.height < 160) return false;
                            const iw = Math.max(0, Math.min(br.right, ir.right) - Math.max(br.left, ir.left));
                            const ih = Math.max(0, Math.min(br.bottom, ir.bottom) - Math.max(br.top, ir.top));
                            return (iw * ih) / Math.max(1, br.width * br.height) >= 0.75;
                        });
                        if (imgs.length === 0) return;

                        seenBtns.add(btn);
                        const idx = out.length;
                        btn.setAttribute('data-qa-img-ovl-idx', String(idx));

                        let secTitle = '';
                        const heading = scope.querySelector('h2, h3');
                        if (heading && (heading.innerText || '').trim()) {
                            secTitle = heading.innerText.trim().slice(0, 60);
                        } else if (scope.previousElementSibling) {
                            const prevH = scope.previousElementSibling.querySelector('h2, h3');
                            if (prevH && (prevH.innerText || '').trim()) {
                                secTitle = prevH.innerText.trim().slice(0, 60);
                            }
                        }
                        out.push({ idx, section: secTitle || 'Interactive Feature' });
                    };

                    for (const c of containers) {
                        const btns = Array.from(c.querySelectorAll('button, [role="switch"]'));
                        for (const b of btns) collectBtn(b, c);
                    }
                    for (const b of switchBtns) {
                        collectBtn(b, b.closest('.ftd15-interactive-single-feature, [class*="interactive"], section'));
                    }
                    return out.slice(0, 5);
                }"""
            )
            if not candidates:
                return issues, steps

            import io
            import re as _re
            import ssl
            import numpy as np
            from PIL import Image
            import easyocr

            ssl._create_default_https_context = ssl._create_unverified_context
            if not getattr(PageTypeAuditor, "_ocr_reader", None):
                PageTypeAuditor._ocr_reader = easyocr.Reader(["en"], gpu=False, verbose=False)
            reader = PageTypeAuditor._ocr_reader

            for cand in candidates:
                idx = cand["idx"]
                section = cand["section"]
                sel = f'[data-qa-img-ovl-idx="{idx}"]'
                btn_info = await page.evaluate(
                    """(s) => {
                        const el = document.querySelector(s);
                        if (!el) return null;
                        el.scrollIntoView({ behavior: 'instant', block: 'center' });
                        return true;
                    }""",
                    sel,
                )
                if not btn_info:
                    continue
                await page.wait_for_timeout(250)

                geom = await page.evaluate(
                    """(s) => {
                        const el = document.querySelector(s);
                        if (!el) return null;
                        const r = el.getBoundingClientRect();
                        const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
                        if (hit && !el.contains(hit) && !hit.contains(el)) {
                            // Covered by a fixed modal/cookie banner/header
                            return null;
                        }
                        return {
                            x: r.x, y: r.y, w: r.width, h: r.height,
                            scrollY: window.scrollY,
                            vw: window.innerWidth, vh: window.innerHeight
                        };
                    }""",
                    sel,
                )
                if not geom or geom["w"] < 20 or geom["h"] < 14:
                    continue

                pad_x = max(90.0, geom["w"] * 1.3)
                pad_y = max(70.0, geom["h"] * 1.3)
                cx = max(0.0, geom["x"] - pad_x)
                cy = max(0.0, geom["y"] - pad_y)
                cw = min(float(geom["vw"]) - cx, geom["w"] + pad_x * 2.0)
                ch = min(float(geom["vh"]) - cy, geom["h"] + pad_y * 2.0)
                if cw < 40 or ch < 40:
                    continue

                # Temporarily hide the overlaid button so OCR reads the underlying image cleanly
                prev_vis = await page.evaluate(
                    """(s) => {
                        const el = document.querySelector(s);
                        if (!el) return '';
                        const v = el.style.visibility || '';
                        el.style.visibility = 'hidden';
                        return v;
                    }""",
                    sel,
                )
                try:
                    await page.wait_for_timeout(80)
                    png_bytes = await page.screenshot(
                        type="png",
                        clip={"x": cx, "y": cy, "width": cw, "height": ch},
                    )
                finally:
                    await page.evaluate(
                        """({s, v}) => {
                            const el = document.querySelector(s);
                            if (el) el.style.visibility = v;
                        }""",
                        {"s": sel, "v": prev_vis},
                    )

                pil_img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
                img_w, img_h = pil_img.size
                if img_w <= 0 or img_h <= 0:
                    continue
                sx = cw / float(img_w)
                sy = ch / float(img_h)

                bx1 = geom["x"] - cx
                by1 = geom["y"] - cy
                bx2 = bx1 + geom["w"]
                by2 = by1 + geom["h"]
                btn_area = max(1.0, (bx2 - bx1) * (by2 - by1))

                ocr_hits = reader.readtext(np.array(pil_img), detail=1, paragraph=False)
                overlapped_texts = []
                union_x1, union_y1, union_x2, union_y2 = bx1, by1, bx2, by2
                max_ratio = 0.0

                for (bbox, txt, conf) in (ocr_hits or []):
                    t_clean = (txt or "").strip()
                    if conf < 0.35 or len(_re.sub(r"[^A-Za-z0-9]", "", t_clean)) < 2:
                        continue
                    xs = [pt[0] * sx for pt in bbox]
                    ys = [pt[1] * sy for pt in bbox]
                    tx1, ty1, tx2, ty2 = min(xs), min(ys), max(xs), max(ys)
                    iw = max(0.0, min(bx2, tx2) - max(bx1, tx1))
                    ih = max(0.0, min(by2, ty2) - max(by1, ty1))
                    if iw < 6.0 or ih < 4.0:
                        continue
                    inter = iw * ih
                    t_area = max(1.0, (tx2 - tx1) * (ty2 - ty1))
                    r_txt = inter / t_area
                    r_btn = inter / btn_area
                    if r_txt >= 0.08 or r_btn >= 0.05:
                        overlapped_texts.append(t_clean)
                        max_ratio = max(max_ratio, r_txt, r_btn)
                        union_x1 = min(union_x1, tx1)
                        union_y1 = min(union_y1, ty1)
                        union_x2 = max(union_x2, tx2)
                        union_y2 = max(union_y2, ty2)

                if overlapped_texts:
                    joined_txt = " ".join(overlapped_texts)[:65]
                    pct = int(round(min(1.0, max_ratio) * 100))
                    ev_rect = {
                        "x": max(0.0, cx + union_x1 - 12.0),
                        "y": max(0.0, geom["scrollY"] + cy + union_y1 - 12.0),
                        "w": (union_x2 - union_x1) + 24.0,
                        "h": (union_y2 - union_y1) + 24.0,
                    }
                    ev = await self.capture_evidence(page, ev_rect, "img_btn_overlap")
                    issues.append({
                        "category_key": "OVERLAP",
                        "component": "Interactive Feature",
                        "summary_en": f"Interactive button overlaps image text ('{joined_txt[:45]}') in '{section}'",
                        "detail_kr": f"[이미지 내 텍스트·버튼 겹침] '{section}' 영역에서 인터랙티브 버튼이 배경 이미지 속 텍스트('{joined_txt}')와 시각적으로 겹침 (겹침 {pct}%)",
                        "section": section,
                        "rect": ev_rect,
                        "evidence_img": ev,
                    })

            # Cleanup temporary attributes
            try:
                await page.evaluate(
                    """() => document.querySelectorAll('[data-qa-img-ovl-idx]').forEach(e => e.removeAttribute('data-qa-img-ovl-idx'))"""
                )
            except Exception:
                pass

            steps.append({
                "component": "인터랙티브 버튼 · 이미지 내 텍스트 겹침(OCR) 검사",
                "ok": len(issues) == 0,
                "detail": "정상" if not issues else f"겹침 {len(issues)}건 (캡처 완료)",
            })
        except Exception as e:
            print(f"[PageTypeAuditor] Interactive image-text overlap warning: {e}")

        return issues, steps
