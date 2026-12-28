"""
Samsung.com Unified QA Suite - Main CLI & Interactive Entry Point
Combines Stage 1 (Fast UI / CTA / Broken Link / Duplicate Section Audit),
Stage 2 (PF Deep Filter & Spec Cross-Audit), and
Stage 3 (Official Verification Guide ver.3.3 Classification & Jira Ticket Generator).
"""

import argparse
import asyncio
import json
import os
import sys
import webbrowser
from urllib.parse import urlparse

import pandas as pd

from unified_validator import SamsungUnifiedValidator
from unified_reporter import UnifiedReporter

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def load_urls_from_file(filepath: str, country_filter: str = None, category_filter: str = None) -> list[dict]:
    targets = []
    if not os.path.exists(filepath):
        print(f"[오류] 입력 파일을 찾을 수 없습니다: {filepath}")
        return targets

    ext = os.path.splitext(filepath)[1].lower()
    try:
        if ext in [".xlsx", ".xls"]:
            df = pd.read_excel(filepath)
        elif ext == ".csv":
            df = pd.read_csv(filepath)
        elif ext == ".json":
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, str) and item.startswith("http"):
                        targets.append({"url": item, "country": None, "category": None})
                    elif isinstance(item, dict) and "url" in item:
                        targets.append({
                            "url": item["url"],
                            "country": item.get("country"),
                            "category": item.get("category"),
                        })
            return targets
        else:
            with open(filepath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("http"):
                        targets.append({"url": line, "country": None, "category": None})
            return targets

        url_col = None
        for col in df.columns:
            if str(col).strip().lower() in ["url", "urls", "link", "page_url", "pf_url", "target_url"]:
                url_col = col
                break
        if not url_col:
            url_col = df.columns[0]

        for _, row in df.iterrows():
            val = str(row.get(url_col, "")).strip()
            if not val.startswith("http"):
                continue

            row_country = str(row.get("Country", row.get("country", row.get("Site", "")))).strip()
            if row_country.lower() == "nan":
                row_country = ""
            row_cat = str(row.get("Category", row.get("category", ""))).strip()
            if row_cat.lower() == "nan":
                row_cat = ""

            if country_filter:
                c_list = [c.strip().lower() for c in country_filter.split(",") if c.strip()]
                path_parts = [p.lower() for p in urlparse(val).path.split("/") if p]
                url_country = path_parts[0] if path_parts else ""
                if not any(c == row_country.lower() or c == url_country for c in c_list):
                    continue

            if category_filter:
                cat_list = [c.strip().lower() for c in category_filter.split(",") if c.strip()]
                url_lower = val.lower()
                if not any(c in row_cat.lower() or c in url_lower for c in cat_list):
                    continue

            targets.append({
                "url": val,
                "country": row_country or None,
                "category": row_cat or None,
            })
    except Exception as e:
        print(f"[오류] 파일 로드 중 예외 발생 ({filepath}): {e}")

    seen = set()
    deduped = []
    for t in targets:
        if t["url"] not in seen:
            seen.add(t["url"])
            deduped.append(t)
    return deduped


def interactive_prompt_config() -> dict:
    """Interactive Korean console menu handled safely inside Python."""
    print("=" * 80)
    print(" 🚀 Samsung.com Unified QA Suite (UI/링크 + PF 필터 + 공식 검증가이드 v3.3)")
    print("=" * 80)
    print("  [검증 모드 선택]")
    print("    1. 스마트 자동 통합 모드 (AUTO - 추천! 기본값)")
    print("       - 모든 페이지: UI / CTA 랜딩 / 브로큰링크 / 가격 / 배너 / 중복컨텐츠 검증")
    print("       - PF 페이지 감지 시: 필터리스트 전수 클릭 & 스펙 교차검증 자동 추가 실행")
    print("    2. 고속 UI / 링크 전용 모드 (FAST Mode)")
    print("       - PF 필터 클릭 없이 UI, CTA, 브로큰링크, 배너, 중복컨텐츠만 빠르게 점검")
    print("    3. PF 필터 정밀 전용 모드 (FILTER Mode)")
    print("       - PF 페이지의 필터리스트 동작 및 제품 스펙 누락 여부만 집중 점검")
    print("    4. Jira 티켓 자동 클론 센터 실행 (수동 검증 사진 클론 / 자동화 결과 클론)")
    print("    Q. 종료 (Quit)")
    print("=" * 80)

    mode_sel = input("모드를 선택하세요 (1~4, 엔터=1): ").strip() or "1"
    if mode_sel.upper() == "Q":
        sys.exit(0)
    if mode_sel == "4":
        from jira_clone_cli import SamsungJiraCloner, run_interactive_from_report, run_interactive_manual
        cloner = SamsungJiraCloner()
        print("\n  [1] 사람이 직접 검증한 이슈 클론 생성 (캡처 사진 + 원본 티켓 입력)")
        print("  [2] 자동화(Unified QA) 리포트 검출 결함에서 선택하여 클론 생성")
        sub = input("번호를 선택하세요 (기본=1): ").strip() or "1"
        if sub == "2":
            run_interactive_from_report(cloner)
        else:
            run_interactive_manual(cloner)
        sys.exit(0)

    mode_map = {"1": "auto", "2": "fast", "3": "filter"}
    qa_mode = mode_map.get(mode_sel, "auto")

    print("\n" + "=" * 80)
    print("  [브라우저 화면 표시 설정]")
    print("    1. Headless 모드 (백그라운드 고속 실행 - 기본값)")
    print("    2. 브라우저 창 띄우기 (실시간 동작 확인)")
    print("=" * 80)
    head_sel = input("선택하세요 (1~2, 엔터=1): ").strip() or "1"
    headless = head_sel != "2"

    print("\n" + "=" * 80)
    print("  [디바이스 환경 선택]")
    print("    1. Desktop (1440 x 900 - 기본값)")
    print("    2. Mobile  (Galaxy S24 Ultra - 412 x 915)")
    print("    3. Both    (Desktop + Mobile 동시 통합 검증)")
    print("=" * 80)
    dev_sel = input("디바이스를 선택하세요 (1~3, 엔터=1): ").strip() or "1"
    dev_choice = "both" if dev_sel == "3" else ("mobile" if dev_sel == "2" else "desktop")
    is_mobile = dev_choice == "mobile"

    print("\n" + "=" * 80)
    print(f"  [검증 대상 선택 - 모드: {qa_mode.upper()}]")
    print("    1. 직접 URL 입력 (단일 URL 또는 콤마로 여러 개 입력, 모든 페이지 타입 가능)")
    print("    2. 국가 코드로 PF 마스터 목록 검증 (예: levant, az, iq_ku, ae, sa)")
    print("    3. 국가 + 카테고리로 PF 마스터 목록 검증 (예: levant + smartphones)")
    print("    4. 사용자 지정 엑셀/CSV 파일 경로 입력 (드래그 앤 드롭 가능)")
    print("    5. 글로벌 PF 마스터 엑셀 전체 실행 (pf_urls_master.xlsx)")
    print("=" * 80)
    target_sel = input("대상을 선택하세요 (1~5, 엔터=1): ").strip() or "1"

    url_arg = None
    input_arg = None
    country_arg = None
    category_arg = None

    if target_sel == "1":
        url_arg = input("\n검증할 URL을 입력하세요 (콤마로 구분 가능): ").strip()
    elif target_sel == "2":
        input_arg = "pf_urls_master.xlsx"
        country_arg = input("\n국가 코드를 입력하세요 (예: levant, az, iq_ku): ").strip()
    elif target_sel == "3":
        input_arg = "pf_urls_master.xlsx"
        country_arg = input("\n국가 코드를 입력하세요 (예: levant, az): ").strip()
        category_arg = input("카테고리 키워드를 입력하세요 (예: smartphones, watches, tvs): ").strip()
    elif target_sel == "4":
        raw_p = input("\n엑셀(.xlsx) 또는 CSV 파일 경로를 입력하세요: ").strip()
        input_arg = raw_p.strip('"').strip("'")
    elif target_sel == "5":
        input_arg = "pf_urls_master.xlsx"

    return {
        "mode": qa_mode,
        "headless": headless,
        "mobile": is_mobile,
        "device": dev_choice,
        "url": url_arg,
        "input": input_arg,
        "country": country_arg,
        "category": category_arg,
    }


async def main_async():
    parser = argparse.ArgumentParser(description="Samsung.com Unified QA Suite (UI + PF Filter + Guide v3.3)")
    parser.add_argument("--interactive", action="store_true", help="대화형 콘솔 메뉴 실행")
    parser.add_argument("--url", type=str, help="단일 또는 콤마(,)로 구분된 검증 대상 URL")
    parser.add_argument("--input", "-i", type=str, help="URL 목록이 포함된 파일 경로 (.xlsx, .csv, .txt, .json)")
    parser.add_argument(
        "--mode",
        "-m",
        type=str,
        default="auto",
        choices=["auto", "fast", "filter"],
        help="검증 모드 선택: auto(기본, 모든 페이지 UI+링크 & PF 자동 필터검증), fast(UI/CTA/링크 전용), filter(PF 필터 전용)",
    )
    parser.add_argument("--country", type=str, default=None, help="마스터 엑셀에서 특정 국가 코드 필터링 (예: levant,az,iq_ku)")
    parser.add_argument("--category", type=str, default=None, help="마스터 엑셀에서 특정 카테고리 필터링 (예: smartphones,watches)")
    parser.add_argument("--filters-per-cat", type=int, default=0, help="PF 필터 카테고리당 최대 클릭 수 (기본: 0 = 전수 조사)")
    parser.add_argument("--max-categories", type=int, default=None, help="PF 최대 필터 카테고리 수 (기본: 전체 전수 조사)")
    parser.add_argument("--concurrency", "-c", type=int, default=2, help="동시 실행 수 (기본: 2)")
    parser.add_argument("--headless", action="store_true", default=True, help="헤드리스 모드 실행 (기본값)")
    parser.add_argument("--headed", action="store_true", help="브라우저 창을 띄워서 실행")
    parser.add_argument("--mobile", action="store_true", help="모바일 뷰포트(Galaxy S24 Ultra 412x915)로 검증")
    parser.add_argument(
        "--device",
        type=str,
        default=None,
        choices=["desktop", "mobile", "both"],
        help="디바이스 환경 선택: desktop(기본), mobile, both(Desktop+Mobile 통합 검증)"
    )
    parser.add_argument("--with-images", action="store_true", default=True, help="이미지/동영상 검증 활성화 (기본값)")
    parser.add_argument("--no-image", action="store_true", help="이미지/동영상 검증 생략")
    parser.add_argument("--image-only", action="store_true", help="이미지/비주얼 검증만 단독 수행 (CTA/링크/앵커 생략)")
    parser.add_argument("--cart-only", action="store_true", help="장바구니 담기 및 카트 가격 비교만 초고속 단독 검증")
    parser.add_argument("--no-cart", action="store_true", help="장바구니 담기 검증 생략")
    parser.add_argument("--scenario", type=str, default="ALL", help="특정 검증 기준(Scenario ID)으로만 검사 제한")
    parser.add_argument("--output-dir", "-o", type=str, default="reports", help="리포트 저장 폴더")
    parser.add_argument("--checkpoint-file", type=str, default=None, help="배치 체크포인트 JSON 파일 경로")
    parser.add_argument("--control-file", type=str, default=None, help="실시간 일시정지/중지 제어 JSON 파일 경로")
    parser.add_argument("--resume", action="store_true", help="체크포인트에서 완료된 URL을 건너뛰고 이어서 실행")
    parser.add_argument("--no-open", action="store_true", help="완료 후 브라우저 자동 열기 비활성화")

    args = parser.parse_args()

    is_interactive = args.interactive or (not args.url and not args.input and not args.country and not args.category)
    if is_interactive:
        cfg = interactive_prompt_config()
        args.mode = cfg["mode"]
        headless = cfg["headless"]
        args.device = cfg.get("device", "desktop")
        args.mobile = (args.device == "mobile")
        args.url = cfg["url"]
        args.input = cfg["input"]
        args.country = cfg["country"]
        args.category = cfg["category"]
    else:
        headless = not args.headed
        if not args.device:
            args.device = "mobile" if args.mobile else "desktop"

    device_mode = args.device
    devices_to_run = ["desktop", "mobile"] if device_mode == "both" else [device_mode]
    device_label = "Both (Desktop + Mobile 통합)" if device_mode == "both" else ("Mobile (Galaxy S24 Ultra)" if device_mode == "mobile" else "Desktop (1440x900)")

    targets = []
    if args.url:
        for part in args.url.replace(";", ",").split(","):
            u = part.strip()
            if u.startswith("http"):
                targets.append({"url": u, "country": None, "category": None})

    if args.input:
        targets.extend(load_urls_from_file(args.input, args.country, args.category))
    elif not targets and (args.country or args.category):
        default_master = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pf_urls_master.xlsx")
        if os.path.exists(default_master):
            targets.extend(load_urls_from_file(default_master, args.country, args.category))

    if not targets:
        print("\n[안내] 검증할 URL이 지정되지 않았습니다. URL 또는 입력 파일을 확인해 주세요.")
        sys.exit(1)

    print("\n" + "=" * 80)
    print(f" 🚀 Samsung.com Unified QA Suite (검증 가이드 ver.3.3 통합 엔진)")
    print(f" - 실행 모드     : {args.mode.upper()} ({'스마트 자동 통합' if args.mode == 'auto' else 'UI/링크 고속' if args.mode == 'fast' else 'PF 필터 정밀'})")
    print(f" - 디바이스 환경 : {device_label}")
    print(f" - 대상 URL 수   : {len(targets)}개 (동시성: {args.concurrency})")
    print("=" * 80)

    output_dir = os.path.abspath(args.output_dir)
    os.makedirs(output_dir, exist_ok=True)
    latest_json_path = os.path.join(output_dir, "latest_unified_results.json")

    checkpoint_path = args.checkpoint_file
    control_path = args.control_file
    completed_map: dict[str, dict] = {}
    error_urls: list[str] = []
    all_target_urls = [t["url"] for t in targets]

    if args.resume and checkpoint_path and os.path.exists(checkpoint_path):
        try:
            with open(checkpoint_path, "r", encoding="utf-8") as cpf:
                cp_data = json.load(cpf)
            saved_map = cp_data.get("completed_map") or {}
            if isinstance(saved_map, dict):
                completed_map.update(saved_map)
                print(f"[RESUME] 이전 체크포인트에서 완료된 {len(completed_map)}개 URL 결과를 복원했습니다.")
        except Exception as e:
            print(f"[경고] 체크포인트 복원 실패: {e}")

    def _read_control_action() -> str:
        if not control_path or not os.path.exists(control_path):
            return "run"
        try:
            with open(control_path, "r", encoding="utf-8") as cf:
                return str(json.load(cf).get("action") or "run")
        except Exception:
            return "run"

    async def _wait_if_paused() -> bool:
        """Returns False if 'stop' was requested, True otherwise."""
        announced_pause = False
        while True:
            act = _read_control_action()
            if act == "stop":
                return False
            if act == "pause":
                if not announced_pause:
                    print("[PAUSED] 사용자 요청으로 일시정지 중입니다... ([계속 진행] 클릭 시 재개)")
                    announced_pause = True
                await asyncio.sleep(0.6)
                continue
            if announced_pause:
                print("[RESUMED] 검증을 다시 이어서 진행합니다.")
            return True

    save_lock = asyncio.Lock()

    async def _persist_progress():
        async with save_lock:
            ordered_partial = [completed_map[u] for u in all_target_urls if u in completed_map]
            try:
                with open(latest_json_path, "w", encoding="utf-8") as jf:
                    json.dump(ordered_partial, jf, ensure_ascii=False, indent=2)
            except Exception:
                pass
            if checkpoint_path:
                from datetime import datetime as _dt
                cp_payload = {
                    "all_urls": all_target_urls,
                    "completed_map": completed_map,
                    "error_urls": error_urls,
                    "device": device_mode,
                    "headless": headless,
                    "mode": args.mode,
                    "scenario": getattr(args, "scenario", "ALL"),
                    "concurrency": args.concurrency,
                    "updated_at": _dt.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                try:
                    with open(checkpoint_path, "w", encoding="utf-8") as cpf:
                        json.dump(cp_payload, cpf, ensure_ascii=False, indent=2)
                except Exception:
                    pass

    sem = asyncio.Semaphore(max(1, args.concurrency))
    stopped_flag = False

    async def _run_single_device(dev: str, idx: int, total: int, item: dict):
        is_mob = (dev == "mobile")
        dev_title = "Mobile" if is_mob else "Desktop"
        validator = SamsungUnifiedValidator(
            mode=args.mode,
            headless=headless,
            is_mobile=is_mob,
            no_image=bool(getattr(args, "no_image", False)),
            image_only=bool(getattr(args, "image_only", False)),
            cart_only=bool(getattr(args, "cart_only", False)),
            no_cart=bool(getattr(args, "no_cart", False)),
            scenario=getattr(args, "scenario", "ALL"),
            filters_per_category=args.filters_per_cat,
            max_categories=args.max_categories,
            audit_spec=True,
        )
        print(f"\n[{idx}/{total}] [{dev_title.upper()}] 검증 시작 -> {item['url']}")
        res = await validator.validate_target(
            url=item["url"],
            country_code=item.get("country"),
            category_name=item.get("category"),
        )
        for d in res.get("guide_defects", []):
            d["device"] = dev_title
        return dev_title, res

    async def _run_one(idx: int, item: dict):
        nonlocal stopped_flag
        u = item["url"]
        if u in completed_map:
            print(f"[{idx}/{len(targets)}] [SKIP/복원됨] {u}")
            print(f"[BATCH_PROGRESS] {len(completed_map)}/{len(targets)}")
            return completed_map[u]

        async with sem:
            if not await _wait_if_paused():
                stopped_flag = True
                return None

            try:
                runs = []
                for dev in devices_to_run:
                    if not await _wait_if_paused():
                        stopped_flag = True
                        return None
                    dev_name, res = await _run_single_device(dev, idx, len(targets), item)
                    runs.append((dev_name, res))

                if len(runs) == 1:
                    final_res = runs[0][1]
                else:
                    desktop_res = runs[0][1]
                    mobile_res = runs[1][1]
                    merged_res = dict(desktop_res)
                    merged_res["device"] = "Both (Desktop + Mobile)"
                    combined_defects = list(desktop_res.get("guide_defects", [])) + list(mobile_res.get("guide_defects", []))
                    merged_res["guide_defects"] = combined_defects
                    merged_steps = [
                        {**st, "component": f"[PC] {st.get('component', '')}"} for st in (desktop_res.get("page_type_steps") or [])
                    ] + [
                        {**st, "component": f"[MO] {st.get('component', '')}"} for st in (mobile_res.get("page_type_steps") or [])
                    ]
                    if merged_steps:
                        merged_res["page_type_steps"] = merged_steps
                    sev_counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
                    for d in combined_defects:
                        s = str(d.get("severity", "")).capitalize()
                        if s in sev_counts:
                            sev_counts[s] += 1
                    merged_res["severity_counts"] = sev_counts
                    final_res = merged_res

                completed_map[u] = final_res
                if u in error_urls:
                    error_urls.remove(u)
                await _persist_progress()
                print(f"[BATCH_PROGRESS] {len(completed_map)}/{len(targets)}")
                return final_res
            except Exception as exc:
                print(f"[ERROR] URL 검증 중 예외 발생 ({u}): {exc}")
                if u not in error_urls:
                    error_urls.append(u)
                await _persist_progress()
                return None

    # Persist initial state immediately so checkpoint exists from 0%
    await _persist_progress()

    tasks = [_run_one(i + 1, t) for i, t in enumerate(targets)]
    raw_results = await asyncio.gather(*tasks)
    results = [r for r in raw_results if isinstance(r, dict)]
    if not results and completed_map:
        results = [completed_map[u] for u in all_target_urls if u in completed_map]

    reporter = UnifiedReporter(output_dir=output_dir)

    label_parts = []
    if args.country:
        label_parts.append(args.country.upper().replace(",", "_"))
    elif len(targets) == 1:
        parts = [p for p in urlparse(targets[0]["url"]).path.split("/") if p]
        if parts:
            label_parts.append(parts[0].upper())
    label_parts.append(args.mode.upper())
    if device_mode == "both":
        label_parts.append("BOTH")
    elif device_mode == "mobile":
        label_parts.append("MOBILE")
    if stopped_flag:
        label_parts.append("PARTIAL")
    custom_name = "_".join(label_parts)

    report_path = reporter.generate_html(results, custom_name=custom_name) if results else ""

    if results:
        try:
            with open(latest_json_path, "w", encoding="utf-8") as jf:
                json.dump(results, jf, ensure_ascii=False, indent=2)
        except Exception:
            pass

    # If all URLs completed without stop and without errors, remove checkpoint!
    if checkpoint_path and not stopped_flag and len(completed_map) >= len(targets) and not error_urls:
        try:
            if os.path.exists(checkpoint_path):
                os.remove(checkpoint_path)
        except Exception:
            pass

    total_defects = sum(len(r.get("guide_defects", [])) for r in results)
    sev_totals = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for r in results:
        for k, v in r.get("severity_counts", {}).items():
            if k in sev_totals:
                sev_totals[k] += v

    print("\n" + "=" * 80)
    print(f" ✅ 통합 QA 검증 완료!")
    print(f" - 전체 URL : {len(results)}개")
    print(
        f" - 공식 가이드 기준 검출 결함 : 총 {total_defects}건 "
        f"(Critical: {sev_totals['Critical']} | High: {sev_totals['High']} | Medium: {sev_totals['Medium']} | Low: {sev_totals['Low']})"
    )
    print(f" - 리포트 파일 : {report_path}")
    print(f" - 결함 데이터 : {latest_json_path}")
    print("=" * 80)

    if not args.no_open and os.path.exists(report_path):
        try:
            webbrowser.open(f"file:///{report_path.replace(os.sep, '/')}")
        except Exception:
            pass

    if is_interactive and total_defects > 0:
        do_clone = input("\n검출된 결함 중 선택한 항목을 Jira 티켓으로 바로 클론 생성하시겠습니까? (Y/N, 엔터=N): ").strip()
        if do_clone.upper() == "Y":
            from jira_clone_cli import SamsungJiraCloner, run_interactive_from_report
            cloner = SamsungJiraCloner()
            run_interactive_from_report(cloner, latest_json_path)


if __name__ == "__main__":
    asyncio.run(main_async())
