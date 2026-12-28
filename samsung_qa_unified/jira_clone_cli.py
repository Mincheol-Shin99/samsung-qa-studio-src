"""
Samsung Jira Auto-Clone CLI & Interactive Tool (jira_clone_cli.py)
Supports two workflows:
1. Manual QA Mode: Human tester provides a source Jira ticket + target URL + (optional defect info, skipped if same as source!) + screenshot(s)
2. Automated QA Mode: Selects detected defect(s) from latest_unified_results.json and clones from a source Jira ticket
"""

import argparse
import json
import os
import re
import sys
import webbrowser

from jira_cloner import (
    SamsungJiraCloner,
    calculate_working_due_date,
    extract_country_from_url,
)

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def parse_defect_body_sections(body_text: str, target_url: str, fallback_actual: str) -> dict:
    """Parse steps, expected, actual, and env from Unified QA pre-formatted Jira body."""
    env = "All Device (Browser)"
    steps = [f"1. Go to {target_url}", "2. Verify the issue area"]
    expected = "The component/element should be displayed and function properly."
    actual = fallback_actual

    if not body_text:
        return {"env": env, "steps": steps, "expected": expected, "actual": actual}

    m_env = re.search(r"\[Test Environment\]\s*\n([^\n\[]+)", body_text, re.I)
    if m_env:
        env = m_env.group(1).strip()

    m_steps = re.search(r"\[Step to Reproduce\]\s*\n(.*?)(?=\n\s*\[Expected Result\]|\Z)", body_text, re.I | re.S)
    if m_steps:
        raw_lines = [ln.strip() for ln in m_steps.group(1).strip().splitlines() if ln.strip()]
        if raw_lines:
            steps = raw_lines

    m_exp = re.search(r"\[Expected Result\]\s*\n(.*?)(?=\n\s*\[Actual Result\]|\Z)", body_text, re.I | re.S)
    if m_exp and m_exp.group(1).strip():
        expected = m_exp.group(1).strip()

    m_act = re.search(r"\[Actual Result\]\s*\n(.*?)(?=\n\s*\[|\Z)", body_text, re.I | re.S)
    if m_act and m_act.group(1).strip():
        actual = m_act.group(1).strip()

    return {"env": env, "steps": steps, "expected": expected, "actual": actual}


import glob
import subprocess


def open_windows_file_picker() -> list:
    """Open native Windows Multi-File Open Dialog for selecting screenshots."""
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$dlg = New-Object System.Windows.Forms.OpenFileDialog; "
        "$dlg.Title = '이슈 캡처 이미지 선택 (복수 선택 가능)'; "
        "$dlg.Filter = 'Image Files (*.png;*.jpg;*.jpeg;*.gif;*.webp;*.bmp)|*.png;*.jpg;*.jpeg;*.gif;*.webp;*.bmp|All Files (*.*)|*.*'; "
        "$dlg.Multiselect = $true; "
        "if ($dlg.ShowDialog() -eq 'OK') { $dlg.FileNames -join '|' }"
    )
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Sta", "-Command", ps_script],
            text=True,
            encoding="utf-8",
            errors="replace",
        ).strip()
        if out:
            return [p.strip() for p in out.split("|") if p.strip() and os.path.exists(p.strip())]
    except Exception:
        pass
    return []


def _recover_corrupted_korean_path(raw_path: str) -> str:
    """
    If cmd.exe chcp 65001 corrupted Korean characters into '?' or replacement chars,
    recover the exact file path via wildcard globbing on common desktop/download folders.
    """
    if os.path.exists(raw_path):
        return raw_path
    # Replace replacement characters or '?' with '*'
    pattern = re.sub(r"[\ufffd\?]+", "*", raw_path)
    if "*" in pattern:
        matches = glob.glob(pattern)
        if len(matches) == 1 and os.path.isfile(matches[0]):
            return matches[0]
    # Also try matching by filename pattern in Desktop / OneDrive Desktop / Downloads
    base = os.path.basename(raw_path)
    base_pat = re.sub(r"[^A-Za-z0-9_\-\.\(\)\s]+", "*", base)
    if base_pat and base_pat != base:
        home = os.path.expanduser("~")
        search_dirs = (
            [os.path.join(home, "Desktop"), os.path.join(home, "Downloads")]
            + glob.glob(os.path.join(home, "OneDrive", "*"))
        )
        for d in search_dirs:
            if os.path.isdir(d):
                cand = glob.glob(os.path.join(d, base_pat))
                if len(cand) == 1 and os.path.isfile(cand[0]):
                    return cand[0]
    return raw_path


def parse_image_paths_input(raw_str: str) -> list:
    """
    Parse 1 or more file paths from console input.
    Supports:
    - Multiple drag-and-drop quoted paths separated by space: "C:\\a b.png" "C:\\c d.png"
    - Comma-separated paths: C:\\a.png, C:\\b.png
    - Unquoted multiple Windows drive paths separated by space: C:\\a.png C:\\b.png
    - Automatic recovery if Windows console encoding mangled Korean characters.
    """
    if not raw_str or not raw_str.strip():
        return []
    s = raw_str.strip()
    if s.startswith("& "):
        s = s[2:].strip()

    candidates = []
    # 1. Extract double-quoted or single-quoted segments first
    quoted = re.findall(r'"([^"]+)"|\'([^\']+)\'', s)
    if quoted:
        for g1, g2 in quoted:
            val = (g1 or g2).strip()
            if val:
                candidates.append(val)
        # Remove quoted parts and check if anything remains
        rem = re.sub(r'"[^"]+"|\'[^\']+\'', "", s).strip(" ,;")
        if rem:
            for part in re.split(r"[,;]+", rem):
                if part.strip():
                    candidates.append(part.strip())
    else:
        # 2. Split on comma/semicolon OR space right before a Windows drive letter (e.g. C:\)
        parts = re.split(r"\s*[,;]\s*|\s+(?=[A-Za-z]:\\)", s)
        for p in parts:
            clean_p = p.strip().strip('"').strip("'")
            if clean_p:
                candidates.append(clean_p)

    valid_paths = []
    for c_path in candidates:
        resolved = _recover_corrupted_korean_path(c_path)
        if os.path.exists(resolved) and os.path.isfile(resolved):
            valid_paths.append(os.path.abspath(resolved))
        else:
            print(f"   [주의] 파일을 찾을 수 없습니다: {c_path}")
    return valid_paths


from datetime import datetime


def grab_image_from_clipboard(save_dir: str = "captures") -> str:
    """Grab image directly from Windows clipboard (Win+Shift+S or PrtScn) and save to PNG."""
    try:
        from PIL import Image, ImageGrab
        cb = ImageGrab.grabclipboard()
        if cb is None:
            return ""
        if isinstance(cb, Image.Image):
            os.makedirs(save_dir, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
            save_path = os.path.abspath(os.path.join(save_dir, f"clipboard_{ts}.png"))
            cb.save(save_path, format="PNG")
            return save_path
        elif isinstance(cb, list):
            valid = [
                p for p in cb
                if isinstance(p, str) and os.path.exists(p) and p.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"))
            ]
            return valid[0] if valid else ""
    except Exception:
        pass
    return ""


def get_clipboard_image_info() -> str:
    """Check if clipboard currently contains an image without consuming it."""
    try:
        from PIL import Image, ImageGrab
        cb = ImageGrab.grabclipboard()
        if isinstance(cb, Image.Image):
            return f"해상도 {cb.size[0]}x{cb.size[1]}"
        elif isinstance(cb, list):
            valid = [p for p in cb if isinstance(p, str) and os.path.exists(p)]
            if valid:
                return f"복사된 파일: {os.path.basename(valid[0])}"
    except Exception:
        pass
    return ""


def run_interactive_manual(cloner: SamsungJiraCloner, prefilled_image: str = None):
    print("\n" + "=" * 80)
    print(" 👤 [모드 1] 수동 검증 이슈 -> Jira 자동 클론 생성")
    if prefilled_image:
        print(f" 📎 드래그 앤 드롭 이미지 감지: {prefilled_image}")
    print("=" * 80)

    source_key = input("1. 클론할 원본 지라 티켓 번호 또는 URL (예: WSC20200086-59511): ").strip()
    if not source_key:
        print("[오류] 원본 티켓 번호가 필요합니다.")
        return

    print("   -> 원본 티켓 정보를 불러오는 중...")
    src_info = cloner.get_issue_xml_info(source_key)
    src_comp = (src_info.get("components") or ["CTA landing"])[0]
    src_sev = src_info.get("priority", "Medium")
    src_pt = src_info.get("page_type", "PD")
    src_clean_sum = src_info.get("clean_summary", "")

    print(f"   [원본 티켓 확인] {src_info['key']} | {src_info['summary']}")
    print(f"   - 컴포넌트: {src_comp} | 우선순위: {src_sev} (마감일: {calculate_working_due_date(src_sev)}) | 페이지타입: {src_pt}")

    target_url = input("\n2. 검증 대상 페이지 URL (예: https://www.samsung.com/ee/...): ").strip()
    site_code = extract_country_from_url(target_url) if target_url else None

    same_as_source = input(
        "\n3. 결함 종류/설명이 원본 티켓과 동일합니까?\n"
        "   [그냥 엔터(Enter) = 원본과 100% 동일하게 자동 적용 (생략!) / N 입력 = 새 결함 내용 직접 입력]: "
    ).strip()

    page_type = None
    severity = None
    component_hint = None
    summary_en = None
    test_env = None
    steps = None
    expected = None
    actual = None

    if same_as_source.upper() == "N":
        page_type = input(f"   - 페이지 타입 (PD / PF / PCD / Offer 등, 엔터 시 원본 '{src_pt}' 유지): ").strip() or None
        print("   - 심각도(Severity) 선택:")
        print(f"     [1] Critical (+1영업일: {calculate_working_due_date('Critical')})")
        print(f"     [2] High     (+2영업일: {calculate_working_due_date('High')})")
        print(f"     [3] Medium   (+5영업일: {calculate_working_due_date('Medium')})")
        print(f"     [4] Low      (+10영업일: {calculate_working_due_date('Low')})")
        sev_choice = input(f"     번호 선택 (엔터 시 원본 '{src_sev}' 유지): ").strip()
        sev_map = {"1": "Critical", "2": "High", "3": "Medium", "4": "Low"}
        severity = sev_map.get(sev_choice, None)

        component_hint = input(f"   - 결함 컴포넌트 (엔터 시 원본 '{src_comp}' 유지): ").strip() or None
        summary_en = input(f"   - 영문 이슈 제목 요약 (엔터 시 원본 '{src_clean_sum}' 유지): ").strip() or None
        test_env = input(f"   - 테스트 환경 (엔터 시 원본 '{src_info.get('test_env')}' 유지): ").strip() or None
        step_extra = input("   - 재현 스텝 2번째 줄 설명 (엔터 시 원본 스텝에서 URL만 자동 변경): ").strip()
        if step_extra:
            steps = [f"1. Go to {target_url}", f"2. {step_extra}"]
        expected = input("   - 기대 결과 Expected Result (엔터 시 원본 유지): ").strip() or None
        actual = input("   - 실제 결과 Actual Result (엔터 시 원본/제목 유지): ").strip() or None
    else:
        print("   -> ✅ 결함 종류/설명을 생략하고 원본 티켓 내용을 그대로 계승합니다! (URL·국가코드·마감일만 자동 갱신)")

    img_paths = []
    if prefilled_image:
        img_paths.extend(parse_image_paths_input(prefilled_image))
    if not img_paths:
        import capture_watcher
        auto_caps = capture_watcher.get_latest_captures(limit=2, max_age_hours=24)
        if auto_caps:
            print("\n4. 첨부할 이슈 캡처 이미지:")
            print(f"   📂 [알캡처 자동 감지] 저장 폴더에서 최근 사진 {len(auto_caps)}장 발견:")
            for c in auto_caps:
                desc = "1번째 사진: 결함 발생 위치" if c["slot"] == 1 else "2번째 사진: 랜딩 화면 결과"
                print(f"      [{c['slot']}] {c['filename']} ({c['time_str'].split(' ')[1]}) -> {desc}")
            auto_ans = input("   👉 위 알캡처 사진을 그대로 사용하시겠습니까? [그냥 엔터(Enter)=사용 / N=직접 캡처·선택 / O=알캡처 폴더 열기]: ").strip()
            if auto_ans.upper() == "O":
                capture_watcher.open_inbox_folder()
                auto_ans = input("   👉 알캡처 폴더가 열렸습니다. 이 사진을 사용하시겠습니까? [엔터=사용 / N=직접 선택]: ").strip()
            if auto_ans.upper() != "N":
                img_paths = [c["path"] for c in auto_caps]
                print(f"   -> ✅ 알캡처 사진 {len(img_paths)}장 자동 적용 완료!")

    if not img_paths:
        print("\n4. 첨부할 이슈 캡처 이미지 (QA 기본: [1] 이슈 발생 위치 + [2] 잘못된 랜딩 화면):")
        print("   💡 [Tip] Win+Shift+S 로 화면 캡처 후 [엔터(Enter)]만 누르면 파일 저장 없이 바로 들어갑니다!")
        print("      (파일 직접 입력/드래그 가능, 'F' 입력 시 파일선택창 열기, 'N' 입력 시 건너뛰기)")

        # ── 1번째 사진 (결함 발생 위치/버튼) ──
        cb_info_1 = get_clipboard_image_info()
        hint_1 = f" (클립보드 감지: {cb_info_1})" if cb_info_1 else ""
        print(f"\n   📸 [1번째 사진: 결함 발생 위치 / 버튼]{hint_1}")
        img_raw_1 = input("      -> Win+Shift+S 캡처 후 [엔터] (또는 파일경로/F/N): ").strip()

        if img_raw_1.upper() == "N":
            img_paths = []
        elif img_raw_1.upper() == "F":
            print("      -> 파일 선택창을 여는 중...")
            img_paths = open_windows_file_picker()
        elif img_raw_1:
            img_paths = parse_image_paths_input(img_raw_1)
        else:
            clip1 = grab_image_from_clipboard()
            if clip1:
                print(f"      -> 📋 1번째 사진 저장 완료: {os.path.basename(clip1)}")
                img_paths.append(clip1)
            else:
                print("      [안내] 클립보드에 캡처 이미지가 없어 건너뜁니다.")

        # ── 2번째 사진 (클릭 후 잘못된 랜딩 화면 / 이동 결과) ──
        if img_paths:
            print("\n   📸 [2번째 사진: 클릭 후 잘못된 랜딩 화면 / 이동 결과]")
            print("      -> 브라우저에서 화면을 이동한 후 Win+Shift+S 로 캡처하고 [엔터]를 누르세요.")
            img_raw_2 = input("      -> Win+Shift+S 캡처 후 [엔터] (추가 사진 없으면 그냥 엔터): ").strip()

            if img_raw_2 and img_raw_2.upper() not in ("N", ""):
                if img_raw_2.upper() == "F":
                    img_paths.extend(open_windows_file_picker())
                else:
                    img_paths.extend(parse_image_paths_input(img_raw_2))
            elif img_raw_2.upper() != "N":
                clip2 = grab_image_from_clipboard()
                # Check that clip2 is not identical to clip1
                if clip2 and (len(img_paths) == 0 or os.path.getmtime(clip2) >= os.path.getmtime(img_paths[0])):
                    print(f"      -> 📋 2번째 사진 저장 완료: {os.path.basename(clip2)}")
                    img_paths.append(clip2)
                else:
                    print("      -> [완료] 1장의 사진으로 티켓을 구성합니다.")

    if img_paths:
        print(f"\n   -> 📎 이 티켓에 첨부될 캡처 사진 총 {len(img_paths)}장: {[os.path.basename(p) for p in img_paths]}")

    from assignee_resolver import resolve_assignee
    resolved_assignee = resolve_assignee(
        site_code=site_code or extract_country_from_url(target_url),
        page_type=page_type or src_pt,
        reporter_name=cloner.get_tester_name(),
    )
    print(f"\n   👤 [지라 어싸인] 자동 매칭 담당자: {resolved_assignee.display} (적용 규칙: {resolved_assignee.matched_rule})")

    print("\n" + "=" * 80)
    print(" 🎯 작업 모드 선택:")
    print("    [1] 엑셀(Excel) 가상 시뮬레이션 (Jira 실티켓 생성 X, 엑셀 파일 출력) ⭐ [기본값 / 안전]")
    print("    [2] 지라(Jira) 실제 자동 티켓 생성 (https://jira.secext.samsung.net)")
    target_mode = input("    번호를 선택하세요 (엔터 = 1번 엑셀 모드): ").strip() or "1"
    print("=" * 80)

    if target_mode == "1":
        from jira_excel_exporter import run_excel_simulation
        res = run_excel_simulation(
            cloner=cloner,
            source_key=source_key,
            target_url=target_url,
            steps=steps,
            expected=expected,
            actual=actual,
            severity=severity,
            component_hint=component_hint,
            page_type=page_type,
            site_code=site_code,
            screenshot_paths=img_paths,
            test_env=test_env,
            summary_en=summary_en,
            open_after=True,
        )
        return

    print("\n" + "-" * 80)
    res = cloner.create_cloned_ticket(
        source_ticket_key=source_key,
        target_url=target_url,
        issue_summary_en=summary_en,
        steps=steps,
        expected_result=expected,
        actual_result=actual,
        severity=severity,
        component_hint=component_hint,
        page_type=page_type,
        site_code=site_code,
        screenshot_paths=img_paths,
        test_env=test_env,
    )
    print("-" * 80)
    print(f" 🎉 생성된 티켓 번호 : {res['new_key']}")
    print(f" 📝 티켓 제목       : {res['summary']}")
    print(f" 🔗 티켓 바로가기   : {res['url']}")
    print(f" 📅 자동 설정 마감일 : {res['due_date']} ({res['severity']} 기준 영업일)")
    print(f" 👤 테스터 이름     : {res['tester_name']}")
    try:
        webbrowser.open(res["url"])
    except Exception:
        pass


def run_interactive_from_report(cloner: SamsungJiraCloner, json_path: str = "reports/latest_unified_results.json"):
    print("\n" + "=" * 80)
    print(" 🤖 [모드 2] 자동화(Unified QA) 검출 결함 -> Jira 선택 클론 생성")
    print("=" * 80)

    if not os.path.exists(json_path):
        print(f"[오류] 최근 자동화 결과 파일이 없습니다: {json_path}")
        print("먼저 run_qa_unified.bat으로 페이지 검증을 실행하거나 JSON 파일 경로를 지정해 주세요.")
        return

    with open(json_path, "r", encoding="utf-8") as f:
        results = json.load(f)

    flat_defects = []
    for r in results:
        url = r.get("url", "")
        country = r.get("country_code", extract_country_from_url(url))
        pt = r.get("qa_page_type", "PD")
        screenshot_path = ""
        if r.get("fast_result") and r["fast_result"].get("screenshot"):
            screenshot_path = r["fast_result"]["screenshot"]
            if not os.path.isabs(screenshot_path):
                screenshot_path = os.path.abspath(screenshot_path)

        for d in r.get("guide_defects", []):
            flat_defects.append({
                "url": url,
                "country": country,
                "page_type": pt,
                "screenshot": screenshot_path,
                "defect": d,
            })

    if not flat_defects:
        print("[안내] 최근 자동화 리포트에 검출된 가이드 결함이 없습니다.")
        return

    print(f"\n총 {len(flat_defects)}건의 자동화 검출 결함이 있습니다:\n")
    for idx, item in enumerate(flat_defects, 1):
        d = item["defect"]
        print(
            f"  [{idx}] [{d.get('severity', 'Medium')}] [{item['country']}][{item['page_type']}] "
            f"{d.get('category_kr', '')} | {d.get('target', '')[:45]}"
        )
        print(f"      제목: {d.get('title', '')}")
        print(f"      내용: {d.get('detail_kr', '')}\n")

    sel_raw = input("클론 생성할 결함 번호를 입력하세요 (콤마로 복수 선택 가능, 예: 1 또는 2,5): ").strip()
    if not sel_raw:
        return

    selected_indices = []
    for part in sel_raw.split(","):
        if part.strip().isdigit():
            i_val = int(part.strip())
            if 1 <= i_val <= len(flat_defects):
                selected_indices.append(i_val)

    if not selected_indices:
        print("[오류] 유효한 결함 번호가 선택되지 않았습니다.")
        return

    source_key = input("클론 기준이 될 원본 지라 티켓 번호 또는 URL을 입력하세요 (예: WSC20200086-59511): ").strip()
    if not source_key:
        print("[오류] 원본 티켓 번호가 필요합니다.")
        return

    extra_img_raw = input("추가로 첨부할 캡처 이미지가 있으면 경로를 입력하세요 (없으면 엔터 시 자동 캡처본 사용): ").strip()
    extra_imgs = [
        p.strip().strip('"').strip("'")
        for p in extra_img_raw.split(",")
        if p.strip() and os.path.exists(p.strip().strip('"').strip("'"))
    ]

    created_tickets = []
    for i_val in selected_indices:
        item = flat_defects[i_val - 1]
        d = item["defect"]
        parsed_body = parse_defect_body_sections(
            d.get("body", ""),
            item["url"],
            d.get("detail_kr", d.get("title", "")),
        )
        imgs_to_use = list(extra_imgs)
        if not imgs_to_use and item["screenshot"] and os.path.exists(item["screenshot"]):
            imgs_to_use.append(item["screenshot"])

        print("\n" + "-" * 80)
        print(f"▶ 결함 #{i_val} 클론 진행 중: {d.get('title', '')}")
        res = cloner.create_cloned_ticket(
            source_ticket_key=source_key,
            target_url=item["url"],
            issue_summary_en=d.get("title", ""),
            steps=parsed_body["steps"],
            expected_result=parsed_body["expected"],
            actual_result=parsed_body["actual"],
            severity=d.get("severity", "Medium"),
            component_hint=d.get("category_key", d.get("category_kr", "CTA landing")),
            page_type=item["page_type"],
            site_code=item["country"],
            screenshot_paths=imgs_to_use,
            test_env=parsed_body["env"],
        )
        created_tickets.append(res)

    print("\n" + "=" * 80)
    print(f" ✅ 총 {len(created_tickets)}건의 Jira 클론 티켓 생성이 완료되었습니다!")
    for ct in created_tickets:
        print(f" - {ct['new_key']} ({ct['severity']}, Due: {ct['due_date']}) -> {ct['url']}")
    print("=" * 80)

    if created_tickets:
        try:
            webbrowser.open(created_tickets[0]["url"])
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser(description="Samsung Jira Auto-Clone CLI (Manual & Automated QA Modes)")
    parser.add_argument("--interactive", action="store_true", help="대화형 메뉴 실행")
    parser.add_argument("--from-report", action="store_true", help="자동화 리포트(latest_unified_results.json) 결함으로부터 클론")
    parser.add_argument("--report-json", type=str, default="reports/latest_unified_results.json", help="자동화 결과 JSON 경로")
    parser.add_argument("--defect-index", type=str, help="자동화 리포트에서 클론할 결함 번호 (예: 1 또는 1,3)")
    parser.add_argument("--source", "-s", type=str, help="클론 기준 원본 티켓 번호 또는 URL (예: WSC20200086-59511)")
    parser.add_argument("--url", "-u", type=str, help="검증 대상 페이지 URL")
    parser.add_argument("--site", type=str, default=None, help="Site 국가 코드 (미지정 시 URL에서 자동 추출)")
    parser.add_argument("--page-type", type=str, default=None, help="페이지 타입 (미지정 시 원본 티켓 계승)")
    parser.add_argument("--severity", type=str, default=None, help="심각도 (미지정 시 원본 티켓 계승)")
    parser.add_argument("--component", type=str, default=None, help="Jira 컴포넌트명 (미지정 시 원본 티켓 계승)")
    parser.add_argument("--summary", type=str, default=None, help="영문 이슈 제목 (미지정 시 원본 티켓 계승)")
    parser.add_argument("--steps", type=str, default=None, help="재현 스텝 (미지정 시 원본 티켓 스텝에서 URL만 교체)")
    parser.add_argument("--expected", type=str, default=None, help="Expected Result (미지정 시 원본 티켓 계승)")
    parser.add_argument("--actual", type=str, default=None, help="Actual Result (미지정 시 원본 티켓 계승)")
    parser.add_argument("--env", type=str, default=None, help="테스트 환경 (미지정 시 원본 티켓 계승)")
    parser.add_argument("--images", type=str, default=None, help="첨부할 캡처 이미지 파일 경로 (콤마 구분)")
    parser.add_argument("--drag-image", type=str, default=None, help="드래그 앤 드롭으로 전달된 캡처 이미지 경로")
    parser.add_argument("--no-open", action="store_true", help="생성 후 브라우저 자동 열기 비활성화")

    args = parser.parse_args()
    cloner = SamsungJiraCloner()

    if args.drag_image:
        run_interactive_manual(cloner, prefilled_image=args.drag_image)
        return

    if args.interactive or (not args.source and not args.from_report):
        print("=" * 80)
        print(" 🚀 Samsung QA 티켓 생성 & 클론 센터 (수동 검증 & 자동화 통합 지원)")
        print("=" * 80)
        print("  [1] 사람이 직접 검증한 이슈 클론 (엑셀 가상 시뮬레이션 / 지라 실제 생성 선택 가능) ⭐")
        print("  [2] 자동화(Unified QA) 리포트 검출 결함에서 선택하여 클론 생성")
        print("  [Q] 종료")
        print("=" * 80)
        choice = input("모드를 선택하세요 (기본=1): ").strip() or "1"
        if choice == "1":
            run_interactive_manual(cloner)
        elif choice == "2":
            run_interactive_from_report(cloner, args.report_json)
        return

    if args.from_report:
        if not args.defect_index or not args.source:
            run_interactive_from_report(cloner, args.report_json)
            return
        with open(args.report_json, "r", encoding="utf-8") as f:
            results = json.load(f)
        flat_defects = []
        for r in results:
            url = r.get("url", "")
            country = r.get("country_code", extract_country_from_url(url))
            pt = r.get("qa_page_type", "PD")
            sc = r.get("fast_result", {}).get("screenshot", "") if r.get("fast_result") else ""
            if sc and not os.path.isabs(sc):
                sc = os.path.abspath(sc)
            for d in r.get("guide_defects", []):
                flat_defects.append({"url": url, "country": country, "page_type": pt, "screenshot": sc, "defect": d})

        for part in args.defect_index.split(","):
            idx = int(part.strip())
            item = flat_defects[idx - 1]
            d = item["defect"]
            parsed = parse_defect_body_sections(d.get("body", ""), item["url"], d.get("detail_kr", ""))
            imgs = [p.strip() for p in (args.images or "").split(",") if p.strip() and os.path.exists(p.strip())]
            if not imgs and item["screenshot"] and os.path.exists(item["screenshot"]):
                imgs = [item["screenshot"]]
            res = cloner.create_cloned_ticket(
                source_ticket_key=args.source,
                target_url=item["url"],
                issue_summary_en=d.get("title", ""),
                steps=parsed["steps"],
                expected_result=parsed["expected"],
                actual_result=parsed["actual"],
                severity=d.get("severity", "Medium"),
                component_hint=d.get("category_key", "CTA landing"),
                page_type=item["page_type"],
                site_code=item["country"],
                screenshot_paths=imgs,
                test_env=parsed["env"],
            )
            if not args.no_open:
                webbrowser.open(res["url"])
        return

    # Direct CLI Manual Mode (any None fields automatically inherit from source ticket!)
    steps_list = None
    if args.steps:
        steps_list = [s.strip() for s in re.split(r"[;\n]+", args.steps) if s.strip()]

    imgs = [
        p.strip().strip('"').strip("'")
        for p in (args.images or "").split(",")
        if p.strip() and os.path.exists(p.strip().strip('"').strip("'"))
    ]
    res = cloner.create_cloned_ticket(
        source_ticket_key=args.source,
        target_url=args.url or "",
        issue_summary_en=args.summary,
        steps=steps_list,
        expected_result=args.expected,
        actual_result=args.actual,
        severity=args.severity,
        component_hint=args.component,
        page_type=args.page_type,
        site_code=args.site,
        screenshot_paths=imgs,
        test_env=args.env,
    )
    if not args.no_open:
        try:
            webbrowser.open(res["url"])
        except Exception:
            pass


if __name__ == "__main__":
    main()
