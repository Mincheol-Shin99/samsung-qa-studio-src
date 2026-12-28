# -*- coding: utf-8 -*-
import os
import urllib.parse
from datetime import datetime
from collections import defaultdict
from unified_reporter import generate_text_fragment

class Reporter:
    def __init__(self, output_dir="reports"):
        self.output_dir = output_dir
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)

    def generate_html(self, results):
        # Group by country
        country_groups = defaultdict(list)
        for r in results:
            country_groups[r.get('country_code', 'GLOBAL')].append(r)
            
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        countries_str = "_".join(sorted(country_groups.keys()))
        countries_str = countries_str.replace("/", "_").replace("\\", "_")
        report_file = os.path.join(self.output_dir, f"qa_path_report_{countries_str}_{timestamp}.html")

        total_pages = len(results)
        cta_fails = sum(r['summary'].get('cta_failed', 0) for r in results)
        anchor_fails = sum(r['summary'].get('anchor_failed', 0) for r in results)
        vid_fails = sum(r['summary'].get('video_failed', 0) for r in results)
        img_fails = sum(sum(1 for img in r.get('images', []) if img.get('status') != '성공') for r in results)
        carousel_fails = sum(r['summary'].get('carousel_failed', 0) for r in results)
        duplicate_product_fails = sum(len(r.get('duplicate_products', [])) for r in results)
        filter_fails = sum(r['summary'].get('filter_failed', 0) for r in results)
        quickview_fails = sum(r['summary'].get('quickview_failed', 0) for r in results)

        # 국가별 요약 테이블 및 사이드바 링크 생성
        country_summary_rows = ""
        sidebar_links = ""
        for country, items in sorted(country_groups.items()):
            c_cta_total = sum(i['summary'].get('cta_total', 0) for i in items)
            c_cta_fails = sum(i['summary'].get('cta_failed', 0) for i in items)
            c_anchor_total = sum(i['summary'].get('anchor_total', 0) for i in items)
            c_anchor_fails = sum(i['summary'].get('anchor_failed', 0) for i in items)
            c_vid_total = sum(i['summary'].get('video_total', 0) for i in items)
            c_vid_fails = sum(i['summary'].get('video_failed', 0) for i in items)
            c_img_total = sum(i['summary'].get('image_total', 0) for i in items)
            c_img_fails = sum(sum(1 for img in i.get('images', []) if img.get('status') != '성공') for i in items)
            c_carousel_total = sum(i['summary'].get('carousel_total', 0) for i in items)
            c_carousel_fails = sum(i['summary'].get('carousel_failed', 0) for i in items)
            c_filter_total = sum(i['summary'].get('filter_total', 0) for i in items)
            c_filter_fails = sum(i['summary'].get('filter_failed', 0) for i in items)
            c_dup_product_fails = sum(len(item.get('duplicate_products', [])) for item in items)
            c_quickview_fails = sum(i['summary'].get('quickview_failed', 0) for i in items)
            
            c_total_fails = c_cta_fails + c_vid_fails + c_anchor_fails + c_img_fails + c_carousel_fails + c_dup_product_fails + c_filter_fails + c_quickview_fails
            status_cls = "tag-fail" if c_total_fails > 0 else "tag-pass"
            status_label = "이슈 발견" if c_total_fails > 0 else "정상"
            
            country_summary_rows += f"""
            <tr>
                <td><span class='country-badge'>{country}</span></td>
                <td>{len(items)}</td>
                <td><span class='{"err-msg" if c_cta_fails > 0 else ""}'>{c_cta_fails}</span> / {c_cta_total}</td>
                <td><span class='{"err-msg" if c_anchor_fails > 0 else ""}'>{c_anchor_fails}</span> / {c_anchor_total}</td>
                <td><span class='{"err-msg" if c_img_fails > 0 else ""}'>{c_img_fails}</span> / {c_img_total}</td>
                <td><span class='{"err-msg" if c_vid_fails > 0 else ""}'>{c_vid_fails}</span> / {c_vid_total}</td>
                <td><span class='{"err-msg" if c_carousel_fails > 0 else ""}'>{c_carousel_fails}</span> / {c_carousel_total}</td>
                <td><span class='{"err-msg" if c_filter_fails > 0 else ""}'>{c_filter_fails}</span> / {c_filter_total}</td>
                <td><span class='{"err-msg" if c_dup_product_fails > 0 else ""}'>{c_dup_product_fails}</span></td>
                <td><span class='tag {status_cls}'>{status_label}</span></td>
            </tr>"""

        # 국가별 분석 내역 및 사이드바 링크 생성
        pages_html = ""
        for country, items in sorted(country_groups.items()):
            sidebar_links += f"<a href='#country-{country}'>{country} ({len(items)})</a>"
            pages_html += f"<div id='country-{country}' class='country-section'><h2 class='country-header'>📍 {country} 분석 내역 ({len(items)} 페이지)</h2>"
            
            for r in items:
                cta_rows = ""
                anchor_rows = ""
                img_rows = ""
                video_rows = ""
                carousel_rows = ""
                dup_product_rows = ""
                filter_rows = ""

                # 1. CTAs (실패 항목 우선 정렬)
                sorted_ctas = sorted(r.get('ctas', []), key=lambda x: 0 if x.get('status') == '실패' or x.get('status') == 'fail' else 1)
                for c in sorted_ctas:
                    is_fail = c.get('status') == '실패' or c.get('status') == 'fail'
                    tag_class = "tag-fail" if is_fail else "tag-pass"
                    err_msg_class = "err-msg" if is_fail else ""
                    status_lbl = "실패" if is_fail else "성공"
                    
                    # 위치 보기 링크 생성
                    source_link = ""
                    if r.get('url'):
                        rect = c.get('rect', {'x': 0, 'y': 0, 'w': 0, 'h': 0})
                        screenshot_path = r.get('screenshot', '')
                        doc_w = r.get('doc_width', 1280)
                        doc_h = r.get('doc_height', 5000)
                        
                        local_link = ""
                        if screenshot_path:
                            local_link = f""" <a href='#' class='view-location-btn' 
                                                data-screenshot='{screenshot_path}' 
                                                data-rect-x='{rect.get("x", 0)}' 
                                                data-rect-y='{rect.get("y", 0)}' 
                                                data-rect-w='{rect.get("w", 0)}' 
                                                data-rect-h='{rect.get("h", 0)}' 
                                                data-doc-w='{doc_w}' 
                                                data-doc-h='{doc_h}'
                                                style='font-size:0.65rem; color:var(--warn); margin-left:8px; text-decoration:none;'>🔍 캡처본 보기</a>"""
                                                 
                        is_carousel = c.get('isCarouselCta', False)
                        if is_carousel and c.get('context'):
                            target_text = c['context']
                            if ' > ' in target_text:
                                target_text = target_text.split(' > ')[0].strip()
                            fragment = generate_text_fragment(target_text, "")
                        else:
                            fragment = generate_text_fragment(c['text'], c.get('context', ''))
                            
                        parentId_hash = c['parentId'] if c.get('parentId') else ""
                        live_url = f"{r['url']}#{parentId_hash}{fragment}"
                        
                        live_link = f""" <a href='{live_url}' target='_blank' 
                                            style='font-size:0.65rem; color:var(--accent); margin-left:8px; text-decoration:none;'>🌐 라이브 위치</a>"""
                        
                        source_link = local_link + live_link
                    
                    cta_name_html = c['text'] or '(텍스트 미식별)'
                    if c.get('start_url') and c['start_url'] != "없음 (href 속성 누락)":
                        cta_name_html = f"<a href='{c['start_url']}' target='_blank' style='color:var(--accent); text-decoration:underline;'><strong>{cta_name_html}</strong></a>"
                    else:
                        cta_name_html = f"<strong>{cta_name_html}</strong>"
                        
                    context_info = ""
                    if c.get('component'): context_info += f"<div style='font-size:0.7rem; color:#8b949e; margin-top:4px;'>⚙️ <strong>컴포넌트:</strong> {c['component']}</div>"
                    if c.get('parentId'): context_info += f"<div style='font-size:0.7rem; color:#8b949e; margin-top:2px;'>🆔 <strong>부모 ID:</strong> #{c['parentId']}</div>"
                    if c.get('context'): context_info += f"<div style='font-size:0.7rem; color:#8b949e; margin-top:2px;'>📍 <strong>위치/제목:</strong> {c['context']}</div>"
                        
                    cta_rows += f"""
                    <tr>
                        <td width='25%'>
                            <span class='area-tag'>{c['area']}</span>{source_link}<br>
                            {cta_name_html}
                            {context_info}
                        </td>
                        <td width='45%'><div class='url-path'>시작: {c['start_url']}</div><div class='url-path final-url'>최종: {c['final_url']}</div></td>
                        <td width='30%'><span class='tag {tag_class}'>{status_lbl}</span>{f"<div class='{err_msg_class}' style='margin-top:5px;'>{c['message']}</div>" if c['message'] else ""}</td>
                    </tr>"""

                # 2. Anchors
                sorted_anchors = sorted(r.get('anchors', []), key=lambda x: 0 if x.get('status') == '실패' or x.get('status') == 'fail' else 1)
                for a in sorted_anchors:
                    is_fail = a.get('status') == '실패' or a.get('status') == 'fail'
                    tag_class = "tag-fail" if is_fail else "tag-pass"
                    status_lbl = "실패" if is_fail else "성공"
                    err_msg = a.get('message', '')
                    anchor_rows += f"""<tr>
                        <td width='20%'><span class='area-tag'>{a.get('area','')}</span><br><strong>{a['text'][:100]}</strong></td>
                        <td width='50%'><div class='url-path'>시작: {a['href']}</div><div class='url-path final-url'>최종: {a['href']}</div></td>
                        <td width='30%'><span class='tag {tag_class}'>{status_lbl}</span>{f"<div class='err-msg' style='margin-top:5px;'>{err_msg}</div>" if is_fail and err_msg else ""}</td>
                    </tr>"""

                # 3. Images
                sorted_images = sorted(r.get('images', []), key=lambda x: 0 if x.get('status') == '실패' or x.get('status') == 'fail' else 1)
                for img in sorted_images:
                    is_fail = img.get('status') == '실패' or img.get('status') == 'fail'
                    
                    category_badge = ""
                    severity_badge = ""
                    sev_color = "#ff7b72"
                    
                    if is_fail:
                        msg = img.get('message', '')
                        if '엑스박스' in msg or '로드 실패' in msg:
                            cat = "Broken Image"
                            sev = "CRITICAL"
                            sev_color = "#f85149" # red
                        elif '비정상 축소' in msg or '레이아웃 깨짐' in msg:
                            cat = "Abnormally Small Image"
                            sev = "MAJOR"
                            sev_color = "#d29922" # orange
                        elif '[Overlap]' in msg or '텍스트' in msg:
                            cat = "Text 이슈"
                            sev = "MAJOR"
                            sev_color = "#d29922"
                        else:
                            cat = "Other Issue"
                            sev = "MINOR"
                            sev_color = "#8b949e" # gray
                            
                        category_badge = f"<span class='tag' style='background:#1f2428; border:1px solid #30363d; color:#c9d1d9; margin-left:5px;'>{cat}</span>"
                        severity_badge = f"<span class='tag' style='background:transparent; border:1px solid {sev_color}; color:{sev_color}; margin-left:5px;'>{sev}</span>"

                    tag_class = "tag-fail" if is_fail else "tag-pass"
                    status_lbl = "실패" if is_fail else "성공"
                    thumb_html = f"<img src='{img['src']}' style='max-width: 80px; max-height: 80px; border-radius: 4px; border: 1px solid #30363d;'/>" if img.get('src') else ""
                    err_msg = img.get('message', '')
                    loc_btn = ""
                    if is_fail and r.get('screenshot') and 'ix' in img and img['ix'] is not None:
                        loc_btn = f"<br><a href='#' class='view-location-btn' data-screenshot='{r.get('screenshot')}' data-rect-x='{img.get('ix',0)}' data-rect-y='{img.get('iy',0)}' data-rect-w='{img.get('iw',0)}' data-rect-h='{img.get('ih',0)}' data-doc-w='1280' data-doc-h='{r.get('page_height', 0)}' style='font-size:0.65rem; color:var(--warn); text-decoration:none;'>🔍 캡처본에서 위치 보기</a>"

                    img_rows += f"""<tr>
                        <td>
                            <div style='display:flex;'>
                                {thumb_html}
                                <div style='margin-left:15px; flex:1;'>
                                    <div class='url-path' style='margin-bottom:4px; word-break:break-all;'>{img['src']}</div>
                                    <div class='area-tag'>{img.get('area','')}</div>
                                    <div class='url-path' style='color:#8b949e; font-size:0.7rem;'>{img.get('className','')}</div>
                                </div>
                            </div>
                        </td>
                        <td>
                            <div style='margin-bottom:8px;'>
                                <span class='tag {tag_class}'>{status_lbl}</span>{category_badge}{severity_badge}
                            </div>
                            {f"<div class='err-msg' style='margin-top:5px; padding:8px; background:#21262d; border-radius:6px; border-left:3px solid {sev_color}; font-size:0.8rem;'>{err_msg}</div>" if is_fail and err_msg else ""}
                            <div class='url-path' style='margin-top:8px;'>크기: {img.get('dimensions','')} | Alt: {img.get('alt','')}{loc_btn}</div>
                        </td>
                    </tr>"""

                # 4. Videos
                sorted_videos = sorted(r.get('videos', []), key=lambda x: 0 if x.get('status') == '실패' or x.get('status') == 'fail' else 1)
                for v in sorted_videos:
                    is_fail = v.get('status') == '실패' or v.get('status') == 'fail'
                    tag_class = "tag-fail" if is_fail else "tag-pass"
                    status_lbl = "실패" if is_fail else "성공"
                    poster_html = f"<img src='{v['poster']}' style='max-width: 120px; max-height: 80px; border-radius: 4px; border: 1px solid #30363d;'/>" if v.get('poster') else "<div class='no-thumb'>썸네일 없음</div>"
                    context_info = f"<div><strong>섹션:</strong> {v.get('section', 'N/A')}</div><div><strong>근처 헤딩:</strong> {v.get('context', '없음')}</div>"
                    err_msg = v.get('message', '')
                    video_rows += f"""<tr>
                        <td>
                            <div style='display: flex;'>
                                {poster_html}
                                <div style='margin-left:15px; flex:1;'>
                                    <div class='url-path' style='margin-bottom: 5px;'>{v['src']}</div>
                                    <div class='area-tag'>{v.get('area','')}</div>
                                    <div style='font-size:0.75rem; color:#c9d1d9; margin-top:8px;'>{context_info}</div>
                                </div>
                            </div>
                        </td>
                        <td>
                            <span class='tag {tag_class}'>{status_lbl}</span>
                            {f"<div class='err-msg'>{err_msg}</div>" if is_fail and err_msg else ""}
                        </td>
                    </tr>"""

                # 5. Carousels
                sorted_carousels = sorted(r.get('carousels', []), key=lambda x: 0 if x.get('status') == '실패' or x.get('status') == 'fail' else 1)
                for c in sorted_carousels:
                    is_fail = c.get('status') == '실패' or c.get('status') == 'fail'
                    tag_class = "tag-fail" if is_fail else "tag-pass"
                    status_lbl = "중복 에러" if is_fail else "정상"
                    dup_info = ""
                    for d in c.get('duplicates', []):
                        snippet = d.get('content', '')[:60] + '...' if len(d.get('content', '')) > 60 else d.get('content', '')
                        dup_info += f"<div style='margin-bottom:8px;'><strong>슬라이드 {d['duplicateIndex']+1}번</strong>이 {d['originalIndex']+1}번과 동일<br><span style='color:#8b949e; font-size:0.8rem;'>내용: &quot;{snippet}&quot;</span></div>"
                    carousel_rows += f"""<tr>
                        <td><span class='area-tag'>{c.get('section','')}</span><br><strong>{c.get('heading','')}</strong></td>
                        <td>
                            <span class='tag {tag_class}'>{status_lbl}</span>
                            <div class='err-msg' style='margin-top:5px;'>{dup_info}</div>
                        </td>
                    </tr>"""

                # 6. Duplicate Products
                for dp in r.get('duplicate_products', []):
                    dup_product_rows += f"""<tr>
                        <td width='30%'>
                            <span class='area-tag'>중복 상품</span><br>
                            <strong>{dp.get('product', '상품명 미식별')}</strong>
                            <div style='font-size:0.7rem; color:#8b949e; margin-top:4px;'>⚙️ <strong>컴포넌트:</strong> {dp.get('component', 'N/A')}</div>
                        </td>
                        <td width='70%'>
                            <span class='tag tag-fail'>중복 발견</span>
                            <div class='err-msg'>{dp.get('error_type', '동일 상품 카드 중복 노출')}</div>
                            <div style='font-size:0.75rem; color:#8b949e; margin-top:5px;'>색상 옵션: {dp.get('color', 'N/A')}</div>
                        </td>
                    </tr>"""

                # 7. Filters
                for fe in r.get('filter_errors', []):
                    is_fail = fe.get('status') == '실패' or fe.get('status') == 'fail'
                    tag_class = "tag-fail" if is_fail else "tag-pass"
                    label = "필터 불일치" if is_fail else "검증 완료"
                    msg_class = "err-msg" if is_fail else ""
                    filter_rows += f"""<tr>
                        <td width='30%'><span class='area-tag'>{fe['category']}</span><br><strong>{fe['filter']}</strong></td>
                        <td width='70%'>
                            <span class='tag {tag_class}'>{label}</span>
                            <div class='{msg_class}'>{fe['message']} (URL: {fe.get('product_url', '')})</div>
                        </td>
                    </tr>"""

                # 8. Quick Views
                quickview_rows = ""
                for qv in r.get('quickviews', []):
                    is_fail = qv.get('status') == '실패' or qv.get('status') == 'fail'
                    tag_class = "tag-fail" if is_fail else "tag-pass"
                    label = "실패" if is_fail else "성공"
                    msg_class = "err-msg" if is_fail else ""
                    quickview_rows += f"""<tr>
                        <td width='35%'>
                            <span class='area-tag'>Quick View</span><br>
                            <strong>{qv.get('product', 'N/A')}</strong><br>
                            <span style='font-size:0.75rem; color:#8b949e;'>SKU: {qv.get('sku', 'N/A')} | 가격: {qv.get('price', 'N/A')}</span>
                        </td>
                        <td width='65%'>
                            <span class='tag {tag_class}'>{label}</span>
                            <div class='{msg_class}' style='margin-top:5px;'>{qv.get('message', '')}</div>
                        </td>
                    </tr>"""

                anchor_section = f"<div class='section-title'>앵커 검증 상세 내역</div><table><thead><tr><th>앵커 요소</th><th>타겟 ID</th><th>상태</th></tr></thead><tbody>{anchor_rows}</tbody></table>" if anchor_rows else ""
                image_section = f"<div class='section-title'>본문 이미지 에러 상세 내역</div><table><thead><tr><th>이미지 정보</th><th>에러 내용</th></tr></thead><tbody>{img_rows}</tbody></table>" if img_rows else ""
                video_section = f"<div class='section-title'>비디오 검증 상세 내역</div><table><thead><tr><th>비디오 소스</th><th>에러 내용</th></tr></thead><tbody>{video_rows}</tbody></table>" if video_rows else ""
                carousel_section = f"<div class='section-title'>캐러셀(Swiper) 중복 상세 내역</div><table><thead><tr><th>컴포넌트 정보</th><th>중복 내역</th></tr></thead><tbody>{carousel_rows}</tbody></table>" if carousel_rows else ""
                dup_product_section = f"<div class='section-title'>중복 상품(List/Grid) 노출 상세 내역</div><table><thead><tr><th>컴포넌트/상품 정보</th><th>에러 내용</th></tr></thead><tbody>{dup_product_rows}</tbody></table>" if dup_product_rows else ""
                filter_section = f"<div class='section-title'>PF 필터 검증 상세 내역</div><table><thead><tr><th>카테고리/필터명</th><th>에러 내용</th></tr></thead><tbody>{filter_rows}</tbody></table>" if filter_rows else ""
                quickview_section = f"<div class='section-title'>Quick View 팝업 검증 상세 내역</div><table><thead><tr><th>상품 정보</th><th>상태 / 에러 상세</th></tr></thead><tbody>{quickview_rows}</tbody></table>" if quickview_rows else ""

                pages_html += f"""
                <div class="page-item">
                    <div class="page-info"><strong>{r.get('qa_page_type', 'ETC')}</strong> | {r['url']}<div class='url-path'>상태: {r['status_code']} | 시간: {r['timestamp']}</div></div>
                    <div class="section-title">CTA 검증 상세 내역</div>
                    <table><thead><tr><th>클릭 요소</th><th>이동 경로</th><th>상태</th></tr></thead><tbody>{cta_rows or '<tr><td colspan=3>데이터 없음</td></tr>'}</tbody></table>
                    {anchor_section} {image_section} {video_section} {carousel_section} {dup_product_section} {filter_section} {quickview_section}
                </div>"""
                
            pages_html += "</div>"

        # Generate HTML from template
        html_template = f"""<!DOCTYPE html>
<html lang="ko">
<head>
    <meta charset="UTF-8">
    <title>Samsung.com QA 글로벌 통합 리포트</title>
    <style>
        :root {{ --bg: #0d1117; --card: #161b22; --border: #30363d; --text: #c9d1d9; --accent: #58a6ff; --fail: #f85149; --pass: #3fb950; --warn: #d29922; }}
        body {{ font-family: 'Inter', sans-serif; background-color: var(--bg); color: var(--text); margin: 0; padding: 0; display: flex; }}
        
        .sidebar {{ width: 220px; background: #010409; border-right: 1px solid var(--border); height: 100vh; position: fixed; padding: 20px; box-sizing: border-box; overflow-y: auto; }}
        .sidebar h2 {{ font-size: 1rem; color: var(--accent); margin-top: 0; }}
        .sidebar a {{ display: block; padding: 10px; color: var(--text); text-decoration: none; border-radius: 6px; font-size: 0.9rem; margin-bottom: 5px; border: 1px solid transparent; }}
        .sidebar a:hover {{ background: #161b22; border-color: var(--border); }}
        
        .content {{ margin-left: 220px; flex: 1; padding: 40px; max-width: 1200px; }}
        header {{ border-bottom: 2px solid var(--accent); padding-bottom: 20px; margin-bottom: 40px; display: flex; justify-content: space-between; align-items: flex-end; }}
        .stats {{ display: flex; gap: 15px; }}
        .stat-box {{ background: var(--card); border: 1px solid var(--border); padding: 15px 20px; border-radius: 10px; text-align: center; }}
        .stat-box .num {{ font-size: 1.4rem; font-weight: bold; display: block; }}
        .stat-box.err .num {{ color: var(--fail); }}

        .summary-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 25px; margin-bottom: 50px; }}
        .summary-card h3 {{ margin-top: 0; color: var(--accent); }}
        .country-section {{ margin-bottom: 60px; scroll-margin-top: 40px; }}
        .country-header {{ border-left: 5px solid var(--accent); padding-left: 15px; color: var(--accent); margin-bottom: 25px; }}
        .country-badge {{ background: var(--accent); color: #fff; padding: 2px 8px; border-radius: 4px; font-weight: bold; }}
        
        .page-item {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; margin-bottom: 30px; overflow: hidden; }}
        .page-info {{ padding: 15px 20px; background: #21262d; border-bottom: 1px solid var(--border); font-size: 1rem; }}
        .section-title {{ padding: 10px 20px; background: #010409; font-weight: bold; color: var(--accent); font-size: 0.85rem; text-transform: uppercase; }}
        
        table {{ width: 100%; border-collapse: collapse; }}
        th {{ background: #161b22; padding: 12px 15px; text-align: left; font-size: 0.75rem; color: #8b949e; border-bottom: 1px solid var(--border); }}
        td {{ padding: 15px; border-bottom: 1px solid var(--border); font-size: 0.85rem; vertical-align: top; }}
        .url-path {{ font-size: 0.75rem; color: #8b949e; word-break: break-all; }}
        .final-url {{ color: var(--accent); font-weight: 500; font-size: 0.8rem; }}
        .tag {{ padding: 3px 10px; border-radius: 6px; font-weight: bold; font-size: 0.7rem; display: inline-block; }}
        .tag-fail {{ background: #442326; color: #ff7b72; border: 1px solid #723b3e; }}
        .tag-pass {{ background: #233426; color: #7ee787; border: 1px solid #2ea043; }}
        .err-msg {{ color: #ff7b72; margin-top: 5px; font-weight: 500; }}
        .area-tag {{ font-size: 0.7rem; color: #d29922; background: #332b1d; padding: 2px 6px; border-radius: 4px; margin-bottom: 5px; display: inline-block; }}
        .no-thumb {{ width: 120px; height: 80px; background: #21262d; display: flex; align-items: center; justify-content: center; font-size: 0.7rem; color: #8b949e; border-radius: 4px; }}
        
        /* 모달 스타일 */
        .modal {{ display: none; position: fixed; z-index: 1000; left: 0; top: 0; width: 100%; height: 100%; background-color: rgba(0, 0, 0, 0.85); }}
        .modal-content {{ position: relative; background-color: #161b22; margin: 2% auto; padding: 20px; border: 1px solid #30363d; width: 90%; max-width: 1200px; height: 85%; border-radius: 12px; display: flex; flex-direction: column; box-sizing: border-box; }}
        .modal-title {{ font-size: 1.1rem; font-weight: bold; color: var(--accent); margin-bottom: 15px; margin-top: 0; }}
        .close-modal {{ position: absolute; right: 25px; top: 20px; color: #8b949e; font-size: 28px; font-weight: bold; cursor: pointer; }}
        .close-modal:hover {{ color: #fff; }}
        .screenshot-container {{ flex: 1; overflow: auto; position: relative; border: 1px solid #30363d; background: #0d1117; border-radius: 6px; }}
        #modalImg {{ display: block; width: 100% !important; height: auto; }}
        #highlightBox {{ position: absolute; border: 4px solid #f85149; background-color: rgba(248, 81, 73, 0.25); box-shadow: 0 0 15px rgba(248, 81, 73, 0.8), inset 0 0 10px rgba(248, 81, 73, 0.5); border-radius: 4px; pointer-events: none; }}
    </style>
</head>
<body>
    <div class="sidebar">
        <h2>🌍 Regions</h2>
        {sidebar_links}
    </div>
    <div class="content">
        <header>
            <h1>삼성 QA 글로벌 리포트 { '[모바일 환경]' if any(r.get('is_mobile') for r in results) else '[PC 환경]' }</h1>
            <div class="stats">
                <div class="stat-box"><span class="num">{total_pages}</span> 페이지</div>
                <div class="stat-box {'err' if cta_fails > 0 else ''}"><span class="num">{cta_fails}</span> CTA 에러</div>
                <div class="stat-box {'err' if anchor_fails > 0 else ''}"><span class="num">{anchor_fails}</span> 앵커 에러</div>
                <div class="stat-box {'err' if img_fails > 0 else ''}"><span class="num">{img_fails}</span> 이미지 에러</div>
                <div class="stat-box {'err' if vid_fails > 0 else ''}"><span class="num">{vid_fails}</span> 비디오 에러</div>
                <div class="stat-box {'err' if carousel_fails > 0 else ''}"><span class="num">{carousel_fails}</span> 중복 캐러셀</div>
                <div class="stat-box {'err' if filter_fails > 0 else ''}"><span class="num">{filter_fails}</span> 필터 에러</div>
                <div class="stat-box {'err' if duplicate_product_fails > 0 else ''}"><span class="num">{duplicate_product_fails}</span> 중복 상품</div>
            </div>
        </header>

        <div class="summary-card">
            <h3>📊 국가별 요약 (이슈/검증수)</h3>
            <table>
                <thead>
                    <tr><th>국가</th><th>페이지</th><th>CTA 이슈</th><th>앵커 이슈</th><th>이미지 이슈</th><th>비디오 이슈</th><th>캐러셀 중복</th><th>필터 이슈</th><th>상품 중복</th><th>상태</th></tr>
                </thead>
                <tbody>
                    {country_summary_rows}
                </tbody>
            </table>
        </div>

        {pages_html}
    </div>

    <!-- 스크린샷 위치 보기 모달 -->
    <div id="screenshotModal" class="modal">
        <div class="modal-content">
            <span class="close-modal">&times;</span>
            <div class="modal-title">🔍 CTA 위치 확인</div>
            <div class="screenshot-container">
                <img id="modalImg" src="" alt="Screen Shot">
                <div id="highlightBox"></div>
            </div>
        </div>
    </div>

    <script>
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
                const rx = parseFloat(this.getAttribute('data-rect-x'));
                const ry = parseFloat(this.getAttribute('data-rect-y'));
                const rw = parseFloat(this.getAttribute('data-rect-w'));
                const rh = parseFloat(this.getAttribute('data-rect-h'));
                const docW = parseFloat(this.getAttribute('data-doc-w'));
                const docH = parseFloat(this.getAttribute('data-doc-h'));

                if (!screenshotUrl || screenshotUrl === 'None' || screenshotUrl === 'null' || screenshotUrl === '') {{
                    alert('이 페이지의 스크린샷이 존재하지 않거나 생성되지 않았습니다.');
                    return;
                }}

                modalImg.src = screenshotUrl;
                modal.style.display = 'block';

                modalImg.onload = function() {{
                    setTimeout(() => {{
                        const imgWidth = modalImg.clientWidth;
                        if (imgWidth === 0) return;

                        const ratioX = imgWidth / docW;
                        const ratioY = ratioX;

                        const boxX = rx * ratioX;
                        const boxY = ry * ratioY;
                        const boxW = rw * ratioX;
                        const boxH = rh * ratioY;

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
                    }}, 50);
                }};
                
                if (modalImg.complete) {{
                    modalImg.onload();
                }}
            }});
        }});

        closeModal.onclick = function() {{
            modal.style.display = 'none';
        }};

        window.onclick = function(event) {{
            if (event.target == modal) {{
                modal.style.display = 'none';
            }}
        }};
    }});
    </script>
</body>
</html>"""

        with open(report_file, "w", encoding="utf-8") as f:
            f.write(html_template)
        return report_file

    def generate_image_json(self, results):
        import json
        
        country_groups = defaultdict(list)
        for r in results:
            country_groups[r.get('country_code', 'GLOBAL')].append(r)
            
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        countries_str = "_".join(sorted(country_groups.keys()))
        countries_str = countries_str.replace("/", "_").replace("\\", "_")
        report_file = os.path.join(self.output_dir, f"qa_image_issues_{countries_str}_{timestamp}.json")

        output_json = []
        for r in results:
            page_obj = {
                "target_url": r.get('url', ''),
                "issue_summary": {
                    "broken_image_count": 0,
                    "text_overlap_count": 0,
                    "abnormally_small_count": 0
                },
                "issues": []
            }
            
            issue_idx = 1
            for img in r.get('images', []):
                if img.get('status') == '실패' or img.get('status') == 'fail':
                    msg = img.get('message', '')
                    
                    if '엑스박스' in msg or '로드 실패' in msg:
                        category = "Broken Image"
                        severity = "CRITICAL"
                        page_obj["issue_summary"]["broken_image_count"] += 1
                    elif '비정상 축소' in msg or '레이아웃 깨짐' in msg:
                        category = "Abnormally Small Image"
                        severity = "MAJOR"
                        page_obj["issue_summary"]["abnormally_small_count"] += 1
                    elif '[Overlap]' in msg or '텍스트' in msg:
                        category = "Text 이슈"
                        severity = "MAJOR"
                        page_obj["issue_summary"]["text_overlap_count"] += 1
                    else:
                        continue # Skip unclassified
                        
                    x = img.get('ix', 0)
                    y = img.get('iy', 0)
                    w = img.get('iw', 0)
                    h = img.get('ih', 0)
                    
                    element_selector = img.get('className', '')
                    if not element_selector:
                        if img.get('src') and 'collapsed-ui' in img.get('src'):
                            element_selector = img['src'].split('?')[0].replace('collapsed-ui://', '')
                        else:
                            element_selector = img.get('src', 'Unknown Element')
                            
                    issue_obj = {
                        "issue_id": f"IMG_ERR_{issue_idx:02d}",
                        "category": category,
                        "severity": severity,
                        "element_selector": element_selector,
                        "description": msg,
                        "rect": {
                            "x": round(x, 2),
                            "y": round(y, 2),
                            "width": round(w, 2),
                            "height": round(h, 2)
                        }
                    }
                    
                    page_obj["issues"].append(issue_obj)
                    issue_idx += 1
            
            output_json.append(page_obj)
            
        if len(output_json) == 1:
            final_output = output_json[0]
        else:
            final_output = output_json
            
        with open(report_file, "w", encoding="utf-8") as f:
            json.dump(final_output, f, ensure_ascii=False, indent=2)
            
        return report_file
