"""
Jira Clone Simulation & Excel Exporter (jira_excel_exporter.py)
Allows QA testers to safely test and preview cloned Jira tickets in Excel (.xlsx)
without creating live tickets on https://jira.secext.samsung.net.
"""

import os
import re
import sys
from datetime import datetime
from typing import Dict, List, Optional

import openpyxl
from openpyxl.drawing.image import Image as OPImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from jira_cloner import (
    SamsungJiraCloner,
    calculate_working_due_date,
    extract_country_from_url,
)


def export_cloned_ticket_to_excel(
    ticket_data: Dict,
    excel_path: Optional[str] = None,
    open_after: bool = True,
) -> str:
    """
    Append or create a simulation ticket row in an Excel workbook with embedded screenshots.
    """
    os.makedirs("reports", exist_ok=True)
    if not excel_path:
        excel_path = os.path.abspath(
            os.path.join("reports", f"jira_clone_simulation_{datetime.now().strftime('%Y%m%d')}.xlsx")
        )

    headers = [
        "순번",
        "생성 예정 제목 (Summary)",
        "Site 코드",
        "Region / Local",
        "담당자 (Assignee)",
        "컴포넌트",
        "심각도 (Priority)",
        "마감일 (Due Date, 영업일)",
        "테스터 이름",
        "검증 대상 URL (Target URL)",
        "재현 스텝 (Step to reproduce)",
        "기대 결과 (Expected result)",
        "실제 결과 (Actual result)",
        "📸 캡처 1 (이슈 위치)",
        "📸 캡처 2 (랜딩 결과)",
        "원본 지라 키",
        "검증 일시",
    ]

    header_fill = PatternFill(start_color="0C4DA2", end_color="0C4DA2", fill_type="solid")  # Samsung Navy
    header_font = Font(name="Malgun Gothic", size=10, bold=True, color="FFFFFF")
    cell_font = Font(name="Malgun Gothic", size=9)
    bold_cell_font = Font(name="Malgun Gothic", size=9, bold=True)
    thin_border = Border(
        left=Side(style="thin", color="D3D3D3"),
        right=Side(style="thin", color="D3D3D3"),
        top=Side(style="thin", color="D3D3D3"),
        bottom=Side(style="thin", color="D3D3D3"),
    )

    if os.path.exists(excel_path):
        wb = openpyxl.load_workbook(excel_path)
        ws = wb.active
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "가상 클론 티켓 목록"
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = thin_border
        ws.row_dimensions[1].height = 28

    current_row = ws.max_row + 1
    item_num = current_row - 1

    steps_text = "\n".join(ticket_data.get("steps", []))
    imgs = ticket_data.get("screenshot_paths", [])

    row_data = [
        item_num,
        ticket_data.get("summary", ""),
        ticket_data.get("site_code", ""),
        f"{ticket_data.get('region', '-') or '-'} / {ticket_data.get('local', '-') or '-'}",
        ticket_data.get("assignee", "-"),
        ticket_data.get("component", ""),
        ticket_data.get("severity", ""),
        ticket_data.get("due_date", ""),
        ticket_data.get("tester_name", ""),
        ticket_data.get("target_url", ""),
        steps_text,
        ticket_data.get("expected_result", ""),
        ticket_data.get("actual_result", ""),
        os.path.basename(imgs[0]) if len(imgs) >= 1 else "없음",
        os.path.basename(imgs[1]) if len(imgs) >= 2 else ("없음" if len(imgs) < 1 else "-"),
        ticket_data.get("source_key", ""),
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    ]

    ws.append(row_data)

    # Style row cells
    for col_idx in range(1, len(row_data) + 1):
        cell = ws.cell(row=current_row, column=col_idx)
        cell.font = bold_cell_font if col_idx in (2, 3, 5, 7, 8) else cell_font
        cell.border = thin_border
        align_h = "center" if col_idx in (1, 3, 4, 6, 7, 8, 9, 14, 15, 16, 17) else "left"
        cell.alignment = Alignment(horizontal=align_h, vertical="center", wrap_text=True)

    # Embed images into Column 14 (N) and Column 15 (O)
    if imgs:
        ws.row_dimensions[current_row].height = 95
        # Embed Image 1 in Col N
        if len(imgs) >= 1 and os.path.exists(imgs[0]):
            try:
                img1 = OPImage(imgs[0])
                aspect1 = (img1.width / img1.height) if img1.height else (16 / 9)
                img1.height = 80
                img1.width = int(80 * aspect1)
                ws.add_image(img1, f"N{current_row}")
            except Exception:
                pass
        # Embed Image 2 in Col O
        if len(imgs) >= 2 and os.path.exists(imgs[1]):
            try:
                img2 = OPImage(imgs[1])
                aspect2 = (img2.width / img2.height) if img2.height else (16 / 9)
                img2.height = 80
                img2.width = int(80 * aspect2)
                ws.add_image(img2, f"O{current_row}")
            except Exception:
                pass
    else:
        ws.row_dimensions[current_row].height = 45

    # Auto-adjust column widths
    col_widths = {
        1: 6,   # 순번
        2: 38,  # 제목
        3: 11,  # Site
        4: 16,  # Region/Local
        5: 28,  # 담당자 (Assignee)
        6: 14,  # 컴포넌트
        7: 12,  # 심각도
        8: 15,  # 마감일
        9: 15,  # 테스터
        10: 45, # URL
        11: 45, # 재현스텝
        12: 35, # 기대결과
        13: 35, # 실제결과
        14: 24, # 캡처 1 (이슈 위치)
        15: 24, # 캡처 2 (랜딩 결과)
        16: 18, # 원본키
        17: 20, # 일시
    }
    for col_idx, width in col_widths.items():
        col_letter = get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width

    try:
        wb.save(excel_path)
    except PermissionError:
        # If the user currently has the file open in Excel, save to a timestamped file
        alt_path = os.path.abspath(
            os.path.join("reports", f"jira_clone_simulation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx")
        )
        wb.save(alt_path)
        excel_path = alt_path

    if open_after:
        try:
            os.startfile(excel_path)
        except Exception:
            pass

    return excel_path


def run_excel_simulation(
    cloner: SamsungJiraCloner,
    source_key: str,
    target_url: str,
    steps: Optional[List[str]] = None,
    expected: Optional[str] = None,
    actual: Optional[str] = None,
    severity: Optional[str] = None,
    component_hint: Optional[str] = None,
    page_type: Optional[str] = None,
    site_code: Optional[str] = None,
    screenshot_paths: Optional[List[str]] = None,
    test_env: Optional[str] = None,
    summary_en: Optional[str] = None,
    open_after: bool = True,
) -> Dict:
    """
    Safely simulate ticket generation and export directly to Excel without creating a Jira issue.
    """
    print(f"\n[엑셀 시뮬레이션] 원본 티켓({source_key}) 조회 중 (Read-Only)...")
    src_info = cloner.get_issue_xml_info(source_key)

    resolved_site = (site_code or extract_country_from_url(target_url) or "GLOBAL").upper()
    resolved_pt = (page_type or src_info.get("page_type") or "PD").upper()
    resolved_sev = (severity or src_info.get("priority") or "Medium").strip()
    src_comps = src_info.get("components") or []
    resolved_comp = (component_hint or (src_comps[0] if src_comps else "CTA landing")).strip()
    resolved_env = (test_env or src_info.get("test_env") or "All Device (Browser)").strip()
    tester_name = cloner.get_tester_name()

    raw_title = (summary_en or src_info.get("clean_summary") or f"{resolved_comp} issue").strip()
    clean_title = re.sub(r"^CLONE\s*-\s*", "", raw_title, flags=re.I)
    if not clean_title.startswith("["):
        final_summary = f"[{resolved_site}][{resolved_pt}] {clean_title}"
    else:
        final_summary = re.sub(r"^\[[^\]]+\]", f"[{resolved_site}]", clean_title, count=1)

    # Clean steps
    if steps:
        resolved_steps = steps
    else:
        resolved_steps = cloner.normalize_inherited_steps(
            src_info.get("steps", []),
            target_url,
            resolved_comp,
        )

    resolved_expected = (
        expected or src_info.get("expected_result") or f"The {resolved_comp} should be displayed and work properly."
    ).strip()
    resolved_actual = (actual or src_info.get("actual_result") or clean_title).strip()
    due_date = calculate_working_due_date(resolved_sev)
    region_name, local_name = cloner._lookup_region_local_for_site(resolved_site)

    from assignee_resolver import resolve_assignee
    resolved_assignee = resolve_assignee(
        site_code=resolved_site,
        page_type=resolved_pt,
        reporter_name=tester_name,
    )

    sim_data = {
        "source_key": src_info["key"],
        "summary": final_summary,
        "site_code": resolved_site,
        "region": region_name,
        "local": local_name,
        "assignee": resolved_assignee.display,
        "assignee_rule": resolved_assignee.matched_rule,
        "component": resolved_comp,
        "severity": resolved_sev,
        "due_date": due_date,
        "tester_name": tester_name,
        "target_url": target_url,
        "steps": resolved_steps,
        "expected_result": resolved_expected,
        "actual_result": resolved_actual,
        "screenshot_paths": screenshot_paths or [],
        "test_env": resolved_env,
    }

    excel_file = export_cloned_ticket_to_excel(sim_data, open_after=open_after)

    print("\n" + "=" * 80)
    print(" 📊 [엑셀 시뮬레이션 결과] Jira 실티켓을 생성하지 않고 엑셀에 안전하게 저장했습니다!")
    print("=" * 80)
    print(f" 📁 엑셀 파일 경로 : {excel_file}")
    print(f" 📝 생성될 제목   : {final_summary}")
    print(f" 🌐 대상 국가코드 : {resolved_site} (Region: {region_name or '-'}, Local: {local_name or '-'})")
    print(f" 👤 자동 매칭 담당자: {resolved_assignee.display} [규칙: {resolved_assignee.matched_rule}]")
    print(f" 📅 자동 계산 마감: {due_date} ({resolved_sev} 기준 영업일)")
    print(f" 🔗 검증 대상 URL : {target_url}")
    print(f" 👣 변경된 스텝1  : {resolved_steps[0] if resolved_steps else ''}")
    print(f" 📎 첨부 캡처 수  : {len(screenshot_paths or [])}개 (엑셀 셀에 썸네일 자동 삽입)")
    print(f" 👤 담당 테스터   : {tester_name}")
    print("=" * 80)

    return sim_data
