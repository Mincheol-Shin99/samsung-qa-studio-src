# -*- coding: utf-8 -*-
"""
Samsung Dotcom Unified QA Dashboard Reporter (unified_reporter.py)
Combines:
- Tab 1: Official Verification Guide (Category Definition ver.3.3) Defect Center & One-Click Jira Ticket Copy
- Tab 2: Stage 1 Fast UI / CTA / Broken Link / Media / Duplicated Content Details (with Screenshot Highlight Modal & Live Scroll-to-Text Links)
- Tab 3: Stage 2 Deep PF Filter & Official Catalog Specification Audit Details
"""

import html
import json
import os
import re
import urllib.parse
from datetime import datetime
from typing import Any, Dict, List


GENERIC_ACTION_WORDS = {
    # English
    "shop now", "learn more", "buy now", "buy", "see all", "view all", "explore all",
    "pre-order now", "pre order now", "order now", "compare", "details", "find out more",
    "add to cart", "continue", "select", "view details", "read more", "sign up", "sign in",
    "register now", "download", "download now", "click here", "more", "next", "previous",
    "prev", "back", "close", "yes", "no", "apply", "submit", "clear all", "reset",
    # Korean
    "구매하기", "자세히 보기", "더 알아보기", "바로가기", "더보기", "사전구매", "신청하기",
    "비교하기", "다운로드", "장바구니 담기", "장바구니", "주문하기", "확인", "취소",
    # German
    "jetzt kaufen", "mehr erfahren", "kaufen", "alle anzeigen", "hier klicken", "weiter",
    # French
    "acheter", "en savoir plus", "découvrir", "voir tout", "commander", "continuer",
    # Spanish
    "comprar ahora", "comprar", "más información", "ver más", "ver todos", "continuar",
    # Italian
    "acquista ora", "acquista", "scopri di più", "vedi tutti", "scopri", "continua",
    # Estonian / Baltic
    "osta kohe", "loe lisaks", "osta", "vaata kõiki", "tutvu lähemalt", "jätka",
    # Polish
    "kup teraz", "dowiedz się więcej", "zobacz więcej", "kup", "zobacz wszystkie",
    # Russian / Ukrainian
    "купить", "подробнее", "узнать больше", "купить сейчас",
}


def is_generic_or_synthetic_phrase(raw: str) -> bool:
    if not raw:
        return True
    s = raw.strip()
    low = s.lower()
    if low in GENERIC_ACTION_WORDS:
        return True
    if any(m in low for m in [
        " -> ", "(누락:", "(status:", "(차액:", "http://", "https://",
        "alt 없음", "동영상 컴포넌트", "비디오 썸네일", "콘텐츠 중복", "broken link", "cta "
    ]):
        return True
    if len(s) < 3:
        return True
    if len(s) <= 18 and any(low.startswith(p) for p in ["shop ", "buy ", "see ", "view ", "learn ", "explore "]):
        return True
    return False


def generate_text_fragment(text: str, context: str = "", prefix: str = "", suffix: str = "") -> str:
    """
    Build Chrome Scroll-to-Text fragment (#:~:text=[prefix-,]textStart[,textEnd][,-suffix])
    Intelligently prioritizes surrounding unique context/headings over generic CTA homonyms (Shop now)
    and synthetic defect labels so clicking jumps right to the relevant card/section.
    """
    non_dom_labels = (
        "Alt 없음",
        "동영상 컴포넌트",
        "비디오 썸네일",
        "콘텐츠 중복 노출 발견",
        "Main Body Component",
        "Main Body",
        "Default",
        "LNB Direct Link",
        "Collapsed UI Component",
        "CSS BG Section",
        "배경 이미지 섹션",
        "Background Image",
        "Image",
        "Video",
        "비디오",
        "이미지",
    )

    def clean_phrase(raw: str) -> str:
        if not raw:
            return ""
        s = re.sub(r"((\.{2,}|…)+$|…)+$", "", raw.strip())
        if "Breadcrumb (" in s:
            s = s.replace("Breadcrumb (", "").replace(")", "").strip()
        lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
        if not lines:
            return ""
        s = lines[0]
        if " > " in s:
            parts = [p.strip() for p in s.split(" > ") if p.strip()]
            s = parts[-1] if parts else s
        s = re.sub(r"^[\"'“”‘’\*\†\‡\※\s]+|[\"'“”‘’\*\†\‡\※\s\.]+$", "", s)
        s = re.sub(r"\s+", " ", s).strip()
        if len(s) > 38:
            s = s[:38].rsplit(" ", 1)[0].strip()
        return s

    cand_text = "" if (not text or text.strip() in non_dom_labels) else clean_phrase(text)
    cand_ctx = "" if (not context or context.strip() in non_dom_labels) else clean_phrase(context)

    # If cand_text is generic (e.g. Shop now) or synthetic defect label, prioritize surrounding context!
    if is_generic_or_synthetic_phrase(cand_text) and cand_ctx and not is_generic_or_synthetic_phrase(cand_ctx):
        chosen = cand_ctx
    elif cand_text and not is_generic_or_synthetic_phrase(cand_text):
        chosen = cand_text
    elif cand_ctx and not is_generic_or_synthetic_phrase(cand_ctx):
        chosen = cand_ctx
    else:
        chosen = cand_text or cand_ctx

    if not chosen:
        return ""

    p_clean = clean_phrase(prefix) if prefix else ""
    s_clean = clean_phrase(suffix) if suffix else ""

    res = urllib.parse.quote(chosen)
    if chosen == cand_text:
        if p_clean and not is_generic_or_synthetic_phrase(p_clean) and p_clean != chosen:
            res = f"{urllib.parse.quote(p_clean)}-,{res}"
        if s_clean and not is_generic_or_synthetic_phrase(s_clean) and s_clean != chosen:
            res = f"{res},-{urllib.parse.quote(s_clean)}"

    return f":~:text={res}" 


def normalize_screenshot_relpath(screenshot_path: str) -> str:
    """Normalize screenshot path relative to the reports/ folder."""
    if not screenshot_path:
        return ""
    p = screenshot_path.replace("\\", "/")
    if p.startswith("reports/"):
        p = p[len("reports/"):]
    return p


def build_location_html(
    page_url: str,
    raw_text: str,
    loc_info: Dict[str, Any],
    screenshot_rel: str,
    doc_w: float,
    doc_h: float,
) -> tuple:
    """
    Returns (action_buttons_html, metadata_details_html) for exact defect pinpointing.
    """
    if not loc_info:
        loc_info = {}
    rect = loc_info.get("rect") or {}
    rx = rect.get("x", 0) or 0
    ry = rect.get("y", 0) or 0
    rw = rect.get("w", 0) or 0
    rh = rect.get("h", 0) or 0

    ctx = str(loc_info.get("context") or "").strip()
    pid = str(loc_info.get("parentId") or "").strip()
    comp = str(loc_info.get("component") or "").strip()
    is_carousel = bool(loc_info.get("isCarouselCta", False))

    # 1. Screenshot Modal Button + Live Page Scroll-to-Text Button
    btns = []
    if screenshot_rel and (rw > 0 or rh > 0 or ry > 0):
        btns.append(
            f'<a href="#" class="loc-btn loc-btn-cap view-location-btn" '
            f'data-screenshot="{html.escape(screenshot_rel)}" '
            f'data-rect-x="{rx}" data-rect-y="{ry}" data-rect-w="{rw}" data-rect-h="{rh}" '
            f'data-doc-w="{doc_w or 1280}" data-doc-h="{doc_h or 5000}">🔍 캡처본 위치 보기</a>'
        )
    if page_url:
        base_page_url = page_url.split("#")[0]
        prefix_t = str(loc_info.get("textPrefix") or "").strip()
        if is_carousel and ctx:
            target_t = ctx.split(" > ")[0].strip() if " > " in ctx else ctx
            frag = generate_text_fragment(target_t, "", prefix_t)
        else:
            frag = generate_text_fragment(raw_text, ctx, prefix_t)
        if frag:
            live_href = f"{base_page_url}#{frag}"
        elif pid:
            live_href = f"{base_page_url}#{pid}"
        else:
            live_href = base_page_url
        btns.append(
            f'<a href="{html.escape(live_href)}" target="_blank" class="loc-btn loc-btn-live">🌐 라이브 위치</a>'
        )
    buttons_html = " ".join(btns)

    # 2. Detailed Location Metadata (Context heading, Parent ID, Component, Y-coordinate & % position)
    meta_lines = []
    if ctx:
        meta_lines.append(f'<div class="loc-meta-item">📍 <strong>섹션/근처 제목:</strong> <span class="highlight-title">{html.escape(ctx)}</span></div>')
    if ry > 0:
        pct_str = ""
        if doc_h and doc_h > 0:
            pct = min(100, max(1, int(round((ry / doc_h) * 100))))
            pos_word = "상단" if pct <= 30 else ("중단" if pct <= 70 else "하단")
            pct_str = f" <span class=\'pos-badge pos-{pos_word}\'>페이지 {pos_word} {pct}% 지점</span>"
        meta_lines.append(f'<div class="loc-meta-item">📏 <strong>화면 위치:</strong> <code>{int(ry):,}px</code>{pct_str}</div>')
    if pid:
        meta_lines.append(f'<div class="loc-meta-item">🆔 <strong>부모 영역 ID:</strong> <code>#{html.escape(pid)}</code></div>')
    if comp:
        meta_lines.append(f'<div class="loc-meta-item">⚙️ <strong>컴포넌트:</strong> <code>{html.escape(comp)}</code></div>')

    meta_html = f'<div class="loc-meta"><div class="loc-meta-title">📍 정확한 결함 위치 안내</div>{"".join(meta_lines)}</div>' if meta_lines else ""
    return buttons_html, meta_html



def build_cta_path_card_html(start_url: str, final_url: str, category_key: str = "", defect_title: str = "") -> str:
    """Build prominent, readable CTA start vs final landing comparison box."""
    # 1. start_url이 http:// 또는 https:// 로 시작하지 않으면 (e.g. collapsed-ui:// 등) 미표시
    if not (start_url and (start_url.startswith("http://") or start_url.startswith("https://"))):
        return ""

    # 2. 비주얼 / 이미지 / 비디오 / 레이아웃 결함은 CTA 경로 표시 금지
    cat_l = (category_key or "").lower()
    title_l = (defect_title or "").lower()
    if any(k in cat_l for k in ("image", "video", "visual", "layout", "overlap")):
        return ""
    if any(k in title_l for k in ("tiny video", "collapsed", "render failure", "alt text", "overlap")):
        return ""
    rows = []
    if start_url:
        s_esc = html.escape(start_url)
        s_attr = html.escape(start_url, quote=True)
        rows.append(
            f'<div class="cta-path-row start">'
            f'  <div class="cta-badge badge-start">🔗 <strong>CTA 시작 주소</strong> <span class="cta-sublabel">(클릭 전 원래 링크)</span></div>'
            f'  <div class="cta-url-wrap">'
            f'    <a href="{s_esc}" target="_blank" class="cta-link" title="새 탭으로 열기">{s_esc}</a>'
            f'    <button class="cta-copy-btn" data-copy="{s_attr}" onclick="copyFromAttr(this, \'CTA 시작 주소가 복사되었습니다!\')">📋 복사</button>'
            f'  </div>'
            f'</div>'
        )
    if final_url:
        f_esc = html.escape(final_url)
        f_attr = html.escape(final_url, quote=True)
        is_diff = bool(start_url and final_url != start_url)
        diff_badge = ' <span class="tag-redirect">리다이렉트 발생</span>' if is_diff else ''
        rows.append(
            f'<div class="cta-path-row final">'
            f'  <div class="cta-badge badge-final">🚨 <strong>실제로 나오는 주소</strong> <span class="cta-sublabel">(클릭 후 최종 랜딩)</span>{diff_badge}</div>'
            f'  <div class="cta-url-wrap">'
            f'    <a href="{f_esc}" target="_blank" class="cta-link cta-link-final" title="새 탭으로 열기">{f_esc}</a>'
            f'    <button class="cta-copy-btn" data-copy="{f_attr}" onclick="copyFromAttr(this, \'실제 랜딩 주소가 복사되었습니다!\')">📋 복사</button>'
            f'  </div>'
            f'</div>'
        )
    return f'<div class="cta-path-card">{"".join(rows)}</div>'

def format_target_cell_html(raw_text: str, max_len: int = 65) -> str:
    """Truncate overly long element text cleanly and provide an expandable details toggle."""
    clean = re.sub(r"\s+", " ", (raw_text or "")).strip() or "(텍스트 미식별)"
    if len(clean) <= max_len:
        return f"<strong>{html.escape(clean)}</strong>"
    short = clean[:max_len] + "..."
    return (
        f"<strong>{html.escape(short)}</strong>"
        f'<details class="text-details">'
        f"<summary>전체 텍스트 펼쳐보기 ({len(clean):,}자)</summary>"
        f'<div class="text-full-box">{html.escape(clean)}</div>'
        f"</details>"
    )


class UnifiedReporter:
    def __init__(self, output_dir: str = "reports"):
        self.output_dir = output_dir
        if not os.path.exists(output_dir):
            os.makedirs(output_dir, exist_ok=True)

    def generate_html(self, unified_results: List[Dict[str, Any]], custom_name: str = "") -> str:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        countries = sorted(list(set(r.get("country_code", "GLOBAL") for r in unified_results)))
        countries_tag = "_".join(countries[:4])
        if len(countries) > 4:
            countries_tag += f"_plus{len(countries)-4}"

        filename = f"unified_qa_report_{custom_name or countries_tag}_{timestamp}.html"
        report_path = os.path.join(self.output_dir, filename)

        total_pages = len(unified_results)
        sev_totals = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
        total_defects = 0
        total_ctas_checked = 0
        total_filters_checked = 0

        for r in unified_results:
            for s_k, s_v in r.get("severity_counts", {}).items():
                if s_k in sev_totals:
                    sev_totals[s_k] += s_v
            total_defects += len(r.get("guide_defects", []))
            if r.get("fast_result"):
                total_ctas_checked += r["fast_result"].get("summary", {}).get("cta_total", 0)
            if r.get("filter_result"):
                total_filters_checked += r["filter_result"].get("total_filters_tested", 0)

        # Build Tab 1: Guide Defects & Jira Center Rows
        defect_rows_html = ""
        defect_idx = 0
        for r in unified_results:
            url = r.get("url", "")
            country = r.get("country_code", "GLOBAL")
            pt = r.get("qa_page_type", "ETC")
            gbm = r.get("gbm", "ETC")
            fast_res = r.get("fast_result") or {}
            screenshot_rel = normalize_screenshot_relpath(fast_res.get("screenshot", ""))
            doc_w = fast_res.get("doc_width", 1280)
            doc_h = fast_res.get("doc_height") or fast_res.get("page_height") or 5000

            for d in r.get("guide_defects", []):
                defect_idx += 1
                sev = d.get("severity", "Medium")
                sev_cls = f"sev-{sev.lower()}"
                cat_kr = html.escape(d.get("category_kr", ""))
                source = html.escape(d.get("source", ""))
                area = html.escape(str(d.get("area", "")))
                raw_target = str(d.get("full_target") or d.get("target") or "")
                detail_kr = html.escape(str(d.get("detail_kr", "")))
                jira_title = d.get("title", "")
                jira_body = d.get("body", "")

                loc_info = d.get("location_info") or {}
                btns_html, meta_html = build_location_html(
                    page_url=url,
                    raw_text=str(d.get("target", "")),
                    loc_info=loc_info,
                    screenshot_rel=screenshot_rel,
                    doc_w=doc_w,
                    doc_h=doc_h,
                )
                target_cell_html = format_target_cell_html(raw_target, max_len=65)

                start_u = str(loc_info.get("start_url") or "")
                final_u = str(loc_info.get("final_url") or "")
                link_path_html = build_cta_path_card_html(start_u, final_u, str(d.get('category_key', '')), jira_title)

                extra_items = d.get("extra_items", [])
                extra_html = ""
                if extra_items:
                    li_str = "".join(f"<li>{html.escape(x)}</li>" for x in extra_items)
                    extra_html = f"""
                    <details class="model-details">
                        <summary>⚠️ 관련 상세 모델 / 항목 ({len(extra_items)}건) 보기</summary>
                        <ul>{li_str}</ul>
                    </details>
                    """

                jira_title_attr = html.escape(jira_title, quote=True)
                jira_full_attr = html.escape(f"{jira_title}\n\n{jira_body}", quote=True)

                dev_tag = d.get("device", "")
                dev_badge = f'<span class="device-badge badge-{dev_tag.lower()}">{dev_tag}</span>' if dev_tag else ""

                defect_rows_html += f"""
                <tr class="defect-row" data-country="{country}" data-severity="{sev}">
                    <td><span class="country-badge">{country}</span> <span class="pt-badge">{pt}/{gbm}</span></td>
                    <td><span class="sev-badge {sev_cls}">{sev.upper()}</span></td>
                    <td><strong>{cat_kr}</strong><br><small style="color:#64748b;">{source}</small>{(" " + dev_badge) if dev_badge else ""}</td>
                    <td style="max-width:340px;">
                        <div style="margin-bottom:4px;">
                            <span class="area-badge">{area}</span> {btns_html}
                        </div>
                        {target_cell_html}
                        {meta_html}
                    </td>
                    <td class="defect-cell">
                        <div class="defect-msg">{detail_kr}</div>
                        {link_path_html}
                        {extra_html}
                        <div class="jira-preview"><code>{html.escape(jira_title)}</code></div>
                    </td>
                    <td style="white-space:nowrap;">
                        <button class="copy-btn" data-copy="{jira_title_attr}" onclick="copyFromAttr(this, 'Jira 제목이 복사되었습니다!')">📋 제목 복사</button>
                        <button class="copy-btn copy-full" data-copy="{jira_full_attr}" onclick="copyFromAttr(this, 'Jira 제목+본문 전체가 복사되었습니다!')">📄 티켓 전체 복사</button>
                    </td>
                </tr>
                """

        if not defect_rows_html:
            defect_rows_html = """
            <tr>
                <td colspan="6" style="text-align:center; padding: 36px; color: #10b981; font-weight: 600; font-size: 16px;">
                    ✅ 검출된 가이드 기준 결함이 없습니다! (모든 검증 항목 정상 통과)
                </td>
            </tr>
            """

        # Build Tab 2: Stage 1 UI / CTA / Broken Link / Duplicated Content Rows
        fast_sections_html = ""
        for r in unified_results:
            fast_res = r.get("fast_result")
            if not fast_res:
                continue
            url = r.get("url", "")
            country = r.get("country_code", "GLOBAL")
            pt = r.get("qa_page_type", "ETC")
            summ = fast_res.get("summary", {})
            screenshot_rel = normalize_screenshot_relpath(fast_res.get("screenshot", ""))
            doc_w = fast_res.get("doc_width", 1280)
            doc_h = fast_res.get("doc_height") or fast_res.get("page_height") or 5000

            dupes = fast_res.get("duplicate_products", [])
            ctas = fast_res.get("ctas", [])
            failed_ctas = [c for c in ctas if c.get("status") == "실패"]
            failed_ancs = [a for a in fast_res.get("anchors", []) if a.get("status") == "실패"]
            failed_vids = [v for v in fast_res.get("videos", []) if v.get("status") == "실패"]
            failed_cars = [c for c in fast_res.get("carousels", []) if c.get("status") == "실패"]

            sub_rows = ""
            for d_item in dupes:
                prod_str = str(d_item.get("product", ""))
                comp_str = str(d_item.get("component", ""))
                btns_html, meta_html = build_location_html(
                    page_url=url,
                    raw_text=prod_str.replace("[섹션 중복]", "").strip(),
                    loc_info={"context": prod_str, "component": comp_str},
                    screenshot_rel=screenshot_rel,
                    doc_w=doc_w,
                    doc_h=doc_h,
                )
                sub_rows += f"""
                <tr class="row-fail">
                    <td><span class="sev-badge sev-medium">MEDIUM</span> 컨텐츠 Duplicated</td>
                    <td><span class="area-badge">메인 본문</span> {btns_html}</td>
                    <td style="max-width:340px;">
                        {format_target_cell_html(prod_str, max_len=65)}
                        {meta_html}
                    </td>
                    <td>
                        <div class="defect-msg">{html.escape(str(d_item.get('error_type', '')))}</div>
                        <div class="url-sub">에셋/옵션: <code>{html.escape(str(d_item.get('color', '')))}</code></div>
                    </td>
                    <td><span class="tag tag-fail">FAIL</span></td>
                </tr>
                """

            for c_item in failed_ctas:
                raw_t = str(c_item.get("text") or "CTA")
                area_str = str(c_item.get("area") or "메인 본문")
                start_u = str(c_item.get("start_url") or c_item.get("href") or "")
                final_u = str(c_item.get("final_url") or "")
                loc_info = {
                    "context": c_item.get("context", ""),
                    "parentId": c_item.get("parentId", ""),
                    "component": c_item.get("component", ""),
                    "rect": c_item.get("rect", {}),
                    "isCarouselCta": c_item.get("isCarouselCta", False),
                }
                btns_html, meta_html = build_location_html(
                    page_url=url,
                    raw_text=raw_t[:65],
                    loc_info=loc_info,
                    screenshot_rel=screenshot_rel,
                    doc_w=doc_w,
                    doc_h=doc_h,
                )
                link_html = build_cta_path_card_html(start_u, final_u, 'CTA_LANDING', d.get('target', ''))

                sub_rows += f"""
                <tr class="row-fail">
                    <td><span class="sev-badge sev-critical">CRITICAL</span> CTA / Broken Link</td>
                    <td style="white-space:nowrap;"><span class="area-badge">{html.escape(area_str)}</span><br>{btns_html}</td>
                    <td style="max-width:360px;">
                        {format_target_cell_html(raw_t, max_len=65)}
                        {meta_html}
                    </td>
                    <td>
                        <div class="defect-msg">{html.escape(str(c_item.get('message', '')))}</div>
                        {link_html}
                    </td>
                    <td><span class="tag tag-fail">FAIL</span></td>
                </tr>
                """

            for a_item in failed_ancs:
                raw_t = str(a_item.get("text") or "Anchor")
                sub_rows += f"""
                <tr class="row-fail">
                    <td><span class="sev-badge sev-high">HIGH</span> Anchor 기능 오류</td>
                    <td><span class="area-badge">{html.escape(str(a_item.get('area', 'Anchor')))}</span></td>
                    <td style="max-width:340px;">{format_target_cell_html(raw_t, max_len=65)}</td>
                    <td>
                        <div class="defect-msg">{html.escape(str(a_item.get('message', '')))}</div>
                        <div class="url-sub">타겟: <code>{html.escape(str(a_item.get('href', '')))}</code></div>
                    </td>
                    <td><span class="tag tag-fail">FAIL</span></td>
                </tr>
                """

            for v_item in failed_vids:
                sub_rows += f"""
                <tr class="row-fail">
                    <td><span class="sev-badge sev-medium">MEDIUM</span> Video 동작 오류</td>
                    <td><span class="area-badge">{html.escape(str(v_item.get('area', 'Video')))}</span></td>
                    <td style="max-width:340px;">
                        <strong>Video Player</strong>
                        <div class="loc-meta">📍 <strong>근처 제목:</strong> {html.escape(str(v_item.get('context', '없음')))}</div>
                    </td>
                    <td>
                        <div class="defect-msg">{html.escape(str(v_item.get('message', '')))}</div>
                        <div class="url-sub">소스: {html.escape(str(v_item.get('src', '')))}</div>
                    </td>
                    <td><span class="tag tag-fail">FAIL</span></td>
                </tr>
                """

            for car_item in failed_cars:
                sub_rows += f"""
                <tr class="row-fail">
                    <td><span class="sev-badge sev-medium">MEDIUM</span> Carousel 기능 오류</td>
                    <td><span class="area-badge">{html.escape(str(car_item.get('section', 'Carousel')))}</span></td>
                    <td style="max-width:340px;">{format_target_cell_html(str(car_item.get('heading', 'Carousel')), max_len=65)}</td>
                    <td><div class="defect-msg">{html.escape(str(car_item.get('message', '슬라이드 중복 오류')))}</div></td>
                    <td><span class="tag tag-fail">FAIL</span></td>
                </tr>
                """

            if not sub_rows:
                sub_rows = """
                <tr>
                    <td colspan="5" style="text-align:center; padding:18px; color:#10b981; font-weight:600;">
                        ✅ 모든 CTA, 링크, 앵커, 비디오, 캐러셀 및 중복 컨텐츠 검사 정상 통과 (PASS)
                    </td>
                </tr>
                """

            fast_sections_html += f"""
            <div class="card">
                <div class="card-header">
                    <div>
                        <span class="country-badge">{country}</span>
                        <span class="pt-badge">{pt}</span>
                        <a href="{html.escape(url)}" target="_blank" class="url-link" style="font-size:15px; font-weight:600; margin-left:8px;">{html.escape(url)}</a>
                    </div>
                    <div style="font-size:13px; color:#475569;">
                        CTA/링크: <strong>{summ.get('cta_total', 0)}</strong>개 (실패 <strong style="color:#ef4444;">{summ.get('cta_failed', 0)}</strong>) |
                        앵커: <strong>{summ.get('anchor_total', 0)}</strong>개 (실패 <strong style="color:#ef4444;">{summ.get('anchor_failed', 0)}</strong>) |
                        비디오: <strong>{summ.get('video_total', 0)}</strong>개 (실패 <strong style="color:#ef4444;">{summ.get('video_failed', 0)}</strong>) |
                        컨텐츠 중복: <strong style="color:#ef4444;">{len(dupes)}</strong>건
                    </div>
                </div>
                <div class="card-body" style="padding:0;">
                    <table>
                        <thead>
                            <tr>
                                <th width="16%">검증 항목</th>
                                <th width="16%">영역 & 위치 보기</th>
                                <th width="30%">대상 요소 & 상세 위치(섹션/ID/Y좌표)</th>
                                <th width="30%">세부 검증 결과 및 이동 경로</th>
                                <th width="8%">판정</th>
                            </tr>
                        </thead>
                        <tbody>
                            {sub_rows}
                        </tbody>
                    </table>
                </div>
            </div>
            """

        if not fast_sections_html:
            fast_sections_html = "<div class='card'><div class='card-body'>Stage 1 (Fast UI/CTA QA)가 실행되지 않았습니다 (Filter 전용 모드).</div></div>"

        # Build Tab 3: Stage 2 PF Filter & Spec Audit Rows
        filter_rows_html = ""
        for r in unified_results:
            f_res = r.get("filter_result")
            if not f_res:
                continue
            country = r.get("country_code", "GLOBAL")
            cat_name = r.get("category", "PF")
            url = r.get("url", "")
            for fd in f_res.get("filter_details", []):
                status = fd.get("status", "PASS")
                status_cls = "tag-pass" if status == "PASS" else "tag-fail"
                api_val = fd.get("api_total") if fd.get("api_total") is not None else "-"
                ui_val = fd.get("ui_count") if fd.get("ui_count") is not None else "-"
                defect_txt = html.escape(str(fd.get("defect", "정상 일치")))
                defect_styled = f"<span class='defect-msg'>{defect_txt}</span>" if status != "PASS" else "<span class='pass-msg'>정상 일치</span>"

                missing_prods = fd.get("missing_products", [])
                missing_html = ""
                if missing_prods:
                    m_items = "".join(f"<li><strong>{html.escape(str(m.get('name','')))}</strong> ({html.escape(str(m.get('modelCode','')))}) - 스펙: {html.escape(str(m.get('spec_val','')))}</li>" for m in missing_prods)
                    missing_html = f"""
                    <details class="model-details">
                        <summary>⚠️ 누락된 모델 {len(missing_prods)}개 목록 보기 (클릭)</summary>
                        <ul>{m_items}</ul>
                    </details>
                    """

                unexp_prods = fd.get("unexpected_products", [])
                unexp_html = ""
                if unexp_prods:
                    u_items = "".join(f"<li><strong>{html.escape(str(u.get('name','')))}</strong> ({html.escape(str(u.get('modelCode','')))}) - {html.escape(str(u.get('reason','')))}</li>" for u in unexp_prods)
                    unexp_html = f"""
                    <details class="model-details">
                        <summary>❌ 부적격 오노출 모델 {len(unexp_prods)}개 목록 보기 (클릭)</summary>
                        <ul>{u_items}</ul>
                    </details>
                    """

                filter_rows_html += f"""
                <tr class="filter-row" data-country="{country}" data-status="{status}">
                    <td><span class="country-badge">{country}</span></td>
                    <td>{html.escape(str(cat_name))}</td>
                    <td><a href="{html.escape(url)}" target="_blank" class="url-link">{html.escape(url[:42])}...</a></td>
                    <td><strong>{html.escape(str(fd.get('category', '')))}</strong></td>
                    <td>{html.escape(str(fd.get('filter', '')))}</td>
                    <td><strong>{api_val}</strong></td>
                    <td><strong>{ui_val}</strong></td>
                    <td><span class="tag {status_cls}">{status}</span></td>
                    <td class="defect-cell">{defect_styled}{missing_html}{unexp_html}</td>
                </tr>
                """

        if not filter_rows_html:
            filter_rows_html = """
            <tr>
                <td colspan="9" style="text-align:center; padding: 30px; color: #64748b;">
                    검사 대상에 PF(Product Finder) 필터 페이지가 없거나 Fast UI 전용 모드로 실행되었습니다.
                </td>
            </tr>
            """

        country_options_html = "".join(f'<option value="{c}">{c}</option>' for c in countries)

        html_doc = f"""<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Samsung Unified QA Suite Report - {timestamp}</title>
    <style>
        :root {{
            --samsung-blue: #1428a0;
            --samsung-navy: #0c1854;
            --bg-gray: #f4f6fa;
            --card-bg: #ffffff;
            --border-color: #e2e8f0;
            --text-main: #1e293b;
            --text-muted: #64748b;
            --pass-color: #10b981;
            --fail-color: #ef4444;
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Malgun Gothic", sans-serif;
            background-color: var(--bg-gray);
            color: var(--text-main);
            line-height: 1.5;
            padding: 24px;
        }}
        .header {{
            background: linear-gradient(135deg, var(--samsung-navy) 0%, var(--samsung-blue) 100%);
            color: white;
            padding: 28px 32px;
            border-radius: 12px;
            box-shadow: 0 4px 12px rgba(20, 40, 160, 0.15);
            margin-bottom: 20px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }}
        .header h1 {{ font-size: 24px; font-weight: 700; margin-bottom: 6px; }}
        .header p {{ font-size: 14px; opacity: 0.9; }}
        .kpi-container {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
            gap: 14px;
            margin-bottom: 22px;
        }}
        .kpi-card {{
            background: var(--card-bg);
            padding: 18px;
            border-radius: 10px;
            border: 1px solid var(--border-color);
            box-shadow: 0 2px 4px rgba(0,0,0,0.03);
        }}
        .kpi-title {{ font-size: 12px; color: var(--text-muted); font-weight: 700; text-transform: uppercase; margin-bottom: 6px; }}
        .kpi-value {{ font-size: 26px; font-weight: 800; }}
        .tabs {{
            display: flex;
            gap: 10px;
            margin-bottom: 20px;
            border-bottom: 2px solid var(--border-color);
            padding-bottom: 10px;
        }}
        .tab-btn {{
            padding: 10px 20px;
            border-radius: 8px;
            border: 1px solid var(--border-color);
            background: #fff;
            color: var(--text-main);
            font-weight: 700;
            font-size: 14px;
            cursor: pointer;
            transition: all 0.2s;
        }}
        .tab-btn.active {{
            background: var(--samsung-blue);
            color: #fff;
            border-color: var(--samsung-blue);
            box-shadow: 0 3px 8px rgba(20, 40, 160, 0.2);
        }}
        .tab-panel {{ display: none; }}
        .tab-panel.active {{ display: block; }}
        .card {{
            background: var(--card-bg);
            border-radius: 10px;
            border: 1px solid var(--border-color);
            box-shadow: 0 2px 4px rgba(0,0,0,0.04);
            margin-bottom: 22px;
            overflow: hidden;
        }}
        .card-header {{
            padding: 16px 22px;
            border-bottom: 1px solid var(--border-color);
            display: flex;
            justify-content: space-between;
            align-items: center;
            background: #fafbfc;
            flex-wrap: wrap;
            gap: 10px;
        }}
        .card-header h2 {{ font-size: 17px; font-weight: 700; }}
        .filter-controls {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
        .search-input, .select-control {{
            padding: 8px 12px;
            border: 1px solid var(--border-color);
            border-radius: 6px;
            font-size: 13px;
        }}
        .search-input {{ min-width: 240px; }}
        table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; text-align: left; }}
        th {{
            background: #f8fafc;
            color: var(--text-muted);
            font-weight: 700;
            padding: 12px 14px;
            border-bottom: 2px solid var(--border-color);
            white-space: nowrap;
        }}
        td {{ padding: 12px 14px; border-bottom: 1px solid var(--border-color); vertical-align: top; }}
        tr:hover td {{ background: #f8fafc; }}
        .country-badge {{
            display: inline-block;
            background: #e0e7ff;
            color: #3730a3;
            font-weight: 700;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 12px;
        }}
        .pt-badge {{
            display: inline-block;
            background: #f1f5f9;
            color: #334155;
            font-weight: 600;
            padding: 2px 7px;
            border-radius: 4px;
            font-size: 11px;
        }}
        .device-badge {{
            display: inline-block;
            font-size: 10px;
            font-weight: 700;
            padding: 2px 6px;
            border-radius: 4px;
            text-transform: uppercase;
            margin-left: 4px;
            vertical-align: middle;
        }}
        .badge-desktop {{
            background: rgba(59, 130, 246, 0.18);
            color: #60a5fa;
            border: 1px solid rgba(59, 130, 246, 0.35);
        }}
        .badge-mobile {{
            background: rgba(168, 85, 247, 0.18);
            color: #c084fc;
            border: 1px solid rgba(168, 85, 247, 0.35);
        }}
        .area-badge {{
            display: inline-block;
            background: #fef3c7;
            color: #92400e;
            border: 1px solid #fde68a;
            font-weight: 700;
            padding: 2px 7px;
            border-radius: 4px;
            font-size: 11px;
            margin-bottom: 4px;
        }}
        .loc-btn {{
            display: inline-block;
            padding: 2px 8px;
            border-radius: 4px;
            font-size: 11.5px;
            font-weight: 700;
            text-decoration: none;
            margin-left: 4px;
            margin-bottom: 4px;
        }}
        .loc-btn-cap {{
            background: #fff7ed;
            color: #c2410c;
            border: 1px solid #fdba74;
        }}
        .loc-btn-cap:hover {{ background: #ffedd5; }}
        .loc-btn-live {{
            background: #eff6ff;
            color: #1d4ed8;
            border: 1px solid #93c5fd;
        }}
        .loc-btn-live:hover {{ background: #dbeafe; }}
        
        /* Enhanced CTA Path & Location Box */
        .cta-path-card {{
            margin-top: 8px;
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-left: 4px solid #ef4444;
            border-radius: 6px;
            padding: 8px 10px;
            display: flex;
            flex-direction: column;
            gap: 6px;
        }}
        .cta-path-row {{
            display: flex;
            flex-direction: column;
            gap: 2px;
        }}
        .cta-badge {{
            font-size: 11px;
            font-weight: 700;
            display: inline-flex;
            align-items: center;
            gap: 4px;
        }}
        .badge-start {{ color: #2563eb; }}
        .badge-final {{ color: #dc2626; }}
        .cta-sublabel {{ font-size: 10.5px; font-weight: 400; color: #64748b; margin-left: 4px; }}
        .tag-redirect {{
            background: #fee2e2;
            color: #b91c1c;
            border: 1px solid #fca5a5;
            padding: 1px 5px;
            border-radius: 3px;
            font-size: 10px;
            font-weight: 600;
            margin-left: 4px;
        }}
        .cta-url-wrap {{
            display: flex;
            align-items: center;
            gap: 6px;
            background: #ffffff;
            border: 1px solid #cbd5e1;
            border-radius: 4px;
            padding: 4px 8px;
        }}
        .cta-link {{
            font-family: Consolas, monospace;
            font-size: 11.5px;
            color: #1d4ed8;
            text-decoration: none;
            word-break: break-all;
            flex: 1;
            line-height: 1.4;
        }}
        .cta-link:hover {{ text-decoration: underline; color: #1e40af; }}
        .cta-link-final {{ color: #c2410c; font-weight: 600; }}
        .cta-copy-btn {{
            font-size: 11px;
            padding: 2px 7px;
            background: #f1f5f9;
            color: #475569;
            border: 1px solid #cbd5e1;
            border-radius: 3px;
            cursor: pointer;
            white-space: nowrap;
            transition: 0.15s;
        }}
        .cta-copy-btn:hover {{ background: #e2e8f0; color: #0f172a; }}
        .loc-meta-title {{ font-size: 11px; font-weight: 700; color: #0369a1; margin-bottom: 4px; }}
        .loc-meta-item {{ margin-bottom: 2px; }}
        .highlight-title {{ font-weight: 600; color: #0f172a; }}
        .pos-badge {{
            background: #e0f2fe;
            color: #0369a1;
            border: 1px solid #bae6fd;
            padding: 1px 5px;
            border-radius: 3px;
            font-weight: 700;
            font-size: 10.5px;
        }}

        .loc-meta {{
            margin-top: 6px;
            padding: 6px 8px;
            background: #f8fafc;
            border-radius: 6px;
            border: 1px solid #e2e8f0;
            font-size: 11.5px;
            color: #475569;
            line-height: 1.45;
        }}
        .url-sub {{
            font-size: 11.5px;
            color: #64748b;
            word-break: break-all;
            margin-top: 4px;
        }}
        .url-final {{
            color: var(--samsung-blue);
            font-weight: 600;
        }}
        .text-details {{
            margin-top: 4px;
            font-size: 11.5px;
            color: #64748b;
            cursor: pointer;
        }}
        .text-details summary {{ font-weight: 600; color: #475569; }}
        .text-full-box {{
            margin-top: 4px;
            padding: 6px 8px;
            background: #f1f5f9;
            border-radius: 4px;
            max-height: 110px;
            overflow-y: auto;
            font-size: 11px;
            color: #334155;
            word-break: break-word;
        }}
        .sev-badge {{
            display: inline-block;
            padding: 3px 9px;
            border-radius: 20px;
            font-weight: 800;
            font-size: 11px;
        }}
        .sev-critical {{ background: #fee2e2; color: #991b1b; border: 1px solid #f87171; }}
        .sev-high {{ background: #ffedd5; color: #9a3412; border: 1px solid #fb923c; }}
        .sev-medium {{ background: #fef9c3; color: #854d0e; border: 1px solid #facc15; }}
        .sev-low {{ background: #e0f2fe; color: #075985; border: 1px solid #38bdf8; }}
        .tag {{
            display: inline-block;
            padding: 3px 10px;
            border-radius: 20px;
            font-weight: 700;
            font-size: 12px;
        }}
        .tag-pass {{ background: #d1fae5; color: #065f46; }}
        .tag-fail {{ background: #fee2e2; color: #991b1b; }}
        .url-link {{ color: var(--samsung-blue); text-decoration: none; font-weight: 500; }}
        .url-link:hover {{ text-decoration: underline; }}
        .defect-msg {{ color: #b91c1c; font-weight: 600; }}
        .pass-msg {{ color: #047857; font-weight: 500; }}
        .jira-preview {{
            margin-top: 6px;
            padding: 4px 8px;
            background: #f8fafc;
            border-left: 3px solid var(--samsung-blue);
            font-size: 12px;
            color: #334155;
        }}
        .model-details {{
            margin-top: 6px;
            cursor: pointer;
            background: #fff5f5;
            padding: 6px 10px;
            border-radius: 6px;
            border: 1px solid #fed7d7;
        }}
        .model-details summary {{ font-weight: 600; color: #c53030; font-size: 12px; }}
        .model-details ul {{ margin: 6px 0 0 18px; font-size: 12px; color: #742a2a; }}
        .copy-btn {{
            background: #eff6ff;
            color: #1d4ed8;
            border: 1px solid #bfdbfe;
            padding: 5px 10px;
            border-radius: 6px;
            font-size: 12px;
            font-weight: 600;
            cursor: pointer;
            margin-right: 4px;
        }}
        .copy-btn:hover {{ background: #dbeafe; }}
        .copy-full {{ background: #1428a0; color: #fff; border-color: #1428a0; }}
        .copy-full:hover {{ background: #0c1854; }}
        #toast {{
            visibility: hidden;
            min-width: 260px;
            background-color: #1e293b;
            color: #fff;
            text-align: center;
            border-radius: 8px;
            padding: 12px 18px;
            position: fixed;
            z-index: 9999;
            right: 30px;
            bottom: 30px;
            font-size: 14px;
            font-weight: 600;
            box-shadow: 0 4px 12px rgba(0,0,0,0.2);
        }}
        #toast.show {{ visibility: visible; }}

        /* Screenshot Location Highlight Modal */
        .modal {{
            display: none;
            position: fixed;
            z-index: 10000;
            left: 0;
            top: 0;
            width: 100%;
            height: 100%;
            background-color: rgba(15, 23, 42, 0.85);
        }}
        .modal-content {{
            position: relative;
            background-color: #1e293b;
            margin: 2% auto;
            padding: 20px;
            border: 1px solid #334155;
            width: 92%;
            max-width: 1250px;
            height: 88%;
            border-radius: 12px;
            display: flex;
            flex-direction: column;
        }}
        .modal-title {{
            font-size: 16px;
            font-weight: 700;
            color: #fff;
            margin-bottom: 12px;
        }}
        .close-modal {{
            position: absolute;
            right: 24px;
            top: 14px;
            color: #cbd5e1;
            font-size: 28px;
            font-weight: bold;
            cursor: pointer;
        }}
        .close-modal:hover {{ color: #fff; }}
        .screenshot-container {{
            flex: 1;
            overflow: auto;
            position: relative;
            border: 1px solid #334155;
            background: #0f172a;
            border-radius: 8px;
        }}
        #modalImg {{ display: block; width: 100% !important; height: auto; }}
        #highlightBox {{
            position: absolute;
            border: 4px solid #ef4444;
            background-color: rgba(239, 68, 68, 0.25);
            box-shadow: 0 0 18px rgba(239, 68, 68, 0.9), inset 0 0 10px rgba(239, 68, 68, 0.5);
            border-radius: 4px;
            pointer-events: none;
        }}
    </style>
</head>
<body>
    <div class="header">
        <div>
            <h1>Samsung Dotcom Unified QA Automation Report</h1>
            <p>검증 일시: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")} | 검증 기준: Category Definition ver.3.3 (UI/CTA + PF Filter + Spec Audit)</p>
        </div>
        <button class="copy-btn" style="background:rgba(255,255,255,0.2); color:#fff; border-color:rgba(255,255,255,0.4); padding:8px 16px;" onclick="window.print()">🖨️ 보고서 인쇄 / PDF</button>
    </div>

    <!-- KPI Cards -->
    <div class="kpi-container">
        <div class="kpi-card">
            <div class="kpi-title">검사 페이지 수</div>
            <div class="kpi-value">{total_pages}</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">총 발견 결함 수</div>
            <div class="kpi-value" style="color:{'#ef4444' if total_defects > 0 else '#10b981'};">{total_defects}</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">CRITICAL (링크/CTA/가격)</div>
            <div class="kpi-value" style="color:#991b1b;">{sev_totals['Critical']}</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">HIGH (필터누락/이미지/오버랩)</div>
            <div class="kpi-value" style="color:#9a3412;">{sev_totals['High']}</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">MEDIUM (컨텐츠중복/비디오)</div>
            <div class="kpi-value" style="color:#854d0e;">{sev_totals['Medium']}</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">검사 CTA / PF 필터 수</div>
            <div class="kpi-value" style="font-size:20px;">CTA {total_ctas_checked} / 필터 {total_filters_checked}</div>
        </div>
    </div>

    <!-- Navigation Tabs -->
    <div class="tabs">
        <button class="tab-btn active" onclick="switchTab('tab-guide', this)">🚨 공식 검증 가이드 결함 & Jira 티켓 센터 ({total_defects})</button>
        <button class="tab-btn" onclick="switchTab('tab-fast', this)">🔗 Stage 1: UI / CTA / 브로큰링크 / 중복 컨텐츠 상세</button>
        <button class="tab-btn" onclick="switchTab('tab-filter', this)">🔍 Stage 2: PF 필터 & 제품 스펙 감사 상세 ({total_filters_checked})</button>
    </div>

    <!-- TAB 1: Official Verification Guide Defect Center -->
    <div id="tab-guide" class="tab-panel active">
        <div class="card">
            <div class="card-header">
                <h2>공식 검증 가이드 기준 결함 목록 및 원클릭 Jira 티켓 생성</h2>
                <div class="filter-controls">
                    <select id="guideSevSelect" class="select-control" onchange="filterGuideTable()">
                        <option value="ALL">모든 심각도 (All Severities)</option>
                        <option value="Critical">Critical Only</option>
                        <option value="High">High Only</option>
                        <option value="Medium">Medium Only</option>
                        <option value="Low">Low Only</option>
                    </select>
                    <select id="guideCountrySelect" class="select-control" onchange="filterGuideTable()">
                        <option value="ALL">전체 국가 (All)</option>
                        {country_options_html}
                    </select>
                    <input type="text" id="guideSearchInput" class="search-input" placeholder="결함명, 섹션명, Jira 타이틀 검색..." onkeyup="filterGuideTable()">
                </div>
            </div>
            <div class="card-body" style="padding:0;">
                <table id="guideTable">
                    <thead>
                        <tr>
                            <th width="9%">국가 / 구분</th>
                            <th width="8%">심각도</th>
                            <th width="14%">가이드 결함 분류</th>
                            <th width="32%">발생 위치 (캡처본/라이브 보기) & 대상 요소</th>
                            <th width="25%">결함 상세 내역 및 표준 Jira 제목</th>
                            <th width="12%">Jira 티켓 복사</th>
                        </tr>
                    </thead>
                    <tbody>
                        {defect_rows_html}
                    </tbody>
                </table>
            </div>
        </div>
    </div>

    <!-- TAB 2: Stage 1 Fast UI / CTA / Link Details -->
    <div id="tab-fast" class="tab-panel">
        {fast_sections_html}
    </div>

    <!-- TAB 3: Stage 2 PF Filter & Spec Audit Details -->
    <div id="tab-filter" class="tab-panel">
        <div class="card">
            <div class="card-header">
                <h2>PF 필터별 API / UI 수량 및 제품 스펙 전수 검증 내역</h2>
                <div class="filter-controls">
                    <select id="pfStatusSelect" class="select-control" onchange="filterPfTable()">
                        <option value="ALL">모든 상태 (All)</option>
                        <option value="FAIL">결함만 보기 (FAIL Only)</option>
                        <option value="PASS">정상만 보기 (PASS Only)</option>
                    </select>
                    <input type="text" id="pfSearchInput" class="search-input" placeholder="필터 그룹, 옵션명, 모델명 검색..." onkeyup="filterPfTable()">
                </div>
            </div>
            <div class="card-body" style="padding:0;">
                <table id="pfTable">
                    <thead>
                        <tr>
                            <th>국가</th>
                            <th>카테고리</th>
                            <th>대상 URL</th>
                            <th>필터 그룹</th>
                            <th>필터 옵션명</th>
                            <th>API 수량</th>
                            <th>UI 수량</th>
                            <th>상태</th>
                            <th>결함 내용 및 누락/오노출 모델</th>
                        </tr>
                    </thead>
                    <tbody>
                        {filter_rows_html}
                    </tbody>
                </table>
            </div>
        </div>
    </div>

    <!-- Screenshot Highlight Modal -->
    <div id="screenshotModal" class="modal">
        <div class="modal-content">
            <span class="close-modal">&times;</span>
            <div class="modal-title">🔍 페이지 캡처본 내 정확한 결함 위치 확인 (빨간 박스로 자동 스크롤)</div>
            <div class="screenshot-container">
                <img id="modalImg" src="" alt="Full Page Screenshot">
                <div id="highlightBox"></div>
            </div>
        </div>
    </div>

    <div id="toast">복사 완료!</div>

    <script>
        function switchTab(tabId, btnEl) {{
            document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
            document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            document.getElementById(tabId).classList.add('active');
            btnEl.classList.add('active');
        }}

        function copyFromAttr(btnEl, msg) {{
            const text = btnEl.getAttribute('data-copy') || '';
            copyText(text, msg);
        }}

        function copyText(text, msg) {{
            navigator.clipboard.writeText(text).then(() => {{
                let t = document.getElementById('toast');
                t.innerText = msg;
                t.classList.add('show');
                setTimeout(() => t.classList.remove('show'), 2200);
            }});
        }}

        function filterGuideTable() {{
            let sev = document.getElementById('guideSevSelect').value;
            let cnt = document.getElementById('guideCountrySelect').value;
            let q = document.getElementById('guideSearchInput').value.toLowerCase();
            document.querySelectorAll('#guideTable tbody tr.defect-row').forEach(row => {{
                let rSev = row.getAttribute('data-severity');
                let rCnt = row.getAttribute('data-country');
                let text = row.innerText.toLowerCase();
                let show = (sev === 'ALL' || rSev === sev) && (cnt === 'ALL' || rCnt === cnt) && (!q || text.includes(q));
                row.style.display = show ? '' : 'none';
            }});
        }}

        function filterPfTable() {{
            let st = document.getElementById('pfStatusSelect').value;
            let q = document.getElementById('pfSearchInput').value.toLowerCase();
            document.querySelectorAll('#pfTable tbody tr.filter-row').forEach(row => {{
                let rSt = row.getAttribute('data-status');
                let text = row.innerText.toLowerCase();
                let show = (st === 'ALL' || rSt === st) && (!q || text.includes(q));
                row.style.display = show ? '' : 'none';
            }});
        }}

        document.addEventListener('DOMContentLoaded', function() {{
            const modal = document.getElementById('screenshotModal');
            const modalImg = document.getElementById('modalImg');
            const highlightBox = document.getElementById('highlightBox');
            const container = document.querySelector('.screenshot-container');
            const closeModal = document.querySelector('.close-modal');

            document.querySelectorAll('.view-location-btn').forEach(btn => {{
                btn.addEventListener('click', function(e) {{
                    e.preventDefault();
                    const screenshotUrl = this.getAttribute('data-screenshot');
                    const rx = parseFloat(this.getAttribute('data-rect-x')) || 0;
                    const ry = parseFloat(this.getAttribute('data-rect-y')) || 0;
                    const rw = Math.max(24, parseFloat(this.getAttribute('data-rect-w')) || 60);
                    const rh = Math.max(24, parseFloat(this.getAttribute('data-rect-h')) || 40);
                    const docW = parseFloat(this.getAttribute('data-doc-w')) || 1280;

                    if (!screenshotUrl) {{
                        alert('이 페이지의 스크린샷이 존재하지 않습니다.');
                        return;
                    }}

                    modalImg.src = screenshotUrl;
                    modal.style.display = 'block';

                    modalImg.onload = function() {{
                        setTimeout(() => {{
                            const imgWidth = modalImg.clientWidth;
                            if (imgWidth === 0) return;

                            const ratio = imgWidth / docW;
                            const boxX = rx * ratio;
                            const boxY = ry * ratio;
                            const boxW = rw * ratio;
                            const boxH = rh * ratio;

                            highlightBox.style.left = boxX + 'px';
                            highlightBox.style.top = boxY + 'px';
                            highlightBox.style.width = boxW + 'px';
                            highlightBox.style.height = boxH + 'px';

                            const scrollTargetY = boxY - (container.clientHeight / 2) + (boxH / 2);
                            container.scrollTo({{
                                top: Math.max(0, scrollTargetY),
                                left: 0,
                                behavior: 'smooth'
                            }});
                        }}, 60);
                    }};

                    if (modalImg.complete) {{
                        modalImg.onload();
                    }}
                }});
            }});

            closeModal.onclick = function() {{ modal.style.display = 'none'; }};
            window.onclick = function(event) {{
                if (event.target == modal) modal.style.display = 'none';
            }};
        }});
    </script>
</body>
</html>
"""
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(html_doc)

        return report_path
