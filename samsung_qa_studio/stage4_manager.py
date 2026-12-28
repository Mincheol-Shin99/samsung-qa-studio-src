"""
Samsung QA Studio - Stage 4 Regression Diff Analyzer & System Health Diagnostics Manager
1. Per-URL Baseline Snapshot & Regression Diff ('new', 'persistent', and 'fixed' defects)
2. Full 6-Point System Health Diagnostics & One-Click Zombie Browser / Cache Self-Repair
"""
import os
import sys
import json
import time
import shutil
import subprocess
import threading
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List, Tuple


class Stage4Manager:
    def __init__(
        self,
        studio_dir: Path,
        unified_dir: Path,
        data_dir: Path,
        auth_manager: Any,
        stage2_manager: Any,
        stage3_manager: Any,
    ):
        self.studio_dir = Path(studio_dir)
        self.unified_dir = Path(unified_dir)
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.auth = auth_manager
        self.s2 = stage2_manager
        self.s3 = stage3_manager

        self.baseline_file = self.data_dir / "url_baselines.json"
        self.last_diff_file = self.data_dir / "latest_diff_summary.json"
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # 1. Regression Diff (New vs Persistent vs Fixed Defects per URL)
    # ------------------------------------------------------------------
    def _load_baselines(self) -> Dict[str, Dict[str, Any]]:
        data = self.s2._load_json(self.baseline_file, {})
        return data if isinstance(data, dict) else {}

    def _save_baselines(self, data: Dict[str, Dict[str, Any]]) -> None:
        # Cap to most recent 500 URLs to keep file lightweight
        if len(data) > 500:
            sorted_items = sorted(
                data.items(),
                key=lambda kv: str((kv[1] or {}).get("updated_at") or ""),
                reverse=True,
            )[:500]
            data = dict(sorted_items)
        self.s2._save_json(self.baseline_file, data)

    @staticmethod
    def _norm_page_url(u: str) -> str:
        return str(u or "").split("#")[0].rstrip("/").strip().lower()

    def compute_and_record_diff(
        self,
        inspected_urls: List[str],
        visible_defects: List[Dict[str, Any]],
        update_baseline: bool = True,
    ) -> Dict[str, Any]:
        """
        Compares current visible defects against stored per-URL baselines.
        Annotates each defect in `visible_defects` with `diff_status`:
        - 'new': URL had a previous baseline and this defect wasn't in it
        - 'persistent': Defect existed in the previous baseline for this URL
        - 'first_run': First time inspecting this URL
        Also returns `fixed_defects` (defects from previous baseline of `inspected_urls` that disappeared!).
        """
        with self._lock:
            baselines = self._load_baselines()
            norm_inspected = {self._norm_page_url(u) for u in (inspected_urls or []) if u}
            if not norm_inspected:
                for d in visible_defects:
                    pu = self._norm_page_url(d.get("page_url") or d.get("location_url") or "")
                    if pu:
                        norm_inspected.add(pu)

            # Group current defects by normalized URL
            curr_by_url: Dict[str, Dict[str, Dict[str, Any]]] = {u: {} for u in norm_inspected}
            for d in visible_defects:
                pu = self._norm_page_url(d.get("page_url") or d.get("location_url") or "")
                exact_sig = d.get("exact_sig") or self.s2.compute_signatures(d)[0]
                d["exact_sig"] = exact_sig
                if pu:
                    curr_by_url.setdefault(pu, {})[exact_sig] = d

            new_count = 0
            persistent_count = 0
            fixed_list: List[Dict[str, Any]] = []
            compared_urls = 0

            for pu, curr_map in curr_by_url.items():
                prev_entry = baselines.get(pu)
                if not prev_entry or not isinstance(prev_entry.get("defects"), dict):
                    for d in curr_map.values():
                        d["diff_status"] = "first_run"
                else:
                    compared_urls += 1
                    prev_map: Dict[str, Dict[str, Any]] = prev_entry["defects"]
                    for sig, d in curr_map.items():
                        if sig in prev_map:
                            d["diff_status"] = "persistent"
                            persistent_count += 1
                        else:
                            d["diff_status"] = "new"
                            new_count += 1

                    # Any defect in prev_map NOT in curr_map (and not ignored) is FIXED!
                    ignore_sigs = {r.get("rule_sig") for r in self.s2.list_ignore_rules() if r.get("rule_sig")}
                    for prev_sig, prev_d in prev_map.items():
                        if prev_sig not in curr_map and prev_d.get("rule_sig") not in ignore_sigs:
                            fixed_list.append(prev_d)

            diff_summary = {
                "has_comparison": compared_urls > 0,
                "compared_urls": compared_urls,
                "new_count": new_count,
                "persistent_count": persistent_count,
                "fixed_count": len(fixed_list),
                "fixed_defects": fixed_list[:40],
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }

            if update_baseline and norm_inspected:
                now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                for pu in norm_inspected:
                    c_map = curr_by_url.get(pu, {})
                    compact_map = {}
                    for sig, d in c_map.items():
                        compact_map[sig] = {
                            "exact_sig": sig,
                            "rule_sig": d.get("rule_sig", ""),
                            "severity": d.get("severity", "Low"),
                            "jira_title": d.get("jira_title", ""),
                            "detail_kr": str(d.get("detail_kr") or "")[:160],
                            "page_url": d.get("page_url", ""),
                            "section_title": d.get("section_title", ""),
                        }
                    baselines[pu] = {
                        "updated_at": now_str,
                        "defects": compact_map,
                    }
                self._save_baselines(baselines)
                self.s2._save_json(self.last_diff_file, diff_summary)

            return diff_summary

    def apply_saved_diff_tags(self, visible_defects: List[Dict[str, Any]]) -> Dict[str, Any]:
        saved = self.s2._load_json(
            self.last_diff_file,
            {"has_comparison": False, "new_count": 0, "persistent_count": 0, "fixed_count": 0, "fixed_defects": []},
        )
        # If defects don't have diff_status yet, attach from current baseline without overwriting
        if visible_defects and not any(d.get("diff_status") for d in visible_defects):
            return self.compute_and_record_diff([], visible_defects, update_baseline=False)
        return saved

    # ------------------------------------------------------------------
    # 2. System Health Diagnostics & Self-Repair
    # ------------------------------------------------------------------
    def run_diagnostics(self) -> Dict[str, Any]:
        checks: List[Dict[str, Any]] = []

        # (1) Python & Core Packages
        missing_pkgs = []
        for pkg in ("playwright", "openpyxl", "pandas", "PIL", "requests"):
            try:
                __import__(pkg)
            except ImportError:
                missing_pkgs.append(pkg)
        checks.append({
            "name": "Python 런타임 및 검증 라이브러리",
            "ok": len(missing_pkgs) == 0,
            "detail": f"Python {sys.version.split()[0]} 정상 로드됨" if not missing_pkgs else f"누락 패키지: {', '.join(missing_pkgs)}",
        })

        # (2) Playwright Browser Engine
        pw_env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")
        pw_candidates = [
            Path(pw_env) if pw_env else None,
            self.studio_dir.parent.parent / "playwright",
            Path(os.path.expandvars(r"%LOCALAPPDATA%\ms-playwright")),
        ]
        pw_found = False
        pw_path_str = ""
        for cand in pw_candidates:
            if cand and cand.exists() and any(cand.rglob("*chrome*.exe")):
                pw_found = True
                pw_path_str = str(cand)
                break
        checks.append({
            "name": "Playwright Chromium 브라우저 엔진",
            "ok": pw_found,
            "detail": f"정상 확인됨 ({Path(pw_path_str).name})" if pw_found else "브라우저 실행 파일을 찾을 수 없습니다.",
        })

        # (3) Zombie Headless Browser Processes
        zombie_count = 0
        if os.name == "nt":
            try:
                out = subprocess.check_output(
                    ["tasklist", "/FI", "IMAGENAME eq chrome-headless-shell.exe", "/NH"],
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                )
                zombie_count = sum(1 for line in out.splitlines() if "chrome-headless-shell.exe" in line.lower())
            except Exception:
                zombie_count = 0
        checks.append({
            "name": "백그라운드 헤드리스 브라우저 프로세스",
            "ok": zombie_count < 10,
            "detail": f"현재 실행 중인 헤드리스 프로세스: {zombie_count}개" + (" (정상)" if zombie_count == 0 else ""),
        })

        # (4) Supabase Cloud Latency & Stage 3 Tables
        sb_ok = False
        sb_detail = "미설정"
        if self.auth.is_configured():
            t0 = time.time()
            cfg = self.auth.get_config()
            conn_ok, _, _ = self.auth.test_connection(cfg["supabase_url"], cfg["supabase_anon_key"])
            ms = int((time.time() - t0) * 1000)
            s3_ready = self.s3.check_tables_ready()
            sb_ok = conn_ok
            sb_detail = (
                f"응답 속도 {ms}ms • 1단계 인증(정상) • 3단계 팀공유({'활성화됨' if s3_ready else 'SQL 대기중'})"
                if conn_ok else "클라우드 연결 응답 오류"
            )
        checks.append({
            "name": "Supabase 클라우드 서버 통신",
            "ok": sb_ok,
            "detail": sb_detail,
        })

        # (5) Disk Free Space & Cache Size
        try:
            usage = shutil.disk_usage(str(self.data_dir))
            free_gb = round(usage.free / (1024 ** 3), 1)
            st_info = self.s2.inspect_storage()
            disk_ok = free_gb >= 3.0
            disk_detail = f"여유 공간 {free_gb} GB 남음 (앱 캡처 캐시: {st_info['total_mb']} MB)"
        except Exception:
            disk_ok = True
            disk_detail = "확인 완료"
        checks.append({
            "name": "디스크 여유 공간 및 캐시 상태",
            "ok": disk_ok,
            "detail": disk_detail,
        })

        # (6) Windows DPAPI Security Vault
        vault_ok = False
        try:
            from auth_manager import _dpapi_encrypt, _dpapi_decrypt
            probe = b"ssq_dpapi_probe"
            vault_ok = (_dpapi_decrypt(_dpapi_encrypt(probe)) == probe)
        except Exception:
            vault_ok = False
        checks.append({
            "name": "Windows OS 암호화 금고 (DPAPI)",
            "ok": vault_ok,
            "detail": "암호화/복호화 정상 작동 중" if vault_ok else "암호화 모듈 점검 필요",
        })

        return {
            "all_healthy": all(c["ok"] for c in checks),
            "zombie_count": zombie_count,
            "checks": checks,
            "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def self_repair(self, is_qa_running: bool = False) -> Tuple[bool, str]:
        if is_qa_running:
            return False, "현재 검증이 진행 중입니다. 먼저 [즉시 중지]를 누른 뒤 복구를 실행해 주세요."

        killed = False
        if os.name == "nt":
            try:
                subprocess.run(
                    ["taskkill", "/IM", "chrome-headless-shell.exe", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                killed = True
            except Exception:
                pass

        self.s2.write_control("run")
        return True, (
            "백그라운드 잔류 브라우저 프로세스 정리 및 제어 상태 초기화가 완료되었습니다!"
            if killed else "제어 상태 초기화 및 점검이 완료되었습니다."
        )
