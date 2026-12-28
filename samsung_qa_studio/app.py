"""
Samsung QA Studio - Modern Native App Server & Core Runner
Includes:
- Left Sidebar Navigation:
  1. 통합 QA 검증 센터
  2. 실행 히스토리 (Execution History & Records)
  3. 검증 시나리오 / 룰셋 (Verification Scenarios & Rulesets)
  4. Jira 자동 등록/클론
- History auto-persistence (history.json)
"""
import os
import sys
import re
import json
import asyncio
import subprocess
import threading
import glob
from pathlib import Path
from datetime import datetime
from functools import wraps
from urllib.parse import urlparse
from flask import Flask, render_template_string, request, jsonify, send_file, send_from_directory

# Paths
STUDIO_DIR = Path(__file__).resolve().parent
UNIFIED_DIR = STUDIO_DIR.parent / "samsung_qa_unified"
HISTORY_FILE = STUDIO_DIR / "history.json"
SCENARIOS_FILE = STUDIO_DIR / "scenarios.json"
PYTHON_EXE = sys.executable

STATIC_DIR = STUDIO_DIR / "static"
STATIC_DIR.mkdir(exist_ok=True)
app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")

if str(STUDIO_DIR) not in sys.path:
    sys.path.insert(0, str(STUDIO_DIR))
if str(UNIFIED_DIR) not in sys.path:
    sys.path.insert(0, str(UNIFIED_DIR))

from auth_manager import AuthManager
from stage2_manager import Stage2Manager
from stage3_manager import Stage3Manager
from stage4_manager import Stage4Manager
from workspace_manager import WorkspaceManager

AUTH_MANAGER = AuthManager(STUDIO_DIR)
_S2_DATA_DIR = Path(os.environ.get("SSQ_DATA_DIR", str(STUDIO_DIR)))
_S2_REPORTS_DIR = Path(os.environ.get("SSQ_DATA_DIR", str(UNIFIED_DIR))) / "reports"
STAGE2_MANAGER = Stage2Manager(_S2_DATA_DIR, _S2_REPORTS_DIR)
STAGE3_MANAGER = Stage3Manager(STUDIO_DIR, _S2_DATA_DIR, AUTH_MANAGER, STAGE2_MANAGER)
STAGE4_MANAGER = Stage4Manager(STUDIO_DIR, UNIFIED_DIR, _S2_DATA_DIR, AUTH_MANAGER, STAGE2_MANAGER, STAGE3_MANAGER)
WORKSPACE_MANAGER = WorkspaceManager(_S2_DATA_DIR, STAGE2_MANAGER)
ACTIVE_PROC = None

# Startup Auto Storage Cleanup (Default: 30 days)
try:
    _auto_days = STAGE2_MANAGER.get_storage_settings().get("auto_clean_days", 30)
    if _auto_days > 0:
        _clean_res = STAGE2_MANAGER.clean_storage(older_than_days=_auto_days, include_reports=False)
        if _clean_res.get("removed_files", 0) > 0:
            print(f"[AutoClean] Cleaned {_clean_res['removed_files']} old files ({_clean_res['freed_mb']} MB freed).")
except Exception as _ce:
    print(f"[AutoClean] Skipped: {_ce}")


def require_active_user(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        st = AUTH_MANAGER.get_auth_state()
        if not st.get("configured"):
            return jsonify({"status": "error", "code": "UNCONFIGURED", "message": "클라우드 인증 초기 설정이 필요합니다."}), 401
        if not st.get("authenticated"):
            acc_st = st.get("account_status", "unauthenticated")
            msg = "로그인이 필요합니다."
            if acc_st == "pending":
                msg = "관리자 승인 대기 중인 계정입니다."
            elif acc_st in ("blocked", "rejected"):
                msg = "접근이 제한(잠금)된 계정입니다. 관리자에게 문의하세요."
            return jsonify({"status": "error", "code": acc_st.upper(), "message": msg}), 403
        return fn(*args, **kwargs)
    return wrapper


def require_admin(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not AUTH_MANAGER.is_admin():
            return jsonify({"status": "error", "code": "FORBIDDEN", "message": "관리자 권한이 필요합니다."}), 403
        return fn(*args, **kwargs)
    return wrapper

# Default Scenarios if not exists
DEFAULT_SCENARIOS = [
    {
        "id": "QA-PD-ALL",
        "name": "상품 상세 페이지 (PD) 종합 검증",
        "page_type": "PCD / MKTPD",
        "priority": "핵심 검증",
        "desc": "상품 상세 페이지의 하위 링크, 비디오/캐러셀 동작, 이미지 누락, 텍스트 겹침, 콘텐츠 중복을 전수 점검합니다.",
        "rules": [
            "하위 링크 404 및 끊어진 링크 점검 (Broken Link)",
            "구매/장바구니 CTA 작동 및 랜딩 점검 (Price / CTA)",
            "상단 앵커 네비게이션 스크롤 이동 점검 (Anchor)",
            "텍스트-이미지 겹침 및 가독성 저하 점검 (Overlap)",
            "동일 텍스트/컴포넌트 중복 노출 점검 (Duplicated)"
        ]
    },
    {
        "id": "QA-VISUAL-BLANK",
        "name": "이미지 공백 · 엑박 · 미디어 깨짐 정밀 검증",
        "page_type": "Visual QA",
        "priority": "핵심 검증",
        "desc": "본문 영역 내 빈 흰색 공백 이미지, 로딩 실패(엑박), 비디오 미재생 및 레이아웃 찌그러짐을 검출합니다.",
        "rules": [
            "빈 흰색 바탕 / 투명 더미(1x1) 이미지 방치 검출",
            "이미지 로딩 실패 (naturalWidth = 0) 및 깨진 파일 검출",
            "원본 대비 비정상 축소(10px 이하) 또는 과도한 확대(픽셀 깨짐) 검출",
            "비디오 소스 누락 및 재생 불가 영역 검출"
        ]
    },
    {
        "id": "QA-VISUAL-OVERLAP",
        "name": "텍스트 겹침 (Overlap) & 배너 가독성 검증",
        "page_type": "Visual QA",
        "priority": "핵심 검증",
        "desc": "배너 및 특장점 섹션에서 텍스트가 제품 그래픽과 겹치거나 배경 대비 가독성이 떨어지는 결함을 검출합니다.",
        "rules": [
            "본문/타이틀 텍스트가 제품 이미지 그래픽을 침범하는 현상 검출",
            "배경색과 텍스트 색상 간 명암비(Contrast) 부족 가독성 불량 검출",
            "UI 스위치/아이콘 그래픽에 의해 텍스트가 가려지는 현상 검출"
        ]
    },
    {
        "id": "QA-LINK-CTA",
        "name": "구매 전환 CTA · 가격 · 매뉴얼 다운로드 검증",
        "page_type": "Link / CTA",
        "priority": "일반 검증",
        "desc": "Buy Now, Add to Cart, 고객지원 매뉴얼(PDF) 다운로드 등 페이지 내 모든 버튼과 링크의 유효성을 점검합니다.",
        "rules": [
            "CTA 클릭 시 404 에러 및 상위 페이지 강제 리다이렉트 검출",
            "사용자 매뉴얼 / 에너지 라벨 PDF 다운로드 링크 정상 연결 확인",
            "빈 링크 (href='#', javascript:void(0)) 방치 여부 검출"
        ]
    },
    {
        "id": "QA-PFS-FILTER",
        "name": "카테고리 샵 (PFS) 필터 & 스펙 교차 검증",
        "page_type": "PFS",
        "priority": "핵심 검증",
        "desc": "필터 옵션을 클릭했을 때 공식 스펙에 부합하는 모델이 누락되거나 무관한 모델이 오노출되는지 교차 검증합니다.",
        "rules": [
            "필터 적용 시 조건 부합 모델 누락 검출 (Missing Model)",
            "필터 스펙과 일치하지 않는 모델 오노출 검출 (Unexpected Model)",
            "필터 표시 수량과 실제 노출 제품 카드 수 일치 여부 확인"
        ]
    },
    {
        "id": "QA-OFFER-PROMO",
        "name": "기획전 및 프로모션 (Offer) 페이지 검증",
        "page_type": "Offer",
        "priority": "일반 검증",
        "desc": "프로모션 페이지의 기간 만료 여부, 번들 구성 가격, 약관 링크 연결 상태를 점검합니다.",
        "rules": [
            "프로모션 종료 및 만료 페이지(Expired) 여부 확인",
            "번들 혜택 안내 및 구매 링크 정상 작동 확인",
            "유의사항 / 약관(Terms) 링크 유효성 확인"
        ]
    }
]

def load_history():
    if HISTORY_FILE.exists():
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def save_history(record):
    records = load_history()
    records.insert(0, record)
    if len(records) > 200:
        records = records[:200]
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error saving history: {e}")

def load_scenarios():
    # Check remote Hot-Config scenarios first if cloud tables are connected
    try:
        rc = STAGE3_MANAGER.get_remote_config()
        remote_scn = rc.get("scenarios")
        if isinstance(remote_scn, list) and len(remote_scn) > 0:
            try:
                with open(SCENARIOS_FILE, "w", encoding="utf-8") as f:
                    json.dump(remote_scn, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
            return remote_scn
    except Exception:
        pass

    if SCENARIOS_FILE.exists():
        try:
            with open(SCENARIOS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return DEFAULT_SCENARIOS
    with open(SCENARIOS_FILE, "w", encoding="utf-8") as f:
        json.dump(DEFAULT_SCENARIOS, f, ensure_ascii=False, indent=2)
    return DEFAULT_SCENARIOS

# Global state for current QA task
QA_STATE = {
    "status": "idle",
    "scenario_id": "",
    "paused": False,
    "progress": 0,
    "batch_done": 0,
    "batch_total": 0,
    "ignored_count": 0,
    "current_stage": "",
    "current_url": "",
    "logs": [],
    "defects": [],
    "summary": {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0},
    "diff_summary": {"has_comparison": False, "new_count": 0, "persistent_count": 0, "fixed_count": 0, "fixed_defects": []},
    "latest_report_path": "",
    "latest_report_filename": "",
}

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Samsung QA Studio</title>
  <link rel="shortcut icon" href="/favicon.ico?v=2">
  <link rel="icon" type="image/x-icon" href="/favicon.ico?v=2">
  <link rel="icon" type="image/png" sizes="256x256" href="/static/ssq_icon.png?v=2">
  <link rel="apple-touch-icon" href="/static/ssq_icon.png?v=2">
  <link rel="manifest" href="/manifest.json">
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
  <link rel="stylesheet" href="/static/workspace.css?v=7">
  <style>
    :root {
      --bg: #17191d;
      --sidebar-bg: #1b1e23;
      --card-bg: #20232a;
      --card-border: #2c3038;
      --primary: #3b4d63;
      --primary-hover: #485d78;
      --primary-glow: rgba(75, 101, 132, 0.2);
      --accent: #94a3b8;
      --success: #4d9375;
      --warning: #b89456;
      --danger: #bf6969;
      --critical: #c46b6b;
      --high: #c28e62;
      --medium: #b5a264;
      --low: #748fa8;
      --text: #d4d8df;
      --text-muted: #848b98;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Malgun Gothic", sans-serif; }
    /* Slim Custom Scrollbars (Eliminates thick white Windows scrollbar) */
    ::-webkit-scrollbar { width: 5px; height: 5px; }
    ::-webkit-scrollbar-track { background: transparent; }
    ::-webkit-scrollbar-thumb { background: #2a2f3a; border-radius: 999px; }
    ::-webkit-scrollbar-thumb:hover { background: #4b5563; }
    body.light-theme ::-webkit-scrollbar-thumb { background: #cbd5e1; }
    html, body { height: 100vh; overflow: hidden; }
    body { background: var(--bg); color: var(--text); padding-top: 38px; display: flex; }

    /* Integrated 38px Full-Width Top Title Bar (Merged with Electron titleBarOverlay) */
    .ssq-top-titlebar {
      position: fixed;
      top: 0;
      left: 0;
      right: 0;
      height: 38px;
      background: #14171d;
      border-bottom: 1px solid #252932;
      z-index: 3000;
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 0 140px 0 12px;
      -webkit-app-region: drag;
      user-select: none;
    }
    body.light-theme .ssq-top-titlebar { background: #f8fafc; border-bottom-color: #e2e8f0; }
    .tb-no-drag { -webkit-app-region: no-drag; display: inline-flex; align-items: center; }
    .tb-icon-btn {
      -webkit-app-region: no-drag;
      background: transparent;
      border: none;
      color: var(--text-muted);
      padding: 4px 7px;
      border-radius: 5px;
      font-size: 12px;
      cursor: pointer;
      transition: 0.15s;
    }
    .tb-icon-btn:hover { color: var(--text); background: rgba(255,255,255,0.06); }
    .tb-pill {
      -webkit-app-region: no-drag;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      background: #1c2028;
      border: 1px solid #2b303c;
      border-radius: 6px;
      padding: 3px 9px;
      font-size: 11.5px;
      color: #d1d5db;
      cursor: pointer;
      transition: 0.15s;
    }
    .tb-pill:hover { border-color: #3f4656; background: #232832; }
    body.light-theme .tb-pill { background: #ffffff; border-color: #cbd5e1; color: #334155; }

    /* Left Sidebar (SyncETA-Style Categorized Hierarchy) */
    .sidebar { width: 205px; background: var(--sidebar-bg); border-right: 1px solid var(--card-border); display: flex; flex-direction: column; flex-shrink: 0; height: calc(100vh - 38px); user-select: none; }
    .sb-project-box {
      margin: 10px 10px 4px 10px;
      padding: 7px 10px;
      background: #1c2028;
      border: 1px solid #2a2f3a;
      border-radius: 7px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 12px;
      font-weight: 700;
      color: var(--text);
      cursor: pointer;
    }
    body.light-theme .sb-project-box { background: #f1f5f9; border-color: #cbd5e1; }
    .sidebar-menu { list-style: none; padding: 6px 8px 10px 8px; display: flex; flex-direction: column; gap: 2px; flex: 1; overflow-y: auto; }
    .sb-section-label { font-size: 10.5px; font-weight: 700; color: #636b78; padding: 12px 10px 4px 10px; letter-spacing: 0.2px; }
    .sb-section-label:first-child { padding-top: 6px; }
    .menu-item { display: flex; align-items: center; gap: 9px; padding: 7px 10px; border-radius: 6px; font-size: 12.5px; font-weight: 600; color: var(--text-muted); cursor: pointer; transition: 0.15s; }
    .menu-item:hover { color: var(--text); background: rgba(255, 255, 255, 0.04); }
    .menu-item.active { background: #282c35; color: #e2e6ed; }
    .menu-item i { font-size: 13px; width: 16px; text-align: center; opacity: 0.85; }

    /* Main Content */
    .main-wrapper { flex: 1; padding: 0; height: calc(100vh - 38px); overflow-y: auto; display: flex; flex-direction: column; }
    .main-inner-scroll { padding: 14px 20px 28px 20px; flex: 1; }
    .tab-content { display: none; }
    .tab-content.active { display: block; }

    /* 2-Pane Workspace inside QA Tab */
    .ssq-workspace-split { display: flex; gap: 14px; align-items: flex-start; }
    .ssq-folder-pane {
      width: 228px;
      flex-shrink: 0;
      background: var(--sidebar-bg);
      border: 1px solid var(--card-border);
      border-radius: 10px;
      padding: 10px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      min-height: calc(100vh - 70px);
      position: sticky;
      top: 14px;
    }
    .ssq-folder-pane.collapsed { display: none; }
    .folder-pane-tabs {
      display: grid;
      grid-template-columns: 1fr 1fr 1fr;
      gap: 3px;
      background: #111318;
      padding: 3px;
      border-radius: 6px;
      border: 1px solid var(--card-border);
    }
    body.light-theme .folder-pane-tabs { background: #f1f5f9; }
    .folder-tab-btn {
      padding: 5px 4px;
      font-size: 11px;
      font-weight: 700;
      color: var(--text-muted);
      background: transparent;
      border: none;
      border-radius: 4px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 4px;
    }
    .folder-tab-btn.active { background: #282c35; color: #d4d8df; }
    body.light-theme .folder-tab-btn.active { background: #ffffff; color: #334155; }
    .folder-tree-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      padding: 6px 8px;
      border-radius: 5px;
      font-size: 12px;
      color: var(--text);
      cursor: pointer;
      border: 1px solid transparent;
      transition: 0.12s;
    }
    .folder-tree-item:hover { background: rgba(255, 255, 255, 0.04); border-color: #2b303c; }
    .ssq-canvas-pane { flex: 1; min-width: 0; }

    /* Eye-Comfort Muted Sage Compact Start Button */
    .btn-run-compact {
      padding: 7px 16px;
      font-size: 12.5px;
      font-weight: 700;
      background: #2f6f58;
      color: #e6ece9;
      border: 1px solid #3c856b;
      border-radius: 6px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 7px;
      transition: 0.15s;
      white-space: nowrap;
    }
    .btn-run-compact:hover:not(:disabled) { background: #387f66; }
    .btn-run-compact:disabled { background: #2c303a; border-color: #383d4a; color: #8b92a0; cursor: not-allowed; box-shadow: none; }

    /* SyncETA Execution Result Distribution Grass Grid & Clean Table */
    .exec-dist-box {
      background: #14171d;
      border: 1px solid var(--card-border);
      border-radius: 8px;
      padding: 12px 14px;
      margin-bottom: 14px;
    }
    body.light-theme .exec-dist-box { background: #f8fafc; }
    .exec-dist-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 10px;
      font-size: 12px;
    }
    .exec-stat-pill {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      background: #1c2028;
      border: 1px solid #2c313d;
      border-radius: 999px;
      padding: 2px 9px;
      font-size: 11px;
      font-weight: 600;
      color: #d1d5db;
    }
    body.light-theme .exec-stat-pill { background: #ffffff; border-color: #cbd5e1; color: #334155; }
    .exec-grass-wrap {
      background: #171a21;
      border: 1px solid #242933;
      border-radius: 7px;
      padding: 12px;
      overflow-x: auto;
    }
    body.light-theme .exec-grass-wrap { background: #f1f5f9; border-color: #e2e8f0; }
    .exec-grass-grid {
      display: grid;
      grid-template-rows: repeat(7, 11px);
      grid-auto-flow: column;
      grid-auto-columns: 11px;
      gap: 4px;
      width: max-content;
    }
    .grass-cell {
      width: 11px;
      height: 11px;
      border-radius: 2.5px;
      background: #232832;
      border: 1px solid rgba(255,255,255,0.03);
      transition: transform 0.1s;
    }
    body.light-theme .grass-cell { background: #e2e8f0; border-color: #cbd5e1; }
    .grass-cell.pass { background: #3b7a5e; border-color: #4b9172; cursor: pointer; }
    .grass-cell.fail { background: #a85858; border-color: #bf6969; cursor: pointer; }
    .grass-cell.stopped { background: #5a606d; border-color: #717887; cursor: pointer; }
    .grass-cell.pass:hover, .grass-cell.fail:hover { transform: scale(1.25); }

    /* Top Bar */
    .top-bar { display: flex; align-items: center; justify-content: space-between; margin-bottom: 22px; padding-bottom: 14px; border-bottom: 1px solid var(--card-border); }
    .page-title h1 { font-size: 22px; font-weight: 700; color: #f3f4f6; }
    .page-title p { font-size: 13px; color: var(--text-muted); margin-top: 4px; }
    .status-badge { font-size: 12px; display: flex; align-items: center; gap: 8px; background: #16181d; padding: 6px 12px; border-radius: 9999px; border: 1px solid var(--card-border); color: #d1d5db; }
    .status-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--success); }
    .status-dot.busy { background: var(--warning); animation: pulse 1.5s infinite; }
    @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.3; } }

    /* Cards */
    .card { background: var(--card-bg); border: 1px solid var(--card-border); border-radius: 12px; padding: 20px; margin-bottom: 20px; box-shadow: 0 4px 10px -2px rgba(0,0,0,0.3); }
    .card-header { font-size: 15px; font-weight: 600; color: #e5e7eb; margin-bottom: 14px; display: flex; align-items: center; gap: 8px; }

    /* Forms */
    .input-group { margin-bottom: 16px; }
    textarea, input[type="text"], input[type="password"], input[type="email"] { width: 100%; background: #131519; border: 1px solid var(--card-border); border-radius: 8px; padding: 12px; color: var(--text); font-size: 14px; outline: none; transition: 0.2s; }
    textarea { height: 90px; resize: vertical; }
    textarea:focus, input:focus { border-color: var(--primary); box-shadow: 0 0 0 2px var(--primary-glow); }
    .dropzone { border: 2px dashed #323742; border-radius: 8px; padding: 14px; text-align: center; cursor: pointer; color: var(--text-muted); font-size: 13px; transition: 0.2s; background: #131519; margin-top: 8px; }
    .dropzone:hover { border-color: var(--primary); color: #e5e7eb; }

    /* Options Grid */
    .options-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin-bottom: 20px; }
    .option-item { background: #131519; border: 1px solid var(--card-border); border-radius: 8px; padding: 12px 14px; }
    .option-label { font-size: 11px; font-weight: 600; color: var(--text-muted); margin-bottom: 8px; text-transform: uppercase; }
    .btn-toggle-group { display: flex; gap: 6px; }
    .btn-toggle { flex: 1; padding: 7px 10px; font-size: 12.5px; background: #22262f; color: var(--text-muted); border: 1px solid transparent; border-radius: 6px; cursor: pointer; transition: 0.2s; font-weight: 500; }
    .btn-toggle.active { background: var(--primary); color: #fff; font-weight: 600; border-color: var(--primary); }

    /* Buttons */
    .btn-run { width: 100%; padding: 15px; font-size: 15px; font-weight: 700; background: var(--primary); color: #fff; border: none; border-radius: 8px; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 10px; transition: 0.2s; box-shadow: 0 4px 14px var(--primary-glow); }
    .btn-run:hover:not(:disabled) { background: var(--primary-hover); transform: translateY(-1px); }
    .btn-run:disabled { background: #2c303a; color: #68707e; cursor: not-allowed; box-shadow: none; }

    /* Progress & Stats */
    .progress-bar-container { background: #131519; border-radius: 9999px; height: 10px; overflow: hidden; margin: 14px 0 8px 0; border: 1px solid var(--card-border); }
    .progress-bar { height: 100%; width: 0%; background: linear-gradient(90deg, #2563eb, #38bdf8); transition: width 0.3s; }
    .progress-info { display: flex; justify-content: space-between; font-size: 13px; color: var(--text-muted); }

    .stats-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 16px; }
    .stat-card { background: #14161a; border: 1px solid var(--card-border); border-radius: 8px; padding: 12px; text-align: center; }
    .stat-num { font-size: 22px; font-weight: 700; margin-bottom: 2px; }
    .stat-label { font-size: 11px; text-transform: uppercase; font-weight: 600; color: var(--text-muted); }
    .stat-card.critical .stat-num { color: var(--critical); }
    .stat-card.high .stat-num { color: var(--high); }
    .stat-card.medium .stat-num { color: var(--medium); }
    .stat-card.low .stat-num { color: var(--low); }

    /* Defects List */
    .defect-list { display: flex; flex-direction: column; gap: 8px; max-height: 480px; overflow-y: auto; padding-right: 4px; }
    .defect-item { background: #1a1d23; border: 1px solid var(--card-border); border-left: 3px solid var(--card-border); border-radius: 6px; padding: 14px; display: flex; flex-direction: column; gap: 8px; }
    .defect-item.critical { border-left-color: #a85c5c; }
    .defect-item.high { border-left-color: #a37c58; }
    .defect-item.medium { border-left-color: #96885a; }
    .defect-item.low { border-left-color: #63798f; }
    
    .defect-top { display: flex; align-items: center; justify-content: space-between; }
    .defect-badge { font-size: 10.5px; font-weight: 700; padding: 2px 6px; border-radius: 4px; text-transform: uppercase; letter-spacing: 0.3px; }
    .badge-critical { background: rgba(180, 95, 95, 0.14); color: #cc8888; border: 1px solid rgba(180, 95, 95, 0.28); }
    .badge-high { background: rgba(180, 130, 85, 0.14); color: #c79c73; border: 1px solid rgba(180, 130, 85, 0.28); }
    .badge-medium { background: rgba(170, 150, 90, 0.14); color: #bdb07a; border: 1px solid rgba(170, 150, 90, 0.28); }
    .badge-low { background: rgba(115, 140, 165, 0.14); color: #92a8bd; border: 1px solid rgba(115, 140, 165, 0.28); }

    .defect-title { font-size: 13.5px; font-weight: 600; color: #d0d5dd; }
    .defect-desc { font-size: 13px; color: var(--text-muted); line-height: 1.4; }
    .defect-actions { display: flex; gap: 8px; margin-top: 4px; }
    .btn-action { font-size: 12px; padding: 5px 10px; background: #242830; color: #b8bfc9; border: 1px solid #323741; border-radius: 5px; cursor: pointer; transition: 0.15s; display: inline-flex; align-items: center; gap: 6px; text-decoration: none; }
    .btn-action:hover { background: #2e333d; color: #e2e6ed; border-color: #434a57; }

    
    /* Enhanced Defect Location & CTA Boxes in QA Studio */
    .defect-location-box {
      background: #101216;
      border: 1px solid #282c34;
      border-left: 3px solid #38bdf8;
      border-radius: 6px;
      padding: 10px 12px;
      margin-top: 4px;
    }
    .loc-box-title {
      font-size: 11.5px;
      font-weight: 700;
      color: #7dd3fc;
      margin-bottom: 6px;
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .loc-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 6px 12px;
    }
    .loc-chip {
      font-size: 12px;
      color: #cbd5e1;
      display: flex;
      align-items: baseline;
      gap: 6px;
      line-height: 1.4;
    }
    .loc-chip-label {
      color: #64748b;
      font-size: 11px;
      font-weight: 600;
      white-space: nowrap;
    }
    .loc-chip-val {
      color: #e2e8f0;
      word-break: break-word;
    }
    .loc-chip-val.pos-highlight {
      color: #38bdf8;
      background: rgba(56, 189, 248, 0.12);
      padding: 1px 6px;
      border-radius: 3px;
      font-weight: 700;
    }
    .loc-chip code {
      background: #1e293b;
      color: #94a3b8;
      padding: 1px 5px;
      border-radius: 3px;
      font-size: 11px;
      font-family: Consolas, monospace;
    }

    .defect-cta-box {
      background: #060b13;
      border: 1px solid rgba(239, 68, 68, 0.25);
      border-left: 3px solid #ef4444;
      border-radius: 6px;
      padding: 10px 12px;
      margin-top: 4px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .cta-box-title {
      font-size: 11.5px;
      font-weight: 700;
      color: #fca5a5;
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .cta-url-row {
      display: flex;
      flex-direction: column;
      gap: 3px;
    }
    .cta-url-badge {
      font-size: 11px;
      font-weight: 700;
      display: inline-flex;
      align-items: center;
      gap: 5px;
    }
    .cta-url-badge.badge-start {
      color: #60a5fa;
    }
    .cta-url-badge.badge-final {
      color: #f87171;
    }
    .cta-sublabel {
      font-size: 10.5px;
      font-weight: 400;
      color: var(--text-muted);
      margin-left: 4px;
    }
    .tag-redirect-pill {
      background: rgba(239, 68, 68, 0.2);
      color: #fca5a5;
      border: 1px solid rgba(239, 68, 68, 0.4);
      padding: 1px 5px;
      border-radius: 3px;
      font-size: 10px;
      font-weight: 600;
      margin-left: 6px;
    }
    .cta-url-content {
      display: flex;
      align-items: center;
      gap: 8px;
      background: #030712;
      border: 1px solid #1e293b;
      border-radius: 4px;
      padding: 6px 10px;
    }
    .cta-url-link {
      font-family: Consolas, monospace;
      font-size: 12px;
      color: #93c5fd;
      text-decoration: none;
      word-break: break-all;
      flex: 1;
      line-height: 1.4;
    }
    .cta-url-link:hover {
      text-decoration: underline;
      color: #bfdbfe;
    }
    .cta-url-link.final-link {
      color: #fb923c;
    }
    .cta-url-link.final-link:hover {
      color: #fdba74;
    }
    .btn-copy-mini {
      font-size: 11px;
      padding: 3px 8px;
      background: #22262f;
      color: #d1d5db;
      border: 1px solid #323742;
      border-radius: 3px;
      cursor: pointer;
      white-space: nowrap;
      transition: 0.15s;
    }
    .btn-copy-mini:hover {
      background: #2d323e;
      color: #fff;
    }
    .btn-action.highlight {
      background: #282d37;
      color: #d0d5dd;
      border-color: #3a414f;
      font-weight: 600;
    }
    .btn-action.highlight:hover {
      background: #323846;
      color: #ffffff;
    }

    /* Console Logs */
    .console-logs { background: #0e1014; border: 1px solid #282c34; border-radius: 8px; padding: 12px; font-family: Consolas, monospace; font-size: 12px; color: #a1a1aa; height: 160px; overflow-y: auto; white-space: pre-wrap; line-height: 1.5; }

    /* Bottom Actions */
    .bottom-actions { display: flex; gap: 12px; justify-content: flex-end; margin-top: 16px; }
    .btn-secondary { padding: 9px 16px; font-size: 13.5px; font-weight: 600; background: #22262f; color: #e5e7eb; border: 1px solid #323742; border-radius: 6px; cursor: pointer; display: inline-flex; align-items: center; gap: 8px; transition: 0.2s; text-decoration: none; }
    .btn-secondary:hover { background: #2d323e; color: #fff; }
    .btn-secondary.primary { background: #10b981; border-color: #10b981; color: #fff; }
    .btn-secondary.primary:hover { background: #059669; }

    /* Table Styles for History */
    .history-table { width: 100%; border-collapse: collapse; font-size: 13px; }
    .history-table th { background: #14161a; color: var(--text-muted); text-align: left; padding: 12px; font-weight: 600; border-bottom: 1px solid var(--card-border); }
    .history-table td { padding: 12px; border-bottom: 1px solid #242830; color: #d1d5db; vertical-align: middle; }
    .history-table tr:hover td { background: rgba(255, 255, 255, 0.02); }
    .badge-pill { padding: 3px 8px; border-radius: 9999px; font-size: 11px; font-weight: 700; display: inline-block; }
    .badge-pill.pass { background: rgba(16, 185, 129, 0.15); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.3); }
    .badge-pill.fail { background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.3); }

    /* Scenarios Card Styles (SyncETA Look & Feel) */
    .scenario-item { background: #14161a; border: 1px solid var(--card-border); border-radius: 8px; padding: 16px; margin-bottom: 12px; display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
    .scenario-info h3 { font-size: 15px; font-weight: 700; color: #f3f4f6; display: flex; align-items: center; gap: 8px; }
    .scenario-info p { font-size: 13px; color: var(--text-muted); margin: 6px 0 10px 0; }
    .rule-tags { display: flex; flex-wrap: wrap; gap: 6px; }
    .rule-tag { background: #22262f; color: #93c5fd; padding: 3px 8px; border-radius: 4px; font-size: 11.5px; border: 1px solid #323742; }
    .btn-apply-scn { padding: 8px 14px; font-size: 12.5px; font-weight: 600; background: var(--primary); color: #fff; border: none; border-radius: 6px; cursor: pointer; transition: 0.2s; white-space: nowrap; }
    .btn-apply-scn:hover { background: var(--primary-hover); }

    .form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 14px; }
    .field-label { font-size: 12.5px; font-weight: 600; color: #cbd5e1; margin-bottom: 6px; display: block; }
    .helper-text { font-size: 11.5px; color: var(--text-muted); margin-top: 4px; }
  
    /* Defect Image Preview Box */
    .defect-img-box {
      margin-top: 10px;
      padding: 10px 14px;
      background: rgba(30, 41, 59, 0.7);
      border: 1px solid rgba(148, 163, 184, 0.2);
      border-radius: 8px;
    }
    .img-box-header {
      font-size: 11px;
      font-weight: 700;
      color: #94a3b8;
      margin-bottom: 8px;
      text-transform: uppercase;
      letter-spacing: 0.5px;
    }
    .img-box-body {
      display: flex;
      gap: 14px;
      align-items: center;
    }
    .defect-thumb {
      max-height: 80px;
      max-width: 140px;
      object-fit: contain;
      border-radius: 6px;
      background: #0f172a;
      border: 1px solid #334155;
      padding: 2px;
      transition: transform 0.2s;
    }
    .defect-thumb:hover {
      transform: scale(1.05);
      border-color: #60a5fa;
    }
    .img-box-meta {
      flex: 1;
      min-width: 0;
    }
    .img-url-text {
      font-family: monospace;
      font-size: 11px;
      color: #cbd5e1;
      word-break: break-all;
      line-height: 1.4;
      margin-bottom: 6px;
    }
    .btn-thumb-view {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      font-size: 11px;
      color: #60a5fa;
      text-decoration: none;
      font-weight: 600;
      padding: 3px 8px;
      border-radius: 4px;
      background: rgba(96, 165, 250, 0.1);
      border: 1px solid rgba(96, 165, 250, 0.25);
    }
    .btn-thumb-view:hover {
      background: rgba(96, 165, 250, 0.2);
      color: #93c5fd;
    }

    /* ==================== Auth Gate, Profile & Admin Center ==================== */
    .auth-gate-overlay {
      position: fixed;
      inset: 0;
      z-index: 9999;
      background: radial-gradient(circle at 20% 20%, #13203d 0%, #090d16 65%);
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 24px;
      overflow-y: auto;
    }
    .auth-card {
      width: 100%;
      max-width: 470px;
      background: rgba(19, 28, 49, 0.96);
      border: 1px solid #263552;
      border-radius: 16px;
      padding: 32px 30px;
      box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.65);
    }
    .auth-card.wide { max-width: 620px; }
    .auth-brand {
      display: flex;
      align-items: center;
      gap: 14px;
      margin-bottom: 22px;
    }
    .auth-brand img {
      width: 46px;
      height: 46px;
      border-radius: 10px;
      box-shadow: 0 0 16px rgba(56, 189, 248, 0.35);
    }
    .auth-brand h1 { font-size: 21px; font-weight: 800; color: #f8fafc; letter-spacing: -0.3px; }
    .auth-brand p { font-size: 12.5px; color: #38bdf8; font-weight: 600; margin-top: 2px; }
    .auth-tabs {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 6px;
      background: #0b1120;
      padding: 5px;
      border-radius: 10px;
      border: 1px solid var(--card-border);
      margin-bottom: 20px;
    }
    .auth-tab-btn {
      padding: 10px;
      font-size: 13.5px;
      font-weight: 700;
      border: none;
      border-radius: 7px;
      background: transparent;
      color: var(--text-muted);
      cursor: pointer;
      transition: 0.2s;
    }
    .auth-tab-btn.active {
      background: var(--primary);
      color: #fff;
      box-shadow: 0 2px 8px var(--primary-glow);
    }
    .auth-msg {
      margin-top: 14px;
      padding: 11px 13px;
      border-radius: 8px;
      font-size: 13px;
      line-height: 1.5;
      display: none;
    }
    .auth-msg.error { display: block; background: rgba(239, 68, 68, 0.14); border: 1px solid rgba(239, 68, 68, 0.4); color: #fca5a5; }
    .auth-msg.success { display: block; background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.4); color: #6ee7b7; }
    .auth-msg.info { display: block; background: rgba(56, 189, 248, 0.12); border: 1px solid rgba(56, 189, 248, 0.35); color: #bae6fd; }

    .setup-step-box {
      background: #0b1120;
      border: 1px solid #1e293b;
      border-left: 3px solid #38bdf8;
      border-radius: 8px;
      padding: 12px 14px;
      margin-bottom: 12px;
      font-size: 12.5px;
      color: #cbd5e1;
      line-height: 1.55;
    }
    .setup-step-box strong { color: #f8fafc; }

    /* Sidebar User Profile Card */
    .sidebar-user-card {
      margin: 0 10px 10px 10px;
      padding: 12px;
      background: #0b1120;
      border: 1px solid #1e293b;
      border-radius: 10px;
      display: none;
      flex-direction: column;
      gap: 10px;
    }
    .user-meta-row { display: flex; align-items: center; gap: 10px; }
    .user-avatar {
      width: 34px;
      height: 34px;
      border-radius: 50%;
      background: linear-gradient(135deg, #2563eb, #38bdf8);
      color: #fff;
      font-weight: 800;
      font-size: 14px;
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
    }
    .user-info-text { min-width: 0; flex: 1; }
    .user-name-line { display: flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 700; color: #f1f5f9; }
    .user-email-line { font-size: 11px; color: #64748b; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 2px; }
    .role-chip { font-size: 10px; padding: 1px 6px; border-radius: 999px; font-weight: 700; white-space: nowrap; }
    .role-chip.super_admin { background: rgba(245, 158, 11, 0.2); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.4); }
    .role-chip.admin { background: rgba(56, 189, 248, 0.18); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.35); }
    .role-chip.member { background: rgba(148, 163, 184, 0.15); color: #cbd5e1; border: 1px solid rgba(148, 163, 184, 0.3); }
    .user-btn-row { display: flex; gap: 6px; }
    .btn-user-mini {
      flex: 1;
      padding: 6px 8px;
      font-size: 11.5px;
      font-weight: 600;
      background: #131c31;
      color: #cbd5e1;
      border: 1px solid #263552;
      border-radius: 6px;
      cursor: pointer;
      transition: 0.15s;
    }
    .btn-user-mini:hover { background: #1e293b; color: #fff; }
    .btn-user-mini.logout:hover { background: rgba(239, 68, 68, 0.2); border-color: rgba(239, 68, 68, 0.45); color: #fca5a5; }

    .nav-badge-count {
      margin-left: auto;
      background: #ef4444;
      color: #fff;
      font-size: 10.5px;
      font-weight: 800;
      padding: 1px 7px;
      border-radius: 999px;
      display: none;
    }

    /* Status Pills for Admin Table */
    .st-pill { padding: 3px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; display: inline-block; }
    .st-pill.active { background: rgba(16, 185, 129, 0.16); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.35); }
    .st-pill.pending { background: rgba(245, 158, 11, 0.18); color: #fbbf24; border: 1px solid rgba(245, 158, 11, 0.4); }
    .st-pill.blocked, .st-pill.rejected { background: rgba(239, 68, 68, 0.16); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.35); }

    /* Modal */
    .modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 9500;
      background: rgba(3, 7, 18, 0.78);
      display: none;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }
    .modal-box {
      width: 100%;
      max-width: 500px;
      background: var(--card-bg);
      border: 1px solid #263552;
      border-radius: 14px;
      padding: 24px;
      box-shadow: 0 20px 45px rgba(0,0,0,0.6);
      max-height: 90vh;
      overflow-y: auto;
    }

    /* ==================== Modern SaaS Redesign: Light Mode, Compact Bar, Accordion, Toast & Drawer ==================== */
    body.light-theme {
      --bg: #f1f5f9;
      --sidebar-bg: #ffffff;
      --card-bg: #ffffff;
      --card-border: #e2e8f0;
      --text: #0f172a;
      --text-muted: #64748b;
      --accent: #0284c7;
    }
    body.light-theme .sidebar-brand h2,
    body.light-theme .page-title h1,
    body.light-theme .defect-title,
    body.light-theme .scenario-info h3,
    body.light-theme .user-name-line { color: #0f172a; }
    body.light-theme .menu-item:hover { color: #0f172a; background: #f1f5f9; }
    body.light-theme .menu-item.active { background: rgba(37, 99, 235, 0.1); color: #2563eb; border-color: rgba(37, 99, 235, 0.25); }
    body.light-theme .card { box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05); }
    body.light-theme .card-header,
    body.light-theme .field-label { color: #334155; }
    body.light-theme textarea,
    body.light-theme input[type="text"],
    body.light-theme input[type="password"],
    body.light-theme input[type="email"],
    body.light-theme select { background: #f8fafc; color: #0f172a; border-color: #cbd5e1; }
    body.light-theme .dropzone { background: #f8fafc; border-color: #cbd5e1; color: #475569; }
    body.light-theme .stat-card,
    body.light-theme .defect-item,
    body.light-theme .scenario-item,
    body.light-theme .sidebar-user-card,
    body.light-theme .status-badge,
    body.light-theme .compact-options-bar { background: #f8fafc; border-color: #e2e8f0; color: #1e293b; }
    body.light-theme .defect-location-box,
    body.light-theme .defect-cta-box,
    body.light-theme .defect-img-box,
    body.light-theme .cta-url-content { background: #f1f5f9; border-color: #cbd5e1; }
    body.light-theme .loc-chip-val,
    body.light-theme .history-table td { color: #1e293b; border-color: #e2e8f0; }
    body.light-theme .history-table th { background: #f1f5f9; color: #475569; border-color: #cbd5e1; }
    body.light-theme .btn-action,
    body.light-theme .btn-secondary,
    body.light-theme .btn-copy-mini,
    body.light-theme .btn-user-mini { background: #ffffff; color: #334155; border-color: #cbd5e1; }
    body.light-theme .btn-action:hover,
    body.light-theme .btn-secondary:hover { background: #f1f5f9; color: #0f172a; }
    body.light-theme .btn-action.highlight { background: #2563eb; color: #fff; border-color: #1d4ed8; }
    body.light-theme .tools-dropdown-menu,
    body.light-theme .slide-drawer { background: #ffffff; border-color: #cbd5e1; box-shadow: 0 12px 32px rgba(15, 23, 42, 0.15); }

    /* Top Tools Dropdown */
    .tools-dropdown-wrap { position: relative; display: inline-block; }
    .tools-dropdown-menu {
      position: absolute;
      right: 0;
      top: calc(100% + 6px);
      min-width: 215px;
      background: #0f172a;
      border: 1px solid #263552;
      border-radius: 10px;
      padding: 6px;
      box-shadow: 0 16px 36px rgba(0, 0, 0, 0.55);
      z-index: 1200;
      display: none;
      flex-direction: column;
      gap: 4px;
    }
    .tools-dropdown-menu.open { display: flex; }
    .tools-menu-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      width: 100%;
      padding: 9px 12px;
      font-size: 12.5px;
      font-weight: 600;
      color: var(--text);
      background: transparent;
      border: none;
      border-radius: 7px;
      cursor: pointer;
      text-align: left;
      transition: 0.15s;
    }
    .tools-menu-item:hover { background: rgba(56, 189, 248, 0.12); }

    /* Compact Single-Row Option Bar */
    .compact-options-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px 16px;
      background: #14161a;
      border: 1px solid var(--card-border);
      border-radius: 10px;
      padding: 10px 14px;
      margin-bottom: 14px;
    }
    .compact-opt-group {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    .compact-opt-label {
      font-size: 11.5px;
      font-weight: 700;
      color: var(--text-muted);
      display: inline-flex;
      align-items: center;
      gap: 5px;
      white-space: nowrap;
    }
    .compact-pill-group {
      display: inline-flex;
      background: #1c1f26;
      padding: 3px;
      border-radius: 8px;
      border: 1px solid #2a2e37;
      gap: 3px;
    }
    body.light-theme .compact-pill-group { background: #e2e8f0; }
    .compact-pill-group .btn-toggle {
      padding: 5px 10px;
      font-size: 12px;
      border-radius: 6px;
      background: transparent;
      white-space: nowrap;
    }
    .compact-pill-group .btn-toggle.active {
      background: #2c313b;
      color: #e2e6ed;
      border-color: #3f4654;
      box-shadow: none;
    }

    /* Clickable Stat Filter Cards */
    .stat-card {
      cursor: pointer;
      transition: transform 0.15s, border-color 0.15s, box-shadow 0.15s;
      position: relative;
      user-select: none;
    }
    .stat-card:hover { transform: translateY(-1px); border-color: #3f4654; }
    .stat-card.active-filter {
      border-width: 1px;
      border-color: #7d899b !important;
      background: #232730;
    }

    /* Defect Filter & Bulk Toolbar */
    .defect-filter-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 10px;
      padding: 10px 12px;
      background: #181b20;
      border: 1px solid var(--card-border);
      border-radius: 8px;
    }
    body.light-theme .defect-filter-bar { background: #f8fafc; }
    .filter-chip-btn {
      padding: 5px 10px;
      font-size: 12px;
      font-weight: 600;
      border-radius: 999px;
      border: 1px solid var(--card-border);
      background: var(--card-bg);
      color: var(--text-muted);
      cursor: pointer;
      transition: 0.15s;
    }
    .filter-chip-btn.active {
      background: #2c313b;
      color: #e2e6ed;
      border-color: #464e5e;
    }
    body.light-theme .filter-chip-btn.active {
      background: #2563eb;
      color: #ffffff;
    }

    /* Accordion Defect Item */
    .defect-item { padding: 11px 14px; gap: 0; transition: border-color 0.15s; }
    .defect-summary-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      cursor: pointer;
      flex-wrap: wrap;
    }
    .defect-summary-left {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
      flex: 1;
      flex-wrap: wrap;
    }
    .defect-summary-right {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-shrink: 0;
    }
    .defect-detail-drawer {
      display: none;
      margin-top: 10px;
      padding-top: 10px;
      border-top: 1px dashed var(--card-border);
      flex-direction: column;
      gap: 8px;
    }
    .defect-item.expanded .defect-detail-drawer { display: flex; }
    .defect-chevron {
      font-size: 12px;
      color: var(--text-muted);
      transition: transform 0.2s;
      padding: 2px 4px;
    }
    .defect-item.expanded .defect-chevron { transform: rotate(180deg); }

    /* Slide-over Jira Drawer */
    .slide-drawer-backdrop {
      position: fixed;
      inset: 0;
      background: rgba(3, 7, 18, 0.55);
      z-index: 9400;
      display: none;
      justify-content: flex-end;
    }
    .slide-drawer-backdrop.open { display: flex; }
    .slide-drawer {
      width: 100%;
      max-width: 520px;
      height: 100vh;
      background: var(--sidebar-bg);
      border-left: 1px solid var(--card-border);
      padding: 24px;
      overflow-y: auto;
      box-shadow: -12px 0 35px rgba(0, 0, 0, 0.5);
      display: flex;
      flex-direction: column;
      gap: 14px;
      animation: slideInRight 0.2s ease-out;
    }
    @keyframes slideInRight {
      from { transform: translateX(100%); }
      to { transform: translateX(0); }
    }

    /* Top User Profile Chip & Dropdown + Sidebar Bottom File/Help Bar */
    .top-user-wrap { position: relative; display: none; }
    .top-user-pill {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      background: #1b1e24;
      border: 1px solid #2c303a;
      border-radius: 999px;
      padding: 4px 12px 4px 5px;
      cursor: pointer;
      transition: 0.15s;
      user-select: none;
    }
    .top-user-pill:hover { border-color: var(--accent); background: #22262f; }
    body.light-theme .top-user-pill { background: #ffffff; border-color: #cbd5e1; }
    body.light-theme .top-user-pill:hover { background: #f8fafc; border-color: #0284c7; }
    .top-user-pill .user-avatar {
      width: 26px;
      height: 26px;
      font-size: 12px;
    }
    .top-user-dropdown {
      position: absolute;
      right: 0;
      top: calc(100% + 8px);
      min-width: 235px;
      background: #181a20;
      border: 1px solid #2c303a;
      border-radius: 12px;
      padding: 12px;
      box-shadow: 0 16px 38px rgba(0, 0, 0, 0.65);
      z-index: 1300;
      display: none;
      flex-direction: column;
      gap: 10px;
    }
    .top-user-dropdown.open { display: flex; }
    body.light-theme .top-user-dropdown {
      background: #ffffff;
      border-color: #cbd5e1;
      box-shadow: 0 12px 32px rgba(15, 23, 42, 0.15);
    }

    .sidebar-bottom-bar {
      margin: 0 10px 8px 10px;
      padding: 8px;
      background: #121418;
      border: 1px solid var(--card-border);
      border-radius: 10px;
      display: flex;
      flex-direction: column;
      gap: 6px;
      position: relative;
    }
    body.light-theme .sidebar-bottom-bar { background: #f8fafc; border-color: #e2e8f0; }
    .sidebar-file-help-row {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 6px;
    }
    .btn-sb-bottom {
      padding: 7px 10px;
      font-size: 12px;
      font-weight: 700;
      background: var(--card-bg);
      color: var(--text-muted);
      border: 1px solid var(--card-border);
      border-radius: 7px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      transition: 0.15s;
    }
    .btn-sb-bottom:hover { color: var(--text); border-color: var(--accent); background: rgba(56, 189, 248, 0.08); }
    .sb-up-menu {
      position: absolute;
      left: 0;
      right: 0;
      bottom: calc(100% + 6px);
      background: #181a20;
      border: 1px solid #2c303a;
      border-radius: 10px;
      padding: 6px;
      box-shadow: 0 -10px 30px rgba(0, 0, 0, 0.65);
      z-index: 1300;
      display: none;
      flex-direction: column;
      gap: 3px;
    }
    .sb-up-menu.open { display: flex; }
    body.light-theme .sb-up-menu { background: #ffffff; border-color: #cbd5e1; box-shadow: 0 -8px 25px rgba(15, 23, 42, 0.12); }

    /* Toast Notifications */
    .toast-container {
      position: fixed;
      right: 24px;
      bottom: 24px;
      z-index: 99999;
      display: flex;
      flex-direction: column;
      gap: 8px;
      pointer-events: none;
    }
    .toast-item {
      pointer-events: auto;
      min-width: 260px;
      max-width: 420px;
      background: #0f172a;
      color: #f8fafc;
      border: 1px solid #334155;
      border-left: 4px solid #38bdf8;
      border-radius: 10px;
      padding: 12px 16px;
      font-size: 13px;
      font-weight: 600;
      box-shadow: 0 12px 28px rgba(0, 0, 0, 0.45);
      display: flex;
      align-items: center;
      gap: 10px;
      animation: toastSlideUp 0.2s ease-out;
    }
    .toast-item.success { border-left-color: #10b981; }
    .toast-item.warning { border-left-color: #f59e0b; }
    .toast-item.error { border-left-color: #ef4444; }
    @keyframes toastSlideUp {
      from { opacity: 0; transform: translateY(12px); }
      to { opacity: 1; transform: translateY(0); }
    }
  </style>
</head>
<body>
  <!-- 0. Full-Screen Authentication Gate Overlay -->
  <div class="auth-gate-overlay" id="authGateOverlay">
    <!-- (A) First-Time Cloud Setup Wizard (Shown ONLY if Supabase URL/Key is not configured yet) -->
    <div class="auth-card wide" id="gateSetupView" style="display:none;">
      <div class="auth-brand">
        <img src="/static/ssq_icon.png?v=2" onerror="this.onerror=null;this.src='/ssq_icon.png';" alt="SSQ">
        <div>
          <h1>SSQ Studio 클라우드 최초 연결</h1>
          <p>무료 Supabase 인증 서버를 1회 연결하면 모든 팀원 계정 관리가 시작됩니다.</p>
        </div>
      </div>

      <div class="setup-step-box">
        <strong>1단계.</strong> <a href="https://supabase.com/dashboard" target="_blank" style="color:#38bdf8;">supabase.com</a> 에서 무료 프로젝트 생성 후, 좌측 메뉴 <strong>Authentication → Providers → Email</strong> 에서 <code>Confirm email</code> 스위치를 <strong>OFF</strong>로 꺼주세요. <span style="color:#94a3b8;">(개인 이메일도 인증 메일 대기 없이 즉시 가입 신청 가능)</span>
      </div>
      <div class="setup-step-box">
        <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
          <span><strong>2단계.</strong> 좌측 메뉴 <strong>SQL Editor → New Query</strong> 클릭 후 오른쪽 버튼으로 복사한 SQL을 붙여넣고 <strong>[Run]</strong>을 실행하세요.</span>
          <button type="button" class="btn-action highlight" onclick="copySchemaSql()"><i class="fa-solid fa-copy"></i> SQL 스키마 원클릭 복사</button>
        </div>
      </div>
      <div class="setup-step-box">
        <strong>3단계.</strong> 좌측 하단 <strong>Project Settings(⚙️) → Data API / API Keys</strong> 에 있는 아래 두 값을 붙여넣고 저장하세요.
      </div>

      <div class="input-group" style="margin-top:14px;">
        <label class="field-label">Supabase Project URL</label>
        <input type="text" id="setupSbUrl" placeholder="예: https://abcdefghijklm.supabase.co">
      </div>
      <div class="input-group">
        <label class="field-label">Supabase Anon (Publishable) Key</label>
        <input type="password" id="setupSbKey" placeholder="eyJhbGciOiJIUzI1NiIs... 또는 sb_publishable_...">
        <div class="helper-text">주의: secret(service_role) 키가 아닌 공개용 <strong>anon / publishable</strong> 키를 입력해 주세요.</div>
      </div>

      <button class="btn-run" id="btnSaveSupabase" onclick="saveSupabaseSetup()">
        <i class="fa-solid fa-plug-circle-check"></i> 연결 테스트 및 설정 완료
      </button>
      <div class="auth-msg" id="setupAuthMsg"></div>
    </div>

    <!-- (B) Login & Sign-Up Card -->
    <div class="auth-card" id="gateAuthView" style="display:none;">
      <div class="auth-brand">
        <img src="/static/ssq_icon.png?v=2" onerror="this.onerror=null;this.src='/ssq_icon.png';" alt="SSQ">
        <div>
          <h1>Samsung QA Studio</h1>
          <p>승인된 QA 계정으로 로그인해 주세요</p>
        </div>
      </div>

      <div class="auth-tabs">
        <button type="button" class="auth-tab-btn active" id="tabBtnLogin" onclick="switchAuthMode('login')">로그인</button>
        <button type="button" class="auth-tab-btn" id="tabBtnSignup" onclick="switchAuthMode('signup')">계정 신청 (회원가입)</button>
      </div>

      <!-- Login Form -->
      <div id="formLoginWrap">
        <div class="input-group">
          <label class="field-label">이메일 주소</label>
          <input type="email" id="loginEmail" placeholder="name@example.com (회사/개인 이메일 모두 가능)" onkeydown="if(event.key==='Enter') submitLogin();">
        </div>
        <div class="input-group">
          <label class="field-label">비밀번호</label>
          <input type="password" id="loginPassword" placeholder="비밀번호 입력" onkeydown="if(event.key==='Enter') submitLogin();">
        </div>
        <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:18px; font-size:12.5px; color:#cbd5e1;">
          <label style="display:flex; align-items:center; gap:7px; cursor:pointer;">
            <input type="checkbox" id="loginRemember" checked style="accent-color:var(--primary); width:15px; height:15px;">
            <span>이 PC에서 자동 로그인 유지</span>
          </label>
          <a href="#" onclick="promptPasswordReset(); return false;" style="color:#60a5fa; text-decoration:none;">비밀번호 찾기</a>
        </div>
        <button class="btn-run" id="btnLoginSubmit" onclick="submitLogin()">
          <i class="fa-solid fa-right-to-bracket"></i> 로그인
        </button>
      </div>

      <!-- Sign-Up Form -->
      <div id="formSignupWrap" style="display:none;">
        <div class="form-row" style="margin-bottom:12px;">
          <div>
            <label class="field-label">이름 (실명) *</label>
            <input type="text" id="signupName" placeholder="예: 홍길동">
          </div>
          <div>
            <label class="field-label">소속 / 파트 (선택)</label>
            <input type="text" id="signupDept" placeholder="예: 글로벌 QA팀">
          </div>
        </div>
        <div class="input-group" style="margin-bottom:12px;">
          <label class="field-label">이메일 주소 * <span style="font-weight:400; color:#94a3b8; font-size:11.5px;">(개인 이메일 사용 가능)</span></label>
          <input type="email" id="signupEmail" placeholder="example@gmail.com / naver.com / 사내메일">
        </div>
        <div class="form-row" style="margin-bottom:12px;">
          <div>
            <label class="field-label">비밀번호 * (6자 이상)</label>
            <input type="password" id="signupPw" placeholder="6자 이상 입력">
          </div>
          <div>
            <label class="field-label">비밀번호 확인 *</label>
            <input type="password" id="signupPwConfirm" placeholder="비밀번호 재입력" onkeydown="if(event.key==='Enter') submitSignup();">
          </div>
        </div>
        <div class="input-group" style="margin-bottom:16px;">
          <label class="field-label">팀 초대 코드 (선택사항)</label>
          <input type="text" id="signupInviteCode" placeholder="관리자에게 전달받은 코드가 있을 때만 입력">
          <div class="helper-text">일반 신청 시 관리자가 [승인] 버튼을 눌러주면 즉시 활성화됩니다. *(최초 1호 가입자는 최고 관리자로 자동 등록됩니다)*</div>
        </div>
        <button class="btn-run" id="btnSignupSubmit" onclick="submitSignup()">
          <i class="fa-solid fa-user-plus"></i> 계정 승인 신청하기
        </button>
      </div>

      <div class="auth-msg" id="authFeedbackMsg"></div>
    </div>

    <!-- (C) Pending / Blocked Account Status View -->
    <div class="auth-card" id="gateStatusView" style="display:none; text-align:center;">
      <div id="gateStatusIcon" style="font-size:44px; margin-bottom:14px;">⏳</div>
      <h2 id="gateStatusTitle" style="font-size:20px; font-weight:800; color:#f8fafc; margin-bottom:8px;">관리자 승인 대기 중입니다</h2>
      <p id="gateStatusDesc" style="font-size:13.5px; color:#94a3b8; line-height:1.6; margin-bottom:18px;">
        가입 신청이 정상 접수되었습니다.<br>관리자가 계정을 승인하면 즉시 모든 QA 기능을 사용하실 수 있습니다.
      </p>
      <div id="gateStatusUserBox" style="background:#0b1120; border:1px solid #1e293b; border-radius:8px; padding:12px; font-size:12.5px; color:#cbd5e1; margin-bottom:18px;"></div>
      <div style="display:flex; gap:10px;">
        <button class="btn-run" style="flex:1; padding:12px;" onclick="checkAuthSession(true)">
          <i class="fa-solid fa-rotate"></i> 승인 상태 다시 확인
        </button>
        <button class="btn-secondary" style="padding:12px 16px;" onclick="doLogout()">
          <i class="fa-solid fa-right-from-bracket"></i> 로그아웃
        </button>
      </div>
    </div>
  </div>

  <!-- 0.5. Original 2-Deck Top Command Hub (Window Title Strip + Full-Width Command Bar) -->
  <div class="ssq-top-titlebar">
    <div class="tb-no-drag" style="gap:9px;">
      <div class="wb-brand-badge" onclick="switchTab('tabDashboard')">
        <img src="/static/ssq_icon.png?v=2" onerror="this.onerror=null;this.src='/ssq_icon.png';" alt="SSQ" style="width:19px; height:19px; border-radius:5px;">
        <span style="font-size:12.5px; font-weight:900; letter-spacing:0.3px; color:var(--text);">S.COM QA WORKBENCH</span>
        <span class="wb-ruleset-tag">RULESET v3.3</span>
      </div>
      <div style="width:1px; height:15px; background:var(--card-border);"></div>
      <button type="button" class="tb-icon-btn" id="btnNavBack" onclick="navGoBack()" title="이전 화면으로 (뒤로)" style="opacity:0.35; cursor:default;"><i class="fa-solid fa-arrow-left"></i></button>
      <button type="button" class="tb-icon-btn" id="btnNavForward" onclick="navGoForward()" title="다음 화면으로 (앞으로)" style="opacity:0.35; cursor:default;"><i class="fa-solid fa-arrow-right"></i></button>
      <div style="display:flex; align-items:center; gap:6px; margin-left:2px;">
        <span id="globalBreadcrumbTitle" style="font-size:12px; font-weight:700; color:var(--text-muted);">브리핑 홈</span>
        <button type="button" class="tb-icon-btn" onclick="location.reload()" title="새로고침 (Ctrl+R)">
          <i class="fa-solid fa-rotate-right"></i>
        </button>
      </div>
    </div>

    <div class="tb-no-drag" style="gap:7px;">
      <!-- Live Engine Status -->
      <div class="tb-pill" onclick="openDiagnosticsModal()" title="엔진 상태 및 시스템 진단">
        <div class="status-dot" id="statusDot"></div>
        <span id="statusText" style="color:var(--text-muted); font-weight:600;">대기 중</span>
      </div>

      <!-- False-Positive Shield Pill -->
      <button type="button" class="tb-pill" onclick="openIgnoreModal()" title="등록된 오탐 제외 규칙 관리">
        <i class="fa-solid fa-shield-halved" style="color:#60a5fa;"></i>
        <span>오탐 제외</span>
        <span id="topIgnoreCountBadge" style="background:#232936; color:#93c5fd; padding:0 5px; border-radius:999px; font-size:10.5px; font-weight:800;">0</span>
      </button>

      <!-- System Diagnostics & Storage Shortcuts -->
      <button type="button" class="tb-icon-btn" onclick="openDiagnosticsModal()" title="프로젝트 진단·설정"><i class="fa-solid fa-sliders"></i></button>
      <button type="button" class="tb-icon-btn" onclick="openStorageModal()" title="휴지통 및 캐시 정리"><i class="fa-regular fa-trash-can"></i></button>

      <!-- Theme Switch Pill -->
      <button type="button" class="tb-pill" id="btnThemeToggle" onclick="toggleAppTheme()" title="라이트 / 다크 테마 전환">
        <i class="fa-solid fa-moon" id="themeToggleIcon" style="color:#9ca3af;"></i>
        <span id="themeToggleText">다크</span>
      </button>

      <!-- Hidden legacy anchor -->
      <div id="toolsDropdownMenu" style="display:none;"></div>

      <!-- Top-Right User Profile Pill -->
      <div class="top-user-wrap tb-no-drag" id="sidebarUserCard">
        <div class="tb-pill" style="padding:2px 9px 2px 4px; border-radius:999px;" onclick="toggleTopUserDropdown(event)" title="내 계정 설정 및 로그아웃">
          <div class="user-avatar" id="sbUserAvatar" style="width:22px; height:22px; font-size:11px;">U</div>
          <span id="sbUserName" style="font-size:12px; font-weight:700; color:var(--text);">사용자</span>
          <span class="role-chip member" id="sbUserRole" style="display:none;">QA</span>
          <i class="fa-solid fa-chevron-down" style="font-size:9px; color:var(--text-muted);"></i>
        </div>
        <div class="top-user-dropdown" id="topUserDropdownMenu">
          <div style="padding:4px 6px 8px 6px; border-bottom:1px solid var(--card-border);">
            <div style="font-size:12.5px; font-weight:800; color:var(--text);">로그인 계정</div>
            <div class="user-email-line" id="sbUserEmail" style="font-size:11px; color:var(--text-muted); margin-top:2px;">-</div>
          </div>
          <div style="display:flex; flex-direction:column; gap:3px;">
            <button type="button" class="tools-menu-item" onclick="closeTopUserDropdown(); openProfileModal();">
              <span><i class="fa-solid fa-user-gear" style="color:#8b94a5; width:18px;"></i> 내 계정 & Jira 금고 설정</span>
            </button>
            <button type="button" class="tools-menu-item" onclick="closeTopUserDropdown(); switchTab('tabScenarios'); loadScenariosData();">
              <span><i class="fa-solid fa-book-open-check" style="color:#8b94a5; width:18px;"></i> 7대 페이지 룰셋 가이드</span>
            </button>
            <button type="button" class="tools-menu-item" onclick="closeTopUserDropdown(); openAppDataFolder();">
              <span><i class="fa-solid fa-folder-open" style="color:#8b94a5; width:18px;"></i> 데이터 및 로그 폴더 열기</span>
            </button>
            <button type="button" class="tools-menu-item" style="color:#e5534b;" onclick="closeTopUserDropdown(); doLogout();">
              <span><i class="fa-solid fa-power-off" style="color:#e5534b; width:18px;"></i> 로그아웃</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>

  <!-- 1. Top Horizontal Command Bar (Replaces SyncETA Left Vertical Sidebar Completely) -->
  <div class="wb-command-bar sidebar">
    <ul class="sidebar-menu wb-nav-pills">
      <li class="menu-item active" id="menuDashboard" onclick="switchTab('tabDashboard'); loadProjectDashboard();">
        <i class="fa-solid fa-compass"></i>
        <span>브리핑 홈</span>
      </li>
      <li class="menu-item" id="menuQA" onclick="switchTab('tabQA'); loadWorkspaceBootstrap(true);">
        <i class="fa-solid fa-flask-vial"></i>
        <span>테스트 워크벤치</span>
      </li>
      <li class="menu-item" id="menuKanban" onclick="switchTab('tabKanban'); loadWorkspaceBootstrap(true);">
        <i class="fa-solid fa-crosshairs"></i>
        <span>이슈 인스펙터</span>
        <span id="navKanbanBadge" style="display:none; background:rgba(239,68,68,0.2); color:#fca5a5; border:1px solid rgba(239,68,68,0.35); padding:0px 6px; border-radius:999px; font-size:10.5px; font-weight:800;">0</span>
      </li>
      <li class="menu-item" id="menuCollections" onclick="switchTab('tabCollections'); loadWorkspaceBootstrap(true);">
        <i class="fa-solid fa-boxes-stacked"></i>
        <span>배치 스위트</span>
      </li>
      <li class="menu-item" id="menuHistory" onclick="switchTab('tabHistory'); loadHistoryData();">
        <i class="fa-solid fa-wave-square"></i>
        <span>실행 타임라인</span>
      </li>
      <li class="menu-item" id="menuScheduler" onclick="openSchedulerSection()">
        <i class="fa-regular fa-calendar-check"></i>
        <span>정기 자동화</span>
      </li>
      <li class="menu-item" id="menuJira" onclick="switchTab('tabJira')">
        <i class="fa-solid fa-ticket-simple"></i>
        <span>Jira 연동</span>
      </li>
      <li class="menu-item" id="menuAdmin" style="display:none;" onclick="switchTab('tabAdmin'); loadAdminCenter();">
        <i class="fa-solid fa-user-shield"></i>
        <span>멤버 승인</span>
        <span class="nav-badge-count" id="navPendingBadge">0</span>
      </li>
      <!-- Hidden compatibility menu items -->
      <li id="menuTeam" style="display:none;"></li>
      <li id="menuScenarios" style="display:none;"></li>
    </ul>

    <!-- Instant URL Launcher Bar (Unique S.com Workbench Signature) -->
    <div class="wb-quick-url-launcher">
      <button type="button" class="tb-icon-btn" id="btnToggleFolderPane" onclick="switchTab('tabQA'); toggleSsqFolderPane()" title="좌측 폴더 드로어 열기/접기">
        <i class="fa-solid fa-folder-tree"></i>
      </button>
      <div class="wb-url-omnibox">
        <i class="fa-solid fa-bolt" style="color:#60a5fa; font-size:11px;"></i>
        <input type="text" id="cmdQuickUrlInput" placeholder="삼성닷컴 URL 붙여넣고 Enter (즉시 검증 실행)..." onkeydown="if(event.key==='Enter'){event.preventDefault(); runQuickUrlFromCommandBar();}">
        <button type="button" class="wb-omni-run-btn" style="background:rgba(56,189,248,0.16); border:1px solid rgba(56,189,248,0.45); color:#38bdf8;" onclick="runQuickUrlFromCommandBar(true)" title="장바구니 담기 및 카트 가격 비교만 초고속 단독 실행"><i class="fa-solid fa-cart-shopping"></i> 카트만</button>
        <button type="button" class="wb-omni-run-btn" onclick="runQuickUrlFromCommandBar()">즉시 검증</button>
      </div>
    </div>
  </div>

  <!-- 2. Main Content Wrapper -->
  <div class="main-wrapper">
    <div class="main-inner-scroll">
      <!-- Global Real-time Team Notice Banner -->
      <div id="globalTeamNoticeBar" style="display:none; background:linear-gradient(90deg, rgba(37,99,235,0.22), rgba(56,189,248,0.12)); border:1px solid rgba(56,189,248,0.4); border-radius:10px; padding:10px 16px; margin-bottom:14px; align-items:center; justify-content:space-between; gap:10px;">
        <div style="font-size:12.5px; color:#f1f5f9; display:flex; align-items:center; gap:9px;">
          <span style="background:#2563eb; color:#fff; font-size:10.5px; font-weight:800; padding:2px 8px; border-radius:999px;">📢 팀 공지</span>
          <span id="globalTeamNoticeText" style="font-weight:600;"></span>
        </div>
        <span id="globalTeamNoticeMeta" style="font-size:11px; color:#94a3b8; white-space:nowrap;"></span>
      </div>

      <!-- TAB 0: Project Dashboard (6 KPIs, Grass Grid, 3 SVG Charts, Expandable Scenario Table, Priority Bugs) -->
      <div class="tab-content active" id="tabDashboard">
        <div class="card" style="padding:12px 18px; margin-bottom:14px; display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap;">
          <div style="display:flex; align-items:center; gap:10px;">
            <div style="width:32px; height:32px; border-radius:7px; background:#222731; border:1px solid #2e3543; display:flex; align-items:center; justify-content:center; color:#9ca3af;">
              <i class="fa-solid fa-table-cells-large"></i>
            </div>
            <div>
              <div style="font-size:14.5px; font-weight:800; color:var(--text);">품질 브리핑 오버뷰</div>
              <div style="font-size:11.5px; color:var(--text-muted);">삼성닷컴 7대 페이지 타입 검증 현황 · 품질 펄스 · 우선 조치 이슈</div>
            </div>
          </div>
          <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
            <select onchange="setDashFilter(null, this.value)" style="background:#14181f; border:1px solid var(--card-border); color:var(--text); border-radius:6px; padding:5px 10px; font-size:12px;">
              <option value="all">실행 타입: 전체</option>
              <option value="수동">실행 타입: 수동</option>
              <option value="스케줄">실행 타입: 스케줄</option>
              <option value="컬렉션">실행 타입: 컬렉션</option>
            </select>
            <select onchange="setDashFilter(this.value, null)" style="background:#14181f; border:1px solid var(--card-border); color:var(--text); border-radius:6px; padding:5px 10px; font-size:12px;">
              <option value="7">기간: 최근 7일</option>
              <option value="30" selected>기간: 최근 30일</option>
              <option value="90">기간: 최근 90일</option>
              <option value="0">기간: 전체 기록</option>
            </select>
            <button type="button" class="ws-btn" onclick="loadProjectDashboard()"><i class="fa-solid fa-rotate-right"></i></button>
            <button type="button" class="ws-btn primary-blue" onclick="downloadExcelReport()"><i class="fa-regular fa-file-lines"></i> 레포트 생성</button>
          </div>
        </div>

        <!-- 6 KPI Cards -->
        <div class="dash-kpi-grid">
          <div class="dash-kpi-card">
            <div class="dash-kpi-label"><span>테스트 횟수</span><i class="fa-solid fa-flask" style="opacity:0.5;"></i></div>
            <div class="dash-kpi-val" id="dKpiTotal">0</div>
            <div class="dash-kpi-sub">누적 검증 실행</div>
          </div>
          <div class="dash-kpi-card">
            <div class="dash-kpi-label"><span>성공한 테스트</span><span style="color:#3fb950;">●</span></div>
            <div class="dash-kpi-val" id="dKpiPass">0</div>
            <div class="dash-kpi-sub" id="dKpiPassSub">성공률 0%</div>
          </div>
          <div class="dash-kpi-card">
            <div class="dash-kpi-label"><span>실패한 테스트</span><span style="color:#e5534b;">●</span></div>
            <div class="dash-kpi-val" id="dKpiFail">0</div>
            <div class="dash-kpi-sub" id="dKpiFailSub">실패율 0%</div>
          </div>
          <div class="dash-kpi-card" style="cursor:pointer;" onclick="openSchedulerSection()">
            <div class="dash-kpi-label"><span>활성 스케줄</span><i class="fa-regular fa-clock" style="opacity:0.5;"></i></div>
            <div class="dash-kpi-val" id="dKpiSched">0</div>
            <div class="dash-kpi-sub">자동 정기 실행</div>
          </div>
          <div class="dash-kpi-card" style="cursor:pointer;" onclick="switchTab('tabQA')">
            <div class="dash-kpi-label"><span>활성 시나리오</span><i class="fa-solid fa-terminal" style="opacity:0.5;"></i></div>
            <div class="dash-kpi-val" id="dKpiScn">0</div>
            <div class="dash-kpi-sub">폴더별 관리 중</div>
          </div>
          <div class="dash-kpi-card" style="cursor:pointer;" onclick="switchTab('tabKanban')">
            <div class="dash-kpi-label"><span>추적 중인 이슈</span><i class="fa-solid fa-crosshairs" style="opacity:0.5;"></i></div>
            <div class="dash-kpi-val" id="dKpiBugs">0</div>
            <div class="dash-kpi-sub" id="dKpiBugsSub">해결됨 0 · 제외 0</div>
          </div>
        </div>

        <!-- Project-Wide Quality Pulse Timeline Strip -->
        <div class="exec-dist-box">
          <div class="exec-dist-header">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <span style="font-weight:800; color:var(--text);"><i class="fa-solid fa-wave-square" style="color:#60a5fa; margin-right:6px;"></i>품질 펄스 타임라인</span>
              <span class="exec-stat-pill" id="dashGrassTotalPill">총 0 건</span>
              <span class="exec-stat-pill"><span style="color:#3fb950;">●</span> 성공 <strong id="dashGrassPassCnt">0</strong></span>
              <span class="exec-stat-pill"><span style="color:#e5534b;">●</span> 실패 <strong id="dashGrassFailCnt">0</strong></span>
              <span class="exec-stat-pill"><strong id="dashGrassRateTxt">0%</strong></span>
            </div>
            <div style="display:flex; align-items:center; gap:10px;">
              <div style="display:flex; align-items:center; gap:8px; font-size:11px; color:var(--text-muted);">
                <span><span style="display:inline-block; width:9px; height:9px; border-radius:2px; background:#3b7a5e; vertical-align:middle; margin-right:3px;"></span>성공</span>
                <span><span style="display:inline-block; width:9px; height:9px; border-radius:2px; background:#a85858; vertical-align:middle; margin-right:3px;"></span>실패</span>
                <span><span style="display:inline-block; width:9px; height:9px; border-radius:2px; background:#5a606d; vertical-align:middle; margin-right:3px;"></span>사용자 중단</span>
              </div>
              <div class="ws-seg-group">
                <button type="button" class="ws-seg-btn active" id="dashGrassBtnRun" onclick="setGrassMode('dash', 'run')">실행별</button>
                <button type="button" class="ws-seg-btn" id="dashGrassBtnDay" onclick="setGrassMode('dash', 'daily')">일별</button>
              </div>
            </div>
          </div>
          <div class="exec-grass-wrap">
            <div class="exec-grass-grid" id="dashExecGrassGrid"></div>
          </div>
        </div>

        <!-- 3 Visual Charts Row -->
        <div class="dash-charts-row">
          <div class="dash-chart-card">
            <div class="dash-chart-title"><span>성공률 추이</span><span style="font-size:11px; color:var(--text-muted); font-weight:400;">일별 무결점 비율</span></div>
            <div id="dashTrendSvgWrap"></div>
          </div>
          <div class="dash-chart-card">
            <div class="dash-chart-title"><span>검출 결함 종류 비율</span><span style="font-size:11px; color:var(--text-muted); font-weight:400;">유형 분포</span></div>
            <div id="dashKindDonut" style="flex:1; display:flex; align-items:center;"></div>
          </div>
          <div class="dash-chart-card">
            <div class="dash-chart-title"><span>판정 이슈 현황 · 상태 비율</span><a href="#" onclick="switchTab('tabKanban'); return false;" style="font-size:11px; color:#6ca0dc; text-decoration:none;">인스펙터 열기 →</a></div>
            <div id="dashBugStatusDonut" style="flex:1; display:flex; align-items:center;"></div>
          </div>
        </div>

        <!-- Expandable Scenario Results Table + Priority Bugs -->
        <div style="display:grid; grid-template-columns:1.5fr 1fr; gap:12px;">
          <div class="card" style="padding:15px 18px; margin-bottom:0;">
            <div class="card-header" style="justify-content:space-between; margin-bottom:10px;">
              <span style="font-size:13.5px; font-weight:700;">시나리오별 검증 성적표 (클릭하여 이력 펼치기)</span>
              <button type="button" class="ws-btn" style="padding:3px 9px; font-size:11px;" onclick="switchTab('tabQA')">+ 워크벤치 이동</button>
            </div>
            <div style="overflow-x:auto;">
              <table class="history-table">
                <thead>
                  <tr>
                    <th>시나리오</th>
                    <th>실행 횟수</th>
                    <th>성공률</th>
                    <th>최근 실행</th>
                    <th>이동</th>
                  </tr>
                </thead>
                <tbody id="dashScenarioGroupBody"></tbody>
              </table>
            </div>
          </div>

          <div class="card" style="padding:15px 18px; margin-bottom:0;">
            <div class="card-header" style="justify-content:space-between; margin-bottom:10px;">
              <span style="font-size:13.5px; font-weight:700;">우선 확인·판정 필요 이슈</span>
              <button type="button" class="ws-btn" style="padding:3px 9px; font-size:11px;" onclick="switchTab('tabKanban')">이슈 인스펙터 →</button>
            </div>
            <div id="dashPriorityBugsWrap" style="display:flex; flex-direction:column; gap:7px;"></div>
          </div>
        </div>
      </div>

      <!-- TAB 1: Scenario Dedicated Workspace & Folder Explorer -->
      <div class="tab-content" id="tabQA">
        <div class="ssq-workspace-split">
          <!-- Left Custom User Folder & Scenario Tree Explorer -->
          <div class="ssq-folder-pane" id="ssqFolderPane">
            <div class="folder-pane-tabs">
              <button type="button" class="folder-tab-btn active" id="fTabBtnFav" onclick="switchFolderPaneTab('fav'); switchQuickUrlMode(false);">
                <i class="fa-solid fa-folder"></i> 폴더
              </button>
              <button type="button" class="folder-tab-btn" id="fTabBtnRec" onclick="switchFolderPaneTab('recent')">
                <i class="fa-solid fa-link"></i> URL
              </button>
              <button type="button" class="folder-tab-btn" id="fTabBtnFile" onclick="switchQuickUrlMode(true); document.getElementById('fileInput').click()">
                <i class="fa-regular fa-file-lines"></i> 문서
              </button>
            </div>

            <div id="fPaneFavBody" style="display:flex; flex-direction:column; gap:4px;">
              <div style="display:flex; align-items:center; justify-content:space-between; padding:4px 4px 4px 4px; border-bottom:1px solid var(--card-border);">
                <span style="font-size:11.5px; font-weight:800; color:var(--text);">QA 폴더</span>
                <div style="display:flex; align-items:center; gap:2px;">
                  <button type="button" class="tb-icon-btn" style="padding:2px 5px; font-size:11px;" onclick="toggleExpandCollapseAllFolders()" title="폴더 전체 펼치기/접기"><i class="fa-solid fa-up-down"></i></button>
                  <button type="button" class="tb-icon-btn" style="padding:2px 5px; font-size:11px;" onclick="promptCreateFolder()" title="새 폴더 만들기 (예: MKTPD 테스트, PD 테스트)"><i class="fa-solid fa-folder-plus"></i></button>
                </div>
              </div>
              <div id="wsFolderTreeWrap" style="display:flex; flex-direction:column; gap:2px; max-height:calc(100vh - 165px); overflow-y:auto;"></div>
              <!-- Legacy hidden anchors -->
              <div id="favUrlsListWrap" style="display:none;"></div>
              <div id="recentUrlsSidebarSubWrap" style="display:none;"></div>
            </div>

            <div id="fPaneRecBody" style="display:none; flex-direction:column; gap:6px;">
              <div style="font-size:11px; font-weight:700; color:var(--text-muted); padding:2px 4px;">최근 검증 실행 URL</div>
              <div id="recentUrlsListWrap" style="display:flex; flex-direction:column; gap:3px; max-height:480px; overflow-y:auto;"></div>
            </div>
          </div>

          <!-- Right Main Inspection & Scenario Canvas -->
          <div class="ssq-canvas-pane">
            <!-- Top Detail Header Strip Card -->
            <div class="card" style="padding:12px 18px; margin-bottom:12px; display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap;">
              <div style="display:flex; align-items:center; gap:12px;">
                <div style="width:34px; height:34px; border-radius:8px; background:#232832; border:1px solid #2f3644; display:flex; align-items:center; justify-content:center; color:#9ca3af; font-size:14px;">
                  <i class="fa-regular fa-file-lines"></i>
                </div>
                <div>
                  <div style="font-size:14px; font-weight:800; color:var(--text);" id="wsTopStripTitle">시나리오 상세</div>
                  <div style="font-size:11.5px; color:var(--text-muted); margin-top:1px;" id="wsTopStripSub">선택한 시나리오의 실행·결과·히스토리를 확인합니다</div>
                </div>
              </div>
              <div style="display:flex; gap:8px; align-items:center;">
                <button type="button" class="ws-btn" id="btnSwitchQuickMode" onclick="switchQuickUrlMode(true)">
                  <i class="fa-solid fa-bolt"></i> 빠른 대량 URL 입력
                </button>
                <button type="button" class="ws-btn primary-blue" onclick="openScenarioCreatorModal()">
                  <i class="fa-solid fa-plus"></i> 시나리오 생성
                </button>
              </div>
            </div>

            <!-- (A) Dedicated Scenario Workspace View (Shown when a Scenario is selected) -->
            <div id="wsScenarioDetailWrap">
              <div class="card" style="padding:16px 18px; margin-bottom:12px;">
                <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; margin-bottom:8px;">
                  <div style="display:flex; align-items:center; gap:8px;">
                    <span id="wsScnFavStar" style="cursor:pointer; font-size:15px;" onclick="toggleActiveScenarioFavorite()" title="즐겨찾기 추가/해제"><i class="fa-regular fa-star"></i></span>
                    <span id="wsScnTitle" style="font-size:16px; font-weight:800; color:var(--text);">-</span>
                  </div>
                  <div style="display:inline-flex; align-items:center; gap:6px; background:#14181f; border:1px solid #262c36; border-radius:6px; padding:3px 9px; font-size:11.5px; color:var(--text-muted);">
                    <span><i class="fa-regular fa-folder" style="margin-right:4px;"></i>시나리오 위치 |</span>
                    <select id="wsScnFolderSelect" onchange="changeActiveScenarioFolder(this.value)" style="background:transparent; border:none; color:var(--text); font-weight:700; font-size:11.5px; outline:none; cursor:pointer;"></select>
                  </div>
                </div>

                <div id="wsScnDesc" style="font-size:12.5px; color:var(--text-muted); margin-bottom:6px;"></div>
                <div id="wsScnUrlsLine" style="margin-bottom:12px;"></div>

                <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; padding-top:10px; border-top:1px solid #232833;">
                  <div id="wsScnMetaRow" style="display:flex; align-items:center; gap:7px; flex-wrap:wrap;"></div>
                  <div style="display:flex; align-items:center; gap:6px;">
                    <button type="button" class="ws-btn" onclick="deleteActiveScenario()" title="시나리오 삭제"><i class="fa-regular fa-trash-can"></i></button>
                    <button type="button" class="ws-btn" onclick="openScenarioCreatorModal(WS_STATE.selectedScenarioId)" title="검사 항목·URL·환경 수정"><i class="fa-solid fa-sliders"></i> 설정 수정</button>
                    <button type="button" class="ws-btn" id="btnScnOpenLogModal" onclick="openScenarioRecordModal('all')" title="시나리오 검증 스텝 레코드 및 실행 로그 보기"><i class="fa-regular fa-eye"></i> 레코드 보기</button>
                    <button type="button" class="ws-btn" id="btnScnRunCartOnly" style="border-color:rgba(56,189,248,0.45); color:#38bdf8; font-weight:700;" onclick="runActiveScenarioCartOnly()" title="링크·이미지 검사를 건너뛰고 장바구니 담기 및 카트 가격만 단독 검증">
                      <i class="fa-solid fa-cart-shopping"></i> 카트만 검증
                    </button>
                    <button type="button" class="ws-btn primary-green" id="btnScnRunHero" onclick="runActiveScenarioNow()">
                      <i class="fa-solid fa-play"></i> 실행
                    </button>
                  </div>
                </div>
              </div>

              <!-- Last Execution Result Summary Card -->
              <div class="last-run-box" id="wsScnLastRunBox"></div>

              <!-- Capture-Linked Triage Inspector (Original Master-Detail Split View) -->
              <div class="card scn-watched-card" style="padding:13px 16px; margin-bottom:12px;">
                <div style="display:flex; align-items:center; justify-content:space-between; cursor:pointer; user-select:none;" onclick="toggleScnWatchedBugsDrawer()">
                  <div style="display:flex; align-items:center; gap:9px; flex-wrap:wrap;">
                    <span class="wb-inspector-badge"><i class="fa-solid fa-crosshairs"></i> TRIAGE</span>
                    <span id="wsScnWatchedBugTitle" style="font-size:13px; font-weight:800; color:var(--text);">검출 이슈 판정 인스펙터 (0건)</span>
                    <span id="wsScnWatchedBugPills" style="display:inline-flex; gap:6px; flex-wrap:wrap;"></span>
                  </div>
                  <div style="display:inline-flex; align-items:center; gap:8px;">
                    <span style="font-size:11px; color:var(--text-muted);">클릭하여 접기/펼치기</span>
                    <i class="fa-solid fa-chevron-up" id="wsScnWatchedBugChev" style="font-size:11px; color:var(--text-muted);"></i>
                  </div>
                </div>
                <div id="wsScnWatchedBugBody" style="display:flex; flex-direction:column; gap:10px; margin-top:12px; padding-top:12px; border-top:1px solid #242a36;">
                  <!-- Top Status Segment Tabs + Sort -->
                  <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;">
                    <div class="triage-seg-tabs" id="wsScnTriageStatusTabs"></div>
                    <div style="display:flex; align-items:center; gap:7px; flex-wrap:wrap;">
                      <div class="scn-bug-filter-bar" id="wsScnBugFilterBar" style="padding:0;"></div>
                      <select id="wsScnBugSortSelect" onchange="setScnBugSortMode(this.value)" style="padding:4px 9px; font-size:11.5px; background:#141820; border:1px solid #28303e; border-radius:6px; color:var(--text);">
                        <option value="recent">최신 검출 순</option>
                        <option value="priority">심각도 높은 순 (P0→P3)</option>
                        <option value="unverified">미재확인 우선</option>
                        <option value="oldest">오래된 순</option>
                      </select>
                    </div>
                  </div>
                  <!-- Master-Detail Triage Inspector Split (Left Issue Queue + Right Capture & Verdict Panel) -->
                  <div id="wsScnWatchedBugList"></div>
                </div>
              </div>
            </div>

            <!-- Checkpoint Resume Banner -->
            <div id="checkpointResumeBanner" style="display:none; background:linear-gradient(90deg, rgba(245,158,11,0.16), rgba(37,99,235,0.14)); border:1px solid rgba(245,158,11,0.45); border-radius:10px; padding:12px 16px; margin-bottom:12px; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap;">
              <div style="font-size:13px; color:#f8fafc; display:flex; align-items:center; gap:10px;">
                <i class="fa-solid fa-bolt" style="color:#fbbf24; font-size:16px;"></i>
                <div>
                  <div style="font-weight:700;" id="cpBannerTitle">중단된 이전 대량 검증 작업이 남아 있습니다!</div>
                  <div style="font-size:11.5px; color:#cbd5e1; margin-top:2px;" id="cpBannerDesc">-</div>
                </div>
              </div>
              <div style="display:flex; gap:8px; flex-wrap:wrap;">
                <button type="button" class="btn-secondary primary" style="padding:6px 12px; font-size:12px;" onclick="resumeCheckpoint('remaining')">
                  <i class="fa-solid fa-play"></i> 남은 URL 이어하기
                </button>
                <button type="button" class="btn-secondary" id="btnRetryErrors" style="padding:6px 12px; font-size:12px; display:none;" onclick="resumeCheckpoint('errors')">
                  <i class="fa-solid fa-rotate"></i> 오류 URL만 재시도
                </button>
                <button type="button" class="btn-action" onclick="discardCheckpoint()">✕ 기록 비우기</button>
              </div>
            </div>

            <!-- (B) Quick Bulk URL Input Card (Shown when in Quick Bulk Mode) -->
            <div class="card" id="qaInputCard" style="padding:16px 18px; margin-bottom:12px; display:none;">
              <div class="card-header" style="justify-content:space-between; margin-bottom:8px; flex-wrap:wrap; gap:8px;">
                <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
                  <i class="fa-solid fa-bolt" style="color:var(--text-muted); font-size:14px;"></i>
                  <span style="font-size:15px; font-weight:800; color:var(--text);">빠른 대량 URL 입력 및 즉시 실행</span>
                  <span id="inputCollapsedSummary" style="display:none; font-size:11.5px; color:var(--accent); background:rgba(148,163,184,0.12); padding:2px 10px; border-radius:999px; font-weight:700;"></span>
                </div>
                <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                  <span class="tb-pill" id="dropzone" onclick="document.getElementById('fileInput').click()" title="엑셀(.xlsx/.csv) 또는 텍스트 파일에서 대량 URL 불러오기">
                    <i class="fa-regular fa-folder-open" style="color:#9ca3af;"></i> 파일에서 URL 불러오기 | <strong>엑셀 · TXT</strong>
                  </span>
                  <input type="file" id="fileInput" accept=".xlsx,.xls,.csv,.txt" style="display:none" onchange="handleFile(this.files[0])">
                  <button type="button" class="ws-btn" style="padding:4px 9px; font-size:11px;" onclick="openScenarioCreatorModal()">+ 이 목록으로 시나리오 저장</button>
                  <button type="button" class="btn-copy-mini" id="btnToggleInputCard" onclick="toggleInputCardCollapse()"><i class="fa-solid fa-chevron-up"></i> 접기</button>
                </div>
              </div>

              <div id="urlPresetsPanel" style="display:none;"></div>

              <div id="inputCardBody">
                <div style="font-size:12px; color:var(--text-muted); margin-bottom:6px;">한 줄에 하나씩 입력하거나 엑셀 파일을 불러와 즉시 대량 검증을 수행합니다</div>
                <div class="input-group" style="margin-bottom:10px;">
                  <textarea id="urlInput" style="height:78px; font-size:12.5px; padding:9px 12px; font-family:Consolas,monospace; color:#b8c2d0;" placeholder="https://www.samsung.com/uk/smartphones/galaxy-s24-ultra/ (여러 URL은 엔터나 쉼표로 구분)"></textarea>
                </div>
              </div>

              <div id="activeScenarioBanner" style="display:none; background:#151920; border:1px solid #2b3240; border-radius:8px; padding:8px 12px; margin-bottom:10px; align-items:center; justify-content:space-between;">
                <div style="font-size:12.5px; color:#e2e8f0; display:flex; align-items:center; gap:8px;">
                  <i class="fa-solid fa-bullseye" style="color:var(--accent);"></i>
                  <span>적용된 검증 기준: <strong id="activeScenarioText" style="color:var(--text);">전체 통합 검증</strong></span>
                </div>
                <button onclick="clearScenario()" class="ws-btn" style="padding:2px 8px; font-size:11px;">✕ 해제</button>
              </div>

              <div class="compact-options-bar" style="margin-bottom:0; padding:7px 10px;">
                <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
                  <div class="compact-opt-group">
                    <span class="compact-opt-label"><i class="fa-solid fa-desktop"></i></span>
                    <div class="compact-pill-group">
                      <button class="btn-toggle active" id="btnDeviceDesktop" onclick="setDevice('desktop')">Chrome PC</button>
                      <button class="btn-toggle" id="btnDeviceMobile" onclick="setDevice('mobile')">Mobile</button>
                      <button class="btn-toggle" id="btnDeviceBoth" onclick="setDevice('both')">PC+모바일</button>
                    </div>
                  </div>
                  <div class="compact-opt-group">
                    <div class="compact-pill-group">
                      <button class="btn-toggle active" id="btnHeadless" onclick="setHeadless(true)">⚡ 백그라운드</button>
                      <button class="btn-toggle" id="btnHeaded" onclick="setHeadless(false)">👀 창 표시</button>
                    </div>
                  </div>
                  <div class="compact-opt-group">
                    <div class="compact-pill-group">
                      <button class="btn-toggle active" id="btnModeAuto" onclick="setMode('auto')">통합 검사</button>
                      <button class="btn-toggle" id="btnModeFast" onclick="setMode('fast')">고속 UI</button>
                    </div>
                  </div>
                  <div class="compact-opt-group">
                    <div class="compact-pill-group">
                      <button class="btn-toggle" id="btnConc1" onclick="setConcurrency(1)">1x</button>
                      <button class="btn-toggle active" id="btnConc2" onclick="setConcurrency(2)">2x</button>
                      <button class="btn-toggle" id="btnConc3" onclick="setConcurrency(3)">3x</button>
                      <button class="btn-toggle" id="btnConc4" onclick="setConcurrency(4)">4x</button>
                    </div>
                  </div>
                </div>

                <div style="display:flex; align-items:center; gap:6px;">
                  <button type="button" class="btn-copy-mini" style="padding:6px 9px;" onclick="document.getElementById('urlInput').value=''; showToast('입력창을 비웠습니다.', 'info');" title="입력창 비우기">
                    <i class="fa-regular fa-trash-can"></i>
                  </button>
                  <button type="button" class="btn-copy-mini" style="padding:6px 10px;" onclick="openScenarioRecordModal('all')" title="검증 스텝 레코드 및 실행 로그 보기">
                    <i class="fa-regular fa-eye"></i> 레코드 보기
                  </button>
                  <button type="button" class="ws-btn" id="btnRunCartOnly" style="border-color:rgba(56,189,248,0.45); color:#38bdf8; font-weight:700;" onclick="startCartOnlyQuickQA()" title="입력한 URL들의 장바구니 담기 및 카트 가격만 단독 검증">
                    <i class="fa-solid fa-cart-shopping"></i> 카트만 검증
                  </button>
                  <button class="ws-btn primary-green" id="btnRun" onclick="startQA()">
                    <i class="fa-solid fa-play"></i> 검사 시작
                  </button>
                </div>
              </div>
            </div>

      <!-- Progress & Remote Control Card -->
      <div class="card" id="progressCard" style="display:none;">
        <div class="card-header" style="justify-content:space-between; flex-wrap:wrap; gap:10px;">
          <span><i class="fa-solid fa-chart-line"></i> 검증 진행 상태 <span id="batchCountBadge" style="font-size:12px; color:#38bdf8; margin-left:8px;"></span></span>
          <div id="batchRemoteControls" style="display:none; gap:8px;">
            <button type="button" class="btn-action" id="btnPauseResume" style="border-color:rgba(245,158,11,0.5); color:#fbbf24; font-weight:700;" onclick="toggleBatchPause()">
              <i class="fa-solid fa-pause"></i> 일시정지
            </button>
            <button type="button" class="btn-action" id="btnStopBatch" style="border-color:rgba(239,68,68,0.5); color:#fca5a5; font-weight:700;" onclick="stopBatchNow()">
              <i class="fa-solid fa-stop"></i> 즉시 중지 (현재 결과 보존)
            </button>
          </div>
        </div>
        <div class="progress-bar-container">
          <div class="progress-bar" id="progressBar"></div>
        </div>
        <div class="progress-info">
          <span id="currentStageText">페이지 로딩 중...</span>
          <span id="progressPercentText">0%</span>
        </div>
      </div>

      <!-- Defects Live Viewer (Scoped to Selected Scenario / QA Folder) -->
      <div class="card" id="defectsCard" style="display:none;">
        <div class="card-header" style="justify-content:space-between; flex-wrap:wrap; gap:10px;">
          <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
            <span><i class="fa-solid fa-triangle-exclamation" style="color:#fb923c;"></i> 검출 결함 내역</span>
            <span id="defectsScopeBar" style="display:inline-flex; align-items:center; gap:5px; flex-wrap:wrap;"></span>
            <span id="filteredCountBadge" style="font-size:12px; color:var(--accent); font-weight:700;"></span>
          </div>
          <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
            <span id="ignoredSummaryHint" style="font-size:12px; color:#94a3b8; cursor:pointer; display:none;" onclick="openIgnoreModal()"></span>
            <button type="button" class="btn-copy-mini" id="btnExpandAllDefects" onclick="toggleExpandAllDefects()">
              <i class="fa-solid fa-up-right-and-down-left-from-center"></i> 전체 상세 펼치기
            </button>
          </div>
        </div>
        
        <!-- Clickable Severity Filter Cards -->
        <div class="stats-grid">
          <div class="stat-card critical" id="statCardCritical" onclick="toggleSeverityFilter('critical')" title="클릭하여 Critical 결함만 필터링">
            <div class="stat-num" id="statCritical">0</div>
            <div class="stat-label">Critical</div>
          </div>
          <div class="stat-card high" id="statCardHigh" onclick="toggleSeverityFilter('high')" title="클릭하여 High 결함만 필터링">
            <div class="stat-num" id="statHigh">0</div>
            <div class="stat-label">High</div>
          </div>
          <div class="stat-card medium" id="statCardMedium" onclick="toggleSeverityFilter('medium')" title="클릭하여 Medium 결함만 필터링">
            <div class="stat-num" id="statMedium">0</div>
            <div class="stat-label">Medium</div>
          </div>
          <div class="stat-card low" id="statCardLow" onclick="toggleSeverityFilter('low')" title="클릭하여 Low 결함만 필터링">
            <div class="stat-num" id="statLow">0</div>
            <div class="stat-label">Low</div>
          </div>
        </div>

        <!-- Stage 4 Regression Diff Summary Banner -->
        <div id="regressionDiffBanner" style="display:none; background:linear-gradient(90deg, rgba(16,185,129,0.14), rgba(37,99,235,0.14)); border:1px solid rgba(56,189,248,0.38); border-radius:8px; padding:10px 14px; margin-bottom:10px; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
          <div style="font-size:12.5px; color:#f1f5f9; display:flex; align-items:center; gap:14px; flex-wrap:wrap;">
            <span style="font-weight:800; color:#38bdf8;"><i class="fa-solid fa-code-compare"></i> 직전 검사 대비 변화 분석</span>
            <span>🎉 해결 완료: <strong id="diffFixedNum" style="color:#34d399;">0</strong>건</span>
            <span>🆕 신규 발생: <strong id="diffNewNum" style="color:#fca5a5;">0</strong>건</span>
            <span>🔁 기존 미해결: <strong id="diffPersistNum" style="color:#fbbf24;">0</strong>건</span>
          </div>
          <button type="button" class="btn-action" id="btnShowFixedDefects" style="display:none; border-color:rgba(16,185,129,0.5); color:#34d399; font-weight:700;" onclick="openFixedDefectsModal()">
            <i class="fa-solid fa-circle-check"></i> 해결된 결함 내역 보기
          </button>
        </div>

        <!-- Defect Search, Category Filter & Bulk Actions Bar -->
        <div class="defect-filter-bar">
          <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
            <label style="display:inline-flex; align-items:center; gap:5px; font-size:12px; font-weight:700; color:var(--text-muted); cursor:pointer; margin-right:4px;">
              <input type="checkbox" id="chkSelectAllDefects" onchange="toggleSelectAllDefects(this.checked)" style="accent-color:var(--primary); width:14px; height:14px;">
              <span>전체선택</span>
            </label>
            <button type="button" class="filter-chip-btn active" id="fChipAll" onclick="setDefectCategoryFilter('all')">전체</button>
            <button type="button" class="filter-chip-btn" id="fChipNew" onclick="setDefectCategoryFilter('new')">🆕 신규만</button>
            <button type="button" class="filter-chip-btn" id="fChipLink" onclick="setDefectCategoryFilter('link')">🔗 링크/CTA</button>
            <button type="button" class="filter-chip-btn" id="fChipVisual" onclick="setDefectCategoryFilter('visual')">🖼️ 이미지/비주얼</button>
          </div>
          <div style="display:flex; align-items:center; gap:8px; flex:1; justify-content:flex-end; min-width:240px; flex-wrap:wrap;">
            <select id="defectUrlFilter" onchange="applyDefectFilters()" style="max-width:210px; padding:6px 10px; font-size:12px; border-radius:6px; background:#0b1120; color:var(--text); border:1px solid var(--card-border); display:none;">
              <option value="all">전체 URL 보기</option>
            </select>
            <input type="text" id="defectSearchInput" oninput="applyDefectFilters()" placeholder="🔍 결함 제목, 섹션, 키워드 검색..." style="max-width:230px; padding:6px 11px; font-size:12px; border-radius:6px;">
          </div>
        </div>

        <!-- Bulk Action Floating Ribbon (Shown when 1+ checkboxes selected) -->
        <div id="bulkActionBar" style="display:none; background:rgba(37,99,235,0.16); border:1px solid rgba(56,189,248,0.45); border-radius:8px; padding:8px 14px; margin-bottom:10px; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
          <span style="font-size:12.5px; font-weight:700; color:#38bdf8;"><i class="fa-solid fa-check-double"></i> <span id="bulkSelectedCount">0</span>개 결함 선택됨</span>
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <button type="button" class="btn-action" onclick="bulkCopySelectedDefects()"><i class="fa-solid fa-copy"></i> 선택 항목 Jira 복사</button>
            <button type="button" class="btn-action" style="color:#fca5a5; border-color:rgba(239,68,68,0.4);" onclick="bulkIgnoreSelectedDefects()"><i class="fa-solid fa-eye-slash"></i> 선택 항목 일괄 정상 디자인(무시) 처리</button>
          </div>
        </div>

        <div class="defect-list" id="defectList" style="max-height:560px;"></div>

        <div class="bottom-actions" style="flex-wrap:wrap;">
          <button class="btn-secondary" onclick="openJiraSlideDrawer()"><i class="fa-solid fa-paper-plane"></i> 우측 Jira 빠른 등록창 열기</button>
          <button class="btn-secondary" onclick="copyAllJira()"><i class="fa-solid fa-copy"></i> Jira 티켓 일괄 복사</button>
          <button class="btn-secondary" style="background:#0c4da2; border-color:#1d4ed8; color:#fff;" onclick="downloadExcelReport()"><i class="fa-solid fa-file-excel"></i> 보고용 엑셀(.xlsx) 다운로드</button>
          <a class="btn-secondary primary" id="btnOpenReport" href="#" target="_blank" style="display:none;"><i class="fa-solid fa-arrow-up-right-from-square"></i> 최종 HTML 보고서 열기</a>
        </div>
      </div>

      <!-- Collapsible Console Logs Drawer -->
      <div class="card" style="padding:11px 16px; margin-bottom:12px;">
        <div class="card-header" style="justify-content:space-between; margin-bottom:0; cursor:pointer; font-size:13px;" onclick="toggleConsoleDrawer()">
          <div style="display:flex; align-items:center; gap:10px; min-width:0; flex:1;">
            <span><i class="fa-solid fa-terminal" style="color:var(--accent);"></i> 실행 로그 콘솔</span>
            <span id="consoleLastLinePreview" style="font-size:11.5px; color:var(--text-muted); font-family:Consolas,monospace; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:520px;">(클릭하여 상세 터미널 로그 펼치기)</span>
          </div>
          <div style="display:flex; align-items:center; gap:10px;">
            <span style="font-size:11px; color:#93c5fd; font-weight:700;" onclick="event.stopPropagation(); openConsoleLogModal();"><i class="fa-solid fa-up-right-from-square" style="font-size:10px;"></i> 팝업 창으로 보기</span>
            <span style="font-size:11px; color:var(--text-muted);" onclick="event.stopPropagation(); clearLogs();">로그 지우기</span>
            <i class="fa-solid fa-chevron-down" id="consoleChevronIcon" style="font-size:12px; color:var(--text-muted);"></i>
          </div>
        </div>
        <div id="consoleDrawerBody" style="display:none; margin-top:10px;">
          <div class="console-logs" id="consoleLogs">시스템 준비 완료. URL을 입력하고 [검사 시작]을 누르세요.</div>
        </div>
      </div>

      <!-- Execution History & Result Distribution Grass Grid Card (Scoped to Selected Scenario or Quick Mode) -->
      <div class="card" style="padding:16px 18px;">
        <div class="card-header" style="justify-content:space-between; margin-bottom:12px;">
          <span style="font-size:13.5px; font-weight:700;"><i class="fa-regular fa-clock" style="color:#8b94a5;"></i> 실행 히스토리</span>
          <button type="button" class="ws-btn" style="padding:3px 9px; font-size:11px;" onclick="renderScenarioWorkspaceView()"><i class="fa-solid fa-rotate-right"></i> 새로고침</button>
        </div>

        <div class="exec-dist-box">
          <div class="exec-dist-header">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <span style="font-weight:800; color:var(--text);"><i class="fa-solid fa-wave-square" style="color:#60a5fa; margin-right:6px;"></i>품질 펄스 타임라인</span>
              <span style="font-size:11px; color:var(--text-muted);">회차별 무결점 비율 추이</span>
              <span class="exec-stat-pill" id="qaGrassTotalPill">총 0 건</span>
              <span class="exec-stat-pill"><span style="color:#3fb950;">●</span> 성공 <strong id="qaGrassPassCount">0</strong></span>
              <span class="exec-stat-pill"><span style="color:#e5534b;">●</span> 실패 <strong id="qaGrassFailCount">0</strong></span>
              <span class="exec-stat-pill"><strong id="qaGrassRateText">0%</strong> <span style="width:24px; height:5px; background:#2b303c; border-radius:99px; display:inline-block; overflow:hidden;"><span id="qaGrassRateBar" style="display:block; height:100%; width:0%; background:#3fb950;"></span></span></span>
            </div>
            <div style="display:flex; align-items:center; gap:10px;">
              <div style="display:flex; align-items:center; gap:8px; font-size:11px; color:var(--text-muted);">
                <span><span style="display:inline-block; width:9px; height:9px; border-radius:2px; background:#3b7a5e; vertical-align:middle; margin-right:3px;"></span>성공</span>
                <span><span style="display:inline-block; width:9px; height:9px; border-radius:2px; background:#a85858; vertical-align:middle; margin-right:3px;"></span>실패</span>
                <span><span style="display:inline-block; width:9px; height:9px; border-radius:2px; background:#5a606d; vertical-align:middle; margin-right:3px;"></span>사용자 중단</span>
              </div>
              <div class="ws-seg-group">
                <button type="button" class="ws-seg-btn active" id="scnGrassBtnRun" onclick="setGrassMode('scn', 'run')">실행별</button>
                <button type="button" class="ws-seg-btn" id="scnGrassBtnDay" onclick="setGrassMode('scn', 'daily')">일별</button>
              </div>
            </div>
          </div>
          <div class="exec-grass-wrap">
            <div class="exec-grass-grid" id="qaExecGrassGrid"></div>
          </div>
        </div>

        <div style="font-size:11.5px; color:var(--text-muted); margin-bottom:8px;">총 <strong id="qaHistoryTotalNum" style="color:var(--text);">0</strong>건</div>
        <div style="overflow-x:auto;">
          <table class="history-table">
            <thead>
              <tr>
                <th>실행 결과 ⇅</th>
                <th>실행 시각 ⇅</th>
                <th>대상 시나리오·URL ⇅</th>
                <th>실행 타입</th>
                <th>실행 환경 ⇅</th>
                <th>검사 기록</th>
              </tr>
            </thead>
            <tbody id="qaInlineHistoryBody">
              <tr><td colspan="6" style="text-align:center; padding:16px; color:var(--text-muted);">실행 기록을 불러오는 중...</td></tr>
            </tbody>
          </table>
        </div>
      </div>
          </div>
        </div>
    </div>

    <!-- TAB: Collections (묶음 실행) -->
    <div class="tab-content" id="tabCollections">
      <div class="card" style="padding:14px 18px; margin-bottom:14px; display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap;">
        <div>
          <div style="font-size:16px; font-weight:800; color:var(--text);">테스트 컬렉션 (묶음 실행)</div>
          <div style="font-size:12px; color:var(--text-muted); margin-top:2px;">폴더에 저장된 여러 시나리오를 하나의 컬렉션으로 묶어 일괄 실행합니다.</div>
        </div>
        <button type="button" class="ws-btn primary-blue" onclick="openCollectionModal()"><i class="fa-solid fa-plus"></i> 컬렉션 생성</button>
      </div>
      <div id="wsCollectionsListWrap"></div>
    </div>

    <!-- TAB: Issue Triage Inspector (Split Capture Inspector + Optional Lane View) -->
    <div class="tab-content" id="tabKanban">
      <div class="card" style="padding:12px 16px; margin-bottom:12px; display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
        <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
          <span class="wb-inspector-badge"><i class="fa-solid fa-crosshairs"></i> INSPECTOR</span>
          <span style="font-size:14.5px; font-weight:800; color:var(--text); margin-right:4px;">통합 이슈 판정 인스펙터</span>
          <button type="button" class="filter-chip-btn active" id="kbFilter_all" onclick="setKanbanQuickFilter('all')">전체</button>
          <button type="button" class="filter-chip-btn" id="kbFilter_mine" onclick="setKanbanQuickFilter('mine')">나에게 배정</button>
          <button type="button" class="filter-chip-btn" id="kbFilter_unassigned" onclick="setKanbanQuickFilter('unassigned')">담당자 미지정</button>
          <button type="button" class="filter-chip-btn" id="kbFilter_nojira" onclick="setKanbanQuickFilter('nojira')">Jira 미등록</button>
        </div>
        <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
          <select id="kbScenarioSelect" onchange="WS_STATE.kanbanScnFilter=this.value; renderKanbanBoard();" style="background:#14181f; border:1px solid var(--card-border); color:var(--text); border-radius:6px; padding:5px 10px; font-size:12px;">
            <option value="all">시나리오 전체</option>
          </select>
          <select onchange="WS_STATE.kanbanPrioFilter=this.value; renderKanbanBoard();" style="background:#14181f; border:1px solid var(--card-border); color:var(--text); border-radius:6px; padding:5px 10px; font-size:12px;">
            <option value="all">우선순위 전체</option>
            <option value="P0">P0 (긴급)</option>
            <option value="P1">P1 (높음)</option>
            <option value="P2">P2 (보통)</option>
            <option value="P3">P3 (낮음)</option>
          </select>
          <input type="text" id="kbSearchInput" oninput="renderKanbanBoard()" placeholder="ID, 요소명, URL 검색..." style="width:190px; padding:5px 10px; font-size:12px;">
          <div class="ws-seg-group">
            <button type="button" class="ws-seg-btn active" id="kbViewModeBtnSplit" onclick="setGlobalInspectorViewMode('split')"><i class="fa-solid fa-table-columns"></i> 인스펙터 뷰</button>
            <button type="button" class="ws-seg-btn" id="kbViewModeBtnBoard" onclick="setGlobalInspectorViewMode('board')"><i class="fa-solid fa-grip"></i> 상태 보드</button>
          </div>
        </div>
      </div>

      <!-- Primary Mode: Capture-Linked Master-Detail Triage Inspector -->
      <div id="kbInspectorSplitWrap">
        <div style="margin-bottom:10px;" id="kbGlobalStatusTabs"></div>
        <div id="kbGlobalSplitMount"></div>
      </div>

      <!-- Optional Secondary Mode: 4-Stage Status Lanes -->
      <div class="kanban-board-grid" id="kbLaneBoardWrap" style="display:none;">
        <div class="kanban-col ssq-dotted-canvas" data-kb-status="backlog" ondragover="onBugColDragOver(event)" ondragleave="onBugColDragLeave(event)" ondrop="onBugColDrop(event, 'backlog')">
          <div class="kanban-col-head">
            <div style="display:flex; align-items:center; justify-content:space-between;">
              <span style="font-size:13px; font-weight:800; color:var(--text); display:inline-flex; align-items:center; gap:6px;"><i class="fa-regular fa-square" style="color:#8b94a5; font-size:12px;"></i>백로그</span>
              <span class="exec-stat-pill" id="kbCount_backlog">0</span>
            </div>
            <div style="font-size:11px; color:var(--text-muted); margin-top:3px;">발견만 된 것 — 실제 버그인지 확인 전</div>
          </div>
          <div class="kanban-col-body" id="kbCol_backlog"></div>
        </div>

        <div class="kanban-col ssq-dotted-canvas" data-kb-status="open" ondragover="onBugColDragOver(event)" ondragleave="onBugColDragLeave(event)" ondrop="onBugColDrop(event, 'open')">
          <div class="kanban-col-head">
            <div style="display:flex; align-items:center; justify-content:space-between;">
              <span style="font-size:13px; font-weight:800; color:var(--text); display:inline-flex; align-items:center; gap:6px;"><i class="fa-solid fa-bug" style="color:#ef4444; font-size:12px;"></i>아직 있음</span>
              <span class="exec-stat-pill" id="kbCount_open">0</span>
            </div>
            <div style="font-size:11px; color:var(--text-muted); margin-top:3px;">실제 버그로 확정한 것</div>
          </div>
          <div class="kanban-col-body" id="kbCol_open"></div>
        </div>

        <div class="kanban-col ssq-dotted-canvas" data-kb-status="resolved" ondragover="onBugColDragOver(event)" ondragleave="onBugColDragLeave(event)" ondrop="onBugColDrop(event, 'resolved')">
          <div class="kanban-col-head">
            <div style="display:flex; align-items:center; justify-content:space-between;">
              <span style="font-size:13px; font-weight:800; color:var(--text); display:inline-flex; align-items:center; gap:6px;"><i class="fa-regular fa-circle-check" style="color:#3fb950; font-size:12.5px;"></i>해결됨</span>
              <span class="exec-stat-pill" id="kbCount_resolved">0</span>
            </div>
            <div style="font-size:11px; color:var(--text-muted); margin-top:3px;">고쳐진 것을 확인했거나 해결로 처리한 것</div>
          </div>
          <div class="kanban-col-body" id="kbCol_resolved"></div>
        </div>

        <div class="kanban-col ssq-dotted-canvas" data-kb-status="closed" ondragover="onBugColDragOver(event)" ondragleave="onBugColDragLeave(event)" ondrop="onBugColDrop(event, 'closed')">
          <div class="kanban-col-head">
            <div style="display:flex; align-items:center; justify-content:space-between;">
              <span style="font-size:13px; font-weight:800; color:var(--text); display:inline-flex; align-items:center; gap:6px;"><i class="fa-solid fa-box-archive" style="color:#7d8594; font-size:11.5px;"></i>종료됨</span>
              <span class="exec-stat-pill" id="kbCount_closed">0</span>
            </div>
            <div style="font-size:11px; color:var(--text-muted); margin-top:3px;">버그가 아니거나 더 보지 않기로 한 것</div>
          </div>
          <div class="kanban-col-body" id="kbCol_closed"></div>
        </div>
      </div>
    </div>

    <!-- TAB: In-App Step-by-Step Execution History Detail View -->
    <div class="tab-content" id="tabRunDetail">
      <div class="card" style="padding:14px 18px; margin-bottom:12px;">
        <div style="display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; margin-bottom:8px;">
          <div style="display:flex; align-items:center; gap:10px;">
            <button type="button" class="ws-btn" onclick="navGoBack()"><i class="fa-solid fa-arrow-left"></i> 목록으로</button>
            <span id="rdTitle" style="font-size:16px; font-weight:800; color:var(--text);">실행 상세</span>
            <span id="rdStatusBadge" style="font-size:13px;"></span>
          </div>
          <div style="display:flex; gap:7px; flex-wrap:wrap;">
            <button type="button" class="ws-btn" onclick="rerunFromRunDetail()"><i class="fa-solid fa-rotate-right"></i> 동일 조건 재실행</button>
            <button type="button" class="ws-btn" onclick="downloadExcelReport()"><i class="fa-regular fa-file-excel"></i> 엑셀 다운로드</button>
            <a id="rdBtnHtmlReport" href="#" target="_blank" class="ws-btn primary-blue" style="display:none;"><i class="fa-solid fa-arrow-up-right-from-square"></i> 원본 HTML 리포트</a>
          </div>
        </div>
        <div id="rdMetaLine" style="font-size:12px; color:var(--text-muted);"></div>
      </div>

      <div style="margin-bottom:14px;">
        <div style="font-size:12.5px; font-weight:700; color:var(--text-muted); margin-bottom:8px;">단계별 실행 타임라인 (클릭하여 세부 항목 확인)</div>
        <div id="rdStepsContainer"></div>
      </div>

      <div class="card" style="padding:14px 18px;">
        <div class="subtab-bar">
          <button type="button" class="subtab-btn active" id="rdTabBtn_summary" onclick="switchRunDetailSubTab('summary')">요약 및 검출 결함</button>
          <button type="button" class="subtab-btn" id="rdTabBtn_network" onclick="switchRunDetailSubTab('network')">🌐 네트워크 · 점검 URL <span id="rdNetCountBadge" class="exec-stat-pill" style="margin-left:4px; padding:1px 6px;">0</span></button>
          <button type="button" class="subtab-btn" id="rdTabBtn_json" onclick="switchRunDetailSubTab('json')">{} JSON</button>
          <button type="button" class="subtab-btn" id="rdTabBtn_comments" onclick="switchRunDetailSubTab('comments')">💬 코멘트</button>
        </div>
        <div id="rdSubTabBody"></div>
      </div>
    </div>

    <!-- TAB 2: Execution History -->
    <div class="tab-content" id="tabHistory">
      <div class="top-bar">
        <div class="page-title">
          <h1>실행 히스토리</h1>
          <p>전체 시나리오 및 빠른 검사 이력을 확인하고 클릭하여 단계별 상세 결과를 열람합니다.</p>
        </div>
        <button class="ws-btn" onclick="loadHistoryData()"><i class="fa-solid fa-rotate-right"></i> 새로고침</button>
      </div>

      <div class="card">
        <div class="exec-dist-box">
          <div class="exec-dist-header">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <span style="font-weight:800; color:var(--text);"><i class="fa-solid fa-wave-square" style="color:#60a5fa; margin-right:6px;"></i>품질 펄스 타임라인</span>
              <span class="exec-stat-pill" id="histGrassTotalPill">총 0 건</span>
              <span class="exec-stat-pill"><span style="color:#3fb950;">●</span> 성공 <strong id="histGrassPassCount">0</strong></span>
              <span class="exec-stat-pill"><span style="color:#e5534b;">●</span> 실패 <strong id="histGrassFailCount">0</strong></span>
            </div>
            <div style="display:flex; align-items:center; gap:10px;">
              <div style="display:flex; align-items:center; gap:10px; font-size:11px; color:var(--text-muted);">
                <span><span style="display:inline-block; width:9px; height:9px; border-radius:2px; background:#3b7a5e; vertical-align:middle; margin-right:3px;"></span>성공</span>
                <span><span style="display:inline-block; width:9px; height:9px; border-radius:2px; background:#a85858; vertical-align:middle; margin-right:3px;"></span>실패</span>
                <span><span style="display:inline-block; width:9px; height:9px; border-radius:2px; background:#5a606d; vertical-align:middle; margin-right:3px;"></span>중단</span>
              </div>
              <div class="ws-seg-group">
                <button type="button" class="ws-seg-btn active" id="histGrassBtnRun" onclick="setGrassMode('hist', 'run')">실행별</button>
                <button type="button" class="ws-seg-btn" id="histGrassBtnDay" onclick="setGrassMode('hist', 'daily')">일별</button>
              </div>
            </div>
          </div>
          <div class="exec-grass-wrap">
            <div class="exec-grass-grid" id="histExecGrassGrid"></div>
          </div>
        </div>

        <div style="overflow-x:auto;">
          <table class="history-table">
            <thead>
              <tr>
                <th>실행 결과 ⇅</th>
                <th>실행 시각 ⇅</th>
                <th>대상 시나리오·URL ⇅</th>
                <th>실행 타입</th>
                <th>실행 환경 ⇅</th>
                <th>검사 기록</th>
              </tr>
            </thead>
            <tbody id="historyTableBody">
              <tr><td colspan="6" style="text-align:center; padding:20px; color:var(--text-muted);">기록을 불러오는 중...</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- TAB 3: QA Verification Guide & Criteria -->
    <div class="tab-content" id="tabScenarios">
      <div class="top-bar">
        <div class="page-title">
          <h1>QA 검증 기준 가이드 (원격 실시간 동기화)</h1>
          <p>관리자가 추가·수정한 검증 시나리오는 재설치 없이 모든 팀원 앱에 실시간 반영됩니다.</p>
        </div>
        <button type="button" class="btn-apply-scn" id="btnAdminAddScenario" style="display:none;" onclick="openScenarioEditorModal()">
          <i class="fa-solid fa-cloud-arrow-up"></i> + 새 검증 기준 원격 배포 (관리자)
        </button>
      </div>

      <div class="card">
        <div class="card-header"><i class="fa-solid fa-shield-halved"></i> 표준 QA 자동 점검 항목</div>
        <div id="scenarioListContainer">
          <!-- Injected via JS -->
        </div>
      </div>
    </div>

    <!-- TAB 6: Stage 3 Team Hub, Shared Analytics & Unattended Scheduler -->
    <div class="tab-content" id="tabTeam">
      <div class="top-bar">
        <div class="page-title">
          <h1><i class="fa-solid fa-earth-asia" style="color:#38bdf8; margin-right:6px;"></i> 팀 통합 대시보드 & 무인 예약 실행</h1>
          <p>전 팀원의 검증 현황과 오탐 무시 규칙·Jira 등록 상태를 실시간 공유하고, 야간/새벽 무인 자동 검증을 예약합니다.</p>
        </div>
        <button class="btn-secondary" onclick="loadTeamDashboard()"><i class="fa-solid fa-rotate-right"></i> 실시간 동기화</button>
      </div>

      <!-- One-time Stage 3 SQL Setup Helper (Shown ONLY until ssq_team_runs table is created) -->
      <div class="card" id="teamSqlSetupBanner" style="display:none; border-color:rgba(56,189,248,0.5); background:rgba(15,23,42,0.9);">
        <div class="card-header" style="color:#38bdf8;"><i class="fa-solid fa-database"></i> 3단계 팀 공유 테이블 최초 1회 활성화 안내 (10초 완료)</div>
        <p style="font-size:13px; color:#cbd5e1; line-height:1.6; margin-bottom:12px;">
          팀원 간 실행 기록 공유·오탐 무시 규칙 실시간 동기화·원격 공지 배포를 위해 아래 <strong>[3단계 SQL 원클릭 복사]</strong> 버튼을 누른 뒤,
          Supabase 대시보드의 <strong>SQL Editor → New Query</strong>에 붙여넣고 <strong>[Run]</strong>을 한 번만 실행해 주세요!
        </p>
        <div style="display:flex; gap:10px; flex-wrap:wrap;">
          <button type="button" class="btn-apply-scn" onclick="copyStage3Sql()"><i class="fa-solid fa-copy"></i> 3단계 팀 공유 SQL 원클릭 복사</button>
          <button type="button" class="btn-secondary" onclick="loadTeamDashboard()"><i class="fa-solid fa-check"></i> SQL 실행 완료 (다시 확인)</button>
        </div>
      </div>

      <!-- Team KPI Grid -->
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-num" id="tmKpiUrls" style="color:#38bdf8;">0</div>
          <div class="stat-label">팀 누적 점검 URL</div>
        </div>
        <div class="stat-card high">
          <div class="stat-num" id="tmKpiDefects">0</div>
          <div class="stat-label">팀 누적 검출 결함</div>
        </div>
        <div class="stat-card" style="border-color:rgba(16,185,129,0.35);">
          <div class="stat-num" id="tmKpiShared" style="color:#34d399;">0 / 0</div>
          <div class="stat-label">공유 무시규칙 / Jira도장</div>
        </div>
        <div class="stat-card">
          <div class="stat-num" id="tmKpiMembers" style="color:#c084fc;">0</div>
          <div class="stat-label">참여 QA 팀원 수</div>
        </div>
      </div>

      <!-- Country & Member Breakdown -->
      <div class="form-row">
        <div class="card" style="margin-bottom:0;">
          <div class="card-header"><i class="fa-solid fa-flag"></i> 국가 코드별 검출 현황 TOP</div>
          <div id="tmCountryBoard" style="font-size:13px; color:#cbd5e1; display:flex; flex-direction:column; gap:8px;">데이터 집계 중...</div>
        </div>
        <div class="card" style="margin-bottom:0;">
          <div class="card-header"><i class="fa-solid fa-user-check"></i> 팀원별 QA 실행 기여도</div>
          <div id="tmMemberBoard" style="font-size:13px; color:#cbd5e1; display:flex; flex-direction:column; gap:8px;">데이터 집계 중...</div>
        </div>
      </div>

      <!-- Live Team Execution Feed -->
      <div class="card" style="margin-top:20px;">
        <div class="card-header"><i class="fa-solid fa-tower-broadcast" style="color:#34d399;"></i> 실시간 팀 전체 검증 실행 피드 (클라우드 공유)</div>
        <div style="overflow-x:auto;">
          <table class="history-table">
            <thead>
              <tr>
                <th>실행 일시</th>
                <th>실행자</th>
                <th>국가 / 대상 URL</th>
                <th>환경 / 모드</th>
                <th>결함 (C/H/M/L)</th>
                <th>상세 열람</th>
              </tr>
            </thead>
            <tbody id="tmRunsTableBody">
              <tr><td colspan="6" style="text-align:center; padding:20px; color:var(--text-muted);">팀 실행 기록을 불러오는 중...</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Unattended Automation Scheduler Card -->
      <div class="card" id="unattendedSchedulerCard">
        <div class="card-header"><i class="fa-solid fa-clock" style="color:#fbbf24;"></i> 야간 · 새벽 무인 예약 실행 스케줄러</div>
        <div class="form-row">
          <div>
            <label class="field-label">예약 작업 이름</label>
            <input type="text" id="schName" placeholder="예: 중남미 92개 PD 새벽 정기 점검">
          </div>
          <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
            <div>
              <label class="field-label">자동 실행 시각 (24시간)</label>
              <input type="text" id="schTime" value="02:00" placeholder="예: 23:30 또는 07:00">
            </div>
            <div>
              <label class="field-label">반복 설정</label>
              <div class="btn-toggle-group">
                <button type="button" class="btn-toggle active" id="btnSchOnce" onclick="setSchedRepeat('once')">1회 실행</button>
                <button type="button" class="btn-toggle" id="btnSchDaily" onclick="setSchedRepeat('daily')">매일 반복</button>
              </div>
            </div>
          </div>
        </div>
        <div class="input-group">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
            <label class="field-label" style="margin-bottom:0;">예약 검증할 URL 목록 (엔터로 구분)</label>
            <button type="button" class="btn-copy-mini" onclick="pullUrlsFromMainInput()">⬅ 검증 센터에 입력된 URL 그대로 가져오기</button>
          </div>
          <textarea id="schUrls" style="height:75px;" placeholder="https://www.samsung.com/uk/..."></textarea>
        </div>
        <button type="button" class="btn-apply-scn" onclick="createScheduleItem()">
          <i class="fa-solid fa-calendar-plus"></i> 무인 예약 등록하기
        </button>

        <div id="schedulesListWrap" style="margin-top:16px; display:flex; flex-direction:column; gap:8px;"></div>
      </div>

      <!-- Admin Remote Config: Team Notice & Messenger Webhook -->
      <div class="card" id="admRemoteConfigCard" style="display:none;">
        <div class="card-header"><i class="fa-solid fa-bullhorn" style="color:#f59e0b;"></i> 팀 전체 공지 배너 & 메신저 웹훅 알림 설정 (관리자 전용)</div>
        <div class="input-group">
          <label class="field-label">전 팀원 상단 공지 문구 (비워두면 공지 배너 숨김)</label>
          <input type="text" id="rcTeamNotice" placeholder="예: [공지] 금주 언팩 신규 PD 점검 시 '스마트 통합' 모드로 실행해 주세요!">
        </div>
        <div class="input-group">
          <label class="field-label">검증 완료 자동 알림 웹훅 URL (Slack / Microsoft Teams / 사내 메신저 Webhook)</label>
          <div style="display:flex; gap:8px;">
            <input type="text" id="rcWebhookUrl" placeholder="https://hooks.slack.com/services/... 또는 Teams Webhook URL">
            <button type="button" class="btn-secondary" style="white-space:nowrap;" onclick="testWebhookSend()"><i class="fa-solid fa-paper-plane"></i> 테스트 발송</button>
          </div>
          <div class="helper-text">등록해 두면 대량 검증이나 야간 예약 실행이 끝날 때 자동으로 메신저 요약 알림이 전송됩니다.</div>
        </div>
        <button type="button" class="btn-apply-scn" onclick="saveRemoteConfig()">
          <i class="fa-solid fa-cloud-arrow-up"></i> 팀 공지 및 웹훅 설정 원격 배포
        </button>
      </div>
    </div>

    <!-- TAB 4: Jira Registration / Clone Center -->
    <div class="tab-content" id="tabJira">
      <div class="top-bar">
        <div class="page-title">
          <h1>Jira 자동 등록 및 클론 센터</h1>
          <p>삼성 SecExt Jira 서버(jira.secext.samsung.net)와 연동하여 티켓을 즉시 클론하고 생성합니다.</p>
        </div>
      </div>

      <!-- Jira Settings Card -->
      <div class="card">
        <div class="card-header"><i class="fa-solid fa-key"></i> Jira 인증 및 기본 설정</div>
        <div class="form-row">
          <div>
            <label class="field-label">Jira 서버 주소</label>
            <input type="text" id="jiraBaseUrl" value="https://jira.secext.samsung.net" readonly style="color:#64748b;">
          </div>
          <div>
            <label class="field-label">Personal Access Token (PAT)</label>
            <input type="password" id="jiraPat" placeholder="Jira 개인 인증 토큰 (미입력 시 기본 내장 토큰 사용)">
            <div class="helper-text">기본 설정된 팀 공용 PAT가 내장되어 있습니다.</div>
          </div>
        </div>
      </div>

      <!-- Jira Issue Creation / Clone Form -->
      <div class="card">
        <div class="card-header"><i class="fa-solid fa-clone"></i> 결함 티켓 생성 (수동 등록 or 원본 티켓 클론)</div>
        
        <div class="form-row">
          <div>
            <label class="field-label">복제할 원본 Jira 티켓 키 (선택사항)</label>
            <input type="text" id="jiraSourceKey" placeholder="예: SMN-12345 (입력 시 프로젝트/컴포넌트 자동 복제)">
            <div class="helper-text">동일 유형의 기존 티켓 키를 넣으면 담당자/라벨이 자동 매핑됩니다.</div>
          </div>
          <div>
            <label class="field-label">검증 대상 URL (Target URL)</label>
            <input type="text" id="jiraTargetUrl" placeholder="https://www.samsung.com/uk/...">
          </div>
        </div>

        <div class="input-group">
          <label class="field-label">Jira 제목 (Summary)</label>
          <input type="text" id="jiraSummary" placeholder="예: [UK][PD][MX] Broken Link (404) on 'Pre-order now'">
        </div>

        <div class="input-group">
          <label class="field-label">Jira 본문 내용 (Description - Expected, Actual, Step to Reproduce)</label>
          <textarea id="jiraDescription" style="height:140px;" placeholder="[Test Environment]&#10;All Device (Browser)&#10;&#10;[Step to Reproduce]&#10;1. Go to URL&#10;2. Click CTA&#10;&#10;[Expected Result]&#10;정상 연결되어야 함&#10;&#10;[Actual Result]&#10;404 Not Found"></textarea>
        </div>

        <button class="btn-run" id="btnCreateJira" onclick="submitJira()">
          <i class="fa-solid fa-paper-plane"></i> Jira 티켓 즉시 등록 (Create Issue)
        </button>

        <div id="jiraResultMsg" style="margin-top:12px; font-size:13px; font-weight:600;"></div>
      </div>
    </div>

    <!-- TAB 5: Admin Center (Visible ONLY to Super Admin / Admin) -->
    <div class="tab-content" id="tabAdmin">
      <div class="top-bar">
        <div class="page-title">
          <h1><i class="fa-solid fa-crown" style="color:#fbbf24; margin-right:6px;"></i> 관리자 센터 (계정 승인 및 권한 관리)</h1>
          <p>팀원의 가입 신청을 승인하거나 퇴사/이탈 계정을 즉시 잠그고 권한 등급을 관리합니다.</p>
        </div>
        <button class="btn-secondary" onclick="loadAdminCenter()"><i class="fa-solid fa-rotate-right"></i> 명단 새로고침</button>
      </div>

      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-num" id="admStatTotal" style="color:#f8fafc;">0</div>
          <div class="stat-label">전체 등록 인원</div>
        </div>
        <div class="stat-card medium">
          <div class="stat-num" id="admStatPending">0</div>
          <div class="stat-label">승인 대기 신청</div>
        </div>
        <div class="stat-card" style="border-color:rgba(16,185,129,0.3);">
          <div class="stat-num" id="admStatActive" style="color:#34d399;">0</div>
          <div class="stat-label">정상 활성 계정</div>
        </div>
        <div class="stat-card critical">
          <div class="stat-num" id="admStatBlocked">0</div>
          <div class="stat-label">잠금 / 반려 계정</div>
        </div>
      </div>

      <!-- Pending Approvals Highlight Card -->
      <div class="card" id="admPendingCard" style="border-color:rgba(245,158,11,0.45); display:none;">
        <div class="card-header" style="color:#fbbf24;">
          <i class="fa-solid fa-bell"></i> 신규 가입 승인 대기 요청 (<span id="admPendingInlineCount">0</span>건)
        </div>
        <div id="admPendingList" style="display:flex; flex-direction:column; gap:10px;"></div>
      </div>

      <!-- All Users Table -->
      <div class="card">
        <div class="card-header" style="justify-content:space-between; flex-wrap:wrap; gap:10px;">
          <span><i class="fa-solid fa-users-gear"></i> 전체 팀원 계정 명단</span>
          <input type="text" id="admUserSearch" placeholder="이름, 이메일, 부서 검색..." oninput="renderAdminUsersTable()" style="max-width:260px; padding:7px 12px; font-size:12.5px;">
        </div>
        <div style="overflow-x:auto;">
          <table class="history-table">
            <thead>
              <tr>
                <th>이름 / 소속</th>
                <th>이메일</th>
                <th>권한 등급</th>
                <th>계정 상태</th>
                <th>최근 접속</th>
                <th>관리 작업</th>
              </tr>
            </thead>
            <tbody id="admUsersTableBody">
              <tr><td colspan="6" style="text-align:center; padding:20px; color:var(--text-muted);">불러오는 중...</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Approval Mode Policy Settings -->
      <div class="card">
        <div class="card-header"><i class="fa-solid fa-sliders"></i> 신규 가입 승인 정책 설정</div>
        <div class="form-row">
          <div>
            <label class="field-label">가입 승인 방식</label>
            <div class="btn-toggle-group">
              <button type="button" class="btn-toggle active" id="btnPolicyManual" onclick="selectPolicyMode('manual')">🛡️ 관리자 직접 승인 (기본)</button>
              <button type="button" class="btn-toggle" id="btnPolicyCode" onclick="selectPolicyMode('invite_code')">🔑 팀 초대 코드 자동 승인</button>
            </div>
            <div class="helper-text">직접 승인 모드에서는 관리자가 [승인]을 눌러야만 앱을 사용할 수 있습니다.</div>
          </div>
          <div>
            <label class="field-label">팀 초대 코드 (자동 승인 모드일 때만 작동)</label>
            <input type="text" id="admInviteCode" placeholder="예: SSQ-2026">
            <div class="helper-text">코드가 일치하는 신청자만 자동 통과되며, 미입력/불일치 시 승인 대기로 들어갑니다.</div>
          </div>
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center; margin-top:8px; flex-wrap:wrap; gap:10px;">
          <button type="button" class="btn-action" id="btnReconfigCloud" style="display:none;" onclick="openCloudReconfig()">
            <i class="fa-solid fa-cloud-bolt"></i> Supabase 연결 키 재설정 (최고관리자)
          </button>
          <button type="button" class="btn-apply-scn" onclick="saveAdminPolicy()">
            <i class="fa-solid fa-floppy-disk"></i> 가입 정책 저장
          </button>
        </div>
      </div>
    </div>
    </div>
  </div>

  <!-- My Profile & Personal Vault Modal -->
  <div class="modal-backdrop" id="myProfileModal" onclick="if(event.target===this) closeProfileModal();">
    <div class="modal-box">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:18px;">
        <h3 style="font-size:17px; font-weight:800; color:#f8fafc;"><i class="fa-solid fa-user-lock" style="color:#38bdf8; margin-right:6px;"></i> 내 계정 설정 & 개인 보안 금고</h3>
        <button type="button" class="btn-copy-mini" onclick="closeProfileModal()">✕ 닫기</button>
      </div>

      <div class="form-row">
        <div>
          <label class="field-label">이름</label>
          <input type="text" id="profName">
        </div>
        <div>
          <label class="field-label">소속 / 부서</label>
          <input type="text" id="profDept">
        </div>
      </div>

      <div class="input-group">
        <label class="field-label">내 전용 Jira 개인 토큰 (PAT) 암호화 보관 <span id="profPatBadge" style="font-size:11px; color:#34d399; margin-left:6px;"></span></label>
        <input type="password" id="profJiraPat" placeholder="변경/저장할 Jira PAT 입력 (비워두면 기존 값 유지)">
        <div class="helper-text">Windows OS 사용자 암호화 금고(DPAPI)에 저장되어 타인이 열람할 수 없으며, Jira 티켓 등록 시 내 토큰이 우선 적용됩니다.</div>
      </div>

      <button type="button" class="btn-run" style="padding:11px; font-size:13.5px; margin-bottom:18px;" onclick="saveMyProfile()">
        <i class="fa-solid fa-check"></i> 프로필 및 내 Jira 금고 저장
      </button>

      <div style="border-top:1px solid #1e293b; padding-top:16px;">
        <label class="field-label">비밀번호 변경</label>
        <div style="display:flex; gap:8px;">
          <input type="password" id="profNewPw" placeholder="새 비밀번호 (6자 이상)">
          <button type="button" class="btn-secondary" style="white-space:nowrap;" onclick="changeMyPassword()">비밀번호 변경</button>
        </div>
      </div>
      <div class="auth-msg" id="profModalMsg"></div>
    </div>
  </div>

  <!-- Ignore Rules (정상 디자인 예외 목록) Modal -->
  <div class="modal-backdrop" id="ignoreRulesModal" onclick="if(event.target===this) closeIgnoreModal();">
    <div class="modal-box" style="max-width:680px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
        <h3 style="font-size:17px; font-weight:800; color:#f8fafc;"><i class="fa-solid fa-eye-slash" style="color:#38bdf8; margin-right:6px;"></i> 정상 디자인 예외(오탐 무시) 목록 관리</h3>
        <button type="button" class="btn-copy-mini" onclick="closeIgnoreModal()">✕ 닫기</button>
      </div>
      <p style="font-size:12.5px; color:#94a3b8; margin-bottom:14px;">여기 등록된 항목은 앞으로 자동 검증에서 결함으로 잡히지 않고 자동 제외됩니다. [복원]을 누르면 다시 결함 목록에 표시됩니다.</p>
      <div id="ignoreRulesListWrap" style="display:flex; flex-direction:column; gap:8px; max-height:420px; overflow-y:auto;"></div>
    </div>
  </div>

  <!-- Storage Cleaner (용량 자동 대청소) Modal -->
  <div class="modal-backdrop" id="storageModal" onclick="if(event.target===this) closeStorageModal();">
    <div class="modal-box" style="max-width:540px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
        <h3 style="font-size:17px; font-weight:800; color:#f8fafc;"><i class="fa-solid fa-broom" style="color:#34d399; margin-right:6px;"></i> 저장공간(스크린샷 캐시) 관리 및 자동 대청소</h3>
        <button type="button" class="btn-copy-mini" onclick="closeStorageModal()">✕ 닫기</button>
      </div>

      <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:16px;">
        <div style="background:#0b1120; border:1px solid #1e293b; border-radius:8px; padding:12px;">
          <div style="font-size:11.5px; color:#94a3b8;">보관 중인 캡처 이미지</div>
          <div style="font-size:18px; font-weight:800; color:#38bdf8; margin-top:4px;" id="stScreenInfo">계산 중...</div>
        </div>
        <div style="background:#0b1120; border:1px solid #1e293b; border-radius:8px; padding:12px;">
          <div style="font-size:11.5px; color:#94a3b8;">HTML 보고서 파일</div>
          <div style="font-size:18px; font-weight:800; color:#f8fafc; margin-top:4px;" id="stReportInfo">계산 중...</div>
        </div>
      </div>

      <div class="input-group">
        <label class="field-label">앱 시작 시 오래된 캡처 자동 삭제 주기</label>
        <div class="btn-toggle-group">
          <button type="button" class="btn-toggle" id="btnClean14" onclick="saveAutoCleanDays(14)">14일 경과</button>
          <button type="button" class="btn-toggle active" id="btnClean30" onclick="saveAutoCleanDays(30)">30일 경과 (권장)</button>
          <button type="button" class="btn-toggle" id="btnClean60" onclick="saveAutoCleanDays(60)">60일 경과</button>
          <button type="button" class="btn-toggle" id="btnClean0" onclick="saveAutoCleanDays(0)">자동삭제 끄기</button>
        </div>
      </div>

      <div style="border-top:1px solid #1e293b; padding-top:14px; display:flex; flex-direction:column; gap:8px;">
        <label class="field-label">지금 즉시 수동 정리</label>
        <div style="display:flex; gap:8px; flex-wrap:wrap;">
          <button type="button" class="btn-secondary" style="flex:1;" onclick="runManualClean(7, false)"><i class="fa-solid fa-clock"></i> 7일 이전 캡처 삭제</button>
          <button type="button" class="btn-secondary" style="flex:1; border-color:rgba(239,68,68,0.4); color:#fca5a5;" onclick="runManualClean(0, false)"><i class="fa-solid fa-trash-can"></i> 전체 캡처 캐시 비우기</button>
        </div>
      </div>
      <div class="auth-msg" id="storageModalMsg"></div>
    </div>
  </div>

  <!-- Team Run Defects Inspector Modal -->
  <div class="modal-backdrop" id="teamRunModal" onclick="if(event.target===this) document.getElementById('teamRunModal').style.display='none';">
    <div class="modal-box" style="max-width:740px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
        <h3 style="font-size:17px; font-weight:800; color:#f8fafc;" id="teamRunModalTitle">팀원 검증 상세 결함 내역</h3>
        <button type="button" class="btn-copy-mini" onclick="document.getElementById('teamRunModal').style.display='none'">✕ 닫기</button>
      </div>
      <div id="teamRunModalBody" style="display:flex; flex-direction:column; gap:10px; max-height:65vh; overflow-y:auto;"></div>
    </div>
  </div>

  <!-- Admin Remote Scenario Publisher Modal -->
  <div class="modal-backdrop" id="scenarioEditorModal" onclick="if(event.target===this) document.getElementById('scenarioEditorModal').style.display='none';">
    <div class="modal-box" style="max-width:560px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
        <h3 style="font-size:17px; font-weight:800; color:#f8fafc;"><i class="fa-solid fa-cloud-arrow-up" style="color:#38bdf8; margin-right:6px;"></i> 새 검증 기준(시나리오) 원격 추가 배포</h3>
        <button type="button" class="btn-copy-mini" onclick="document.getElementById('scenarioEditorModal').style.display='none'">✕ 닫기</button>
      </div>
      <div class="form-row">
        <div>
          <label class="field-label">기준 ID (영문 대문자)</label>
          <input type="text" id="newScnId" placeholder="예: QA-UNPACKED-2026">
        </div>
        <div>
          <label class="field-label">대상 페이지 유형</label>
          <input type="text" id="newScnType" placeholder="예: PCD / Promotion">
        </div>
      </div>
      <div class="input-group">
        <label class="field-label">검증 기준 제목</label>
        <input type="text" id="newScnName" placeholder="예: 신제품 언팩 캠페인 페이지 집중 점검">
      </div>
      <div class="input-group">
        <label class="field-label">설명 요약</label>
        <input type="text" id="newScnDesc" placeholder="점검 목적 및 대상 설명을 입력하세요">
      </div>
      <div class="input-group">
        <label class="field-label">세부 점검 규칙 (엔터로 구분)</label>
        <textarea id="newScnRules" style="height:90px;" placeholder="사전예약 CTA 정상 작동 확인&#10;배너 텍스트 겹침 점검"></textarea>
      </div>
      <button type="button" class="btn-run" style="padding:12px;" onclick="publishNewRemoteScenario()">
        <i class="fa-solid fa-bolt"></i> 저장 및 전 팀원 앱에 즉시 배포
      </button>
    </div>
  </div>

  <!-- Stage 4: System Health Diagnostics & One-Click Self-Repair Modal -->
  <div class="modal-backdrop" id="diagnosticsModal" onclick="if(event.target===this) document.getElementById('diagnosticsModal').style.display='none';">
    <div class="modal-box" style="max-width:600px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
        <h3 style="font-size:17px; font-weight:800; color:#f8fafc;"><i class="fa-solid fa-stethoscope" style="color:#c084fc; margin-right:6px;"></i> 시스템 자가진단 및 원클릭 복구 센터</h3>
        <button type="button" class="btn-copy-mini" onclick="document.getElementById('diagnosticsModal').style.display='none'">✕ 닫기</button>
      </div>
      <div id="diagOverallBanner" style="background:#0b1120; border:1px solid #1e293b; border-radius:8px; padding:11px 14px; margin-bottom:12px; font-size:13px; font-weight:700; color:#cbd5e1;">
        시스템 상태를 점검하는 중입니다...
      </div>
      <div id="diagChecksList" style="display:flex; flex-direction:column; gap:8px; margin-bottom:16px;"></div>
      <div style="display:flex; gap:10px; flex-wrap:wrap;">
        <button type="button" class="btn-secondary" style="flex:1; justify-content:center;" onclick="loadSystemDiagnostics()">
          <i class="fa-solid fa-rotate"></i> 다시 점검하기
        </button>
        <button type="button" class="btn-secondary primary" id="btnRunSelfRepair" style="flex:1.4; justify-content:center; background:#7c3aed; border-color:#7c3aed;" onclick="runSelfRepair()">
          <i class="fa-solid fa-screwdriver-wrench"></i> 잔류 브라우저 초기화 및 자가 복구
        </button>
      </div>
      <div class="auth-msg" id="diagModalMsg"></div>
    </div>
  </div>

  <!-- Stage 4: Fixed (Resolved) Defects Viewer Modal -->
  <div class="modal-backdrop" id="fixedDefectsModal" onclick="if(event.target===this) document.getElementById('fixedDefectsModal').style.display='none';">
    <div class="modal-box" style="max-width:680px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
        <h3 style="font-size:17px; font-weight:800; color:#34d399;"><i class="fa-solid fa-circle-check" style="margin-right:6px;"></i> 직전 검사 대비 해결 완료(Fixed) 결함 목록</h3>
        <button type="button" class="btn-copy-mini" onclick="document.getElementById('fixedDefectsModal').style.display='none'">✕ 닫기</button>
      </div>
      <p style="font-size:12.5px; color:#94a3b8; margin-bottom:14px;">동일 URL의 이전 검증에서는 검출되었으나, 이번 재검증에서는 정상 수정되어 사라진 항목들입니다.</p>
      <div id="fixedDefectsListWrap" style="display:flex; flex-direction:column; gap:8px; max-height:60vh; overflow-y:auto;"></div>
    </div>
  </div>

  <!-- Slide-Over Quick Jira Registration Drawer -->
  <div class="slide-drawer-backdrop" id="jiraSlideDrawer" onclick="if(event.target===this) closeJiraSlideDrawer();">
    <div class="slide-drawer">
      <div style="display:flex; justify-content:space-between; align-items:center; padding-bottom:12px; border-bottom:1px solid var(--card-border);">
        <div>
          <h3 style="font-size:17px; font-weight:800; color:var(--text);"><i class="fa-solid fa-ticket-simple" style="color:#38bdf8; margin-right:6px;"></i> Jira 티켓 빠른 등록 패널</h3>
          <p style="font-size:12px; color:var(--text-muted); margin-top:2px;">현재 결함 화면을 벗어나지 않고 바로 Jira 이슈를 생성합니다.</p>
        </div>
        <button type="button" class="btn-copy-mini" onclick="closeJiraSlideDrawer()">✕ 닫기</button>
      </div>

      <div class="input-group" style="margin-bottom:0;">
        <label class="field-label">검증 대상 URL (Target URL)</label>
        <input type="text" id="drawerJiraUrl" placeholder="https://www.samsung.com/...">
      </div>

      <div class="input-group" style="margin-bottom:0;">
        <label class="field-label">복제할 원본 티켓 키 (선택사항 - 프로젝트/담당자 자동 매핑)</label>
        <input type="text" id="drawerJiraSourceKey" placeholder="예: SMN-12345 (비워두면 기본 프로젝트로 생성)">
      </div>

      <div class="input-group" style="margin-bottom:0;">
        <label class="field-label">Jira 제목 (Summary) *</label>
        <input type="text" id="drawerJiraSummary" placeholder="[국가][PD] 결함 제목">
      </div>

      <div class="input-group" style="margin-bottom:0; flex:1; display:flex; flex-direction:column;">
        <label class="field-label">Jira 상세 본문 (Description)</label>
        <textarea id="drawerJiraDesc" style="flex:1; min-height:200px; font-family:Consolas,monospace; font-size:12.5px;"></textarea>
      </div>

      <div id="drawerJiraMsg" style="font-size:12.5px; font-weight:600;"></div>

      <div style="display:flex; gap:8px;">
        <button type="button" class="btn-run" id="btnSubmitDrawerJira" style="flex:1; padding:12px;" onclick="submitDrawerJira()">
          <i class="fa-solid fa-paper-plane"></i> 즉시 Jira 티켓 생성
        </button>
        <button type="button" class="btn-secondary" onclick="closeJiraSlideDrawer(); switchTab('tabJira');">전체 탭으로 보기</button>
      </div>
    </div>
  </div>

  <!-- Non-blocking Toast Notification Container -->
  <div class="toast-container" id="toastContainer"></div>

  <!-- Scenario Creation & Granular Check Configuration Modal (Video 2 Exact Design) -->
  <div class="modal-backdrop" id="wsScenarioCreatorModal" onclick="if(event.target===this) closeScenarioCreatorModal();">
    <div class="modal-box" style="max-width:600px; padding:22px 24px;">
      <input type="hidden" id="scnModalEditId" value="">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
        <div>
          <h3 id="scnModalHeaderTitle" style="font-size:17px; font-weight:800; color:var(--text);">시나리오 생성</h3>
          <p style="font-size:12px; color:var(--text-muted); margin-top:2px;">깨진 링크 · 디자인 결함 찾기 시나리오 및 검사 항목을 구성합니다</p>
        </div>
        <button type="button" class="ws-btn ghost" onclick="closeScenarioCreatorModal()">✕</button>
      </div>

      <div class="scn-check-section">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
          <label class="field-label" style="margin-bottom:0;">검사할 URL (한 줄에 하나씩)</label>
          <div style="display:flex; gap:6px;">
            <input type="file" id="scnModalFileIn" accept=".xlsx,.xls,.csv,.txt" style="display:none" onchange="handleScnModalExcelUpload(this.files[0])">
            <button type="button" class="ws-btn" style="padding:3px 9px; font-size:11px;" onclick="document.getElementById('scnModalFileIn').click()"><i class="fa-regular fa-file-excel"></i> Excel·TXT 가져오기</button>
          </div>
        </div>
        <textarea id="scnModalUrls" style="height:74px; font-family:Consolas,monospace; font-size:12px;" placeholder="https://www.samsung.com/uk/smartphones/galaxy-s24-ultra/"></textarea>

        <div style="margin-top:10px;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:5px;">
            <label class="field-label" style="margin-bottom:0;">시나리오 저장 폴더</label>
            <button type="button" class="ws-btn" style="padding:2px 8px; font-size:11px;" onclick="promptNewFolderInsideModal()">+ 새 폴더 추가</button>
          </div>
          <select id="scnModalFolder" style="width:100%; background:#13161b; border:1px solid var(--card-border); border-radius:7px; padding:9px 11px; color:var(--text); font-size:12.5px;"></select>
        </div>
      </div>

      <!-- 기본 정보 & 중요도 -->
      <div class="scn-check-section">
        <div class="form-row" style="margin-bottom:10px;">
          <div>
            <label class="field-label">시나리오 제목 (선택)</label>
            <input type="text" id="scnModalName" placeholder="비워 두면 URL 기반으로 자동 생성됩니다" style="padding:8px 11px; font-size:12.5px;">
          </div>
          <div>
            <label class="field-label">중요도</label>
            <div class="prio-pill-bar">
              <button type="button" class="prio-pill-opt" id="scnPrio_Low" onclick="setScnModalPriority('Low')">Low</button>
              <button type="button" class="prio-pill-opt active" id="scnPrio_Medium" onclick="setScnModalPriority('Medium')">Medium</button>
              <button type="button" class="prio-pill-opt" id="scnPrio_High" onclick="setScnModalPriority('High')">High</button>
              <button type="button" class="prio-pill-opt" id="scnPrio_Critical" onclick="setScnModalPriority('Critical')">Critical</button>
            </div>
          </div>
        </div>
        <div>
          <label class="field-label">설명 (선택)</label>
          <input type="text" id="scnModalDesc" placeholder="시나리오 목적과 범위를 간단히 적어주세요" style="padding:8px 11px; font-size:12.5px;">
        </div>
      </div>

      <!-- 페이지 타입별 자동 룰셋 안내 -->
      <div class="scn-check-section">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:7px; flex-wrap:wrap; gap:6px;">
          <div style="font-size:12.5px; font-weight:700; color:var(--text);">페이지 타입별 전용 룰셋 (자동 판별 및 실행)</div>
          <span style="font-size:10.5px; color:var(--text-muted);">클릭하여 페이지별 자동 점검 항목 미리보기</span>
        </div>
        <div class="prio-pill-bar" style="margin-bottom:8px;">
          <button type="button" class="prio-pill-opt active" id="ptRuleBtn_AUTO" onclick="previewPageTypeRuleset('AUTO')">자동 감지</button>
          <button type="button" class="prio-pill-opt" id="ptRuleBtn_PD" onclick="previewPageTypeRuleset('PD')">PD</button>
          <button type="button" class="prio-pill-opt" id="ptRuleBtn_MKTPD" onclick="previewPageTypeRuleset('MKTPD')">MKTPD</button>
          <button type="button" class="prio-pill-opt" id="ptRuleBtn_PF" onclick="previewPageTypeRuleset('PF')">PF</button>
          <button type="button" class="prio-pill-opt" id="ptRuleBtn_PCD" onclick="previewPageTypeRuleset('PCD')">PCD</button>
          <button type="button" class="prio-pill-opt" id="ptRuleBtn_PFS" onclick="previewPageTypeRuleset('PFS')">PFS</button>
          <button type="button" class="prio-pill-opt" id="ptRuleBtn_Offer" onclick="previewPageTypeRuleset('Offer')">Offer</button>
          <button type="button" class="prio-pill-opt" id="ptRuleBtn_Explore" onclick="previewPageTypeRuleset('Explore')">Explore</button>
        </div>
        <div id="ptRulesetPreviewBox" style="font-size:11.5px; color:var(--text-muted); line-height:1.55; background:#11141a; border:1px solid #222834; border-radius:6px; padding:8px 10px;">
          접속한 URL의 페이지 타입(PD · MKTPD · PF · PCD · PFS · Offer · Explore)을 엔진이 자동 인식하여 공통 검사 + 해당 페이지 전용 컴포넌트 룰셋을 함께 실행합니다.
        </div>
      </div>

      <!-- 검사 항목: 장바구니 담기 · 카트 가격 검증 (단독 실행 프리셋 포함) -->
      <div class="scn-check-section" style="border-color:rgba(56,189,248,0.35); background:rgba(14,165,233,0.06);">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap;">
          <div>
            <div style="font-size:13px; font-weight:700; color:#e0f2fe; display:flex; align-items:center; gap:7px; flex-wrap:wrap;">
              <span><i class="fa-solid fa-cart-shopping" style="color:#38bdf8;"></i> 장바구니 담기 · 카트 가격 검증</span>
              <button type="button" class="btn-copy-mini" style="padding:2px 8px; font-size:10.5px; color:#38bdf8; border-color:rgba(56,189,248,0.45);" onclick="applyCartOnlyPresetInModal()" title="하위 링크·표시 상태 검사를 끄고 장바구니 담기 검증만 단독 활성화">🛒 카트 단독 프리셋</button>
              <button type="button" class="btn-copy-mini" style="padding:2px 8px; font-size:10.5px;" onclick="applyAllChecksPresetInModal()" title="모든 검사 항목 다시 켜기">전체 켜기</button>
            </div>
            <div style="font-size:11px; color:var(--text-muted); margin-top:2px;">첫 화면 대표 가격 캡처 → 장바구니 담기(직행·부가상품·/buy/ 무옵션) → 카트 담김 확인·가격 비교 및 카트 화면 캡처</div>
          </div>
          <label class="ws-switch"><input type="checkbox" id="chkScn_cart_check" checked><span class="ws-switch-slider"></span></label>
        </div>
      </div>

      <!-- 검사 항목: 하위 링크 검사 -->
      <div class="scn-check-section">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
          <div>
            <div style="font-size:13px; font-weight:700; color:var(--text);">하위 링크 검사</div>
            <div style="font-size:11px; color:var(--text-muted);">페이지의 모든 링크와 미디어가 제대로 열리는지 봅니다.</div>
          </div>
          <label class="ws-switch"><input type="checkbox" id="chkScn_link_group" checked onchange="toggleScnGroupChildren('link_group')"><span class="ws-switch-slider"></span></label>
        </div>
        <div id="wrapScn_link_group" style="display:grid; grid-template-columns:1fr 1fr; gap:4px 12px;">
          <label class="scn-check-row"><input type="checkbox" id="chkScn_anchor" checked><div><div style="font-size:12px; font-weight:600; color:var(--text);">페이지 안 앵커(#id) 대상</div><div style="font-size:10.5px; color:var(--text-muted);"># 이동 링크가 실제 위치로 가는지 확인</div></div></label>
          <label class="scn-check-row"><input type="checkbox" id="chkScn_external_download" checked><div><div style="font-size:12px; font-weight:600; color:var(--text);">외부 · 다운로드 링크</div><div style="font-size:10.5px; color:var(--text-muted);">매뉴얼 PDF 및 외부 연결 링크 확인</div></div></label>
          <label class="scn-check-row"><input type="checkbox" id="chkScn_cta_landing" checked><div><div style="font-size:12px; font-weight:600; color:var(--text);">이동한 곳이 누른 것과 맞는지</div><div style="font-size:10.5px; color:var(--text-muted);">구매/CTA 클릭 시 404·오류 리다이렉트 검출</div></div></label>
          <label class="scn-check-row"><input type="checkbox" id="chkScn_video_play" checked><div><div style="font-size:12px; font-weight:600; color:var(--text);">동영상 재생</div><div style="font-size:10.5px; color:var(--text-muted);">본문·팝업 동영상 정상 재생 여부 확인</div></div></label>
        </div>
      </div>

      <!-- 검사 항목: 표시 상태 검사 -->
      <div class="scn-check-section">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
          <div>
            <div style="font-size:13px; font-weight:700; color:var(--text);">표시 상태 검사</div>
            <div style="font-size:11px; color:var(--text-muted);">겹침 · 깨진 이미지 · 중복 문구처럼 눈에 보이는 결함을 찾습니다.</div>
          </div>
          <label class="ws-switch"><input type="checkbox" id="chkScn_visual_group" checked onchange="toggleScnGroupChildren('visual_group')"><span class="ws-switch-slider"></span></label>
        </div>
        <div id="wrapScn_visual_group" style="display:grid; grid-template-columns:1fr 1fr; gap:4px 12px;">
          <label class="scn-check-row"><input type="checkbox" id="chkScn_overlap" checked><div><div style="font-size:12px; font-weight:600; color:var(--text);">겹침 (Overlap)</div><div style="font-size:10.5px; color:var(--text-muted);">글자·이미지 침범 및 배경 명암비 불량</div></div></label>
          <label class="scn-check-row"><input type="checkbox" id="chkScn_broken_image" checked><div><div style="font-size:12px; font-weight:600; color:var(--text);">깨진 이미지</div><div style="font-size:10.5px; color:var(--text-muted);">안 뜨는 엑박 및 비정상 축소·확대 이미지</div></div></label>
          <label class="scn-check-row"><input type="checkbox" id="chkScn_blank_area" checked><div><div style="font-size:12px; font-weight:600; color:var(--text);">빈 영역</div><div style="font-size:10.5px; color:var(--text-muted);">흰색·단색 더미로만 방치된 빈 이미지 영역</div></div></label>
          <label class="scn-check-row"><input type="checkbox" id="chkScn_overflow" checked><div><div style="font-size:12px; font-weight:600; color:var(--text);">오버플로 · 레이아웃</div><div style="font-size:10.5px; color:var(--text-muted);">요소 찌그러짐 및 영역 밖 이탈</div></div></label>
          <label class="scn-check-row"><input type="checkbox" id="chkScn_duplicated" checked><div><div style="font-size:12px; font-weight:600; color:var(--text);">중복 콘텐츠</div><div style="font-size:10.5px; color:var(--text-muted);">같은 항목이나 구역이 두 번 이상 노출됨</div></div></label>
          <label class="scn-check-row"><input type="checkbox" id="chkScn_pfs_filter" checked><div><div style="font-size:12px; font-weight:600; color:var(--text);">PFS 필터 · 스펙 교차</div><div style="font-size:10.5px; color:var(--text-muted);">카테고리 필터 조건과 노출 모델 정합성</div></div></label>
        </div>
      </div>

      <!-- 실행 환경 설정 -->
      <div class="scn-check-section" style="margin-bottom:16px;">
        <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
          <div>
            <div style="font-size:11.5px; font-weight:700; color:var(--text-muted); margin-bottom:5px;">실행 브라우저 및 해상도</div>
            <div class="prio-pill-bar">
              <button type="button" class="prio-pill-opt active" id="scnDev_desktop" onclick="setScnModalDevice('desktop')">Chrome 1280×720</button>
              <button type="button" class="prio-pill-opt" id="scnDev_mobile" onclick="setScnModalDevice('mobile')">Mobile 390×844</button>
              <button type="button" class="prio-pill-opt" id="scnDev_both" onclick="setScnModalDevice('both')">PC + Mobile</button>
            </div>
          </div>
          <div>
            <div style="font-size:11.5px; font-weight:700; color:var(--text-muted); margin-bottom:5px;">창 표시 / 병렬 속도</div>
            <div class="prio-pill-bar">
              <button type="button" class="prio-pill-opt active" id="scnHeadlessTrue" onclick="setScnModalHeadless(true)">백그라운드</button>
              <button type="button" class="prio-pill-opt" id="scnHeadlessFalse" onclick="setScnModalHeadless(false)">창 표시</button>
              <button type="button" class="prio-pill-opt" id="scnConc_1" onclick="setScnModalConc(1)">1x</button>
              <button type="button" class="prio-pill-opt active" id="scnConc_2" onclick="setScnModalConc(2)">2x</button>
              <button type="button" class="prio-pill-opt" id="scnConc_3" onclick="setScnModalConc(3)">3x</button>
              <button type="button" class="prio-pill-opt" id="scnConc_4" onclick="setScnModalConc(4)">4x</button>
            </div>
          </div>
        </div>
      </div>

      <div style="display:flex; justify-content:flex-end; gap:8px;">
        <button type="button" class="ws-btn" onclick="closeScenarioCreatorModal()">취소</button>
        <button type="button" class="ws-btn" onclick="submitScenarioModal(false)">저장만 하기</button>
        <button type="button" class="ws-btn primary-blue" onclick="submitScenarioModal(true)"><i class="fa-solid fa-play"></i> 저장하고 검사 시작</button>
      </div>
    </div>
  </div>

  <!-- Collection Create / Edit Modal -->
  <div class="modal-backdrop" id="wsCollectionModal" onclick="if(event.target===this) this.style.display='none';">
    <div class="modal-box" style="max-width:520px;">
      <input type="hidden" id="colModalEditId" value="">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px;">
        <h3 style="font-size:16px; font-weight:800; color:var(--text);">컬렉션 구성</h3>
        <button type="button" class="ws-btn ghost" onclick="document.getElementById('wsCollectionModal').style.display='none'">✕</button>
      </div>
      <div class="input-group">
        <label class="field-label">컬렉션 이름</label>
        <input type="text" id="colModalName" placeholder="예: MKTPD + PD 주간 정기 점검 묶음">
      </div>
      <div class="input-group">
        <label class="field-label">설명 (선택)</label>
        <input type="text" id="colModalDesc" placeholder="컬렉션 실행 목적 입력">
      </div>
      <div class="input-group">
        <label class="field-label">포함할 시나리오 선택</label>
        <div id="colModalScenariosList" style="max-height:240px; overflow-y:auto;"></div>
      </div>
      <div style="display:flex; justify-content:flex-end; gap:8px;">
        <button type="button" class="ws-btn" onclick="document.getElementById('wsCollectionModal').style.display='none'">취소</button>
        <button type="button" class="ws-btn primary-blue" onclick="submitCollectionModal()">컬렉션 저장</button>
      </div>
    </div>
  </div>

  <!-- 2-Column Bug Detail & Triage Modal (Video 1 Kanban Detail Style) -->
  <div class="modal-backdrop" id="wsBugDetailModal" onclick="if(event.target===this) this.style.display='none';">
    <div class="modal-box" style="max-width:860px; padding:22px 24px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:14px; padding-bottom:10px; border-bottom:1px solid var(--card-border);">
        <span id="bmBugId" style="font-family:Consolas,monospace; font-size:12.5px; font-weight:800; color:var(--text-muted);">SSQ-1</span>
        <button type="button" class="ws-btn ghost" onclick="document.getElementById('wsBugDetailModal').style.display='none'">✕ 닫기</button>
      </div>

      <div class="bug-modal-split">
        <!-- Left: Details, Snapshot, Activity & Comments -->
        <div>
          <h3 id="bmTitle" style="font-size:16px; font-weight:800; color:var(--text); line-height:1.4; margin-bottom:8px;">-</h3>
          <div id="bmDetailKr" style="font-size:13px; color:var(--text-muted); line-height:1.5; margin-bottom:12px;"></div>

          <div style="background:#14181f; border:1px solid #252b36; border-radius:7px; padding:10px 12px; margin-bottom:12px; font-size:12px;">
            <div style="margin-bottom:5px;"><span style="color:var(--text-muted);">대상 URL:</span> <a href="#" id="bmPageUrl" style="color:#6ca0dc; text-decoration:none; word-break:break-all;">-</a></div>
            <div><span style="color:var(--text-muted);">감지 영역:</span> <span id="bmMetaLoc" style="color:var(--text);">-</span></div>
          </div>

          <div id="bmSnapshotWrap" style="display:none; margin-bottom:12px;"></div>

          <div style="margin-bottom:12px;">
            <div style="font-size:12px; font-weight:700; color:var(--text-muted); margin-bottom:6px;">코멘트 (@멘션)</div>
            <div id="bmCommentsWrap" style="max-height:140px; overflow-y:auto; margin-bottom:8px;"></div>
            <div style="display:flex; gap:6px;">
              <input type="text" id="bmCommentInput" placeholder="@담당자 코멘트를 입력하세요..." style="padding:7px 10px; font-size:12px;" onkeydown="if(event.key==='Enter') submitBugComment();">
              <button type="button" class="ws-btn" onclick="submitBugComment()">등록</button>
            </div>
          </div>

          <div>
            <div style="font-size:12px; font-weight:700; color:var(--text-muted); margin-bottom:5px;">상태 변경 이력</div>
            <div id="bmActivitiesWrap" style="max-height:120px; overflow-y:auto;"></div>
          </div>
        </div>

        <!-- Right: Verdict, Status, Priority, Assignee, Jira -->
        <div style="background:#14181f; border:1px solid #252b36; border-radius:8px; padding:14px; display:flex; flex-direction:column; gap:12px;">
          <div>
            <div class="field-label">버그 판정</div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:6px;">
              <button type="button" class="ws-btn" onclick="quickBugVerdict(WS_STATE.activeBugModalId, 'real_bug')"><span style="color:#e5534b;">●</span> 실제 버그</button>
              <button type="button" class="ws-btn" onclick="quickBugVerdict(WS_STATE.activeBugModalId, 'not_bug')">🚫 버그 아님</button>
            </div>
          </div>

          <div>
            <label class="field-label">진행 상태</label>
            <select id="bmStatusSelect" style="width:100%; background:#1a1e26; border:1px solid var(--card-border); border-radius:6px; padding:8px 10px; color:var(--text); font-size:12.5px;">
              <option value="backlog">백로그 (발견됨)</option>
              <option value="open">아직 있음 (미해결)</option>
              <option value="resolved">해결됨</option>
              <option value="closed">종료됨</option>
            </select>
          </div>

          <div>
            <label class="field-label">우선순위</label>
            <select id="bmPrioSelect" style="width:100%; background:#1a1e26; border:1px solid var(--card-border); border-radius:6px; padding:8px 10px; color:var(--text); font-size:12.5px;">
              <option value="P0">•••• P0 (긴급)</option>
              <option value="P1">••• P1 (높음)</option>
              <option value="P2">•• P2 (보통)</option>
              <option value="P3">• P3 (낮음)</option>
              <option value="P4">P4 (참고)</option>
            </select>
          </div>

          <div>
            <label class="field-label">담당자</label>
            <input type="text" id="bmAssigneeInput" placeholder="예: 신민철" style="padding:8px 10px; font-size:12.5px;">
          </div>

          <div>
            <label class="field-label">마감 목표일</label>
            <input type="date" id="bmDueDateInput" style="width:100%; background:#1a1e26; border:1px solid var(--card-border); border-radius:6px; padding:7px 10px; color:var(--text); font-size:12.5px;">
          </div>

          <div style="font-size:11.5px; color:var(--text-muted);">연결 시나리오: <strong id="bmScenarioLabel" style="color:var(--text);">-</strong></div>

          <button type="button" class="ws-btn primary-blue" style="width:100%; padding:9px;" onclick="saveBugModalFields()">변경사항 저장</button>

          <div style="border-top:1px solid #252b36; padding-top:10px; display:flex; flex-direction:column; gap:6px;">
            <button type="button" class="ws-btn" style="width:100%;" onclick="document.getElementById('wsBugDetailModal').style.display='none'; openBugJiraDrawer(WS_STATE.activeBugModalId);"><i class="fa-solid fa-ticket-simple"></i> Jira 티켓 등록 / 클론</button>
            <button type="button" class="ws-btn" style="width:100%;" onclick="document.getElementById('wsBugDetailModal').style.display='none'; reverifySingleBugNow(WS_STATE.activeBugModalId);"><i class="fa-solid fa-play" style="color:#3fb950;"></i> 지금 해당 페이지 재확인</button>
          </div>
        </div>
      </div>
    </div>
  </div>

  <!-- Real-Time Execution Console Log Popup Modal -->
  <div class="modal-backdrop" id="ssqConsoleLogModal" style="display:none; z-index:9600;" onclick="if(event.target===this) closeConsoleLogModal()">
    <div class="modal-box" style="width:min(980px, 92vw); max-width:980px; padding:0; background:#11151d; border:1px solid #2b3446; border-radius:12px; overflow:hidden; box-shadow:0 24px 64px rgba(0,0,0,0.65);">
      <div style="display:flex; align-items:center; justify-content:space-between; gap:12px; padding:13px 18px; background:#151a24; border-bottom:1px solid #252d3d; flex-wrap:wrap;">
        <div style="display:flex; align-items:center; gap:9px; flex-wrap:wrap;">
          <span style="width:28px; height:28px; border-radius:7px; background:rgba(56,189,248,0.14); border:1px solid rgba(56,189,248,0.32); display:inline-flex; align-items:center; justify-content:center; color:#38bdf8; font-size:13px;">
            <i class="fa-solid fa-terminal"></i>
          </span>
          <span style="font-size:14.5px; font-weight:800; color:var(--text);">실행 로그 콘솔</span>
          <span id="modalConsoleStatusBadge" class="exec-stat-pill" style="font-size:11px; padding:2px 8px;">대기 중</span>
          <span id="modalConsoleLineCount" style="font-size:11px; color:var(--text-muted); font-family:Consolas,monospace;">0줄</span>
        </div>
        <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
          <label style="display:inline-flex; align-items:center; gap:5px; font-size:11.5px; color:var(--text-muted); cursor:pointer; user-select:none; margin-right:4px;">
            <input type="checkbox" id="chkModalAutoScroll" checked style="accent-color:#3b82f6; width:13px; height:13px;">
            <span>자동 스크롤</span>
          </label>
          <button type="button" class="ws-btn" style="padding:5px 10px; font-size:11.5px;" onclick="copyConsoleLogs()">
            <i class="fa-regular fa-copy"></i> 전체 복사
          </button>
          <button type="button" class="ws-btn" style="padding:5px 10px; font-size:11.5px;" onclick="clearLogs()">
            <i class="fa-regular fa-trash-can"></i> 로그 지우기
          </button>
          <button type="button" class="ws-btn" style="padding:5px 10px; font-size:11.5px;" onclick="closeConsoleLogModal()">
            <i class="fa-solid fa-xmark"></i> 닫기
          </button>
        </div>
      </div>

      <div style="padding:10px 18px; background:#0e121a; border-bottom:1px solid #1e2533; display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
        <div id="modalConsoleStageLabel" style="font-size:11.5px; color:#93c5fd; font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; flex:1; min-width:200px;">
          현재 단계: 대기 중
        </div>
        <input type="text" id="modalConsoleFilterInput" oninput="renderModalConsoleLogs()" placeholder="🔍 로그 키워드 필터 (예: ERROR, Stage 2, URL...)" style="max-width:280px; padding:5px 10px; font-size:11.5px; border-radius:6px; background:#141923; border:1px solid #283142; color:var(--text);">
      </div>

      <div style="padding:14px 18px; background:#0a0d13;">
        <div class="console-logs" id="modalConsoleLogs" style="height:58vh; max-height:64vh; margin:0; background:#070a0f; border:1px solid #1f2736; border-radius:8px; padding:14px 16px; font-family:Consolas,'Malgun Gothic',monospace; font-size:12px; line-height:1.65; color:#d1d5db; overflow-y:auto; white-space:pre-wrap; word-break:break-all;">시스템 준비 완료. 시나리오 [실행]을 누르면 실시간 검증 로그가 표시됩니다.</div>
      </div>
    </div>
  </div>

  <script src="/static/workspace.js?v=21"></script>
  <script>
    let config = { device: 'desktop', headless: true, mode: 'auto', scenario: 'ALL', scenarioName: '', concurrency: 2 };
    let pollingInterval = null;
    let currentAuth = { authenticated: false, profile: null, has_jira_pat: false };
    let adminUsersCache = [];
    let adminPolicyMode = 'manual';
    let latestDefectsCache = [];
    let pendingJiraExactSig = '';
    let isBatchPaused = false;

    let currentActiveTabId = 'tabDashboard';
    let navBackStack = [];
    let navForwardStack = [];

    function updateNavArrowsUI() {
      const bBack = document.getElementById('btnNavBack');
      const bFwd = document.getElementById('btnNavForward');
      if (bBack) {
        bBack.style.opacity = navBackStack.length > 0 ? '1' : '0.35';
        bBack.style.cursor = navBackStack.length > 0 ? 'pointer' : 'default';
      }
      if (bFwd) {
        bFwd.style.opacity = navForwardStack.length > 0 ? '1' : '0.35';
        bFwd.style.cursor = navForwardStack.length > 0 ? 'pointer' : 'default';
      }
    }

    function switchTab(tabId, skipStack) {
      if (!tabId || !document.getElementById(tabId)) return;
      if (!skipStack && tabId !== currentActiveTabId) {
        navBackStack.push(currentActiveTabId);
        if (navBackStack.length > 30) navBackStack.shift();
        navForwardStack = [];
      }
      currentActiveTabId = tabId;
      updateNavArrowsUI();

      document.querySelectorAll('.tab-content').forEach(el => el.classList.remove('active'));
      document.querySelectorAll('.sidebar-menu .menu-item').forEach(el => el.classList.remove('active'));
      document.getElementById(tabId).classList.add('active');
      const titleMap = {
        tabDashboard: '브리핑 홈',
        tabQA: '테스트 워크벤치',
        tabCollections: '배치 스위트',
        tabKanban: '이슈 인스펙터',
        tabRunDetail: '실행 리포트 상세',
        tabHistory: '실행 타임라인',
        tabTeam: '정기 자동화 & 팀 피드',
        tabScenarios: '7대 페이지 룰셋 가이드',
        tabJira: 'Jira 티켓 연동',
        tabAdmin: '멤버 승인 관리'
      };
      const bc = document.getElementById('globalBreadcrumbTitle');
      if (bc && titleMap[tabId]) bc.innerText = titleMap[tabId];
      if (tabId === 'tabDashboard') { document.getElementById('menuDashboard')?.classList.add('active'); loadProjectDashboard(); }
      if (tabId === 'tabQA') { document.getElementById('menuQA')?.classList.add('active'); renderScenarioWorkspaceView(); }
      if (tabId === 'tabCollections') { document.getElementById('menuCollections')?.classList.add('active'); renderCollectionsTab(); }
      if (tabId === 'tabKanban') { document.getElementById('menuKanban')?.classList.add('active'); renderKanbanBoard(); }
      if (tabId === 'tabRunDetail') { document.getElementById('menuHistory')?.classList.add('active'); }
      if (tabId === 'tabHistory') { document.getElementById('menuHistory')?.classList.add('active'); if (skipStack) loadHistoryData(); }
      if (tabId === 'tabTeam') { document.getElementById('menuScheduler')?.classList.add('active'); if (skipStack) loadTeamDashboard(); }
      if (tabId === 'tabScenarios') { if (skipStack) loadScenariosData(); }
      if (tabId === 'tabJira') document.getElementById('menuJira')?.classList.add('active');
      if (tabId === 'tabAdmin') { document.getElementById('menuAdmin')?.classList.add('active'); if (skipStack) loadAdminCenter(); }
    }

    function navGoBack() {
      if (navBackStack.length === 0) return;
      const prevTab = navBackStack.pop();
      navForwardStack.push(currentActiveTabId);
      switchTab(prevTab, true);
    }

    function navGoForward() {
      if (navForwardStack.length === 0) return;
      const nextTab = navForwardStack.pop();
      navBackStack.push(currentActiveTabId);
      switchTab(nextTab, true);
    }

    // Prevent hardware mouse back button from ever navigating back to the Electron data: splash screen
    try {
      window.history.replaceState({ ssqTab: 'tabQA' }, '', window.location.pathname);
      window.history.pushState({ ssqTab: 'tabQA' }, '', window.location.pathname);
      window.addEventListener('popstate', () => {
        window.history.pushState({ ssqTab: currentActiveTabId }, '', window.location.pathname);
        navGoBack();
      });
    } catch(e) {}

    function setDevice(d) {
      config.device = d;
      document.getElementById('btnDeviceDesktop').classList.toggle('active', d === 'desktop');
      document.getElementById('btnDeviceMobile').classList.toggle('active', d === 'mobile');
      const bBoth = document.getElementById('btnDeviceBoth');
      if (bBoth) bBoth.classList.toggle('active', d === 'both');
    }

    function setHeadless(h) {
      config.headless = h;
      document.getElementById('btnHeadless').classList.toggle('active', h === true);
      document.getElementById('btnHeaded').classList.toggle('active', h === false);
    }

    function setMode(m) {
      config.mode = m;
      document.getElementById('btnModeAuto').classList.toggle('active', m === 'auto');
      document.getElementById('btnModeFast').classList.toggle('active', m === 'fast');
    }

    function setConcurrency(c) {
      config.concurrency = c;
      [1, 2, 3, 4].forEach(n => {
        const el = document.getElementById('btnConc' + n);
        if (el) el.classList.toggle('active', n === c);
      });
    }

    function handleFile(file) {
      if (!file) return;
      document.getElementById('dropzone').innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> 파일 읽는 중: ' + file.name;
      const formData = new FormData();
      formData.append('file', file);
      fetch('/api/upload_file', { method: 'POST', body: formData })
        .then(r => r.json())
        .then(data => {
          if (data.urls && data.urls.length > 0) {
            document.getElementById('urlInput').value = data.urls.join('\\n');
            document.getElementById('dropzone').innerHTML = '<i class="fa-solid fa-check" style="color:var(--success)"></i> ' + file.name + ' (' + data.urls.length + '개 URL 로드 완료)';
          } else {
            alert('파일에서 URL을 추출하지 못했습니다.');
            document.getElementById('dropzone').innerHTML = '<i class="fa-solid fa-file-excel"></i> 파일 선택 또는 드래그';
          }
        });
    }

    // Drag and Drop
    const dropzone = document.getElementById('dropzone');
    dropzone.addEventListener('dragover', (e) => { e.preventDefault(); dropzone.style.borderColor = 'var(--primary)'; });
    dropzone.addEventListener('dragleave', () => { dropzone.style.borderColor = '#334155'; });
    dropzone.addEventListener('drop', (e) => {
      e.preventDefault();
      dropzone.style.borderColor = '#334155';
      if (e.dataTransfer.files.length > 0) handleFile(e.dataTransfer.files[0]);
    });

    function startQA(resumeOpts) {
      let urls = [];
      let isResume = false;
      let scnId = '';
      let scnName = '';
      let scnChecks = null;
      let runType = '수동';

      if (resumeOpts && Array.isArray(resumeOpts.urls) && resumeOpts.urls.length > 0) {
        urls = resumeOpts.urls;
        isResume = Boolean(resumeOpts.resume);
        scnId = resumeOpts.scenario_id || '';
        scnName = resumeOpts.scenario_name || '';
        scnChecks = resumeOpts.checks || null;
        runType = resumeOpts.run_type || '수동';
        if (resumeOpts.device) {
          setDevice(resumeOpts.device);
        }
        document.getElementById('urlInput').value = urls.join('\\n');
      } else {
        const urlText = document.getElementById('urlInput').value.trim();
        if (!urlText) {
          showToast('검증할 URL을 입력해 주세요.', 'warning');
          return;
        }
        urls = urlText.split(/[\\r\\n,;]+/).map(u => u.trim()).filter(u => u.startsWith('http'));
        if (urls.length === 0) {
          showToast('올바른 형식(http:// 또는 https://)의 URL이 없습니다.', 'warning');
          return;
        }
        const activeScn = (typeof getActiveScenarioObj === 'function') ? getActiveScenarioObj() : null;
        if (activeScn && !WS_STATE.quickUrlMode) {
          scnId = activeScn.id;
          scnName = activeScn.name;
          scnChecks = activeScn.checks || null;
        }
      }

      if (scnId && typeof WS_STATE !== 'undefined') {
        WS_STATE.quickUrlMode = false;
        WS_STATE.selectedScenarioId = scnId;
        WS_STATE.defectScopeMode = 'scenario';
        const runScnObj = (WS_STATE.scenarios || []).find(s => s.id === scnId);
        if (runScnObj && runScnObj.folder_id) {
          WS_STATE.selectedFolderId = runScnObj.folder_id;
        }
        if (typeof renderScenarioFolderTree === 'function') renderScenarioFolderTree();
      }

      isBatchPaused = false;
      updatePauseBtnUI(false);
      if (WS_STATE.quickUrlMode) setInputCardCollapsed(true, urls.length);
      document.getElementById('checkpointResumeBanner').style.display = 'none';
      const effMode = (resumeOpts && resumeOpts.mode) ? resumeOpts.mode : config.mode;
      document.getElementById('btnRun').disabled = true;
      document.getElementById('btnRun').innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> 실행 중...';
      const cartQuickBtn = document.getElementById('btnRunCartOnly');
      if (cartQuickBtn) cartQuickBtn.disabled = true;
      const heroBtn = document.getElementById('btnScnRunHero');
      if (heroBtn) {
        heroBtn.disabled = true;
        heroBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> 실행 중...';
      }
      const heroCartBtn = document.getElementById('btnScnRunCartOnly');
      if (heroCartBtn) heroCartBtn.disabled = true;
      document.getElementById('statusDot').className = 'status-dot busy';
      document.getElementById('statusText').innerText = (effMode === 'cart_only' ? '🛒 카트 단독 검증 중 (' : '검증 실행 중 (') + urls.length + '개 대상)';
      document.getElementById('progressCard').style.display = 'block';
      document.getElementById('batchRemoteControls').style.display = 'flex';
      document.getElementById('defectsCard').style.display = 'block';
      if (!isResume) {
        document.getElementById('defectList').innerHTML = '<div style="color:var(--text-muted); padding:10px; text-align:center;">실시간 검증 중... 완료된 페이지부터 결함이 즉시 여기에 추가됩니다.</div>';
        document.getElementById('btnOpenReport').style.display = 'none';
      }

      fetch('/api/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          urls: urls,
          device: config.device,
          headless: config.headless,
          mode: effMode,
          scenario: config.scenario || 'ALL',
          scenario_id: scnId,
          scenario_name: scnName,
          checks: scnChecks,
          run_type: runType,
          concurrency: config.concurrency || 2,
          resume: isResume
        })
      }).then(r => r.json()).then(res => {
        if (res.status === 'started') {
          if (pollingInterval) clearInterval(pollingInterval);
          pollingInterval = setInterval(pollState, 1000);
        } else {
          showToast('오류: ' + res.message, 'error');
          resetUI();
        }
      });
    }

    function pollState() {
      fetch('/api/status')
        .then(r => r.json())
        .then(st => {
          document.getElementById('progressBar').style.width = st.progress + '%';
          document.getElementById('progressPercentText').innerText = st.progress + '%';
          document.getElementById('currentStageText').innerText = st.current_stage || '검증 수행 중...';

          if (st.logs && st.logs.length > 0) {
            const logsEl = document.getElementById('consoleLogs');
            logsEl.innerText = st.logs.join('\\n');
            logsEl.scrollTop = logsEl.scrollHeight;
            const prevEl = document.getElementById('consoleLastLinePreview');
            if (prevEl) prevEl.innerText = st.logs[st.logs.length - 1];
          }
          if (typeof syncConsoleLogsState === 'function') syncConsoleLogsState(st);

          document.getElementById('statCritical').innerText = st.summary.critical;
          document.getElementById('statHigh').innerText = st.summary.high;
          document.getElementById('statMedium').innerText = st.summary.medium;
          document.getElementById('statLow').innerText = st.summary.low;

          if (st.defects && st.defects.length > 0) {
            document.getElementById('defectsCard').style.display = 'block';
            renderDefects(st.defects);
          }

          if (st.latest_report_filename) {
            const rBtn = document.getElementById('btnOpenReport');
            rBtn.href = '/reports/' + encodeURIComponent(st.latest_report_filename);
            rBtn.style.display = 'inline-flex';
          }

          if (st.status === 'completed' || st.status === 'error') {
            clearInterval(pollingInterval);
            resetUI(st.status === 'completed');
          }
        });
    }

    function resetUI(isSuccess) {
      document.getElementById('btnRun').disabled = false;
      document.getElementById('btnRun').innerHTML = '<i class="fa-solid fa-play"></i> 검사 시작';
      const cartQuickBtn = document.getElementById('btnRunCartOnly');
      if (cartQuickBtn) cartQuickBtn.disabled = false;
      const heroBtn = document.getElementById('btnScnRunHero');
      if (heroBtn) {
        heroBtn.disabled = false;
        heroBtn.innerHTML = '<i class="fa-solid fa-play"></i> 실행';
      }
      const heroCartBtn = document.getElementById('btnScnRunCartOnly');
      if (heroCartBtn) heroCartBtn.disabled = false;
      document.getElementById('statusDot').className = 'status-dot';
      document.getElementById('statusText').innerText = isSuccess ? '최근 시나리오 실행 완료' : '대기 중';
      document.getElementById('batchRemoteControls').style.display = 'none';
      loadCheckpointBanner();
      renderUrlPresetsPanel();
      loadHistoryData();
      if (typeof loadWorkspaceBootstrap === 'function') loadWorkspaceBootstrap(true);
    }

    let activeSeverityFilter = 'all';
    let activeCategoryFilter = 'all';
    let expandAllDefects = false;
    let expandedDefectSigs = new Set();
    let selectedDefectSigs = new Set();
    let lastRenderedJsonHash = '';

    function renderDefects(defects, forceRender) {
      latestDefectsCache = defects || [];
      // Avoid unnecessary DOM rebuilds during 1s polling if nothing changed
      const currHash = JSON.stringify(
        latestDefectsCache.map(d => [d.exact_sig, d.jira_title, d.diff_status, d.jira_stamped_key])
      ) + '|' + activeSeverityFilter + '|' + activeCategoryFilter;
      if (!forceRender && currHash === lastRenderedJsonHash && document.getElementById('defectList').children.length > 0) {
        return;
      }
      lastRenderedJsonHash = currHash;

      // Populate URL filter dropdown if multiple URLs
      const urlSel = document.getElementById('defectUrlFilter');
      if (urlSel) {
        const uniqueUrls = Array.from(new Set(latestDefectsCache.map(d => d.page_url).filter(Boolean)));
        if (uniqueUrls.length > 1) {
          const prevVal = urlSel.value || 'all';
          urlSel.style.display = 'inline-block';
          urlSel.innerHTML = `<option value="all">전체 URL (${uniqueUrls.length}개 페이지)</option>` +
            uniqueUrls.map(u => `<option value="${escapeHtml(u)}">${escapeHtml(u.replace(/^https?:\/\/(www\.)?samsung\.com/, ''))}</option>`).join('');
          if (uniqueUrls.includes(prevVal)) urlSel.value = prevVal;
        } else {
          urlSel.style.display = 'none';
          urlSel.value = 'all';
        }
      }

      const container = document.getElementById('defectList');
      container.innerHTML = '';
      if (!defects || defects.length === 0) {
        document.getElementById('filteredCountBadge').innerText = '';
        updateBulkActionBar();
        container.innerHTML = '<div style="color:var(--success); padding:18px; font-weight:700; text-align:center;"><i class="fa-solid fa-circle-check"></i> 검출된 가이드 결함이 없습니다. (모든 검증 PASS)</div>';
        return;
      }

      const q = ((document.getElementById('defectSearchInput') || {}).value || '').trim().toLowerCase();
      const selectedUrl = (urlSel && urlSel.style.display !== 'none') ? urlSel.value : 'all';

      let visibleCount = 0;
      defects.forEach((d, idx) => {
        const sevClass = (d.severity || 'low').toLowerCase();
        const sigKey = d.exact_sig || ('idx_' + idx);
        const src = (d.source || '').toLowerCase();
        const title = (d.jira_title || '').toLowerCase();
        const cat = (d.category_key || '').toLowerCase();
        const isVisualDefect = src.includes('visual') || cat.includes('image') || cat.includes('video') ||
                               title.includes('tiny video') || title.includes('collapsed') || title.includes('render failure') ||
                               title.includes('alt text') || title.includes('overlap');

        // Apply interactive filters
        if (activeSeverityFilter !== 'all' && sevClass !== activeSeverityFilter) return;
        if (activeCategoryFilter === 'new' && d.diff_status !== 'new') return;
        if (activeCategoryFilter === 'visual' && !isVisualDefect) return;
        if (activeCategoryFilter === 'link' && isVisualDefect) return;
        if (selectedUrl !== 'all' && d.page_url !== selectedUrl) return;
        if (q) {
          const hay = `${d.jira_title || ''} ${d.detail_kr || ''} ${d.section_title || ''} ${d.target_text || ''} ${d.page_url || ''}`.toLowerCase();
          if (!hay.includes(q)) return;
        }
        visibleCount++;

        const isExpanded = expandAllDefects || expandedDefectSigs.has(sigKey);
        const isChecked = selectedDefectSigs.has(sigKey);
        const item = document.createElement('div');
        item.className = 'defect-item ' + sevClass + (isExpanded ? ' expanded' : '');
        item.dataset.sig = sigKey;

        // 1. Build Location Box
        let locationBoxHtml = '';
        const locParts = [];
        const dummyContexts = ['Main Body', 'Main Body Component', 'CSS BG Section', '배경 이미지 섹션', 'Default', '비디오 썸네일', '비디오 컴포넌트', '동영상 컴포넌트', 'Video Player', '팝업 비디오'];
        let displaySection = d.section_title;
        if ((!displaySection || dummyContexts.includes(displaySection)) && d.component && !dummyContexts.includes(d.component) && !d.component.startsWith('pd') && !d.component.startsWith('div')) {
          displaySection = d.component;
        }
        if (d.is_breadcrumb || (displaySection && displaySection.toLowerCase().includes('breadcrumb'))) {
          locParts.push(`<div class="loc-chip" style="grid-column: 1 / -1;"><span class="loc-chip-label">📍 위치 영역:</span> <strong class="loc-chip-val" style="color:#38bdf8; font-size:13px;"><i class="fa-solid fa-folder-tree"></i> 브레드크럼 (Breadcrumb - 하단 페이지 경로 네비게이션)</strong></div>`);
          if (displaySection && !displaySection.startsWith('Breadcrumb')) {
            locParts.push(`<div class="loc-chip"><span class="loc-chip-label">경로:</span> <code>${escapeHtml(displaySection)}</code></div>`);
          }
        } else if (displaySection && !dummyContexts.includes(displaySection)) {
          locParts.push(`<div class="loc-chip" style="grid-column: 1 / -1;"><span class="loc-chip-label">📍 섹션 명칭 / 헤드라인:</span> <strong class="loc-chip-val" style="color:#60a5fa; font-size:13px;">${escapeHtml(displaySection)}</strong></div>`);
        }
        if (d.position_str) {
          locParts.push(`<div class="loc-chip"><span class="loc-chip-label">📏 화면 위치:</span> <strong class="loc-chip-val pos-highlight">${escapeHtml(d.position_str)}</strong></div>`);
        }
        if (d.parent_id) {
          locParts.push(`<div class="loc-chip"><span class="loc-chip-label">🆔 부모 영역 ID:</span> <code>#${escapeHtml(d.parent_id)}</code></div>`);
        }
        if (d.component && !d.is_breadcrumb) {
          locParts.push(`<div class="loc-chip"><span class="loc-chip-label">⚙️ 컴포넌트:</span> <code>${escapeHtml(d.component)}</code></div>`);
        }
        const nonDomTargets = ['Collapsed UI Component', 'CSS BG Section', 'Alt 없음', 'Image', 'Video', '배경 이미지 섹션', 'Background Image', 'Default'];
        if (d.target_text && d.target_text !== d.jira_title && !nonDomTargets.includes(d.target_text)) {
          const targetLabel = d.is_breadcrumb ? '🍞 브레드크럼 타겟 링크:' : '🎯 대상 요소/텍스트:';
          locParts.push(`<div class="loc-chip" style="grid-column: 1 / -1;"><span class="loc-chip-label">${targetLabel}</span> <strong>${escapeHtml(d.target_text)}</strong></div>`);
        } else if (d.img_src) {
          locParts.push(`<div class="loc-chip" style="grid-column: 1 / -1;"><span class="loc-chip-label">🎯 대상 요소:</span> <strong>이미지 (클릭 시 해당 섹션 헤드라인 위치로 스크롤)</strong></div>`);
        }

        if (locParts.length > 0) {
          locationBoxHtml = `
            <div class="defect-location-box">
              <div class="loc-box-title"><i class="fa-solid fa-location-dot"></i> 정확한 결함 위치 안내</div>
              <div class="loc-grid">${locParts.join('')}</div>
            </div>
          `;
        }

        // 2. Build Image / Red-Box Evidence Preview Box
        let imgPreviewHtml = '';
        if (d.img_src && (d.img_src.startsWith('http://') || d.img_src.startsWith('https://') || d.img_src.startsWith('/reports/'))) {
          const isEvidenceCrop = d.img_src.startsWith('/reports/screenshots/evidence_');
          let assetKeyword = '';
          if (!isEvidenceCrop) {
            try {
              const uObj = new URL(d.img_src);
              const pathParts = uObj.pathname.split('/');
              const lastPart = pathParts[pathParts.length - 1] || '';
              const m = lastPart.match(/([a-zA-Z0-9_\-]+)/);
              if (m && m[1].length >= 5) assetKeyword = m[1];
            } catch(e) {}
            if (!assetKeyword) {
              const m2 = d.img_src.match(/([a-zA-Z0-9_\-]{8,})/);
              if (m2) assetKeyword = m2[1];
            }
          }

          imgPreviewHtml = `
            <div class="defect-img-box">
              <div class="img-box-header"><i class="fa-solid fa-camera"></i> ${isEvidenceCrop ? '결함 발생 부위 자동 캡처 (빨간 박스 표시)' : '결함 대상 이미지 미리보기'}</div>
              <div class="img-box-body">
                <a href="${escapeHtml(d.img_src)}" target="_blank" title="새 탭에서 크게 보기">
                  <img src="${escapeHtml(d.img_src)}" class="defect-thumb" style="${isEvidenceCrop ? 'max-height:130px; max-width:240px; border-color:#ef4444;' : ''}" alt="Target Image" onerror="this.parentElement.style.display='none'" />
                </a>
                <div class="img-box-meta">
                  <div class="img-url-text">${isEvidenceCrop ? '자동 촬영된 결함 현장 스냅샷' : escapeHtml(d.img_src)}</div>
                  <div style="display: flex; gap: 8px; align-items: center; margin-top: 6px; flex-wrap: wrap;">
                    <a href="${escapeHtml(d.img_src)}" target="_blank" class="btn-thumb-view"><i class="fa-solid fa-arrow-up-right-from-square"></i> ${isEvidenceCrop ? '캡처 원본 크게 열기' : '원본 이미지 새 탭 열기'}</a>
                    ${assetKeyword ? `
                      <button type="button" class="btn-action" style="font-size: 11px; padding: 4px 8px;" onclick="copyText('${escapeHtml(assetKeyword)}', '파일 키워드가 복사되었습니다: ${escapeHtml(assetKeyword)}')">
                        <i class="fa-regular fa-copy"></i> 파일 키워드 (${escapeHtml(assetKeyword)}) 복사
                      </button>
                    ` : ''}
                  </div>
                </div>
              </div>
            </div>
          `;
        }

        // 3. Build CTA URL Box
        let ctaUrlBoxHtml = '';
        const isRealHttp = (u) => typeof u === 'string' && (u.startsWith('http://') || u.startsWith('https://'));

        if (!isVisualDefect && (isRealHttp(d.start_url) || isRealHttp(d.final_url))) {
          const isDiff = Boolean(d.start_url && d.final_url && d.start_url !== d.final_url);
          ctaUrlBoxHtml = `
            <div class="defect-cta-box">
              <div class="cta-box-title"><i class="fa-solid fa-route"></i> CTA 랜딩 URL 상세 경로</div>
              ${isRealHttp(d.start_url) ? `
                <div class="cta-url-row start">
                  <span class="cta-url-badge badge-start"><i class="fa-solid fa-link"></i> CTA 시작 주소 <span class="cta-sublabel">(클릭 전 원래 링크)</span></span>
                  <div class="cta-url-content">
                    <a href="${escapeHtml(d.start_url)}" target="_blank" class="cta-url-link" title="새 탭으로 열기">${escapeHtml(d.start_url)}</a>
                    <button class="btn-copy-mini" onclick="copyText('${escapeHtml(d.start_url)}', 'CTA 시작 주소가 복사되었습니다!')"><i class="fa-solid fa-copy"></i> 복사</button>
                  </div>
                </div>
              ` : ''}
              ${isRealHttp(d.final_url) ? `
                <div class="cta-url-row final">
                  <span class="cta-url-badge badge-final"><i class="fa-solid fa-arrow-right-to-bracket"></i> 실제로 나오는 주소 <span class="cta-sublabel">(클릭 후 최종 도달)</span>${isDiff ? '<span class="tag-redirect-pill">리다이렉트 발생</span>' : ''}</span>
                  <div class="cta-url-content">
                    <a href="${escapeHtml(d.final_url)}" target="_blank" class="cta-url-link final-link" title="새 탭으로 열기">${escapeHtml(d.final_url)}</a>
                    <button class="btn-copy-mini" onclick="copyText('${escapeHtml(d.final_url)}', '실제 랜딩 주소가 복사되었습니다!')"><i class="fa-solid fa-copy"></i> 복사</button>
                  </div>
                </div>
              ` : ''}
            </div>
          `;
        }

        const jiraStampHtml = d.jira_stamped_key
          ? `<a href="${escapeHtml(d.jira_stamped_url || '#')}" target="_blank" onclick="event.stopPropagation();" style="background:rgba(16,185,129,0.18); color:#34d399; border:1px solid rgba(16,185,129,0.45); padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; text-decoration:none;"><i class="fa-solid fa-check-double"></i> ${escapeHtml(d.jira_stamped_key)} ↗</a>`
          : '';
        const diffBadgeHtml = d.diff_status === 'new'
          ? `<span style="background:rgba(239,68,68,0.2); color:#fca5a5; border:1px solid rgba(239,68,68,0.45); padding:2px 7px; border-radius:999px; font-size:10.5px; font-weight:700;">🆕 신규</span>`
          : (d.diff_status === 'persistent'
              ? `<span style="background:rgba(245,158,11,0.16); color:#fbbf24; border:1px solid rgba(245,158,11,0.4); padding:2px 7px; border-radius:999px; font-size:10.5px; font-weight:700;">🔁 미해결</span>`
              : '');
        const secShortBadge = (displaySection && !dummyContexts.includes(displaySection))
          ? `<span style="font-size:11px; color:#949ba8; background:#252830; border:1px solid #313540; padding:1px 7px; border-radius:4px; max-width:220px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(displaySection)}</span>`
          : '';

        const devStr = String(d.device || '');
        const hasMoDev = /mobile|\bmo\b/i.test(devStr);
        const hasPcDev = /desktop|\bpc\b/i.test(devStr) || !hasMoDev;
        const pcRowBadge = `<span style="background:rgba(59,130,246,0.14); color:#93c5fd; border:1px solid rgba(96,165,250,0.36); padding:1px 6px; border-radius:4px; font-size:10px; font-weight:800; white-space:nowrap;"><i class="fa-solid fa-desktop" style="font-size:9px;"></i> PC</span>`;
        const moRowBadge = `<span style="background:rgba(168,85,247,0.2); color:#e9d5ff; border:1px solid rgba(192,132,252,0.5); padding:1px 6px; border-radius:4px; font-size:10px; font-weight:800; white-space:nowrap;"><i class="fa-solid fa-mobile-screen" style="font-size:9px;"></i> MO</span>`;
        const devRowBadge = (hasPcDev && hasMoDev)
          ? `<span style="display:inline-flex; align-items:center; gap:4px;">${pcRowBadge}${moRowBadge}</span>`
          : (hasMoDev ? moRowBadge : pcRowBadge);

        item.innerHTML = `
          <div class="defect-summary-row" onclick="toggleDefectCardExpand('${escapeHtml(sigKey)}', this.parentElement)">
            <div class="defect-summary-left">
              <input type="checkbox" class="defect-chk" ${isChecked ? 'checked' : ''} onclick="event.stopPropagation(); toggleSelectDefect('${escapeHtml(sigKey)}', this.checked)" style="accent-color:#4b6584; width:14px; height:14px; cursor:pointer;">
              <span class="defect-badge badge-${sevClass}">${d.severity || 'INFO'}</span>
              ${devRowBadge}
              ${diffBadgeHtml}
              ${jiraStampHtml}
              <span class="defect-title" style="font-size:13px;">${escapeHtml(d.jira_title || d.summary_en || '이슈')}</span>
              ${secShortBadge}
            </div>
            <div class="defect-summary-right" onclick="event.stopPropagation();">
              ${d.location_url ? `<button type="button" class="btn-action" style="padding:4px 9px; font-size:11.5px;" onclick="openLiveUrl('${escapeHtml(d.location_url)}')" title="라이브 페이지 결함 위치로 바로 이동"><i class="fa-solid fa-arrow-up-right-from-square" style="font-size:10px; opacity:0.8;"></i> 위치 이동</button>` : ''}
              <button type="button" class="btn-action" style="padding:4px 9px; font-size:11.5px;" onclick="copyDefectJira(${idx})" title="Jira 포맷 클립보드 복사"><i class="fa-regular fa-copy" style="opacity:0.8;"></i> 복사</button>
              <button type="button" class="btn-action" style="padding:4px 9px; font-size:11.5px;" onclick="fillJiraFromIdx(${idx})" title="우측 슬라이드 창에서 즉시 Jira 티켓 등록">Jira 등록</button>
              <i class="fa-solid fa-chevron-down defect-chevron" onclick="toggleDefectCardExpand('${escapeHtml(sigKey)}', this.closest('.defect-item'))" title="상세 정보 펼치기/접기"></i>
            </div>
          </div>

          <div class="defect-detail-drawer">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
              <div class="defect-desc"><i class="fa-solid fa-circle-exclamation" style="color:var(--${sevClass}); margin-right:4px;"></i>${escapeHtml(d.detail_kr || d.description || '')}</div>
              <span style="font-size:11.5px; color:var(--text-muted);">${d.source || 'UI QA'}${d.device ? ` • <strong style="color:${d.device === 'Mobile' ? '#c084fc' : '#60a5fa'}">${d.device}</strong>` : ''}</span>
            </div>
            ${locationBoxHtml}
            ${imgPreviewHtml}
            ${ctaUrlBoxHtml}
            <div class="defect-actions" style="flex-wrap:wrap; padding-top:4px;">
              <button class="btn-action" onclick="copyDefectJira(${idx})"><i class="fa-solid fa-copy"></i> Jira 전체 본문 복사</button>
              <button class="btn-action" onclick="fillJiraFromIdx(${idx})"><i class="fa-solid fa-paper-plane"></i> 우측 Jira 슬라이드 창으로 열기</button>
              <button class="btn-action" onclick="manualStampJira(${idx})" title="수동으로 등록한 Jira 티켓 번호 매핑"><i class="fa-solid fa-tag"></i> ${d.jira_stamped_key ? '티켓번호 변경' : '등록완료 도장 찍기'}</button>
              <button class="btn-action" style="border-color:rgba(148,163,184,0.35); color:#94a3b8;" onclick="ignoreDefectByIdx(${idx})" title="정상 디자인으로 등록하여 앞으로 자동 제외"><i class="fa-solid fa-eye-slash"></i> 정상 디자인 (오탐 무시)</button>
              ${d.location_url ? `<a class="btn-action highlight" href="${escapeHtml(d.location_url)}" target="_blank" onclick="openLiveUrl('${escapeHtml(d.location_url)}'); return false;"><i class="fa-solid fa-crosshairs"></i> 라이브 페이지 위치로 이동</a>` : ''}
            </div>
          </div>
        `;
        container.appendChild(item);
      });

      const fBadge = document.getElementById('filteredCountBadge');
      if (fBadge) {
        fBadge.innerText = visibleCount < defects.length
          ? `(필터됨: ${visibleCount} / 전체 ${defects.length}건)`
          : `(총 ${defects.length}건 • 클릭하여 상세 펼침)`;
      }
      if (visibleCount === 0) {
        container.innerHTML = '<div style="color:var(--text-muted); padding:20px; text-align:center;">선택한 필터/검색 조건과 일치하는 결함이 없습니다. <button class="btn-copy-mini" style="margin-left:8px;" onclick="resetAllDefectFilters()">필터 초기화</button></div>';
      }
      updateBulkActionBar();
    }

    function copyDefectJira(idx) {
      const d = latestDefectsCache[idx];
      if (!d) return;
      copyText(d.jira_full || d.jira_title || '', 'Jira 티켓 내용이 클립보드에 복사되었습니다!');
    }

    function fillJiraFromIdx(idx) {
      const d = latestDefectsCache[idx];
      if (!d) return;
      if (d.jira_stamped_key) {
        if (!confirm(`⚠️ 이 결함은 이미 Jira 티켓 [${d.jira_stamped_key}] 으로 등록 완료 표시되어 있습니다.\\n그래도 중복 등록을 위해 Jira 창으로 가져오시겠습니까?`)) {
          return;
        }
      }
      pendingJiraExactSig = d.exact_sig || '';
      // Also populate tabJira in background and open the sleek slide-over drawer!
      document.getElementById('jiraSummary').value = d.jira_title || d.summary_en || '';
      document.getElementById('jiraDescription').value = d.jira_full || d.jira_title || '';
      if (d.location_url) document.getElementById('jiraTargetUrl').value = d.location_url;
      openJiraSlideDrawer(idx);
    }

    async function manualStampJira(idx) {
      const d = latestDefectsCache[idx];
      if (!d || !d.exact_sig) return;
      const currentKey = d.jira_stamped_key || '';
      const inputKey = await openSsqInputModal({
        title: 'Jira 티켓 번호 매핑',
        subtitle: '연결할 티켓 번호를 입력하세요 (비워두고 확인 시 해제됩니다).',
        label: 'Jira 티켓 키',
        placeholder: '예: SMN-12345',
        defaultValue: currentKey,
      });
      if (inputKey === null) return;
      fetch('/api/triage/jira_stamp', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ exact_sig: d.exact_sig, ticket_key: inputKey.trim(), jira_title: d.jira_title || '' })
      }).then(r => r.json()).then(() => {
        pollState();
        if (typeof loadWorkspaceBootstrap === 'function') loadWorkspaceBootstrap(true);
      });
    }

    function ignoreDefectByIdx(idx) {
      const d = latestDefectsCache[idx];
      if (!d) return;
      if (!confirm(`[정상 디자인 제외]\\n"${d.jira_title || '이 항목'}"\\n\\n이 요소를 정상 디자인으로 등록하여 목록에서 숨기고, 다음 검사부터 자동으로 건너뛰시겠습니까?\\n(상단 [무시 규칙 관리]에서 언제든 복원할 수 있습니다)`)) {
        return;
      }
      fetch('/api/triage/ignore', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ defect: d })
      }).then(r => r.json()).then(res => {
        if (res.status === 'success') {
          loadIgnoreBadgeCount();
          pollState();
        }
      });
    }

    function openLiveUrl(url) {
      if (!url) return;
      fetch('/api/open_browser', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: url })
      }).catch(err => {
        window.open(url, '_blank');
      });
    }

    function fillJiraTab(summary, full, url) {
      switchTab('tabJira');
      document.getElementById('jiraSummary').value = summary;
      document.getElementById('jiraDescription').value = full;
      if (url) document.getElementById('jiraTargetUrl').value = url;
    }

    function sendDefectsToJiraTab() {
      fetch('/api/status').then(r => r.json()).then(st => {
        if (!st.defects || st.defects.length === 0) {
          alert('전송할 결함이 없습니다.');
          return;
        }
        const first = st.defects[0];
        fillJiraTab(first.jira_title || first.summary_en, first.jira_full || first.jira_title, first.location_url);
      });
    }

    function submitJira() {
      const summary = document.getElementById('jiraSummary').value.trim();
      const description = document.getElementById('jiraDescription').value.trim();
      const targetUrl = document.getElementById('jiraTargetUrl').value.trim();
      const sourceKey = document.getElementById('jiraSourceKey').value.trim();
      const pat = document.getElementById('jiraPat').value.trim();

      if (!summary) {
        alert('Jira 제목을 입력해 주세요.');
        return;
      }

      const btn = document.getElementById('btnCreateJira');
      const resMsg = document.getElementById('jiraResultMsg');
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Jira 등록 중...';
      resMsg.innerText = '';

      fetch('/api/jira/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          summary: summary,
          description: description,
          target_url: targetUrl,
          source_key: sourceKey,
          pat: pat,
          exact_sig: pendingJiraExactSig
        })
      }).then(r => r.json()).then(res => {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-paper-plane"></i> Jira 티켓 즉시 등록 (Create Issue)';
        if (res.status === 'success') {
          resMsg.style.color = 'var(--success)';
          resMsg.innerHTML = '🎉 등록 성공! 생성된 티켓: <a href="' + res.ticket_url + '" target="_blank" style="color:var(--accent);">' + res.ticket_key + '</a> (결함 카드에 등록완료 도장이 자동 표시되었습니다)';
          pollState();
        } else {
          resMsg.style.color = 'var(--danger)';
          resMsg.innerText = '❌ 등록 실패: ' + res.message;
        }
      }).catch(err => {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-paper-plane"></i> Jira 티켓 즉시 등록 (Create Issue)';
        resMsg.style.color = 'var(--danger)';
        resMsg.innerText = '오류: ' + err;
      });
    }

    // Load History Data + Render SyncETA Execution Distribution Grass Grid
    function renderGrassGridAndTable(records) {
      const list = records || [];
      const total = list.length;
      const passCnt = list.filter(r => !r.summary || (r.summary.total || 0) === 0).length;
      const failCnt = total - passCnt;
      const rate = total > 0 ? Math.round((passCnt / total) * 100) : 0;

      ['qa', 'hist'].forEach(prefix => {
        const totEl = document.getElementById(prefix + 'GrassTotalPill');
        const pEl = document.getElementById(prefix + 'GrassPassCount');
        const fEl = document.getElementById(prefix + 'GrassFailCount');
        if (totEl) totEl.innerText = `총 ${total} 건`;
        if (pEl) pEl.innerText = passCnt;
        if (fEl) fEl.innerText = failCnt;
      });
      const rTxt = document.getElementById('qaGrassRateText');
      const rBar = document.getElementById('qaGrassRateBar');
      const numEl = document.getElementById('qaHistoryTotalNum');
      if (rTxt) rTxt.innerText = rate + '%';
      if (rBar) rBar.style.width = rate + '%';
      if (numEl) numEl.innerText = total;

      // Build 266-cell Grass Grid (38 cols x 7 rows), filling latest runs at the bottom-right like SyncETA!
      const totalCells = 266;
      const recentSlice = list.slice(0, totalCells).reverse();
      const emptyCount = Math.max(0, totalCells - recentSlice.length);
      let cellsHtml = '';
      for (let i = 0; i < emptyCount; i++) {
        cellsHtml += '<div class="grass-cell"></div>';
      }
      recentSlice.forEach(rec => {
        const defCount = rec.summary ? (rec.summary.total || 0) : 0;
        const cls = rec.stopped ? 'stopped' : (defCount === 0 ? 'pass' : 'fail');
        const firstU = (rec.urls && rec.urls[0]) ? rec.urls[0] : '-';
        const tip = `${rec.timestamp || ''} | ${firstU} | ${defCount === 0 ? '성공 (0건)' : '결함 ' + defCount + '건'}`;
        const clickAttr = rec.report_filename ? `onclick="window.open('/reports/${encodeURIComponent(rec.report_filename)}', '_blank')"` : '';
        cellsHtml += `<div class="grass-cell ${cls}" title="${escapeHtml(tip)}" ${clickAttr}></div>`;
      });

      ['qaExecGrassGrid', 'histExecGrassGrid'].forEach(gId => {
        const gEl = document.getElementById(gId);
        if (gEl) gEl.innerHTML = cellsHtml;
      });

      const rowsHtml = list.length === 0
        ? '<tr><td colspan="6" style="text-align:center; padding:20px; color:var(--text-muted);">실행 기록이 없습니다.</td></tr>'
        : list.slice(0, 50).map(rec => {
            const defTotal = rec.summary ? (rec.summary.total || 0) : 0;
            const statusDotHtml = defTotal === 0
              ? `<span style="color:#10b981; font-weight:700;"><span style="margin-right:6px;">●</span>성공</span>`
              : `<span style="color:#ef4444; font-weight:700;"><span style="margin-right:6px;">●</span>실패 <span style="font-size:11px; color:var(--text-muted);">(${defTotal}건)</span></span>`;
            const c = rec.summary ? `${rec.summary.critical}/${rec.summary.high}/${rec.summary.medium}/${rec.summary.low}` : '0/0/0/0';
            const shortUrl = rec.urls && rec.urls.length > 0 ? (rec.urls[0].length > 48 ? rec.urls[0].substring(0, 48) + '...' : rec.urls[0]) : '-';
            const moreBadge = rec.urls && rec.urls.length > 1 ? ` <span style="font-size:11px; background:#232832; padding:2px 5px; border-radius:4px;">+${rec.urls.length - 1}개</span>` : '';
            const envText = rec.device === 'mobile' ? 'Chrome Mobile (360×800)' : (rec.device === 'both' ? 'Chrome PC + Mobile' : 'Chrome 1280×720');
            return `
              <tr>
                <td>${statusDotHtml}</td>
                <td style="font-weight:600;">${escapeHtml(rec.timestamp || '-')}</td>
                <td title="${escapeHtml((rec.urls || []).join('\\n'))}"><a href="${escapeHtml((rec.urls || ['#'])[0])}" target="_blank" style="color:var(--text); text-decoration:none;">${escapeHtml(shortUrl)}</a>${moreBadge}</td>
                <td style="color:var(--text-muted);">${envText}</td>
                <td style="font-family:Consolas,monospace; font-size:12px;">${c}</td>
                <td>
                  ${rec.report_filename ? `<a href="/reports/${encodeURIComponent(rec.report_filename)}" target="_blank" class="btn-copy-mini" style="text-decoration:none;"><i class="fa-regular fa-file-lines"></i> 리포트</a>` : '-'}
                </td>
              </tr>
            `;
          }).join('');

      ['qaInlineHistoryBody', 'historyTableBody'].forEach(tbId => {
        const tb = document.getElementById(tbId);
        if (tb) tb.innerHTML = rowsHtml;
      });
    }

    function loadHistoryData() {
      fetch('/api/history')
        .then(r => r.json())
        .then(records => {
          if (typeof renderScopedGrassAndTable === 'function') {
            renderScopedGrassAndTable(records || [], {
              mode: (typeof WS_STATE !== 'undefined' && WS_STATE.histGrassMode) || 'run',
              gridId: 'histExecGrassGrid',
              tbodyId: 'historyTableBody',
              totalPillId: 'histGrassTotalPill',
              passCntId: 'histGrassPassCount',
              failCntId: 'histGrassFailCount',
              rateTxtId: '',
              rateBarId: '',
              totalNumId: '',
            });
            if (typeof WS_STATE !== 'undefined' && WS_STATE.quickUrlMode) {
              renderScopedGrassAndTable(records || [], {
                mode: WS_STATE.scnGrassMode || 'run',
                gridId: 'qaExecGrassGrid',
                tbodyId: 'qaInlineHistoryBody',
                totalPillId: 'qaGrassTotalPill',
                passCntId: 'qaGrassPassCount',
                failCntId: 'qaGrassFailCount',
                rateTxtId: 'qaGrassRateText',
                rateBarId: 'qaGrassRateBar',
                totalNumId: 'qaHistoryTotalNum',
              });
            }
          } else {
            renderGrassGridAndTable(records || []);
          }
        }).catch(() => {});
    }

    function openSchedulerSection() {
      switchTab('tabTeam');
      document.querySelectorAll('.sidebar-menu .menu-item').forEach(el => el.classList.remove('active'));
      const mSch = document.getElementById('menuScheduler');
      if (mSch) mSch.classList.add('active');
      const bc = document.getElementById('globalBreadcrumbTitle');
      if (bc) bc.innerText = '무인 스케줄러';
      loadTeamDashboard();
      setTimeout(() => {
        const card = document.getElementById('unattendedSchedulerCard');
        if (card) card.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }, 150);
    }

    // Load Scenarios Data
    function loadScenariosData() {
      fetch('/api/scenarios')
        .then(r => r.json())
        .then(scenarios => {
          const container = document.getElementById('scenarioListContainer');
          container.innerHTML = '';
          scenarios.forEach(s => {
            const div = document.createElement('div');
            div.className = 'scenario-item';
            div.innerHTML = `
              <div class="scenario-info">
                <h3>
                  <span>${escapeHtml(s.name)}</span>
                  <span style="font-size:11px; background:rgba(56,189,248,0.15); color:var(--accent); padding:2px 6px; border-radius:4px;">${escapeHtml(s.page_type)}</span>
                  <span style="font-size:11px; background:rgba(234,88,12,0.15); color:#fb923c; padding:2px 6px; border-radius:4px;">${escapeHtml(s.priority)}</span>
                </h3>
                <p>${escapeHtml(s.desc)}</p>
                <div class="rule-tags">
                  ${(s.rules || []).map(r => `<span class="rule-tag"><i class="fa-solid fa-check"></i> ${escapeHtml(r)}</span>`).join('')}
                </div>
              </div>
              <div>
                <button class="btn-apply-scn" onclick="applyScenario('${escapeHtml(s.id)}', '${escapeHtml(s.name)}')"><i class="fa-solid fa-play"></i> 이 기준으로 검증</button>
              </div>
            `;
            container.appendChild(div);
          });
        });
    }

    function applyScenario(scnId, scnName) {
      config.scenario = scnId || 'ALL';
      config.scenarioName = scnName || scnId;
      const banner = document.getElementById('activeScenarioBanner');
      const txt = document.getElementById('activeScenarioText');
      if (config.scenario && config.scenario !== 'ALL') {
        banner.style.display = 'flex';
        txt.innerText = config.scenarioName + ' [' + config.scenario + ']';
      } else {
        banner.style.display = 'none';
      }
      switchTab('tabQA');
    }

    function clearScenario() {
      config.scenario = 'ALL';
      config.scenarioName = '';
      document.getElementById('activeScenarioBanner').style.display = 'none';
    }

    function copyText(txt, msg) {
      navigator.clipboard.writeText(txt).then(() => showToast(msg || '클립보드에 복사되었습니다!', 'success'));
    }

    function copyAllJira() {
      fetch('/api/status').then(r => r.json()).then(st => {
        if (!st.defects || st.defects.length === 0) {
          showToast('복사할 결함 내역이 없습니다.', 'warning');
          return;
        }
        const full = st.defects.map(d => d.jira_full || d.jira_title).join('\\n\\n' + '='.repeat(60) + '\\n\\n');
        navigator.clipboard.writeText(full).then(() => showToast('총 ' + st.defects.length + '개의 Jira 티켓이 일괄 복사되었습니다!', 'success'));
      });
    }

    let cachedConsoleLogLines = [];
    let cachedConsoleStatusObj = { status: 'idle', progress: 0, current_stage: '대기 중' };

    function clearLogs() {
      cachedConsoleLogLines = [];
      const logsEl = document.getElementById('consoleLogs');
      if (logsEl) logsEl.innerText = '';
      const prevEl = document.getElementById('consoleLastLinePreview');
      if (prevEl) prevEl.innerText = '(로그가 비워졌습니다)';
      renderModalConsoleLogs();
      showToast('콘솔 로그를 비웠습니다.', 'info');
    }

    function escapeHtml(str) {
      return String(str ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    // ==================== Authentication & Admin Center JS ====================
    function showFeedback(elId, type, msg) {
      const el = document.getElementById(elId);
      if (!el) return;
      if (!msg) {
        el.className = 'auth-msg';
        el.style.display = 'none';
        el.innerText = '';
        return;
      }
      el.className = 'auth-msg ' + type;
      el.style.display = 'block';
      el.innerText = msg;
    }

    function switchAuthMode(mode) {
      const isLogin = mode === 'login';
      document.getElementById('tabBtnLogin').classList.toggle('active', isLogin);
      document.getElementById('tabBtnSignup').classList.toggle('active', !isLogin);
      document.getElementById('formLoginWrap').style.display = isLogin ? 'block' : 'none';
      document.getElementById('formSignupWrap').style.display = isLogin ? 'none' : 'block';
      showFeedback('authFeedbackMsg', '', '');
    }

    function copySchemaSql() {
      fetch('/api/auth/schema_sql').then(r => r.json()).then(res => {
        if (res.sql) {
          navigator.clipboard.writeText(res.sql).then(() => {
            showFeedback('setupAuthMsg', 'info', '✅ SQL 스키마 전체 코드가 클립보드에 복사되었습니다! Supabase SQL Editor에 붙여넣고 [Run]을 눌러주세요.');
          });
        }
      });
    }

    function saveSupabaseSetup() {
      const url = document.getElementById('setupSbUrl').value.trim();
      const key = document.getElementById('setupSbKey').value.trim();
      const btn = document.getElementById('btnSaveSupabase');
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> 연결 및 테이블 확인 중...';
      showFeedback('setupAuthMsg', '', '');

      fetch('/api/auth/setup_supabase', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ supabase_url: url, supabase_anon_key: key })
      }).then(r => r.json()).then(res => {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-plug-circle-check"></i> 연결 테스트 및 설정 완료';
        if (res.status === 'success') {
          showFeedback('setupAuthMsg', 'success', res.message);
          setTimeout(() => {
            checkAuthSession(true);
            switchAuthMode('signup');
            showFeedback('authFeedbackMsg', 'info', '🎉 클라우드 연결 완료! 지금 첫 번째로 가입하시는 계정에 [최고 관리자] 권한이 자동 부여됩니다.');
          }, 700);
        } else {
          showFeedback('setupAuthMsg', 'error', res.message || '연결 실패');
        }
      }).catch(e => {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-plug-circle-check"></i> 연결 테스트 및 설정 완료';
        showFeedback('setupAuthMsg', 'error', '통신 오류: ' + e);
      });
    }

    function applyAuthUI(st) {
      currentAuth = st || { authenticated: false, profile: null };
      const gate = document.getElementById('authGateOverlay');
      const vSetup = document.getElementById('gateSetupView');
      const vAuth = document.getElementById('gateAuthView');
      const vStatus = document.getElementById('gateStatusView');

      if (!st.configured) {
        gate.style.display = 'flex';
        vSetup.style.display = 'block';
        vAuth.style.display = 'none';
        vStatus.style.display = 'none';
        document.getElementById('sidebarUserCard').style.display = 'none';
        return;
      }

      if (st.authenticated && st.profile) {
        gate.style.display = 'none';
        const p = st.profile;
        document.getElementById('sidebarUserCard').style.display = 'flex';
        document.getElementById('sbUserName').innerText = p.name || p.email.split('@')[0];
        document.getElementById('sbUserEmail').innerText = p.email || '';
        document.getElementById('sbUserAvatar').innerText = (p.name || p.email || 'U').trim().charAt(0).toUpperCase();

        const roleEl = document.getElementById('sbUserRole');
        roleEl.className = 'role-chip ' + (p.role || 'member');
        roleEl.innerText = p.role === 'super_admin' ? '최고관리자' : (p.role === 'admin' ? '관리자' : 'QA');

        const isAdmin = p.role === 'super_admin' || p.role === 'admin';
        document.getElementById('menuAdmin').style.display = isAdmin ? 'flex' : 'none';
        const reconfigBtn = document.getElementById('btnReconfigCloud');
        if (reconfigBtn) reconfigBtn.style.display = p.role === 'super_admin' ? 'inline-flex' : 'none';

        const badge = document.getElementById('navPendingBadge');
        if (isAdmin && st.pending_count > 0) {
          badge.innerText = st.pending_count;
          badge.style.display = 'inline-block';
        } else {
          badge.style.display = 'none';
        }

        pollState();
        return;
      }

      // Pending / Blocked / Rejected
      gate.style.display = 'flex';
      vSetup.style.display = 'none';
      document.getElementById('sidebarUserCard').style.display = 'none';

      if (st.account_status === 'pending' || st.account_status === 'blocked' || st.account_status === 'rejected') {
        vAuth.style.display = 'none';
        vStatus.style.display = 'block';
        const p = st.profile || {};
        document.getElementById('gateStatusUserBox').innerHTML = `신청 계정: <strong>${escapeHtml(p.name || '-')}</strong> (${escapeHtml(p.email || '-')})`;
        if (st.account_status === 'pending') {
          document.getElementById('gateStatusIcon').innerText = '⏳';
          document.getElementById('gateStatusTitle').innerText = '관리자 승인 대기 중입니다';
          document.getElementById('gateStatusDesc').innerHTML = '가입 신청이 정상 접수되었습니다.<br>관리자가 <strong>[승인]</strong>을 누른 뒤 아래 [승인 상태 다시 확인]을 클릭하시면 바로 입장됩니다.';
        } else if (st.account_status === 'rejected') {
          document.getElementById('gateStatusIcon').innerText = '❌';
          document.getElementById('gateStatusTitle').innerText = '가입 신청이 반려되었습니다';
          document.getElementById('gateStatusDesc').innerHTML = '관리자에 의해 가입 요청이 반려되었습니다.<br>문의가 필요하시면 팀 관리자에게 연락해 주세요.';
        } else {
          document.getElementById('gateStatusIcon').innerText = '🔒';
          document.getElementById('gateStatusTitle').innerText = '접근이 제한(잠금)된 계정입니다';
          document.getElementById('gateStatusDesc').innerHTML = '관리자에 의해 계정 사용이 일시 중지되었습니다.<br>관리자에게 잠금 해제를 요청해 주세요.';
        }
      } else {
        vAuth.style.display = 'block';
        vStatus.style.display = 'none';
      }
    }

    function checkAuthSession(forceRefresh) {
      const q = forceRefresh ? '?refresh=1' : '';
      fetch('/api/auth/me' + q)
        .then(r => r.json())
        .then(st => applyAuthUI(st))
        .catch(() => {});
    }

    function submitLogin() {
      const email = document.getElementById('loginEmail').value.trim();
      const password = document.getElementById('loginPassword').value;
      const remember = document.getElementById('loginRemember').checked;
      if (!email || !password) {
        showFeedback('authFeedbackMsg', 'error', '이메일 주소와 비밀번호를 모두 입력해 주세요.');
        return;
      }
      const btn = document.getElementById('btnLoginSubmit');
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> 인증 확인 중...';
      showFeedback('authFeedbackMsg', '', '');

      fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password, remember_me: remember })
      }).then(r => r.json()).then(res => {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-right-to-bracket"></i> 로그인';
        if (res.status === 'error') {
          showFeedback('authFeedbackMsg', 'error', res.message);
        } else {
          document.getElementById('loginPassword').value = '';
          checkAuthSession(true);
        }
      }).catch(e => {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-right-to-bracket"></i> 로그인';
        showFeedback('authFeedbackMsg', 'error', '로그인 통신 오류: ' + e);
      });
    }

    function submitSignup() {
      const name = document.getElementById('signupName').value.trim();
      const dept = document.getElementById('signupDept').value.trim();
      const email = document.getElementById('signupEmail').value.trim();
      const pw = document.getElementById('signupPw').value;
      const pw2 = document.getElementById('signupPwConfirm').value;
      const inviteCode = document.getElementById('signupInviteCode').value.trim();

      if (!name) { showFeedback('authFeedbackMsg', 'error', '이름(실명)을 입력해 주세요.'); return; }
      if (!email || !email.includes('@')) { showFeedback('authFeedbackMsg', 'error', '올바른 이메일 주소를 입력해 주세요.'); return; }
      if (pw.length < 6) { showFeedback('authFeedbackMsg', 'error', '비밀번호는 6자 이상으로 설정해 주세요.'); return; }
      if (pw !== pw2) { showFeedback('authFeedbackMsg', 'error', '비밀번호 확인이 일치하지 않습니다.'); return; }

      const btn = document.getElementById('btnSignupSubmit');
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> 가입 신청 처리 중...';
      showFeedback('authFeedbackMsg', '', '');

      fetch('/api/auth/signup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password: pw, name, department: dept, invite_code: inviteCode })
      }).then(r => r.json()).then(res => {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-user-plus"></i> 계정 승인 신청하기';
        if (res.status === 'error') {
          showFeedback('authFeedbackMsg', 'error', res.message);
        } else if (res.status === 'email_confirm_required') {
          switchAuthMode('login');
          document.getElementById('loginEmail').value = email;
          showFeedback('authFeedbackMsg', 'info', res.message);
        } else {
          checkAuthSession(true);
        }
      }).catch(e => {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-user-plus"></i> 계정 승인 신청하기';
        showFeedback('authFeedbackMsg', 'error', '가입 요청 오류: ' + e);
      });
    }

    async function promptPasswordReset() {
      const defaultEmail = document.getElementById('loginEmail').value.trim();
      const email = await openSsqInputModal({
        title: '비밀번호 재설정',
        subtitle: '재설정 링크를 받을 가입 이메일 주소를 입력해 주세요.',
        label: '이메일 주소',
        placeholder: 'name@example.com',
        defaultValue: defaultEmail,
      });
      if (!email) return;
      fetch('/api/auth/reset_password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email.trim() })
      }).then(r => r.json()).then(res => {
        showFeedback('authFeedbackMsg', res.status === 'success' ? 'success' : 'error', res.message);
      });
    }

    function doLogout() {
      fetch('/api/auth/logout', { method: 'POST' }).then(() => {
        switchTab('tabQA');
        checkAuthSession(true);
      });
    }

    // Profile & Vault Modal
    function openProfileModal() {
      const p = currentAuth.profile || {};
      document.getElementById('profName').value = p.name || '';
      document.getElementById('profDept').value = p.department || '';
      document.getElementById('profJiraPat').value = '';
      document.getElementById('profNewPw').value = '';
      document.getElementById('profPatBadge').innerText = currentAuth.has_jira_pat ? '🔒 개인 토큰 암호화 저장됨' : '(미등록 — 기본 토큰 사용 중)';
      showFeedback('profModalMsg', '', '');
      document.getElementById('myProfileModal').style.display = 'flex';
    }

    function closeProfileModal() {
      document.getElementById('myProfileModal').style.display = 'none';
    }

    function saveMyProfile() {
      const name = document.getElementById('profName').value.trim();
      const dept = document.getElementById('profDept').value.trim();
      const pat = document.getElementById('profJiraPat').value.trim();
      fetch('/api/auth/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, department: dept, jira_pat: pat })
      }).then(r => r.json()).then(res => {
        showFeedback('profModalMsg', res.status === 'success' ? 'success' : 'error', res.message);
        if (res.status === 'success') {
          document.getElementById('profJiraPat').value = '';
          checkAuthSession(true);
        }
      });
    }

    function changeMyPassword() {
      const newPw = document.getElementById('profNewPw').value;
      if (!newPw || newPw.length < 6) {
        showFeedback('profModalMsg', 'error', '새 비밀번호를 6자 이상 입력해 주세요.');
        return;
      }
      fetch('/api/auth/change_password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ new_password: newPw })
      }).then(r => r.json()).then(res => {
        showFeedback('profModalMsg', res.status === 'success' ? 'success' : 'error', res.message);
        if (res.status === 'success') document.getElementById('profNewPw').value = '';
      });
    }

    // Admin Center Functions
    function loadAdminCenter() {
      fetch('/api/admin/users').then(r => r.json()).then(res => {
        if (res.status !== 'success') {
          alert(res.message || '관리자 정보를 불러오지 못했습니다.');
          return;
        }
        adminUsersCache = res.users || [];
        const settings = res.settings || { approval_mode: 'manual', invite_code: '' };
        selectPolicyMode(settings.approval_mode || 'manual');
        document.getElementById('admInviteCode').value = settings.invite_code || '';

        const total = adminUsersCache.length;
        const pendingList = adminUsersCache.filter(u => u.status === 'pending');
        const activeCount = adminUsersCache.filter(u => u.status === 'active').length;
        const blockedCount = adminUsersCache.filter(u => u.status === 'blocked' || u.status === 'rejected').length;

        document.getElementById('admStatTotal').innerText = total;
        document.getElementById('admStatPending').innerText = pendingList.length;
        document.getElementById('admStatActive').innerText = activeCount;
        document.getElementById('admStatBlocked').innerText = blockedCount;

        const navBadge = document.getElementById('navPendingBadge');
        if (pendingList.length > 0) {
          navBadge.innerText = pendingList.length;
          navBadge.style.display = 'inline-block';
        } else {
          navBadge.style.display = 'none';
        }

        // Render Pending Requests Highlight Card
        const pCard = document.getElementById('admPendingCard');
        const pWrap = document.getElementById('admPendingList');
        if (pendingList.length > 0) {
          pCard.style.display = 'block';
          document.getElementById('admPendingInlineCount').innerText = pendingList.length;
          pWrap.innerHTML = pendingList.map(u => `
            <div style="background:#0b1120; border:1px solid #263552; border-radius:8px; padding:12px 16px; display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap;">
              <div>
                <div style="font-size:14px; font-weight:700; color:#f8fafc;">
                  ${escapeHtml(u.name || '이름 미입력')}
                  ${u.department ? `<span style="font-size:12px; color:#38bdf8; font-weight:600; margin-left:6px;">[${escapeHtml(u.department)}]</span>` : ''}
                </div>
                <div style="font-size:12px; color:#94a3b8; margin-top:3px;">
                  이메일: <strong style="color:#cbd5e1;">${escapeHtml(u.email)}</strong> • 신청일: ${formatKstDate(u.created_at)}
                </div>
              </div>
              <div style="display:flex; gap:8px;">
                <button class="btn-secondary primary" style="padding:7px 14px; font-size:12.5px;" onclick="adminChangeStatus('${u.id}', 'active', '${escapeHtml(u.name || u.email)}')">
                  <i class="fa-solid fa-check"></i> 가입 승인
                </button>
                <button class="btn-action" style="border-color:rgba(239,68,68,0.45); color:#fca5a5;" onclick="adminChangeStatus('${u.id}', 'rejected', '${escapeHtml(u.name || u.email)}')">
                  <i class="fa-solid fa-xmark"></i> 반려
                </button>
              </div>
            </div>
          `).join('');
        } else {
          pCard.style.display = 'none';
          pWrap.innerHTML = '';
        }

        renderAdminUsersTable();
      });
    }

    function formatKstDate(isoStr) {
      if (!isoStr) return '-';
      try {
        const d = new Date(isoStr);
        return d.toLocaleString('ko-KR', { year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit' });
      } catch(e) { return isoStr; }
    }

    function renderAdminUsersTable() {
      const q = (document.getElementById('admUserSearch').value || '').trim().toLowerCase();
      const tbody = document.getElementById('admUsersTableBody');
      const myId = (currentAuth.profile || {}).id;
      const amSuper = (currentAuth.profile || {}).role === 'super_admin';

      const filtered = adminUsersCache.filter(u => {
        if (!q) return true;
        return (u.name || '').toLowerCase().includes(q) ||
               (u.email || '').toLowerCase().includes(q) ||
               (u.department || '').toLowerCase().includes(q);
      });

      if (filtered.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" style="text-align:center; padding:20px; color:var(--text-muted);">일치하는 계정이 없습니다.</td></tr>';
        return;
      }

      tbody.innerHTML = filtered.map(u => {
        const roleLabel = u.role === 'super_admin' ? '👑 최고관리자' : (u.role === 'admin' ? '🛡️ 관리자' : '👤 일반 QA');
        const stMap = { active: '정상 활성', pending: '승인 대기', blocked: '접속 잠금', rejected: '가입 반려' };
        const stLabel = stMap[u.status] || u.status;
        const isMe = u.id === myId;
        const isTargetSuper = u.role === 'super_admin';

        const actions = [];
        if (!isMe && (!isTargetSuper || amSuper)) {
          if (u.status === 'pending') {
            actions.push(`<button class="btn-action" style="color:#34d399; border-color:rgba(16,185,129,0.4);" onclick="adminChangeStatus('${u.id}', 'active', '${escapeHtml(u.name || u.email)}')"><i class="fa-solid fa-check"></i> 승인</button>`);
          } else if (u.status === 'active') {
            actions.push(`<button class="btn-action" style="color:#fca5a5; border-color:rgba(239,68,68,0.4);" onclick="adminChangeStatus('${u.id}', 'blocked', '${escapeHtml(u.name || u.email)}')"><i class="fa-solid fa-lock"></i> 잠금</button>`);
          } else {
            actions.push(`<button class="btn-action" style="color:#38bdf8; border-color:rgba(56,189,248,0.4);" onclick="adminChangeStatus('${u.id}', 'active', '${escapeHtml(u.name || u.email)}')"><i class="fa-solid fa-lock-open"></i> 활성화</button>`);
          }

          if (amSuper && !isTargetSuper) {
            if (u.role === 'member') {
              actions.push(`<button class="btn-action" onclick="adminChangeRole('${u.id}', 'admin', '${escapeHtml(u.name || u.email)}')"><i class="fa-solid fa-user-shield"></i> 부관리자 임명</button>`);
            } else if (u.role === 'admin') {
              actions.push(`<button class="btn-action" onclick="adminChangeRole('${u.id}', 'member', '${escapeHtml(u.name || u.email)}')">일반 전환</button>`);
            }
          }
          actions.push(`<button class="btn-action" title="비밀번호 재설정 이메일 발송" onclick="adminSendResetEmail('${escapeHtml(u.email)}')"><i class="fa-solid fa-envelope"></i> 비번초기화</button>`);
        } else {
          actions.push(`<span style="font-size:11.5px; color:#64748b;">${isMe ? '(내 계정)' : '-'}</span>`);
        }

        return `
          <tr>
            <td>
              <div style="font-weight:700; color:#f1f5f9;">${escapeHtml(u.name || '-')}</div>
              <div style="font-size:11.5px; color:#64748b;">${escapeHtml(u.department || '소속 미지정')}</div>
            </td>
            <td>${escapeHtml(u.email)}</td>
            <td><span class="role-chip ${u.role}">${roleLabel}</span></td>
            <td><span class="st-pill ${u.status}">${stLabel}</span></td>
            <td style="font-size:12px; color:#94a3b8;">${formatKstDate(u.last_login_at || u.created_at)}</td>
            <td><div style="display:flex; gap:6px; flex-wrap:wrap;">${actions.join('')}</div></td>
          </tr>
        `;
      }).join('');
    }

    function adminChangeStatus(uid, newStatus, label) {
      const actionWords = { active: '승인(활성화)', blocked: '잠금(접속 차단)', rejected: '가입 반려' };
      if (!confirm(`[${label}] 계정을 '${actionWords[newStatus] || newStatus}' 처리하시겠습니까?`)) return;
      fetch('/api/admin/user_status', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: uid, status: newStatus })
      }).then(r => r.json()).then(res => {
        if (res.status !== 'success') alert(res.message);
        loadAdminCenter();
      });
    }

    function adminChangeRole(uid, newRole, label) {
      const rWord = newRole === 'admin' ? '부관리자(Admin)' : '일반 QA(Member)';
      if (!confirm(`[${label}] 님의 권한을 '${rWord}'(으)로 변경하시겠습니까?`)) return;
      fetch('/api/admin/user_role', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: uid, role: newRole })
      }).then(r => r.json()).then(res => {
        if (res.status !== 'success') alert(res.message);
        loadAdminCenter();
      });
    }

    function adminSendResetEmail(email) {
      if (!confirm(`[${email}] 주소로 비밀번호 재설정 링크 메일을 발송하시겠습니까?`)) return;
      fetch('/api/admin/reset_email', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email })
      }).then(r => r.json()).then(res => alert(res.message));
    }

    function selectPolicyMode(mode) {
      adminPolicyMode = mode === 'invite_code' ? 'invite_code' : 'manual';
      document.getElementById('btnPolicyManual').classList.toggle('active', adminPolicyMode === 'manual');
      document.getElementById('btnPolicyCode').classList.toggle('active', adminPolicyMode === 'invite_code');
    }

    function saveAdminPolicy() {
      const code = document.getElementById('admInviteCode').value.trim();
      if (adminPolicyMode === 'invite_code' && !code) {
        alert('자동 승인 모드를 사용하려면 팀 초대 코드를 입력해 주세요.');
        return;
      }
      fetch('/api/admin/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approval_mode: adminPolicyMode, invite_code: code })
      }).then(r => r.json()).then(res => {
        alert(res.message);
      });
    }

    function openCloudReconfig() {
      if (!confirm('Supabase 클라우드 URL / API Key 설정 화면을 여시겠습니까?')) return;
      document.getElementById('authGateOverlay').style.display = 'flex';
      document.getElementById('gateSetupView').style.display = 'block';
      document.getElementById('gateAuthView').style.display = 'none';
      document.getElementById('gateStatusView').style.display = 'none';
    }

    // ==================== Stage 2: Batch Control, Ignore Rules, Excel, Storage ====================
    let cachedCheckpoint = null;

    function updatePauseBtnUI(paused) {
      isBatchPaused = Boolean(paused);
      const btn = document.getElementById('btnPauseResume');
      if (!btn) return;
      if (isBatchPaused) {
        btn.innerHTML = '<i class="fa-solid fa-play"></i> 계속 진행';
        btn.style.color = '#34d399';
        btn.style.borderColor = 'rgba(16,185,129,0.5)';
      } else {
        btn.innerHTML = '<i class="fa-solid fa-pause"></i> 일시정지';
        btn.style.color = '#fbbf24';
        btn.style.borderColor = 'rgba(245,158,11,0.5)';
      }
    }

    function toggleBatchPause() {
      const nextAction = isBatchPaused ? 'run' : 'pause';
      fetch('/api/batch/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: nextAction })
      }).then(r => r.json()).then(res => {
        if (res.status === 'success') {
          updatePauseBtnUI(nextAction === 'pause');
          pollState();
        }
      });
    }

    function stopBatchNow() {
      if (!confirm('검증을 즉시 중지하시겠습니까?\\n(지금까지 완료된 URL의 결함 결과는 그대로 보존되며, 나중에 남은 URL만 이어서 실행할 수 있습니다.)')) {
        return;
      }
      document.getElementById('btnStopBatch').disabled = true;
      document.getElementById('btnStopBatch').innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> 안전 중지 중...';
      fetch('/api/batch/control', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'stop' })
      }).then(r => r.json()).then(() => {
        document.getElementById('btnStopBatch').disabled = false;
        document.getElementById('btnStopBatch').innerHTML = '<i class="fa-solid fa-stop"></i> 즉시 중지 (현재 결과 보존)';
        pollState();
      });
    }

    function loadCheckpointBanner() {
      fetch('/api/batch/checkpoint').then(r => r.json()).then(cp => {
        cachedCheckpoint = cp;
        const banner = document.getElementById('checkpointResumeBanner');
        if (cp && cp.has_checkpoint && QA_STATE_CLIENT_STATUS !== 'running') {
          banner.style.display = 'flex';
          document.getElementById('cpBannerTitle').innerText =
            `중단된 대량 검증 작업이 있습니다 (전체 ${cp.total_count}개 중 ${cp.completed_count}개 완료 • 남은 ${cp.remaining_count}개)`;
          document.getElementById('cpBannerDesc').innerText =
            `마지막 저장: ${cp.updated_at || '-'} | 환경: ${(cp.device || 'desktop').toUpperCase()} | 모드: ${(cp.mode || 'auto').toUpperCase()}`;
          const retryBtn = document.getElementById('btnRetryErrors');
          if (cp.error_count > 0) {
            retryBtn.style.display = 'inline-flex';
            retryBtn.innerHTML = `<i class="fa-solid fa-rotate"></i> 오류 URL만 재시도 (${cp.error_count}개)`;
          } else {
            retryBtn.style.display = 'none';
          }
        } else {
          banner.style.display = 'none';
        }
      }).catch(() => {});
    }

    function resumeCheckpoint(kind) {
      if (!cachedCheckpoint || !cachedCheckpoint.has_checkpoint) return;
      setDevice(cachedCheckpoint.device || 'desktop');
      setHeadless(cachedCheckpoint.headless !== false);
      setMode(cachedCheckpoint.mode || 'auto');
      setConcurrency(cachedCheckpoint.concurrency || 2);
      if (kind === 'errors' && cachedCheckpoint.error_urls && cachedCheckpoint.error_urls.length > 0) {
        startQA({ urls: cachedCheckpoint.error_urls, resume: false });
      } else {
        startQA({ urls: cachedCheckpoint.all_urls, resume: true });
      }
    }

    function discardCheckpoint() {
      if (!confirm('저장된 이어하기 체크포인트 기록을 비우시겠습니까?')) return;
      fetch('/api/batch/checkpoint', { method: 'DELETE' }).then(() => {
        document.getElementById('checkpointResumeBanner').style.display = 'none';
        cachedCheckpoint = null;
      });
    }

    function loadIgnoreBadgeCount() {
      fetch('/api/triage/ignore_list').then(r => r.json()).then(res => {
        if (res.status === 'success') {
          const cnt = (res.rules || []).length;
          const b = document.getElementById('topIgnoreCountBadge');
          if (b) b.innerText = cnt;
        }
      }).catch(() => {});
    }

    function openIgnoreModal() {
      document.getElementById('ignoreRulesModal').style.display = 'flex';
      const wrap = document.getElementById('ignoreRulesListWrap');
      wrap.innerHTML = '<div style="padding:16px; text-align:center; color:#94a3b8;">불러오는 중...</div>';
      fetch('/api/triage/ignore_list').then(r => r.json()).then(res => {
        const rules = res.rules || [];
        document.getElementById('topIgnoreCountBadge').innerText = rules.length;
        if (rules.length === 0) {
          wrap.innerHTML = '<div style="padding:24px; text-align:center; color:#64748b;">등록된 오탐 무시 규칙이 없습니다.<br><span style="font-size:12px;">결함 카드에서 [정상 디자인 (무시)] 버튼을 누르면 이곳에 추가됩니다.</span></div>';
          return;
        }
        wrap.innerHTML = rules.map(r => `
          <div style="background:#0b1120; border:1px solid #1e293b; border-radius:8px; padding:12px 14px; display:flex; align-items:center; justify-content:space-between; gap:12px;">
            <div style="min-width:0; flex:1;">
              <div style="font-size:13.5px; font-weight:700; color:#f1f5f9;">${escapeHtml(r.jira_title)}</div>
              <div style="font-size:12px; color:#94a3b8; margin-top:3px;">${escapeHtml(r.detail_kr || '')}</div>
              <div style="font-size:11px; color:#64748b; margin-top:4px;">등록자: ${escapeHtml(r.created_by || '-')} • ${escapeHtml(r.created_at || '-')}</div>
            </div>
            <button type="button" class="btn-action" style="color:#38bdf8; border-color:rgba(56,189,248,0.4); white-space:nowrap;" onclick="restoreIgnoreRule('${escapeHtml(r.rule_sig)}')">
              <i class="fa-solid fa-rotate-left"></i> 복원 (해제)
            </button>
          </div>
        `).join('');
      });
    }

    function closeIgnoreModal() {
      document.getElementById('ignoreRulesModal').style.display = 'none';
    }

    function restoreIgnoreRule(ruleSig) {
      fetch('/api/triage/unignore', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ rule_sig: ruleSig })
      }).then(r => r.json()).then(() => {
        openIgnoreModal();
        pollState();
      });
    }

    function downloadExcelReport() {
      if (typeof downloadScopedExcelReport === 'function') {
        downloadScopedExcelReport();
        return;
      }
      window.location.href = '/api/export_excel';
    }

    function openStorageModal() {
      showFeedback('storageModalMsg', '', '');
      document.getElementById('storageModal').style.display = 'flex';
      loadStorageInfo();
    }

    function closeStorageModal() {
      document.getElementById('storageModal').style.display = 'none';
    }

    function loadStorageInfo() {
      fetch('/api/storage/info').then(r => r.json()).then(st => {
        if (st.status !== 'success') return;
        document.getElementById('stScreenInfo').innerText = `${st.screenshots_mb} MB (${st.screenshots_count}장)`;
        document.getElementById('stReportInfo').innerText = `${st.reports_mb} MB (${st.reports_count}개)`;
        [14, 30, 60, 0].forEach(d => {
          const b = document.getElementById('btnClean' + d);
          if (b) b.classList.toggle('active', Number(st.auto_clean_days) === d);
        });
      });
    }

    function saveAutoCleanDays(days) {
      fetch('/api/storage/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ auto_clean_days: days })
      }).then(r => r.json()).then(res => {
        loadStorageInfo();
        showFeedback('storageModalMsg', 'info', days > 0 ? `앱 시작 시 ${days}일이 지난 오래된 스크린샷을 자동으로 정리합니다.` : '자동 삭제가 비활성화되었습니다.');
      });
    }

    function runManualClean(days, incReports) {
      const msgConfirm = days === 0
        ? '보관 중인 모든 임시 스크린샷 캐시를 지금 비우시겠습니까? (HTML 결과 보고서는 유지됩니다)'
        : `${days}일 이전에 촬영된 오래된 스크린샷을 삭제하시겠습니까?`;
      if (!confirm(msgConfirm)) return;
      fetch('/api/storage/clean', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ older_than_days: days, include_reports: Boolean(incReports) })
      }).then(r => r.json()).then(res => {
        if (res.status === 'success') {
          loadStorageInfo();
          showFeedback('storageModalMsg', 'success', `🧹 총 ${res.removed_files}개 파일 정리 완료! (${res.freed_mb} MB 용량 확보)`);
        }
      });
    }

    let QA_STATE_CLIENT_STATUS = 'idle';
    // Wrap pollState to react to remote account lockouts, live batch progress, pause/stop & ignore counts
    const _origPollState = pollState;
    pollState = function() {
      fetch('/api/status')
        .then(r => r.json())
        .then(st => {
          if (st.authenticated === false) {
            if (pollingInterval) clearInterval(pollingInterval);
            checkAuthSession(true);
            return;
          }
          QA_STATE_CLIENT_STATUS = st.status || 'idle';
          document.getElementById('progressBar').style.width = st.progress + '%';
          document.getElementById('progressPercentText').innerText = st.progress + '%';
          document.getElementById('currentStageText').innerText = st.current_stage || '검증 수행 중...';

          const batchBadge = document.getElementById('batchCountBadge');
          if (batchBadge) {
            batchBadge.innerText = st.batch_total > 0 ? `[${st.batch_done || 0} / ${st.batch_total} URL 완료]` : '';
          }

          if (st.status === 'running') {
            document.getElementById('progressCard').style.display = 'block';
            document.getElementById('batchRemoteControls').style.display = 'flex';
            updatePauseBtnUI(st.paused);
          }

          if (st.logs && st.logs.length > 0) {
            const logsEl = document.getElementById('consoleLogs');
            logsEl.innerText = st.logs.join('\\n');
            logsEl.scrollTop = logsEl.scrollHeight;
            const prevEl = document.getElementById('consoleLastLinePreview');
            if (prevEl) prevEl.innerText = st.logs[st.logs.length - 1];
          }
          if (typeof syncConsoleLogsState === 'function') syncConsoleLogsState(st);

          const isQuickMode = (typeof WS_STATE !== 'undefined' && WS_STATE.quickUrlMode);
          const runningMatchesView = (st.status === 'running') && (
            isQuickMode || !WS_STATE.selectedScenarioId || (st.scenario_id && st.scenario_id === WS_STATE.selectedScenarioId)
          );

          if (runningMatchesView || isQuickMode) {
            document.getElementById('statCritical').innerText = st.summary.critical;
            document.getElementById('statHigh').innerText = st.summary.high;
            document.getElementById('statMedium').innerText = st.summary.medium;
            document.getElementById('statLow').innerText = st.summary.low;

            const igHint = document.getElementById('ignoredSummaryHint');
            if (igHint) {
              if (st.ignored_count > 0) {
                igHint.style.display = 'inline-block';
                igHint.innerHTML = `<i class="fa-solid fa-eye-slash"></i> 정상 디자인 자동 제외됨: <strong>${st.ignored_count}건</strong> [목록 관리]`;
              } else {
                igHint.style.display = 'none';
              }
            }

            if ((st.defects && st.defects.length > 0) || st.status === 'completed' || st.status === 'stopped') {
              document.getElementById('defectsCard').style.display = 'block';
              renderRegressionDiffBanner(st.diff_summary);
              renderDefects(st.defects || []);
            }

            if (st.latest_report_filename) {
              const rBtn = document.getElementById('btnOpenReport');
              rBtn.href = '/reports/' + encodeURIComponent(st.latest_report_filename);
              rBtn.style.display = 'inline-flex';
            }
          } else if (typeof syncWorkspaceDefectsCard === 'function') {
            if (st.latest_report_filename && typeof WS_STATE !== 'undefined' && WS_STATE.selectedScenarioId && WS_STATE.latestRunByScn) {
              const prevRec = WS_STATE.latestRunByScn[WS_STATE.selectedScenarioId] || {};
              WS_STATE.latestRunByScn[WS_STATE.selectedScenarioId] = Object.assign({}, prevRec, { report_filename: st.latest_report_filename });
            }
            syncWorkspaceDefectsCard();
          }

          if (st.status === 'completed' || st.status === 'stopped' || st.status === 'error') {
            if (pollingInterval) clearInterval(pollingInterval);
            resetUI(st.status === 'completed' || st.status === 'stopped');
            if (st.status === 'stopped') {
              document.getElementById('statusText').innerText = '사용자 중지됨 (현재 결과 보존)';
            }
          }
        });
    };

    // ==================== Stage 3: Team Hub, Remote Config & Scheduler JS ====================
    let teamRunsCache = [];
    let schedRepeatMode = 'once';

    function copyStage3Sql() {
      fetch('/api/team/stage3_sql').then(r => r.json()).then(res => {
        if (res.sql) {
          navigator.clipboard.writeText(res.sql).then(() => {
            alert('✅ 3단계 팀 공유 테이블 SQL 코드가 복사되었습니다!\\nSupabase SQL Editor -> New Query에 붙여넣고 [Run]을 클릭한 뒤 [SQL 실행 완료 (다시 확인)]을 눌러주세요.');
          });
        }
      });
    }

    function applyNoticeBanner(rc) {
      const bar = document.getElementById('globalTeamNoticeBar');
      if (!bar) return;
      const txt = (rc && rc.team_notice) ? rc.team_notice.trim() : '';
      if (txt) {
        bar.style.display = 'flex';
        document.getElementById('globalTeamNoticeText').innerText = txt;
        document.getElementById('globalTeamNoticeMeta').innerText = rc.updated_by ? `게시자: ${rc.updated_by}` : '';
      } else {
        bar.style.display = 'none';
      }
    }

    function refreshTeamNoticeSilently() {
      fetch('/api/team/remote_config').then(r => r.json()).then(res => {
        if (res.status === 'success') applyNoticeBanner(res.config);
      }).catch(() => {});
    }

    function loadTeamDashboard() {
      fetch('/api/team/dashboard').then(r => r.json()).then(res => {
        if (res.status !== 'success') return;
        const sqlBanner = document.getElementById('teamSqlSetupBanner');
        sqlBanner.style.display = res.tables_ready ? 'none' : 'block';

        const kpi = res.kpi || {};
        document.getElementById('tmKpiUrls').innerText = (kpi.total_urls || 0).toLocaleString();
        document.getElementById('tmKpiDefects').innerText = (kpi.total_defects || 0).toLocaleString();
        document.getElementById('tmKpiShared').innerText = `${kpi.ignore_rules || 0} / ${kpi.jira_links || 0}`;
        document.getElementById('tmKpiMembers').innerText = kpi.active_members || 0;

        applyNoticeBanner(res.remote_config || {});
        const isAdmin = currentAuth.profile && (currentAuth.profile.role === 'super_admin' || currentAuth.profile.role === 'admin');
        const rcCard = document.getElementById('admRemoteConfigCard');
        if (rcCard) {
          rcCard.style.display = isAdmin ? 'block' : 'none';
          if (res.remote_config) {
            document.getElementById('rcTeamNotice').value = res.remote_config.team_notice || '';
            document.getElementById('rcWebhookUrl').value = res.remote_config.webhook_url || '';
          }
        }

        // Country board
        const cBoard = document.getElementById('tmCountryBoard');
        const cStats = res.country_stats || [];
        cBoard.innerHTML = cStats.length === 0
          ? '<div style="color:#64748b; padding:8px 0;">아직 집계된 국가별 실행 데이터가 없습니다.</div>'
          : cStats.map(c => `
              <div style="display:flex; justify-content:space-between; align-items:center; background:#0b1120; padding:8px 12px; border-radius:6px; border:1px solid #1e293b;">
                <span><strong style="color:#38bdf8;">[${escapeHtml(c.country)}]</strong> 실행 ${c.runs}회</span>
                <span style="font-weight:700; color:${c.defects > 0 ? '#fb923c' : '#34d399'};">검출 결함 ${c.defects}건</span>
              </div>
            `).join('');

        // Member board
        const mBoard = document.getElementById('tmMemberBoard');
        const mStats = res.member_stats || [];
        mBoard.innerHTML = mStats.length === 0
          ? '<div style="color:#64748b; padding:8px 0;">아직 집계된 팀원 실행 기록이 없습니다.</div>'
          : mStats.map(m => `
              <div style="display:flex; justify-content:space-between; align-items:center; background:#0b1120; padding:8px 12px; border-radius:6px; border:1px solid #1e293b;">
                <span><strong>${escapeHtml(m.name)}</strong> <span style="font-size:11.5px; color:#64748b;">(${m.runs}회 실행)</span></span>
                <span style="color:#cbd5e1;">URL <strong>${m.urls}</strong>개 점검 • 결함 <strong style="color:#f87171;">${m.defects}</strong>건</span>
              </div>
            `).join('');

        // Runs Table
        teamRunsCache = res.runs || [];
        const tbody = document.getElementById('tmRunsTableBody');
        if (teamRunsCache.length === 0) {
          tbody.innerHTML = '<tr><td colspan="6" style="text-align:center; padding:20px; color:#64748b;">공유된 팀 실행 기록이 아직 없습니다. 검증을 실행하면 이곳에 실시간으로 기록됩니다!</td></tr>';
        } else {
          tbody.innerHTML = teamRunsCache.map((r, idx) => {
            const sm = r.summary || {};
            const chml = `${sm.critical || 0}/${sm.high || 0}/${sm.medium || 0}/${sm.low || 0}`;
            const ccBadges = (r.countries || []).slice(0, 4).map(c => `<span style="background:#1e293b; color:#38bdf8; padding:1px 5px; border-radius:4px; font-size:11px; margin-right:4px;">${escapeHtml(c)}</span>`).join('');
            const firstU = (r.urls && r.urls[0]) ? (r.urls[0].length > 38 ? r.urls[0].substring(0, 38) + '...' : r.urls[0]) : '-';
            return `
              <tr>
                <td style="font-size:12px;">${formatKstDate(r.created_at)}</td>
                <td><strong>${escapeHtml(r.runner_name || '-')}</strong></td>
                <td>${ccBadges}<span style="font-size:12px; color:#cbd5e1;">${escapeHtml(firstU)}</span> ${r.url_count > 1 ? `<strong style="color:#94a3b8; font-size:11px;">(총 ${r.url_count}개)</strong>` : ''}</td>
                <td style="font-size:12px;">${escapeHtml((r.device || 'desktop').toUpperCase())} • ${escapeHtml(r.mode || 'auto')}</td>
                <td><span class="badge-pill ${(sm.total || 0) === 0 ? 'pass' : 'fail'}">${sm.total || 0}건 (${chml})</span></td>
                <td><button class="btn-action" onclick="inspectTeamRun(${idx})"><i class="fa-solid fa-magnifying-glass"></i> 결함 열람</button></td>
              </tr>
            `;
          }).join('');
        }

        loadSchedulesList();
        loadIgnoreBadgeCount();
      });
    }

    function inspectTeamRun(idx) {
      const r = teamRunsCache[idx];
      if (!r) return;
      document.getElementById('teamRunModalTitle').innerText = `${r.runner_name || '팀원'} 님의 검증 결함 내역 (${r.url_count || 0}개 URL 점검)`;
      const wrap = document.getElementById('teamRunModalBody');
      const defs = r.top_defects || [];
      if (defs.length === 0) {
        wrap.innerHTML = '<div style="padding:24px; text-align:center; color:#34d399; font-weight:700;">검출된 결함이 없습니다! (ALL PASS)</div>';
      } else {
        wrap.innerHTML = defs.map(d => {
          const sev = (d.severity || 'low').toLowerCase();
          return `
            <div class="defect-item ${sev}">
              <div class="defect-top">
                <span class="defect-badge badge-${sev}">${escapeHtml(d.severity || 'LOW')}</span>
                <span style="font-size:12px; color:#94a3b8;">${escapeHtml(d.source || '')} ${d.jira_stamped_key ? `• <strong style="color:#34d399;">Jira: ${escapeHtml(d.jira_stamped_key)}</strong>` : ''}</span>
              </div>
              <div class="defect-title">${escapeHtml(d.jira_title || '')}</div>
              <div class="defect-desc">${escapeHtml(d.detail_kr || '')}</div>
              ${d.location_url ? `<div style="margin-top:4px;"><a href="${escapeHtml(d.location_url)}" target="_blank" class="btn-thumb-view"><i class="fa-solid fa-arrow-up-right-from-square"></i> 해당 라이브 페이지 열기</a></div>` : ''}
            </div>
          `;
        }).join('');
      }
      document.getElementById('teamRunModal').style.display = 'flex';
    }

    // Scheduler Functions
    function setSchedRepeat(rep) {
      schedRepeatMode = rep;
      document.getElementById('btnSchOnce').classList.toggle('active', rep === 'once');
      document.getElementById('btnSchDaily').classList.toggle('active', rep === 'daily');
    }

    function pullUrlsFromMainInput() {
      const v = document.getElementById('urlInput').value.trim();
      if (!v) {
        alert('먼저 [통합 QA 검증 센터]의 입력창에 URL이나 엑셀 파일을 올려주세요.');
        return;
      }
      document.getElementById('schUrls').value = v;
    }

    function loadSchedulesList() {
      fetch('/api/schedules').then(r => r.json()).then(res => {
        const list = res.schedules || [];
        const wrap = document.getElementById('schedulesListWrap');
        if (list.length === 0) {
          wrap.innerHTML = '<div style="font-size:12.5px; color:#64748b; padding:8px 0;">등록된 무인 예약 일정이 없습니다.</div>';
          return;
        }
        wrap.innerHTML = list.map(s => `
          <div style="background:#0b1120; border:1px solid #1e293b; border-radius:8px; padding:12px 14px; display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
            <div>
              <div style="font-size:14px; font-weight:700; color:#f8fafc;">
                <span style="color:#fbbf24; margin-right:6px;">⏰ ${escapeHtml(s.time_hhmm)}</span>
                ${escapeHtml(s.name)}
                <span style="font-size:11px; background:#1e293b; color:#38bdf8; padding:2px 6px; border-radius:4px; margin-left:6px;">${s.repeat_type === 'daily' ? '매일 반복' : '1회 실행'}</span>
              </div>
              <div style="font-size:12px; color:#94a3b8; margin-top:3px;">
                대상 URL ${(s.urls || []).length}개 • 환경: ${escapeHtml((s.device || 'desktop').toUpperCase())} ${s.last_run_at ? `• 최근 자동 실행: ${escapeHtml(s.last_run_at)}` : ''}
              </div>
            </div>
            <div style="display:flex; gap:8px; align-items:center;">
              <button class="btn-action" style="color:${s.enabled ? '#34d399' : '#64748b'};" onclick="toggleSchedItem('${s.id}', ${!s.enabled})">
                <i class="fa-solid ${s.enabled ? 'fa-toggle-on' : 'fa-toggle-off'}"></i> ${s.enabled ? '예약 켜짐' : '꺼짐'}
              </button>
              <button class="btn-action" style="color:#fca5a5;" onclick="deleteSchedItem('${s.id}')"><i class="fa-solid fa-trash"></i> 삭제</button>
            </div>
          </div>
        `).join('');
      });
    }

    function createScheduleItem() {
      const name = document.getElementById('schName').value.trim() || '무인 예약 검증';
      const timeVal = document.getElementById('schTime').value.trim();
      const rawUrls = document.getElementById('schUrls').value.trim();
      if (!/^([01]\\d|2[0-3]):([0-5]\\d)$/.test(timeVal)) {
        alert('실행 시각을 24시간 HH:MM 형식으로 입력해 주세요 (예: 02:00 또는 23:30)');
        return;
      }
      const urls = rawUrls.split(/[\\r\\n,;]+/).map(u => u.trim()).filter(u => u.startsWith('http'));
      if (urls.length === 0) {
        alert('예약 실행할 유효한 URL(http/https)을 1개 이상 입력해 주세요.');
        return;
      }
      fetch('/api/schedules', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name,
          time_hhmm: timeVal,
          repeat_type: schedRepeatMode,
          urls,
          device: config.device,
          mode: config.mode,
          concurrency: config.concurrency || 2
        })
      }).then(r => r.json()).then(res => {
        if (res.status === 'success') {
          document.getElementById('schName').value = '';
          loadSchedulesList();
          alert(`⏰ [${timeVal}] 무인 예약이 등록되었습니다! 해당 시각에 앱이 켜져 있으면 자동으로 검증을 수행합니다.`);
        }
      });
    }

    function toggleSchedItem(id, enabled) {
      fetch('/api/schedules/toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id, enabled })
      }).then(() => loadSchedulesList());
    }

    function deleteSchedItem(id) {
      if (!confirm('이 예약 일정을 삭제하시겠습니까?')) return;
      fetch('/api/schedules/' + encodeURIComponent(id), { method: 'DELETE' }).then(() => loadSchedulesList());
    }

    // Remote Config & Scenario Hot-Deploy
    function saveRemoteConfig() {
      const notice = document.getElementById('rcTeamNotice').value;
      const wh = document.getElementById('rcWebhookUrl').value;
      fetch('/api/team/remote_config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ team_notice: notice, webhook_url: wh })
      }).then(r => r.json()).then(res => {
        alert(res.message);
        refreshTeamNoticeSilently();
      });
    }

    function testWebhookSend() {
      const wh = document.getElementById('rcWebhookUrl').value.trim();
      if (!wh) {
        alert('먼저 테스트할 웹훅(Webhook) URL을 입력해 주세요.');
        return;
      }
      fetch('/api/team/test_webhook', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ webhook_url: wh })
      }).then(r => r.json()).then(res => alert(res.message));
    }

    function openScenarioEditorModal() {
      document.getElementById('scenarioEditorModal').style.display = 'flex';
    }

    function publishNewRemoteScenario() {
      const sId = document.getElementById('newScnId').value.trim().toUpperCase();
      const sType = document.getElementById('newScnType').value.trim() || 'Visual / Link';
      const sName = document.getElementById('newScnName').value.trim();
      const sDesc = document.getElementById('newScnDesc').value.trim();
      const sRules = document.getElementById('newScnRules').value.split(/[\\r\\n]+/).map(x => x.trim()).filter(Boolean);
      if (!sId || !sName || sRules.length === 0) {
        alert('기준 ID, 제목, 세부 점검 규칙(1줄 이상)을 모두 입력해 주세요.');
        return;
      }
      fetch('/api/scenarios/publish', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: sId, page_type: sType, priority: '원격 배포', name: sName, desc: sDesc, rules: sRules })
      }).then(r => r.json()).then(res => {
        alert(res.message);
        if (res.status === 'success') {
          document.getElementById('scenarioEditorModal').style.display = 'none';
          loadScenariosData();
        }
      });
    }

    // ==================== Stage 4: Regression Diff & System Diagnostics JS ====================
    let latestDiffSummary = null;

    function renderRegressionDiffBanner(ds) {
      latestDiffSummary = ds || null;
      const banner = document.getElementById('regressionDiffBanner');
      if (!banner) return;
      if (!ds || !ds.has_comparison) {
        banner.style.display = 'none';
        return;
      }
      banner.style.display = 'flex';
      document.getElementById('diffFixedNum').innerText = ds.fixed_count || 0;
      document.getElementById('diffNewNum').innerText = ds.new_count || 0;
      document.getElementById('diffPersistNum').innerText = ds.persistent_count || 0;
      const btnFixed = document.getElementById('btnShowFixedDefects');
      if (btnFixed) {
        btnFixed.style.display = (ds.fixed_count || 0) > 0 ? 'inline-flex' : 'none';
      }
    }

    function openFixedDefectsModal() {
      const wrap = document.getElementById('fixedDefectsListWrap');
      const list = (latestDiffSummary && latestDiffSummary.fixed_defects) ? latestDiffSummary.fixed_defects : [];
      if (list.length === 0) {
        wrap.innerHTML = '<div style="padding:20px; text-align:center; color:#94a3b8;">해결된 결함 내역이 없습니다.</div>';
      } else {
        wrap.innerHTML = list.map(f => `
          <div style="background:#0b1120; border:1px solid rgba(16,185,129,0.35); border-left:4px solid #10b981; border-radius:8px; padding:12px 14px;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:4px;">
              <span style="font-size:11px; font-weight:800; color:#34d399;">✅ FIXED (해결됨) • ${escapeHtml(f.severity || 'LOW')}</span>
              <span style="font-size:11px; color:#64748b;">${escapeHtml(f.section_title || '')}</span>
            </div>
            <div style="font-size:13.5px; font-weight:700; color:#f1f5f9;">${escapeHtml(f.jira_title || '')}</div>
            <div style="font-size:12px; color:#94a3b8; margin-top:4px;">${escapeHtml(f.detail_kr || '')}</div>
          </div>
        `).join('');
      }
      document.getElementById('fixedDefectsModal').style.display = 'flex';
    }

    function openDiagnosticsModal() {
      showFeedback('diagModalMsg', '', '');
      document.getElementById('diagnosticsModal').style.display = 'flex';
      loadSystemDiagnostics();
    }

    function loadSystemDiagnostics() {
      const banner = document.getElementById('diagOverallBanner');
      const wrap = document.getElementById('diagChecksList');
      banner.innerHTML = '<i class="fa-solid fa-spinner fa-spin" style="color:#38bdf8;"></i> 6대 핵심 구동 환경을 정밀 진단 중입니다...';
      wrap.innerHTML = '';
      fetch('/api/system/diagnostics').then(r => r.json()).then(res => {
        if (res.status !== 'success') return;
        if (res.all_healthy) {
          banner.style.borderColor = 'rgba(16,185,129,0.45)';
          banner.style.color = '#34d399';
          banner.innerHTML = `✅ 모든 시스템 구성 요소가 정상 작동 중입니다! <span style="font-size:11px; color:#94a3b8; font-weight:400; margin-left:6px;">(${escapeHtml(res.checked_at || '')})</span>`;
        } else {
          banner.style.borderColor = 'rgba(245,158,11,0.5)';
          banner.style.color = '#fbbf24';
          banner.innerHTML = `⚠️ 일부 점검 항목 확인이 필요합니다. 아래 내역을 확인하거나 [자가 복구]를 실행해 주세요.`;
        }
        wrap.innerHTML = (res.checks || []).map(c => `
          <div style="background:#0b1120; border:1px solid ${c.ok ? '#1e293b' : 'rgba(239,68,68,0.45)'}; border-radius:8px; padding:10px 14px; display:flex; align-items:center; justify-content:space-between; gap:12px;">
            <div>
              <div style="font-size:13px; font-weight:700; color:#f1f5f9;">${escapeHtml(c.name)}</div>
              <div style="font-size:12px; color:#94a3b8; margin-top:2px;">${escapeHtml(c.detail)}</div>
            </div>
            <span class="badge-pill ${c.ok ? 'pass' : 'fail'}" style="white-space:nowrap;">${c.ok ? '정상' : '점검필요'}</span>
          </div>
        `).join('');
      });
    }

    function runSelfRepair() {
      const btn = document.getElementById('btnRunSelfRepair');
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> 프로세스 정리 및 복구 중...';
      fetch('/api/system/self_repair', { method: 'POST' })
        .then(r => r.json())
        .then(res => {
          btn.disabled = false;
          btn.innerHTML = '<i class="fa-solid fa-screwdriver-wrench"></i> 잔류 브라우저 초기화 및 자가 복구';
          showFeedback('diagModalMsg', res.status === 'success' ? 'success' : 'error', res.message);
          loadSystemDiagnostics();
        });
    }

    // ==================== Modern SaaS UX: Toast, Theme, Accordion, Filters, Bulk, Favorites & Jira Drawer ====================
    function showToast(msg, type) {
      const wrap = document.getElementById('toastContainer');
      if (!wrap) return;
      const item = document.createElement('div');
      const kind = type || 'info';
      const iconMap = {
        success: '<i class="fa-solid fa-circle-check" style="color:#34d399; font-size:15px;"></i>',
        warning: '<i class="fa-solid fa-triangle-exclamation" style="color:#fbbf24; font-size:15px;"></i>',
        error: '<i class="fa-solid fa-circle-xmark" style="color:#f87171; font-size:15px;"></i>',
        info: '<i class="fa-solid fa-circle-info" style="color:#38bdf8; font-size:15px;"></i>'
      };
      item.className = 'toast-item ' + kind;
      item.innerHTML = `${iconMap[kind] || iconMap.info}<span>${escapeHtml(msg)}</span>`;
      wrap.appendChild(item);
      setTimeout(() => {
        item.style.opacity = '0';
        item.style.transform = 'translateY(8px)';
        item.style.transition = '0.2s';
        setTimeout(() => item.remove(), 220);
      }, 2600);
    }

    function applyAppTheme(theme) {
      const isLight = theme === 'light';
      document.body.classList.toggle('light-theme', isLight);
      const icon = document.getElementById('themeToggleIcon');
      const txt = document.getElementById('themeToggleText');
      if (icon) {
        icon.className = isLight ? 'fa-solid fa-sun' : 'fa-solid fa-moon';
        icon.style.color = isLight ? '#f59e0b' : '#fbbf24';
      }
      if (txt) txt.innerText = isLight ? '라이트' : '다크';
      try { localStorage.setItem('ssq_theme', isLight ? 'light' : 'dark'); } catch(e) {}
    }

    function toggleAppTheme() {
      const isLight = document.body.classList.contains('light-theme');
      applyAppTheme(isLight ? 'dark' : 'light');
      showToast(isLight ? '🌙 다크 테마로 전환되었습니다.' : '☀️ 라이트 테마로 전환되었습니다.', 'info');
    }

    function toggleToolsDropdown(e) {
      if (e) e.stopPropagation();
      const menu = document.getElementById('toolsDropdownMenu');
      if (menu) menu.classList.toggle('open');
    }

    function closeToolsDropdown() {
      const menu = document.getElementById('toolsDropdownMenu');
      if (menu) menu.classList.remove('open');
    }

    function toggleTopUserDropdown(e) {
      if (e) e.stopPropagation();
      const menu = document.getElementById('topUserDropdownMenu');
      if (menu) menu.classList.toggle('open');
    }

    function closeTopUserDropdown() {
      const menu = document.getElementById('topUserDropdownMenu');
      if (menu) menu.classList.remove('open');
    }

    function toggleSbBottomMenu(menuId, e) {
      if (e) e.stopPropagation();
      ['sbFileMenu', 'sbHelpMenu'].forEach(id => {
        const el = document.getElementById(id);
        if (!el) return;
        if (id === menuId) el.classList.toggle('open');
        else el.classList.remove('open');
      });
    }

    function closeSbBottomMenus() {
      ['sbFileMenu', 'sbHelpMenu'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.classList.remove('open');
      });
    }

    function openAppDataFolder() {
      fetch('/api/system/open_data_folder', { method: 'POST' })
        .then(r => r.json())
        .then(res => {
          if (res.status === 'success') showToast('📂 데이터 및 로그 폴더를 열었습니다.', 'info');
          else showToast(res.message || '폴더를 열지 못했습니다.', 'warning');
        });
    }

    function showAboutAppToast() {
      showToast('Samsung QA Studio v1.0.3 (Engine: Unified ver 3.3 • Cloud Auth & Vault ON)', 'info');
    }

    document.addEventListener('click', (e) => {
      const wrap = document.querySelector('.tools-dropdown-wrap');
      if (wrap && !wrap.contains(e.target)) closeToolsDropdown();
      const uWrap = document.getElementById('sidebarUserCard');
      if (uWrap && !uWrap.contains(e.target)) closeTopUserDropdown();
      const sbWrap = document.querySelector('.sidebar-bottom-bar');
      if (sbWrap && !sbWrap.contains(e.target)) closeSbBottomMenus();
    });

    function setInputCardCollapsed(collapsed, urlCountHint) {
      const body = document.getElementById('inputCardBody');
      const btn = document.getElementById('btnToggleInputCard');
      const summary = document.getElementById('inputCollapsedSummary');
      const presets = document.getElementById('urlPresetsPanel');
      if (!body || !btn) return;
      if (collapsed) {
        body.style.display = 'none';
        if (presets) presets.style.display = 'none';
        btn.innerHTML = '<i class="fa-solid fa-chevron-down"></i> 입력창 펼치기';
        const raw = (document.getElementById('urlInput').value || '').trim();
        const cnt = urlCountHint || raw.split(/[\\r\\n,;]+/).filter(u => u.trim().startsWith('http')).length;
        if (summary) {
          summary.style.display = 'inline-block';
          summary.innerText = `대상 URL ${cnt}개 • ${config.device.toUpperCase()} • ${config.concurrency}x 병렬`;
        }
      } else {
        body.style.display = 'block';
        btn.innerHTML = '<i class="fa-solid fa-chevron-up"></i> 입력창 접기';
        if (summary) summary.style.display = 'none';
      }
    }

    function toggleInputCardCollapse() {
      const body = document.getElementById('inputCardBody');
      setInputCardCollapsed(body && body.style.display !== 'none');
    }

    function toggleConsoleDrawer() {
      const body = document.getElementById('consoleDrawerBody');
      const icon = document.getElementById('consoleChevronIcon');
      if (!body) return;
      const isHidden = body.style.display === 'none';
      body.style.display = isHidden ? 'block' : 'none';
      if (icon) icon.className = isHidden ? 'fa-solid fa-chevron-up' : 'fa-solid fa-chevron-down';
    }

    function syncConsoleLogsState(st) {
      if (!st) return;
      cachedConsoleStatusObj = {
        status: st.status || 'idle',
        progress: Number(st.progress || 0),
        current_stage: st.current_stage || (st.status === 'running' ? '검증 수행 중...' : '대기 중'),
      };
      if (Array.isArray(st.logs) && st.logs.length > 0) {
        cachedConsoleLogLines = st.logs.slice();
      }
      const modal = document.getElementById('ssqConsoleLogModal');
      if (modal && modal.style.display === 'flex') {
        renderModalConsoleLogs();
      }
    }

    function renderModalConsoleLogs() {
      const outEl = document.getElementById('modalConsoleLogs');
      const badgeEl = document.getElementById('modalConsoleStatusBadge');
      const cntEl = document.getElementById('modalConsoleLineCount');
      const stageEl = document.getElementById('modalConsoleStageLabel');
      const filterEl = document.getElementById('modalConsoleFilterInput');
      const autoChk = document.getElementById('chkModalAutoScroll');
      if (!outEl) return;

      const st = cachedConsoleStatusObj.status || 'idle';
      if (badgeEl) {
        if (st === 'running') {
          badgeEl.innerHTML = `<span style="color:#38bdf8;">●</span> 실행 중 (${cachedConsoleStatusObj.progress || 0}%)`;
          badgeEl.style.borderColor = 'rgba(56,189,248,0.45)';
          badgeEl.style.color = '#bae6fd';
        } else if (st === 'completed') {
          badgeEl.innerHTML = `<span style="color:#34b368;">●</span> 최근 실행 완료`;
          badgeEl.style.borderColor = 'rgba(52,179,104,0.4)';
          badgeEl.style.color = '#86efac';
        } else if (st === 'error') {
          badgeEl.innerHTML = `<span style="color:#ef4444;">●</span> 실행 오류/중단`;
          badgeEl.style.borderColor = 'rgba(239,68,68,0.4)';
          badgeEl.style.color = '#fca5a5';
        } else {
          badgeEl.innerHTML = `<span style="color:#94a3b8;">●</span> 대기 중`;
          badgeEl.style.borderColor = '#2b3446';
          badgeEl.style.color = 'var(--text-muted)';
        }
      }
      if (stageEl) {
        stageEl.innerText = `현재 단계: ${cachedConsoleStatusObj.current_stage || '대기 중'}`;
      }

      const rawLines = cachedConsoleLogLines.length > 0
        ? cachedConsoleLogLines
        : (document.getElementById('consoleLogs')?.innerText ? document.getElementById('consoleLogs').innerText.split('\\n') : []);

      const q = (filterEl ? filterEl.value : '').trim().toLowerCase();
      const filtered = q ? rawLines.filter(line => String(line).toLowerCase().includes(q)) : rawLines;

      if (cntEl) {
        cntEl.innerText = q ? `${filtered.length} / ${rawLines.length}줄` : `${rawLines.length}줄`;
      }

      if (filtered.length === 0) {
        outEl.innerText = q
          ? `'${filterEl.value}' 키워드와 일치하는 로그 라인이 없습니다.`
          : '아직 출력된 실행 로그가 없습니다. 시나리오 [실행] 버튼을 누르면 실시간 로그가 기록됩니다.';
      } else {
        outEl.innerText = filtered.join('\\n');
      }

      if (!autoChk || autoChk.checked) {
        outEl.scrollTop = outEl.scrollHeight;
      }
    }

    function openConsoleLogModal() {
      const modal = document.getElementById('ssqConsoleLogModal');
      if (!modal) return;
      modal.style.display = 'flex';
      renderModalConsoleLogs();
      fetch('/api/status')
        .then(r => r.json())
        .then(st => syncConsoleLogsState(st))
        .catch(() => {});
    }

    function closeConsoleLogModal() {
      const modal = document.getElementById('ssqConsoleLogModal');
      if (modal) modal.style.display = 'none';
    }

    function copyConsoleLogs() {
      const outEl = document.getElementById('modalConsoleLogs');
      const txt = outEl ? outEl.innerText : '';
      if (!txt.trim()) {
        showToast('복사할 로그가 없습니다.', 'warning');
        return;
      }
      navigator.clipboard?.writeText(txt).then(() => {
        showToast('콘솔 로그가 클립보드에 복사되었습니다.', 'success');
      });
    }

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        const m = document.getElementById('ssqConsoleLogModal');
        if (m && m.style.display === 'flex') closeConsoleLogModal();
      }
    });

    // Defect Accordion, Filters & Bulk Actions
    function toggleDefectCardExpand(sigKey, itemEl) {
      if (!itemEl) return;
      const nowExp = !itemEl.classList.contains('expanded');
      itemEl.classList.toggle('expanded', nowExp);
      if (nowExp) expandedDefectSigs.add(sigKey);
      else expandedDefectSigs.delete(sigKey);
    }

    function toggleExpandAllDefects() {
      expandAllDefects = !expandAllDefects;
      const btn = document.getElementById('btnExpandAllDefects');
      if (btn) {
        btn.innerHTML = expandAllDefects
          ? '<i class="fa-solid fa-down-left-and-up-right-to-center"></i> 전체 상세 접기'
          : '<i class="fa-solid fa-up-right-and-down-left-from-center"></i> 전체 상세 펼치기';
      }
      if (!expandAllDefects) expandedDefectSigs.clear();
      renderDefects(latestDefectsCache, true);
    }

    function toggleSeverityFilter(sev) {
      activeSeverityFilter = (activeSeverityFilter === sev) ? 'all' : sev;
      ['critical', 'high', 'medium', 'low'].forEach(s => {
        const card = document.getElementById('statCard' + s.charAt(0).toUpperCase() + s.slice(1));
        if (card) card.classList.toggle('active-filter', activeSeverityFilter === s);
      });
      renderDefects(latestDefectsCache, true);
    }

    function setDefectCategoryFilter(cat) {
      activeCategoryFilter = cat || 'all';
      const map = { all: 'fChipAll', new: 'fChipNew', link: 'fChipLink', visual: 'fChipVisual' };
      Object.keys(map).forEach(k => {
        const el = document.getElementById(map[k]);
        if (el) el.classList.toggle('active', k === activeCategoryFilter);
      });
      renderDefects(latestDefectsCache, true);
    }

    function applyDefectFilters() {
      renderDefects(latestDefectsCache, true);
    }

    function resetAllDefectFilters() {
      activeSeverityFilter = 'all';
      ['Critical', 'High', 'Medium', 'Low'].forEach(s => {
        const card = document.getElementById('statCard' + s);
        if (card) card.classList.remove('active-filter');
      });
      const sIn = document.getElementById('defectSearchInput');
      if (sIn) sIn.value = '';
      const uSel = document.getElementById('defectUrlFilter');
      if (uSel) uSel.value = 'all';
      setDefectCategoryFilter('all');
    }

    function toggleSelectDefect(sigKey, checked) {
      if (checked) selectedDefectSigs.add(sigKey);
      else selectedDefectSigs.delete(sigKey);
      updateBulkActionBar();
    }

    function toggleSelectAllDefects(checked) {
      document.querySelectorAll('#defectList .defect-item').forEach(el => {
        const sig = el.dataset.sig;
        const chk = el.querySelector('.defect-chk');
        if (chk) chk.checked = checked;
        if (sig) {
          if (checked) selectedDefectSigs.add(sig);
          else selectedDefectSigs.delete(sig);
        }
      });
      updateBulkActionBar();
    }

    function updateBulkActionBar() {
      const bar = document.getElementById('bulkActionBar');
      const cntEl = document.getElementById('bulkSelectedCount');
      if (!bar || !cntEl) return;
      const cnt = selectedDefectSigs.size;
      cntEl.innerText = cnt;
      bar.style.display = cnt > 0 ? 'flex' : 'none';
      const chkAll = document.getElementById('chkSelectAllDefects');
      if (chkAll && cnt === 0) chkAll.checked = false;
    }

    function bulkCopySelectedDefects() {
      const selected = latestDefectsCache.filter((d, idx) => selectedDefectSigs.has(d.exact_sig || ('idx_' + idx)));
      if (selected.length === 0) return;
      const txt = selected.map(d => d.jira_full || d.jira_title).join('\\n\\n' + '='.repeat(60) + '\\n\\n');
      navigator.clipboard.writeText(txt).then(() => {
        showToast(`선택한 ${selected.length}건의 Jira 티켓이 복사되었습니다!`, 'success');
      });
    }

    async function bulkIgnoreSelectedDefects() {
      const selected = latestDefectsCache.filter((d, idx) => selectedDefectSigs.has(d.exact_sig || ('idx_' + idx)));
      if (selected.length === 0) return;
      if (!confirm(`선택한 ${selected.length}건의 항목을 모두 [정상 디자인 (오탐 무시)] 규칙으로 등록하시겠습니까?`)) return;
      for (const d of selected) {
        await fetch('/api/triage/ignore', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ defect: d })
        });
      }
      selectedDefectSigs.clear();
      loadIgnoreBadgeCount();
      pollState();
      showToast(`선택한 ${selected.length}건이 정상 디자인(무시)으로 일괄 처리되었습니다.`, 'success');
    }

    // Favorite & Recent URLs Quick-Picker
    const DEFAULT_FAV_PRESETS = [
      { name: '🇬🇧 UK Galaxy S24 Ultra PD', urls: ['https://www.samsung.com/uk/smartphones/galaxy-s24-ultra/'] },
      { name: '🇦🇪 AE The Serif TV PD', urls: ['https://www.samsung.com/ae/lifestyle-tvs/the-serif/'] }
    ];

    function getSavedFavUrls() {
      try {
        const raw = localStorage.getItem('ssq_fav_urls');
        if (raw) {
          const parsed = JSON.parse(raw);
          if (Array.isArray(parsed) && parsed.length > 0) return parsed;
        }
      } catch(e) {}
      return DEFAULT_FAV_PRESETS;
    }

    function toggleUrlPresetsPanel() {
      const panel = document.getElementById('urlPresetsPanel');
      if (!panel) return;
      const willOpen = panel.style.display === 'none';
      if (willOpen) {
        setInputCardCollapsed(false);
        renderUrlPresetsPanel();
        panel.style.display = 'block';
      } else {
        panel.style.display = 'none';
      }
    }

    async function saveCurrentUrlFavorite() {
      const raw = (document.getElementById('urlInput').value || '').trim();
      const urls = raw.split(/[\\r\\n,;]+/).map(u => u.trim()).filter(u => u.startsWith('http'));
      if (urls.length === 0) {
        showToast('먼저 입력창에 저장할 URL을 입력해 주세요.', 'warning');
        return;
      }
      const label = await openSsqInputModal({
        title: '즐겨찾기 저장',
        subtitle: '저장할 즐겨찾기 이름을 입력하세요.',
        label: '즐겨찾기 이름',
        placeholder: '이름 입력',
        defaultValue: `${urls[0].replace(/^https?:\/\/(www\.)?samsung\.com/, '').slice(0, 28)} (${urls.length}개)`,
      });
      if (!label) return;
      const list = getSavedFavUrls();
      list.unshift({ name: label.trim(), urls: urls });
      try { localStorage.setItem('ssq_fav_urls', JSON.stringify(list.slice(0, 20))); } catch(e) {}
      renderUrlPresetsPanel();
      document.getElementById('urlPresetsPanel').style.display = 'block';
      showToast(`⭐ '${label}' 즐겨찾기가 저장되었습니다!`, 'success');
    }

    function removeFavUrlItem(idx) {
      const list = getSavedFavUrls();
      list.splice(idx, 1);
      try { localStorage.setItem('ssq_fav_urls', JSON.stringify(list)); } catch(e) {}
      renderUrlPresetsPanel();
    }

    function loadPresetUrlsToInput(urls) {
      document.getElementById('urlInput').value = (urls || []).join('\\n');
      document.getElementById('urlPresetsPanel').style.display = 'none';
      showToast(`URL ${(urls || []).length}개를 입력창에 불러왔습니다.`, 'info');
    }

    function toggleSsqFolderPane() {
      const pane = document.getElementById('ssqFolderPane');
      if (!pane) return;
      pane.classList.toggle('collapsed');
      if (!pane.classList.contains('collapsed')) {
        renderUrlPresetsPanel();
      }
    }

    function switchFolderPaneTab(tab) {
      const isFav = tab === 'fav';
      const bFav = document.getElementById('fTabBtnFav');
      const bRec = document.getElementById('fTabBtnRec');
      const pFav = document.getElementById('fPaneFavBody');
      const pRec = document.getElementById('fPaneRecBody');
      if (bFav) bFav.classList.toggle('active', isFav);
      if (bRec) bRec.classList.toggle('active', !isFav);
      if (pFav) pFav.style.display = isFav ? 'flex' : 'none';
      if (pRec) pRec.style.display = isFav ? 'none' : 'flex';
      renderUrlPresetsPanel();
    }

    function renderUrlPresetsPanel() {
      const favWrap = document.getElementById('favUrlsListWrap');
      const recWrap = document.getElementById('recentUrlsListWrap');
      const favs = getSavedFavUrls();
      if (favWrap) {
        favWrap.innerHTML = favs.map((f, idx) => `
          <div class="folder-tree-item" onclick='loadPresetUrlsToInput(${JSON.stringify(f.urls || [])})'>
            <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap; flex:1; font-weight:600; color:#c8cdd6;">
              <i class="fa-regular fa-folder" style="color:#848b98; margin-right:6px;"></i>${escapeHtml(f.name)}
            </span>
            <span style="font-size:10.5px; color:#848b98; font-weight:600;">${(f.urls || []).length}</span>
            <button type="button" class="btn-copy-mini" style="padding:0 5px; font-size:10px; border:none; background:transparent; color:#6b7280;" onclick="event.stopPropagation(); removeFavUrlItem(${idx})">✕</button>
          </div>
        `).join('');
      }
      if (recWrap) {
        fetch('/api/history').then(r => r.json()).then(records => {
          renderGrassGridAndTable(records || []);
          const recent = (records || []).slice(0, 10);
          if (recent.length === 0) {
            recWrap.innerHTML = '<div style="font-size:11.5px; color:var(--text-muted); padding:6px 4px;">최근 실행 이력이 없습니다.</div>';
            return;
          }
          const itemsHtml = recent.map(r => {
            const uList = r.urls || [];
            const first = (uList[0] || '-').replace(/^https?:\/\/(www\.)?samsung\.com/, '');
            const totalDef = (r.summary && r.summary.total) || 0;
            return `
              <div class="folder-tree-item" onclick='loadPresetUrlsToInput(${JSON.stringify(uList)})' title="${escapeHtml((uList || []).join('\\n'))}">
                <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap; flex:1; color:#b8bfc9;">
                  <i class="fa-regular fa-file-lines" style="color:#78808f; margin-right:6px;"></i>${escapeHtml(first)}
                </span>
                <span style="font-size:10.5px; color:${totalDef > 0 ? '#b87a7a' : '#6c9c84'}; font-weight:600;">${totalDef}</span>
              </div>
            `;
          }).join('');
          recWrap.innerHTML = itemsHtml;
          const subWrap = document.getElementById('recentUrlsSidebarSubWrap');
          if (subWrap) subWrap.innerHTML = itemsHtml;
        }).catch(() => {});
      }
    }

    setTimeout(() => renderUrlPresetsPanel(), 300);

    // Slide-Over Quick Jira Registration Drawer
    function openJiraSlideDrawer(defectIdx) {
      const d = (typeof defectIdx === 'number' && latestDefectsCache[defectIdx])
        ? latestDefectsCache[defectIdx]
        : (latestDefectsCache[0] || null);
      if (d) {
        pendingJiraExactSig = d.exact_sig || '';
        document.getElementById('drawerJiraUrl').value = d.location_url || d.page_url || '';
        document.getElementById('drawerJiraSummary').value = d.jira_title || d.summary_en || '';
        document.getElementById('drawerJiraDesc').value = d.jira_full || d.detail_kr || '';
      }
      document.getElementById('drawerJiraMsg').innerText = '';
      document.getElementById('jiraSlideDrawer').classList.add('open');
    }

    function closeJiraSlideDrawer() {
      document.getElementById('jiraSlideDrawer').classList.remove('open');
    }

    function submitDrawerJira() {
      const summary = document.getElementById('drawerJiraSummary').value.trim();
      const description = document.getElementById('drawerJiraDesc').value.trim();
      const targetUrl = document.getElementById('drawerJiraUrl').value.trim();
      const sourceKey = document.getElementById('drawerJiraSourceKey').value.trim();
      const pat = (document.getElementById('jiraPat') || {}).value ? document.getElementById('jiraPat').value.trim() : '';

      if (!summary) {
        showToast('Jira 제목(Summary)을 입력해 주세요.', 'warning');
        return;
      }
      const btn = document.getElementById('btnSubmitDrawerJira');
      const msgEl = document.getElementById('drawerJiraMsg');
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> 티켓 생성 중...';
      msgEl.innerText = '';

      fetch('/api/jira/create', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          summary,
          description,
          target_url: targetUrl,
          source_key: sourceKey,
          pat,
          exact_sig: pendingJiraExactSig
        })
      }).then(r => r.json()).then(res => {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-paper-plane"></i> 즉시 Jira 티켓 생성';
        if (res.status === 'success') {
          msgEl.style.color = 'var(--success)';
          msgEl.innerHTML = `🎉 생성 완료: <a href="${res.ticket_url}" target="_blank" style="color:var(--accent);">${res.ticket_key} ↗</a>`;
          showToast(`🎫 Jira 티켓 [${res.ticket_key}] 생성 완료!`, 'success');
          lastRenderedJsonHash = '';
          pollState();
          if (typeof loadWorkspaceBootstrap === 'function') loadWorkspaceBootstrap(true);
        } else {
          msgEl.style.color = 'var(--danger)';
          msgEl.innerText = '❌ 등록 실패: ' + res.message;
          showToast('Jira 등록 실패: ' + res.message, 'error');
        }
      }).catch(err => {
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-paper-plane"></i> 즉시 Jira 티켓 생성';
        msgEl.style.color = 'var(--danger)';
        msgEl.innerText = '오류: ' + err;
      });
    }

    try {
      const savedTheme = localStorage.getItem('ssq_theme');
      if (savedTheme === 'light') applyAppTheme('light');
    } catch(e) {}

    // Hook applyAuthUI to also load workspace, dashboard, checkpoint banner, ignore badge & team notice upon login
    const _origApplyAuthUI = applyAuthUI;
    applyAuthUI = function(st) {
      _origApplyAuthUI(st);
      if (st && st.authenticated) {
        const isAdmin = st.profile && (st.profile.role === 'super_admin' || st.profile.role === 'admin');
        const scnBtn = document.getElementById('btnAdminAddScenario');
        if (scnBtn) scnBtn.style.display = isAdmin ? 'inline-flex' : 'none';
        loadIgnoreBadgeCount();
        loadCheckpointBanner();
        refreshTeamNoticeSilently();
        if (typeof loadWorkspaceBootstrap === 'function') loadWorkspaceBootstrap(true);
        if (currentActiveTabId === 'tabDashboard' && typeof loadProjectDashboard === 'function') loadProjectDashboard();
      }
    };

    // Initialize Authentication Gate on startup
    checkAuthSession(false);
  </script>
</body>
</html>
"""

@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route("/ssq_icon.png")
def serve_root_icon():
    return send_from_directory(STUDIO_DIR, "ssq_icon.png")

@app.route("/favicon.ico")
def favicon():
    return send_from_directory(STUDIO_DIR, "ssq_icon.ico", mimetype="image/vnd.microsoft.icon")

@app.route("/manifest.json")
def manifest():
    return send_from_directory(STUDIO_DIR, "manifest.json", mimetype="application/manifest+json")

# ==================== Auth & Admin Center API Routes ====================
@app.route("/api/auth/me")
def api_auth_me():
    force = request.args.get("refresh") == "1"
    st = AUTH_MANAGER.get_auth_state(force_refresh=force)
    pending_count = 0
    if st.get("authenticated") and AUTH_MANAGER.is_admin():
        ok, _, users = AUTH_MANAGER.admin_list_users()
        if ok:
            pending_count = sum(1 for u in users if u.get("status") == "pending")
    st["pending_count"] = pending_count
    return jsonify(st)

@app.route("/api/auth/schema_sql")
def api_auth_schema_sql():
    return jsonify({"sql": AUTH_MANAGER.get_schema_sql()})

@app.route("/api/auth/setup_supabase", methods=["POST"])
def api_setup_supabase():
    # Only allow initial setup when unconfigured, OR reconfiguration by active super_admin
    if AUTH_MANAGER.is_configured():
        prof = AUTH_MANAGER.get_active_profile()
        if not prof or prof.get("role") != "super_admin":
            return jsonify({"status": "error", "message": "이미 클라우드 연결이 설정되어 있습니다. 변경하려면 최고 관리자 권한이 필요합니다."}), 403
    data = request.json or {}
    ok, msg = AUTH_MANAGER.save_config(
        data.get("supabase_url", ""),
        data.get("supabase_anon_key", ""),
    )
    return jsonify({"status": "success" if ok else "error", "message": msg})

@app.route("/api/auth/signup", methods=["POST"])
def api_auth_signup():
    data = request.json or {}
    res = AUTH_MANAGER.sign_up(
        email=data.get("email", ""),
        password=data.get("password", ""),
        name=data.get("name", ""),
        department=data.get("department", ""),
        invite_code=data.get("invite_code", ""),
    )
    return jsonify(res)

@app.route("/api/auth/login", methods=["POST"])
def api_auth_login():
    data = request.json or {}
    res = AUTH_MANAGER.sign_in(
        email=data.get("email", ""),
        password=data.get("password", ""),
        remember_me=bool(data.get("remember_me", True)),
    )
    return jsonify(res)

@app.route("/api/auth/logout", methods=["POST"])
def api_auth_logout():
    AUTH_MANAGER.sign_out()
    return jsonify({"status": "success"})

@app.route("/api/auth/reset_password", methods=["POST"])
def api_auth_reset_pw():
    data = request.json or {}
    ok, msg = AUTH_MANAGER.send_password_reset_email(data.get("email", ""))
    return jsonify({"status": "success" if ok else "error", "message": msg})

@app.route("/api/auth/profile", methods=["POST"])
@require_active_user
def api_auth_update_profile():
    data = request.json or {}
    ok, msg, prof = AUTH_MANAGER.update_my_profile(
        name=data.get("name", ""),
        department=data.get("department", ""),
    )
    if not ok:
        return jsonify({"status": "error", "message": msg})
    pat = (data.get("jira_pat") or "").strip()
    if pat:
        AUTH_MANAGER.save_my_jira_pat(pat)
        msg = "프로필 정보와 내 전용 Jira 암호화 토큰이 저장되었습니다."
    return jsonify({"status": "success", "message": msg, "profile": prof})

@app.route("/api/auth/change_password", methods=["POST"])
@require_active_user
def api_auth_change_password():
    data = request.json or {}
    ok, msg = AUTH_MANAGER.change_my_password(data.get("new_password", ""))
    return jsonify({"status": "success" if ok else "error", "message": msg})

@app.route("/api/admin/users")
@require_active_user
@require_admin
def api_admin_users():
    ok, msg, users = AUTH_MANAGER.admin_list_users()
    if not ok:
        return jsonify({"status": "error", "message": msg}), 400
    _, settings = AUTH_MANAGER.admin_get_settings()
    return jsonify({"status": "success", "users": users, "settings": settings})

@app.route("/api/admin/user_status", methods=["POST"])
@require_active_user
@require_admin
def api_admin_set_status():
    data = request.json or {}
    ok, msg = AUTH_MANAGER.admin_set_user_status(
        target_id=data.get("user_id", ""),
        new_status=data.get("status", ""),
    )
    return jsonify({"status": "success" if ok else "error", "message": msg})

@app.route("/api/admin/user_role", methods=["POST"])
@require_active_user
@require_admin
def api_admin_set_role():
    data = request.json or {}
    ok, msg = AUTH_MANAGER.admin_set_user_role(
        target_id=data.get("user_id", ""),
        new_role=data.get("role", ""),
    )
    return jsonify({"status": "success" if ok else "error", "message": msg})

@app.route("/api/admin/settings", methods=["POST"])
@require_active_user
@require_admin
def api_admin_save_settings():
    data = request.json or {}
    ok, msg = AUTH_MANAGER.admin_update_settings(
        approval_mode=data.get("approval_mode", "manual"),
        invite_code=data.get("invite_code", ""),
    )
    return jsonify({"status": "success" if ok else "error", "message": msg})

@app.route("/api/admin/reset_email", methods=["POST"])
@require_active_user
@require_admin
def api_admin_reset_email():
    data = request.json or {}
    ok, msg = AUTH_MANAGER.send_password_reset_email(data.get("email", ""))
    return jsonify({"status": "success" if ok else "error", "message": msg})

# ==================== Protected QA Engine Routes ====================
@app.route("/api/status")
def get_status():
    # Returns HTTP 200 for Electron health probe, but masks QA data unless actively authenticated
    st = AUTH_MANAGER.get_auth_state()
    if not st.get("authenticated"):
        return jsonify({
            "authenticated": False,
            "account_status": st.get("account_status", "unauthenticated"),
            "status": "idle",
            "progress": 0,
            "current_stage": "",
            "logs": [],
            "defects": [],
            "summary": {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0},
            "latest_report_filename": "",
        })
    if QA_STATE.get("status") != "running":
        populate_state_from_latest_results()
    resp = dict(QA_STATE)
    resp["authenticated"] = True
    return jsonify(resp)

@app.route("/api/history")
@require_active_user
def get_history():
    return jsonify(load_history())

@app.route("/api/scenarios")
@require_active_user
def get_scenarios():
    return jsonify(load_scenarios())

@app.route("/api/upload_file", methods=["POST"])
@require_active_user
def upload_file():
    if "file" not in request.files:
        return jsonify({"urls": []})
    f = request.files["file"]
    filename = f.filename.lower()
    save_path = STUDIO_DIR / f.filename
    f.save(save_path)
    
    urls = []
    try:
        if filename.endswith(".csv"):
            import pandas as pd
            df = pd.read_csv(save_path)
            for col in df.columns:
                matches = df[col].astype(str).str.extractall(r'(https?://[^\s,;"\']+)')
                if not matches.empty:
                    urls.extend(matches[0].tolist())
        elif filename.endswith((".xlsx", ".xls")):
            import pandas as pd
            df = pd.read_excel(save_path)
            for col in df.columns:
                matches = df[col].astype(str).str.extractall(r'(https?://[^\s,;"\']+)')
                if not matches.empty:
                    urls.extend(matches[0].tolist())
        else:
            with open(save_path, "r", encoding="utf-8", errors="ignore") as fp:
                for line in fp:
                    import re
                    m = re.findall(r'https?://[^\s,;"\']+', line)
                    urls.extend(m)
    except Exception as e:
        print(f"Error parsing file: {e}")
    finally:
        if os.path.exists(save_path):
            try:
                os.remove(save_path)
            except Exception:
                pass

    dedup = []
    seen = set()
    for u in urls:
        if u not in seen:
            seen.add(u)
            dedup.append(u)
    return jsonify({"urls": dedup})

@app.route("/api/open_browser", methods=["POST"])
@require_active_user
def open_browser():
    data = request.json or {}
    url = data.get("url", "").strip()
    if url and (url.startswith("http://") or url.startswith("https://")):
        try:
            if hasattr(os, "startfile"):
                os.startfile(url)
            else:
                import webbrowser
                webbrowser.open(url)
            return jsonify({"status": "ok", "url": url})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500
    return jsonify({"status": "invalid_url"}), 400

@app.route("/api/jira/create", methods=["POST"])
@require_active_user
def create_jira_issue():
    data = request.json or {}
    summary = data.get("summary")
    description = data.get("description")
    target_url = data.get("target_url")
    source_key = data.get("source_key")
    pat = (data.get("pat") or "").strip()
    exact_sig = (data.get("exact_sig") or "").strip()

    prof = AUTH_MANAGER.get_active_profile() or {}
    user_label = prof.get("name") or prof.get("email") or "QA"

    try:
        from jira_client import SamsungJiraClient, DEFAULT_JIRA_PAT
        from jira_cloner import SamsungJiraCloner
        
        vault_pat = AUTH_MANAGER.get_my_jira_pat()
        token = pat if pat else (vault_pat if vault_pat else DEFAULT_JIRA_PAT)
        cloner = SamsungJiraCloner(pat=token)

        if source_key:
            res = cloner.clone_issue(
                source_key=source_key,
                target_url=target_url or "https://www.samsung.com",
                summary_override=summary,
                body_override=description,
                comment=f"Cloned via Samsung QA Studio for {target_url}"
            )
            if res.get("status") == "success":
                t_key = res.get("cloned_issue_key")
                t_url = f"https://jira.secext.samsung.net/browse/{t_key}"
                if exact_sig and t_key:
                    entry = STAGE2_MANAGER.stamp_jira_link(exact_sig, t_key, t_url, user_label, summary or "")
                    STAGE3_MANAGER.push_jira_stamp_cloud(entry)
                    populate_state_from_latest_results()
                return jsonify({
                    "status": "success",
                    "ticket_key": t_key,
                    "ticket_url": t_url
                })
            else:
                return jsonify({"status": "error", "message": res.get("message", "Cloning failed")})
        else:
            client = SamsungJiraClient(pat=token)
            m = re.search(r"\[([A-Z0-9_-]+)\]", summary)
            proj = m.group(1) if m else "SMN"
            create_payload = {
                "fields": {
                    "project": {"key": proj},
                    "summary": summary,
                    "description": description,
                    "issuetype": {"name": "Bug"}
                }
            }
            res = client._request("POST", "issue", create_payload)
            k = res.get("key")
            t_url = f"https://jira.secext.samsung.net/browse/{k}"
            if exact_sig and k:
                entry = STAGE2_MANAGER.stamp_jira_link(exact_sig, k, t_url, user_label, summary or "")
                STAGE3_MANAGER.push_jira_stamp_cloud(entry)
                populate_state_from_latest_results()
            return jsonify({
                "status": "success",
                "ticket_key": k,
                "ticket_url": t_url
            })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})

# ==================== Stage 2 API Routes (Batch, Triage, Excel, Storage) ====================
@app.route("/api/batch/checkpoint", methods=["GET", "DELETE"])
@require_active_user
def api_batch_checkpoint():
    if request.method == "DELETE":
        STAGE2_MANAGER.clear_checkpoint()
        return jsonify({"status": "success"})
    return jsonify(STAGE2_MANAGER.get_checkpoint_summary())

@app.route("/api/batch/control", methods=["POST"])
@require_active_user
def api_batch_control():
    global ACTIVE_PROC, QA_STATE
    data = request.json or {}
    action = str(data.get("action") or "run").lower()
    if action not in ("run", "pause", "stop"):
        return jsonify({"status": "error", "message": "잘못된 제어 명령입니다."}), 400

    STAGE2_MANAGER.write_control(action)
    if action == "pause":
        QA_STATE["paused"] = True
        QA_STATE["current_stage"] = "⏸ 일시정지 중 ([계속 진행]을 누르면 이어서 검사합니다)"
    elif action == "run":
        QA_STATE["paused"] = False
        QA_STATE["current_stage"] = "▶ 검증을 다시 이어서 수행 중..."
    elif action == "stop":
        QA_STATE["paused"] = False
        QA_STATE["current_stage"] = "⏹ 사용자 중지 처리 및 완료 결과 저장 중..."
        proc_ref = ACTIVE_PROC
        if proc_ref is not None and proc_ref.poll() is None:
            def _kill_gracefully(p):
                import time as _t
                _t.sleep(1.2)
                if p.poll() is None:
                    try:
                        if os.name == "nt":
                            subprocess.run(
                                ["taskkill", "/pid", str(p.pid), "/T", "/F"],
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL,
                            )
                        else:
                            p.terminate()
                    except Exception:
                        pass
            threading.Thread(target=_kill_gracefully, args=(proc_ref,), daemon=True).start()

    return jsonify({"status": "success", "action": action})

@app.route("/api/triage/ignore_list")
@require_active_user
def api_triage_ignore_list():
    STAGE3_MANAGER.sync_team_triage()
    return jsonify({"status": "success", "rules": STAGE2_MANAGER.list_ignore_rules()})

@app.route("/api/triage/ignore", methods=["POST"])
@require_active_user
def api_triage_ignore():
    data = request.json or {}
    defect = data.get("defect") or {}
    prof = AUTH_MANAGER.get_active_profile() or {}
    user_label = prof.get("name") or prof.get("email") or "QA"
    rule = STAGE2_MANAGER.add_ignore_rule(defect, user_label=user_label)
    STAGE3_MANAGER.push_ignore_rule_cloud(rule)
    populate_state_from_latest_results(keep_running_status=True)
    return jsonify({"status": "success", "rule": rule})

@app.route("/api/triage/unignore", methods=["POST"])
@require_active_user
def api_triage_unignore():
    data = request.json or {}
    r_sig = str(data.get("rule_sig") or "")
    STAGE2_MANAGER.remove_ignore_rule(r_sig)
    STAGE3_MANAGER.delete_ignore_rule_cloud(r_sig)
    populate_state_from_latest_results(keep_running_status=True)
    return jsonify({"status": "success"})

@app.route("/api/triage/jira_stamp", methods=["POST"])
@require_active_user
def api_triage_jira_stamp():
    data = request.json or {}
    exact_sig = str(data.get("exact_sig") or "").strip()
    ticket_key = str(data.get("ticket_key") or "").strip()
    prof = AUTH_MANAGER.get_active_profile() or {}
    user_label = prof.get("name") or prof.get("email") or "QA"
    if not ticket_key:
        STAGE2_MANAGER.remove_jira_link(exact_sig)
        STAGE3_MANAGER.delete_jira_stamp_cloud(exact_sig)
    else:
        entry = STAGE2_MANAGER.stamp_jira_link(
            exact_sig=exact_sig,
            ticket_key=ticket_key,
            user_label=user_label,
            jira_title=str(data.get("jira_title") or ""),
        )
        STAGE3_MANAGER.push_jira_stamp_cloud(entry)
    populate_state_from_latest_results(keep_running_status=True)
    return jsonify({"status": "success"})

@app.route("/api/export_excel", methods=["GET", "POST"])
@require_active_user
def api_export_excel():
    import io as _io
    prof = AUTH_MANAGER.get_active_profile() or {}
    runner = f"{prof.get('name', '')} ({prof.get('email', '')})".strip()
    if request.method == "POST" and request.is_json:
        payload = request.json or {}
        scoped_defs = payload.get("defects") or []
        sm = {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": len(scoped_defs)}
        for d in scoped_defs:
            sv = str(d.get("severity") or "low").lower()
            if sv in sm:
                sm[sv] += 1
        xlsx_bytes = STAGE2_MANAGER.generate_excel_bytes(
            defects=scoped_defs,
            summary=sm,
            meta={"runner": runner, "scope": payload.get("scope_label", "")},
            ignored_count=0,
        )
    else:
        if QA_STATE.get("status") != "running":
            populate_state_from_latest_results()
        xlsx_bytes = STAGE2_MANAGER.generate_excel_bytes(
            defects=QA_STATE.get("defects", []),
            summary=QA_STATE.get("summary", {}),
            meta={"runner": runner},
            ignored_count=int(QA_STATE.get("ignored_count", 0)),
        )
    fname = f"Samsung_QA_Report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return send_file(
        _io.BytesIO(xlsx_bytes),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=fname,
    )

@app.route("/api/storage/info")
@require_active_user
def api_storage_info():
    info = STAGE2_MANAGER.inspect_storage()
    info["status"] = "success"
    return jsonify(info)

@app.route("/api/storage/settings", methods=["POST"])
@require_active_user
def api_storage_settings():
    data = request.json or {}
    cfg = STAGE2_MANAGER.save_storage_settings(int(data.get("auto_clean_days", 30)))
    return jsonify({"status": "success", **cfg})

@app.route("/api/storage/clean", methods=["POST"])
@require_active_user
def api_storage_clean():
    data = request.json or {}
    res = STAGE2_MANAGER.clean_storage(
        older_than_days=int(data.get("older_than_days", 30)),
        include_reports=bool(data.get("include_reports", False)),
    )
    res["status"] = "success"
    return jsonify(res)

def extract_smart_location(d, page_u):
    try:
        from unified_reporter import generate_text_fragment
    except Exception:
        def generate_text_fragment(raw_text, context_text="", prefix="", suffix=""):
            return ""

    loc_info = d.get("location_info") or {}
    ctx = str(loc_info.get("context") or "").strip()
    comp = str(loc_info.get("component") or "").strip()
    raw_t = str(d.get("full_target") or d.get("target") or "").strip()
    area = str(d.get("area") or "").strip()
    detail = str(d.get("detail_kr") or d.get("detail") or "").strip()
    pid = str(loc_info.get("parentId") or "").strip()
    prefix_t = str(loc_info.get("textPrefix") or "").strip()
    cat = str(d.get("category_key") or "").upper()
    is_img_defect = cat in ("IMAGE", "VIDEO", "OVERLAP") or "Visual" in str(d.get("source", "")) or "Media" in str(d.get("source", ""))
    is_carousel = bool(loc_info.get("isCarouselCta", False))

    non_dom_labels = (
        "Alt 없음", "동영상 컴포넌트", "비디오 썸네일", "콘텐츠 중복 노출 발견",
        "Main Body Component", "Main Body", "Default", "LNB Direct Link",
        "Collapsed UI Component", "CSS BG Section", "배경 이미지 섹션",
        "Background Image", "Image", "Video", "비디오 컴포넌트", "Video Player", "팝업 비디오",
        "Default > Default", "Main Body (GNB 아래 ~ Breadcrumb 전)"
    )

    if (not ctx or ctx in non_dom_labels) and comp and comp not in non_dom_labels and not comp.startswith(("pd", "div", "Default")):
        ctx = comp

    if cat == "DUPLICATED" or "중복" in detail or "중복" in raw_t:
        m = re.search(r'\[텍스트 미리보기\]:.*?<span[^>]*>([\s\S]*?)</span>', detail)
        if m:
            raw_snippet = m.group(1).strip()
            lines = [l.strip() for l in raw_snippet.split('\n') if l.strip()]
            if lines:
                first = lines[0]
                first_clean = re.sub(r'[\.\d\*\‡\†]+$', '', first).strip()
                if '.' in first_clean and len(first_clean.split('.')[0]) >= 10:
                    first_clean = first_clean.split('.')[0].strip()
                if len(first_clean) >= 4:
                    ctx = first_clean[:50]
        m_id = re.search(r'\(([a-zA-Z0-9_\-]+)\)', detail)
        if m_id and not pid:
            pid = m_id.group(1)

    if (not ctx or ctx in non_dom_labels) and area and ("섹션:" in area or "Section:" in area or len(area) > 5):
        clean_area = re.sub(r'^(섹션|Section|Area)\s*:\s*', '', area, flags=re.I).rstrip('.').strip()
        clean_area = clean_area.split('...')[0].strip()
        if '.' in clean_area and len(clean_area.split('.')[0]) >= 10:
            clean_area = clean_area.split('.')[0].strip()
        if clean_area and clean_area not in non_dom_labels:
            ctx = clean_area

    if raw_t in non_dom_labels or not raw_t:
        raw_t = ctx if (ctx and ctx not in non_dom_labels) else ""
    elif is_img_defect and ctx and ctx not in non_dom_labels:
        raw_t = ctx

    is_bc = "breadcrumb" in ctx.lower() or "브레드크럼" in area.lower() or "breadcrumb" in comp.lower()
    if is_bc and not prefix_t:
        prefix_t = "Home"

    frag = ""
    if page_u and page_u.startswith("http"):
        if is_img_defect:
            if ctx and ctx not in non_dom_labels:
                if " > " in ctx:
                    parts = [p.strip() for p in ctx.split(" > ") if p.strip()]
                    frag = generate_text_fragment(parts[-1], "")
                    if not frag and len(parts) > 1:
                        frag = generate_text_fragment(parts[0], "")
                else:
                    frag = generate_text_fragment(ctx, "")
            if not frag and comp and comp not in non_dom_labels and not comp.startswith(("pd", "div", "Default")):
                frag = generate_text_fragment(comp, "")
            if not frag and raw_t and raw_t not in non_dom_labels:
                frag = generate_text_fragment(raw_t, "")
        elif is_carousel and ctx:
            target_t = ctx.split(" > ")[0].strip() if " > " in ctx else ctx
            frag = generate_text_fragment(target_t, "", prefix_t)
        else:
            frag = generate_text_fragment(raw_t, ctx, prefix_t)
            if not frag and ctx and ctx not in non_dom_labels:
                frag = generate_text_fragment(ctx, "")

        base_u = page_u.split("#")[0]
        if frag:
            live_url = f"{base_u}#{frag}"
        elif pid:
            live_url = f"{base_u}#{pid}"
        else:
            live_url = base_u
    else:
        raw_start_u = str(loc_info.get("start_url") or "").strip()
        live_url = raw_start_u if raw_start_u.startswith("http") else ""

    clean_sec = ctx if (ctx and ctx not in non_dom_labels) else (comp if (comp and comp not in non_dom_labels and not comp.startswith(("pd", "div", "Default"))) else "")
    return {
        "live_url": live_url,
        "section_title": clean_sec,
        "target_text": raw_t,
        "parent_id": pid,
        "is_breadcrumb": is_bc
    }

def _parse_results_data(res_data, fallback_urls=None):
    raw_defects = []
    if isinstance(res_data, list):
        for page_item in res_data:
            if isinstance(page_item, dict):
                p_url = page_item.get("url") or ""
                fr = page_item.get("fast_result") or {}
                doc_h = fr.get("doc_height") or 0
                p_shot = f"/reports/{str(fr.get('screenshot')).lstrip('/').replace(chr(92), '/')}" if fr.get("screenshot") else ""
                for gd in page_item.get("guide_defects", []):
                    if isinstance(gd, dict):
                        gd["_page_url"] = p_url
                        gd["_doc_height"] = doc_h
                        gd["_page_screenshot"] = p_shot
                        raw_defects.append(gd)
    elif isinstance(res_data, dict):
        p_url = res_data.get("url") or (fallback_urls[0] if fallback_urls else "")
        fr = res_data.get("fast_result") or {}
        doc_h = fr.get("doc_height") or 0
        p_shot = f"/reports/{str(fr.get('screenshot')).lstrip('/').replace(chr(92), '/')}" if fr.get("screenshot") else ""
        for gd in (res_data.get("defects", []) or res_data.get("guide_defects", [])):
            if isinstance(gd, dict):
                gd["_page_url"] = p_url
                gd["_doc_height"] = doc_h
                gd["_page_screenshot"] = p_shot
                raw_defects.append(gd)

    parsed_defects = []
    for d in raw_defects:
        sev = d.get("severity", "Low")
        loc_info = d.get("location_info") or {}
        page_u = d.get("_page_url") or d.get("url") or (fallback_urls[0] if fallback_urls else "")
        loc_res = extract_smart_location(d, page_u)

        raw_start_u = str(loc_info.get("start_url") or "").strip()
        evidence_img = str(loc_info.get("evidence_img") or "").strip()
        is_img_defect = d.get("category_key") in ("IMAGE", "VIDEO", "OVERLAP") or "Visual" in str(d.get("source", ""))
        img_src = ""
        if evidence_img:
            img_src = evidence_img
        elif is_img_defect and (raw_start_u.startswith("http://") or raw_start_u.startswith("https://")):
            img_src = raw_start_u

        comp = str(loc_info.get("component") or "").strip()
        start_u = str(loc_info.get("start_url") or "").strip()
        if not (start_u.startswith("http://") or start_u.startswith("https://")):
            start_u = ""
        final_u = str(loc_info.get("final_url") or "").strip()
        if not (final_u.startswith("http://") or final_u.startswith("https://")):
            final_u = ""
        rect = loc_info.get("rect") or {}
        ry = rect.get("y", 0) or 0
        doc_h = d.get("_doc_height") or 0

        pos_str = ""
        if ry > 0:
            pos_str = f"Y: {int(ry):,}px"
            if doc_h > 0:
                pct = min(100, max(1, int(round((ry / doc_h) * 100))))
                pos_word = "상단" if pct <= 30 else ("중단" if pct <= 70 else "하단")
                pos_str += f" (페이지 {pos_word} {pct}%)"

        parsed_defects.append({
            "severity": sev,
            "source": d.get("source", "UI QA"),
            "device": d.get("device", ""),
            "page_url": page_u,
            "jira_title": d.get("title") or d.get("jira_title") or d.get("summary_en") or d.get("target"),
            "jira_full": d.get("body") or d.get("jira_full_description") or d.get("jira_title"),
            "detail_kr": d.get("detail_kr") or d.get("detail"),
            "location_url": loc_res["live_url"],
            "section_title": loc_res["section_title"],
            "parent_id": loc_res["parent_id"],
            "component": comp,
            "position_str": pos_str,
            "target_text": loc_res["target_text"],
            "start_url": start_u,
            "final_url": final_u,
            "img_src": img_src,
            "page_screenshot": d.get("_page_screenshot") or "",
            "is_breadcrumb": loc_res["is_breadcrumb"]
        })

    return STAGE2_MANAGER.apply_triage_to_defects(parsed_defects)


def run_qa_worker(
    urls,
    device,
    headless,
    mode,
    scenario="ALL",
    runner_label="",
    concurrency=2,
    resume=False,
    scenario_id="",
    scenario_name="",
    checks=None,
    run_type="수동",
):
    global QA_STATE, ACTIVE_PROC
    import time as _time_mod
    t_started = _time_mod.time()
    start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    run_id = f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
    STAGE2_MANAGER.write_control("run")
    if not resume:
        STAGE2_MANAGER.clear_checkpoint()

    QA_STATE["status"] = "running"
    QA_STATE["paused"] = False
    QA_STATE["progress"] = 5
    QA_STATE["batch_done"] = 0
    QA_STATE["batch_total"] = len(urls)
    QA_STATE["current_stage"] = "엔진 초기화 및 대상 로드"
    scn_label = f" (기준: {scenario})" if scenario and scenario != "ALL" else ""
    who_label = f" [실행자: {runner_label}]" if runner_label else ""
    resume_label = " [체크포인트 이어하기]" if resume else ""
    QA_STATE["logs"] = [f"[START] Samsung QA Unified Engine 기동: 총 {len(urls)}개 URL 검증{scn_label}{who_label}{resume_label}"]
    if not resume:
        QA_STATE["defects"] = []
        QA_STATE["summary"] = {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0}
        QA_STATE["diff_summary"] = {"has_comparison": False, "new_count": 0, "persistent_count": 0, "fixed_count": 0, "fixed_defects": []}
        QA_STATE["ignored_count"] = 0
        QA_STATE["latest_report_filename"] = ""

    is_cart_only = (
        str(mode).lower() == "cart_only"
        or str(scenario).upper() == "QA-CART-ONLY"
        or (
            isinstance(checks, dict)
            and bool(checks.get("cart_check", True))
            and not bool(checks.get("link_group", True))
            and not bool(checks.get("visual_group", True))
        )
    )
    cli_mode = "fast" if is_cart_only else (mode if mode in ("auto", "fast", "filter") else "auto")

    # Write URLs to a temporary UTF-8 file and pass via --input to avoid Windows 32,767-char CLI length limit (500+ URLs)
    batch_url_file = _S2_DATA_DIR / f"batch_urls_{run_id}.txt"
    try:
        batch_url_file.write_text("\n".join(urls) + "\n", encoding="utf-8")
    except Exception as _uf_err:
        QA_STATE["logs"].append(f"[WARN] 임시 URL 파일 생성 실패({_uf_err}), 기본 인자 방식으로 폴백합니다.")
        batch_url_file = None

    cmd = [
        PYTHON_EXE,
        "-u",
        str(UNIFIED_DIR / "unified_main.py"),
        *(["--input", str(batch_url_file)] if batch_url_file else ["--url", ",".join(urls)]),
        "--mode", cli_mode,
        "--concurrency", str(max(1, min(4, int(concurrency or 2)))),
        "--checkpoint-file", str(STAGE2_MANAGER.checkpoint_file),
        "--control-file", str(STAGE2_MANAGER.control_file),
        "--no-open"
    ]
    if is_cart_only:
        cmd.append("--cart-only")
    elif isinstance(checks, dict) and checks.get("cart_check") is False:
        cmd.append("--no-cart")
    if resume:
        cmd.append("--resume")
    if scenario and scenario != "ALL":
        cmd.extend(["--scenario", scenario])
    if device == "mobile":
        cmd.extend(["--device", "mobile"])
    elif device == "both":
        cmd.extend(["--device", "both"])
    else:
        cmd.extend(["--device", "desktop"])
    if not headless:
        cmd.append("--headed")

    QA_STATE["logs"].append(f"[CMD] {' '.join(cmd)}")
    QA_STATE["progress"] = 10
    QA_STATE["current_stage"] = "Playwright 브라우저 렌더링 및 UI 검증 중..."

    try:
        results_json_path = UNIFIED_DIR / "reports" / "latest_unified_results.json"
        if not resume and results_json_path.exists():
            try:
                results_json_path.unlink()
            except Exception:
                pass

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        creation_flags = 0x00008000 if os.name == "nt" else 0  # ABOVE_NORMAL_PRIORITY_CLASS to prevent Windows EcoQoS throttling

        proc = subprocess.Popen(
            cmd,
            cwd=str(UNIFIED_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
            creationflags=creation_flags
        )
        ACTIVE_PROC = proc

        for line in proc.stdout:
            clean_line = line.rstrip()
            if not clean_line:
                continue
            QA_STATE["logs"].append(clean_line)
            if len(QA_STATE["logs"]) > 200:
                QA_STATE["logs"].pop(0)

            if clean_line.startswith("[BATCH_PROGRESS]"):
                try:
                    parts_p = clean_line.replace("[BATCH_PROGRESS]", "").strip().split("/")
                    done_n, tot_n = int(parts_p[0]), int(parts_p[1])
                    QA_STATE["batch_done"] = done_n
                    QA_STATE["batch_total"] = tot_n
                    if tot_n > 0:
                        QA_STATE["progress"] = min(96, max(12, int(round((done_n / tot_n) * 90)) + 6))
                    QA_STATE["current_stage"] = f"대량 검증 진행 중 ({done_n}/{tot_n} 페이지 완료)"
                    populate_state_from_latest_results(keep_running_status=True, fallback_urls=urls)
                except Exception:
                    pass
            elif len(urls) == 1:
                if "Starting on" in clean_line:
                    QA_STATE["progress"] = 25
                    QA_STATE["current_stage"] = "페이지 접속 및 레이아웃 안정화"
                elif "Starting gradual scroll" in clean_line:
                    QA_STATE["progress"] = 35
                    QA_STATE["current_stage"] = "전체 페이지 스크롤 및 숨김 요소 수집"
                elif "Capturing full page screenshot" in clean_line:
                    QA_STATE["progress"] = 50
                    QA_STATE["current_stage"] = "풀페이지 고해상도 캡처 촬영 중"
                elif "Testing" in clean_line and ("CTAs" in clean_line or "Anchors" in clean_line):
                    QA_STATE["progress"] = 60
                    QA_STATE["current_stage"] = "CTA 링크 랜딩 및 앵커 이동 검증 중"
                elif "Validating Main Body Images" in clean_line:
                    QA_STATE["progress"] = 75
                    QA_STATE["current_stage"] = "이미지 엑박 / 비주얼 오버랩 픽셀 대비 정밀 분석"
                elif "STAGE 1 DONE" in clean_line:
                    QA_STATE["progress"] = 88
                    QA_STATE["current_stage"] = "가이드 ver.3.3 분류 및 Jira 티켓 생성 중"
                elif "통합 QA 검증 완료" in clean_line:
                    QA_STATE["progress"] = 95

        proc.wait()
        ACTIVE_PROC = None
        was_stopped = (STAGE2_MANAGER.read_control() == "stop")

        results_json_path = UNIFIED_DIR / "reports" / "latest_unified_results.json"
        res_data = None
        if results_json_path.exists():
            with open(results_json_path, "r", encoding="utf-8") as rf:
                res_data = json.load(rf)

            visible_defects, counts, ignored_cnt = _parse_results_data(res_data, fallback_urls=urls)
            if checks and isinstance(checks, dict):
                visible_defects, counts = WORKSPACE_MANAGER.filter_defects_by_checks(visible_defects, checks)
            try:
                QA_STATE["diff_summary"] = STAGE4_MANAGER.compute_and_record_diff(
                    inspected_urls=urls,
                    visible_defects=visible_defects,
                    update_baseline=(not was_stopped),
                )
            except Exception as _s4e:
                print(f"[Stage4Diff] Warning: {_s4e}")
            QA_STATE["defects"] = visible_defects
            QA_STATE["summary"] = counts
            QA_STATE["ignored_count"] = ignored_cnt

            # Sync detected defects into 4-Stage Bug Kanban Board
            try:
                WORKSPACE_MANAGER.sync_defects_to_kanban(
                    inspected_urls=urls,
                    defects=visible_defects,
                    scenario_id=scenario_id or "",
                    scenario_name=scenario_name or "",
                    runner_name=runner_label.split("(")[0].strip() if runner_label else "QA",
                    was_stopped=(was_stopped or str(mode).lower() == "cart_only"),
                    device_mode=device,
                )
            except Exception as _kbe:
                print(f"[KanbanSync] Warning: {_kbe}")

            # If hard-stopped mid-batch before HTML report generation, build partial HTML report automatically
            if was_stopped and isinstance(res_data, list) and len(res_data) > 0:
                try:
                    from unified_reporter import UnifiedReporter
                    rep_dir = UNIFIED_DIR / "reports"
                    UnifiedReporter(output_dir=str(rep_dir)).generate_html(res_data, custom_name="PARTIAL_STOPPED")
                except Exception as _re:
                    print(f"[PartialReport] Warning: {_re}")

        report_files = sorted(
            glob.glob(str(UNIFIED_DIR / "reports" / "unified_qa_report_*.html")),
            key=os.path.getmtime,
            reverse=True
        )
        if report_files:
            QA_STATE["latest_report_path"] = report_files[0]
            QA_STATE["latest_report_filename"] = os.path.basename(report_files[0])

        QA_STATE["paused"] = False
        if was_stopped:
            QA_STATE["status"] = "stopped"
            QA_STATE["current_stage"] = f"⏹ 사용자 중지 완료 ({QA_STATE['batch_done']}/{QA_STATE['batch_total']}개 완료 결과 보존됨)"
            QA_STATE["logs"].append(f"[STOPPED] 검증이 안전하게 중지되었습니다. 완료된 {QA_STATE['batch_done']}개 URL 결과가 보존되었습니다.")
        else:
            QA_STATE["progress"] = 100
            QA_STATE["current_stage"] = "검증 완료!"
            QA_STATE["status"] = "completed"
            QA_STATE["logs"].append(f"[DONE] 검증이 성공적으로 완료되었습니다! 유효 결함: {len(QA_STATE['defects'])}건 (오탐 제외: {QA_STATE['ignored_count']}건)")

        duration_sec = round(max(1.0, _time_mod.time() - t_started), 1)
        hist_record = {
            "run_id": run_id,
            "timestamp": start_time,
            "scenario_id": scenario_id or "",
            "scenario_name": scenario_name or "",
            "run_type": run_type or "수동",
            "duration_sec": duration_sec,
            "urls": urls,
            "device": device,
            "mode": f"{mode} ({scenario})" if scenario and scenario != "ALL" else mode,
            "summary": QA_STATE["summary"],
            "report_filename": QA_STATE["latest_report_filename"],
            "runner": runner_label,
            "stopped": was_stopped,
        }
        save_history(hist_record)
        try:
            WORKSPACE_MANAGER.save_run_detail(
                run_id=run_id,
                meta=hist_record,
                raw_res_data=res_data,
                visible_defects=QA_STATE.get("defects", []),
                logs=QA_STATE.get("logs", []),
            )
        except Exception as _rde:
            print(f"[RunDetail] Warning: {_rde}")
        try:
            STAGE3_MANAGER.record_team_run(
                urls=urls,
                device=device,
                mode=f"{mode} ({scenario})" if scenario and scenario != "ALL" else mode,
                summary=QA_STATE["summary"],
                defects=QA_STATE["defects"],
                stopped=was_stopped,
                runner_name=runner_label.split("(")[0].strip() if runner_label else "QA",
            )
            STAGE3_MANAGER.send_webhook_notification(
                title="검증 중지 요약" if was_stopped else "자동 검증 완료 알림",
                urls_count=len(urls),
                summary=QA_STATE["summary"],
                runner_label=runner_label,
            )
        except Exception as _s3e:
            print(f"[Stage3PostRun] Warning: {_s3e}")

    except Exception as e:
        ACTIVE_PROC = None
        QA_STATE["paused"] = False
        QA_STATE["status"] = "error"
        QA_STATE["current_stage"] = f"오류 발생: {e}"
        QA_STATE["logs"].append(f"[ERROR] {e}")
    finally:
        if batch_url_file is not None:
            try:
                batch_url_file.unlink(missing_ok=True)
            except Exception:
                pass

@app.route("/api/start", methods=["POST"])
@require_active_user
def start_qa():
    if QA_STATE["status"] == "running":
        return jsonify({"status": "error", "message": "이미 다른 검증 작업이 실행 중입니다."})

    data = request.json or {}
    urls = data.get("urls", [])
    device = data.get("device", "desktop")
    headless = data.get("headless", True)
    mode = data.get("mode", "auto")
    scenario = data.get("scenario", "ALL")
    scenario_id = str(data.get("scenario_id") or "")
    scenario_name = str(data.get("scenario_name") or "")
    checks = data.get("checks") if isinstance(data.get("checks"), dict) else None
    run_type = str(data.get("run_type") or "수동")
    concurrency = int(data.get("concurrency", 2) or 2)
    resume = bool(data.get("resume", False))

    if scenario_id and not checks:
        scn_obj = WORKSPACE_MANAGER.get_scenario(scenario_id)
        if scn_obj:
            checks = scn_obj.get("checks")
            if not scenario_name:
                scenario_name = scn_obj.get("name", "")

    if not urls:
        return jsonify({"status": "error", "message": "URL 목록이 비어 있습니다."})

    prof = AUTH_MANAGER.get_active_profile() or {}
    runner_label = f"{prof.get('name', '')} ({prof.get('email', '')})".strip()
    QA_STATE["scenario_id"] = scenario_id

    t = threading.Thread(
        target=run_qa_worker,
        args=(urls, device, headless, mode, scenario, runner_label, concurrency, resume, scenario_id, scenario_name, checks, run_type),
        daemon=True,
    )
    t.start()
    return jsonify({"status": "started"})

@app.route("/reports/<path:filename>")
@require_active_user
def serve_report(filename):
    report_dir = UNIFIED_DIR / "reports"
    file_path = report_dir / filename
    if file_path.exists():
        return send_file(file_path)
    return "Report not found", 404


def populate_state_from_latest_results(keep_running_status=False, fallback_urls=None):
    global QA_STATE
    results_json_path = UNIFIED_DIR / "reports" / "latest_unified_results.json"
    if not results_json_path.exists():
        return
    try:
        with open(results_json_path, "r", encoding="utf-8") as rf:
            res_data = json.load(rf)

        visible_defects, counts, ignored_cnt = _parse_results_data(res_data, fallback_urls=fallback_urls)
        if not keep_running_status:
            try:
                QA_STATE["diff_summary"] = STAGE4_MANAGER.apply_saved_diff_tags(visible_defects)
            except Exception:
                pass
        QA_STATE["defects"] = visible_defects
        QA_STATE["summary"] = counts
        QA_STATE["ignored_count"] = ignored_cnt

        if not keep_running_status:
            QA_STATE["progress"] = 100
            QA_STATE["status"] = "completed"
            QA_STATE["current_stage"] = "검증 완료 (결과 보존)"

            report_files = sorted(
                glob.glob(str(UNIFIED_DIR / "reports" / "unified_qa_report_*.html")),
                key=os.path.getmtime,
                reverse=True
            )
            if report_files:
                QA_STATE["latest_report_path"] = report_files[0]
                QA_STATE["latest_report_filename"] = os.path.basename(report_files[0])
            print(f"[INIT] Loaded {len(visible_defects)} visible defects (ignored={ignored_cnt}) into QA_STATE.")
    except Exception as e:
        print(f"[WARN] Failed to load latest results: {e}")

# ==================== Stage 3 Team Hub, Remote Config & Scheduler Routes ====================
@app.route("/api/team/stage3_sql")
@require_active_user
def api_team_stage3_sql():
    return jsonify({"sql": STAGE3_MANAGER.get_stage3_sql()})

@app.route("/api/team/dashboard")
@require_active_user
def api_team_dashboard():
    data = STAGE3_MANAGER.get_team_dashboard_data()
    data["status"] = "success"
    return jsonify(data)

@app.route("/api/team/remote_config", methods=["GET", "POST"])
@require_active_user
def api_team_remote_config():
    if request.method == "GET":
        return jsonify({"status": "success", "config": STAGE3_MANAGER.get_remote_config()})
    if not AUTH_MANAGER.is_admin():
        return jsonify({"status": "error", "message": "관리자만 팀 공지 및 웹훅을 변경할 수 있습니다."}), 403
    body = request.json or {}
    ok, msg = STAGE3_MANAGER.update_remote_config(
        team_notice=body.get("team_notice", ""),
        webhook_url=body.get("webhook_url", ""),
    )
    return jsonify({"status": "success" if ok else "error", "message": msg})

@app.route("/api/team/test_webhook", methods=["POST"])
@require_active_user
@require_admin
def api_team_test_webhook():
    body = request.json or {}
    prof = AUTH_MANAGER.get_active_profile() or {}
    who = f"{prof.get('name', '')} ({prof.get('email', '')})".strip()
    ok, msg = STAGE3_MANAGER.send_webhook_notification(
        title="웹훅 연동 테스트 알림",
        urls_count=1,
        summary={"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0},
        runner_label=who,
        webhook_override=body.get("webhook_url", ""),
    )
    return jsonify({"status": "success" if ok else "error", "message": msg})

@app.route("/api/scenarios/publish", methods=["POST"])
@require_active_user
@require_admin
def api_publish_scenario():
    item = request.json or {}
    scns = load_scenarios()
    scns = [s for s in scns if s.get("id") != item.get("id")]
    scns.insert(0, {
        "id": item.get("id"),
        "name": item.get("name"),
        "page_type": item.get("page_type", "Visual / Link"),
        "priority": item.get("priority", "원격 배포"),
        "desc": item.get("desc", ""),
        "rules": item.get("rules", []),
    })
    with open(SCENARIOS_FILE, "w", encoding="utf-8") as f:
        json.dump(scns, f, ensure_ascii=False, indent=2)
    ok, msg = STAGE3_MANAGER.update_remote_config(scenarios=scns)
    return jsonify({"status": "success" if ok else "error", "message": "새 검증 기준이 저장되어 전 팀원 앱에 배포되었습니다!" if ok else msg})

@app.route("/api/schedules", methods=["GET", "POST"])
@require_active_user
def api_schedules():
    if request.method == "GET":
        return jsonify({"status": "success", "schedules": STAGE3_MANAGER.list_schedules()})
    body = request.json or {}
    prof = AUTH_MANAGER.get_active_profile() or {}
    who = prof.get("name") or prof.get("email") or "QA"
    new_s = STAGE3_MANAGER.add_schedule(
        name=body.get("name", ""),
        time_hhmm=body.get("time_hhmm", "02:00"),
        repeat_type=body.get("repeat_type", "once"),
        urls=body.get("urls", []),
        device=body.get("device", "desktop"),
        mode=body.get("mode", "auto"),
        concurrency=int(body.get("concurrency", 2) or 2),
        created_by=who,
    )
    return jsonify({"status": "success", "schedule": new_s})

@app.route("/api/schedules/toggle", methods=["POST"])
@require_active_user
def api_schedules_toggle():
    body = request.json or {}
    STAGE3_MANAGER.toggle_schedule(str(body.get("id") or ""), bool(body.get("enabled", True)))
    return jsonify({"status": "success"})

@app.route("/api/schedules/<sched_id>", methods=["DELETE"])
@require_active_user
def api_schedules_delete(sched_id):
    STAGE3_MANAGER.delete_schedule(sched_id)
    return jsonify({"status": "success"})


def _trigger_scheduled_job(sched_item):
    if QA_STATE.get("status") == "running":
        return False
    urls = sched_item.get("urls") or []
    if not urls:
        return False
    label = f"⏰ 자동예약: {sched_item.get('name', '스케줄')} ({sched_item.get('created_by', 'QA')})"
    t = threading.Thread(
        target=run_qa_worker,
        args=(
            urls,
            sched_item.get("device", "desktop"),
            True,
            sched_item.get("mode", "auto"),
            "ALL",
            label,
            int(sched_item.get("concurrency", 2) or 2),
            False,
            "",
            sched_item.get("name", "정기 스케줄"),
            None,
            "스케줄",
        ),
        daemon=True,
    )
    t.start()
    return True


# ==================== Workspace, Dashboard, Folders, Scenarios, Collections, Kanban & Run Detail Routes ====================
@app.route("/api/ws/bootstrap")
@require_active_user
def api_ws_bootstrap():
    hist = load_history()
    if QA_STATE.get("defects"):
        WORKSPACE_MANAGER.seed_bugs_from_defects_if_empty(QA_STATE["defects"])
    return jsonify({
        "status": "success",
        "folders": WORKSPACE_MANAGER.list_folders(),
        "scenarios": WORKSPACE_MANAGER.list_scenarios(include_stats=True, history_records=hist),
        "collections": WORKSPACE_MANAGER.list_collections(),
        "bugs": WORKSPACE_MANAGER.list_bugs(),
    })

@app.route("/api/ws/project_dashboard")
@require_active_user
def api_ws_project_dashboard():
    days = int(request.args.get("days", 30) or 0)
    run_type = str(request.args.get("run_type") or "all")
    hist = load_history()
    if QA_STATE.get("defects"):
        WORKSPACE_MANAGER.seed_bugs_from_defects_if_empty(QA_STATE["defects"])
    scheds = STAGE3_MANAGER.list_schedules()
    dash = WORKSPACE_MANAGER.get_project_dashboard(hist, scheds, days=days, run_type_filter=run_type)
    dash["status"] = "success"
    return jsonify(dash)

@app.route("/api/ws/folders", methods=["POST"])
@require_active_user
def api_ws_create_folder():
    body = request.json or {}
    f = WORKSPACE_MANAGER.create_folder(body.get("name", ""))
    return jsonify({"status": "success", "folder": f})

@app.route("/api/ws/folders/<folder_id>", methods=["PUT", "DELETE"])
@require_active_user
def api_ws_modify_folder(folder_id):
    if request.method == "DELETE":
        WORKSPACE_MANAGER.delete_folder(folder_id)
        return jsonify({"status": "success"})
    body = request.json or {}
    WORKSPACE_MANAGER.rename_folder(folder_id, body.get("name", ""))
    return jsonify({"status": "success"})

@app.route("/api/ws/scenarios", methods=["POST"])
@require_active_user
def api_ws_save_scenario():
    body = request.json or {}
    prof = AUTH_MANAGER.get_active_profile() or {}
    who = prof.get("name") or prof.get("email") or "QA"
    scn = WORKSPACE_MANAGER.save_scenario(body, user_label=who)
    return jsonify({"status": "success", "scenario": scn})

@app.route("/api/ws/scenarios/<scenario_id>", methods=["DELETE"])
@require_active_user
def api_ws_delete_scenario(scenario_id):
    WORKSPACE_MANAGER.delete_scenario(scenario_id)
    return jsonify({"status": "success"})

@app.route("/api/ws/scenarios/<scenario_id>/favorite", methods=["POST"])
@require_active_user
def api_ws_fav_scenario(scenario_id):
    WORKSPACE_MANAGER.toggle_scenario_favorite(scenario_id)
    return jsonify({"status": "success"})

@app.route("/api/ws/scenarios/<scenario_id>/move", methods=["POST"])
@require_active_user
def api_ws_move_scenario(scenario_id):
    body = request.json or {}
    WORKSPACE_MANAGER.move_scenario_folder(scenario_id, str(body.get("folder_id") or ""))
    return jsonify({"status": "success"})

@app.route("/api/ws/collections", methods=["POST"])
@require_active_user
def api_ws_save_collection():
    body = request.json or {}
    prof = AUTH_MANAGER.get_active_profile() or {}
    who = prof.get("name") or prof.get("email") or "QA"
    col = WORKSPACE_MANAGER.save_collection(body, user_label=who)
    return jsonify({"status": "success", "collection": col})

@app.route("/api/ws/collections/<col_id>", methods=["DELETE"])
@require_active_user
def api_ws_delete_collection(col_id):
    WORKSPACE_MANAGER.delete_collection(col_id)
    return jsonify({"status": "success"})

@app.route("/api/ws/bugs/<bug_id>", methods=["PATCH"])
@require_active_user
def api_ws_update_bug(bug_id):
    body = request.json or {}
    prof = AUTH_MANAGER.get_active_profile() or {}
    who = prof.get("name") or prof.get("email") or "QA"
    updated = WORKSPACE_MANAGER.update_bug(bug_id, body, actor=who)
    if body.get("verdict") == "not_bug" and body.get("add_ignore_rule") and updated:
        # Also sync new ignore rule to cloud if enabled
        rules = STAGE2_MANAGER.list_ignore_rules()
        if rules:
            STAGE3_MANAGER.push_ignore_rule_cloud(rules[0])
        populate_state_from_latest_results(keep_running_status=True)
    return jsonify({"status": "success" if updated else "error", "bug": updated})

@app.route("/api/ws/bugs/<bug_id>/comments", methods=["POST"])
@require_active_user
def api_ws_bug_comment(bug_id):
    body = request.json or {}
    prof = AUTH_MANAGER.get_active_profile() or {}
    who = prof.get("name") or prof.get("email") or "QA"
    updated = WORKSPACE_MANAGER.add_bug_comment(bug_id, body.get("text", ""), author=who)
    return jsonify({"status": "success" if updated else "error", "bug": updated})

@app.route("/api/ws/runs/<run_id>")
@require_active_user
def api_ws_get_run_detail(run_id):
    detail = WORKSPACE_MANAGER.get_run_detail(run_id, fallback_history=load_history())
    if not detail:
        return jsonify({"status": "error", "message": "실행 상세 기록을 찾을 수 없습니다."}), 404
    return jsonify({"status": "success", "detail": detail})

@app.route("/api/ws/runs/<run_id>/comments", methods=["POST"])
@require_active_user
def api_ws_add_run_comment(run_id):
    body = request.json or {}
    prof = AUTH_MANAGER.get_active_profile() or {}
    who = prof.get("name") or prof.get("email") or "QA"
    detail = WORKSPACE_MANAGER.add_run_comment(run_id, body.get("text", ""), author=who)
    if not detail:
        return jsonify({"status": "error", "message": "해당 실행 기록에 코멘트를 저장할 수 없습니다."}), 400
    return jsonify({"status": "success", "detail": detail})


# ==================== Stage 4 System Health Diagnostics & Self-Repair Routes ====================
@app.route("/api/system/diagnostics")
@require_active_user
def api_system_diagnostics():
    diag = STAGE4_MANAGER.run_diagnostics()
    diag["status"] = "success"
    return jsonify(diag)

@app.route("/api/system/self_repair", methods=["POST"])
@require_active_user
def api_system_self_repair():
    ok, msg = STAGE4_MANAGER.self_repair(is_qa_running=(QA_STATE.get("status") == "running"))
    return jsonify({"status": "success" if ok else "error", "message": msg})

@app.route("/api/system/open_data_folder", methods=["POST"])
@require_active_user
def api_system_open_data_folder():
    try:
        if hasattr(os, "startfile"):
            os.startfile(str(_S2_DATA_DIR))
        return jsonify({"status": "success", "path": str(_S2_DATA_DIR)})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


populate_state_from_latest_results()
STAGE3_MANAGER.start_scheduler_daemon(_trigger_scheduled_job)

if __name__ == "__main__":
    port = 8899
    print(f"🚀 Samsung QA Studio Server started on http://127.0.0.1:{port}")
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True, use_reloader=True)
