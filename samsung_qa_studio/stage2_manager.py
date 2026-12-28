"""
Samsung QA Studio - Stage 2 Enterprise Workflow Manager
1. False-Positive Ignore Rules (원클릭 정상 디자인 무시 & 복원)
2. Jira Ticket Link Stamp & Duplicate Prevention (Jira 등록 완료 도장 & 중복 경고)
3. Styled Multi-Sheet Excel (.xlsx) Report Exporter (보고용 엑셀 다운로드)
4. Storage Auto-Cleaner & Disk Usage Inspector (스크린샷/리포트 자동 용량 청소)
"""
import os
import re
import io
import json
import time
import hashlib
import threading
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse
from typing import Dict, Any, List, Optional, Tuple


class Stage2Manager:
    def __init__(self, data_dir: Path, reports_dir: Path):
        self.data_dir = Path(data_dir)
        self.reports_dir = Path(reports_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)

        self.ignore_file = self.data_dir / "ignore_rules.json"
        self.jira_links_file = self.data_dir / "jira_links.json"
        self.storage_cfg_file = self.data_dir / "storage_settings.json"
        self.checkpoint_file = self.data_dir / "batch_checkpoint.json"
        self.control_file = self.data_dir / "batch_control.json"

        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # Helpers: JSON Persistence
    # ------------------------------------------------------------------
    def _load_json(self, path: Path, default: Any) -> Any:
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return default
        return default

    def _save_json(self, path: Path, data: Any) -> None:
        with self._lock:
            try:
                path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception as e:
                print(f"[Stage2Manager] Failed saving {path.name}: {e}")

    # ------------------------------------------------------------------
    # 1. Defect Signature, Ignore Rules & Jira Link Stamps
    # ------------------------------------------------------------------
    @staticmethod
    def extract_asset_key(url_str: str) -> str:
        if not url_str or not isinstance(url_str, str):
            return ""
        raw = url_str.strip()
        low = raw.lower()
        # Exclude locally generated evidence crops / full-page screenshots whose random suffixes change every run
        if low.startswith(("/reports/", "reports/", "data:", "blob:", "html_")):
            return ""
        base = raw.split("?")[0].split("#")[0].rstrip("/")
        last = (base.split("/")[-1] if "/" in base else base).lower().strip()
        if last.startswith(("evidence_", "screenshot_", "page_shot_", "capture_", "crop_")):
            return ""
        return last

    @classmethod
    def compute_signatures(cls, d: Dict[str, Any]) -> Tuple[str, str]:
        """
        Returns:
        - exact_sig: specific to page + defect (device-agnostic so PC & MO duplicates merge into 1 card with [PC][MO] badges)
        - rule_sig: reusable pattern for ignoring false-positive design elements across devices
        """
        page_u = str(d.get("page_url") or d.get("location_url") or "").split("#")[0].rstrip("/").strip().lower()
        source = str(d.get("source") or "").strip().lower()
        title = str(d.get("jira_title") or d.get("title") or "").strip()
        # Normalize country prefix like [UK][PD] so rule works cleanly on that page/element
        clean_title = re.sub(r"^\[[A-Z0-9_]+\]", "", title).strip().lower()
        img_key = cls.extract_asset_key(str(d.get("img_src") or ""))
        start_u = str(d.get("start_url") or "").split("#")[0].strip().lower()
        target_t = str(d.get("target_text") or "").strip().lower()[:60]

        key_anchor = img_key or start_u or target_t or clean_title
        exact_raw = f"{page_u}|{source}|{clean_title}|{key_anchor}"
        rule_raw = f"{source}|{clean_title}|{key_anchor}"

        exact_sig = hashlib.sha1(exact_raw.encode("utf-8", errors="ignore")).hexdigest()[:16]
        rule_sig = hashlib.sha1(rule_raw.encode("utf-8", errors="ignore")).hexdigest()[:16]
        return exact_sig, rule_sig

    def list_ignore_rules(self) -> List[Dict[str, Any]]:
        rules = self._load_json(self.ignore_file, [])
        return rules if isinstance(rules, list) else []

    def add_ignore_rule(self, defect: Dict[str, Any], user_label: str = "") -> Dict[str, Any]:
        exact_sig, rule_sig = self.compute_signatures(defect)
        rules = self.list_ignore_rules()
        for r in rules:
            if r.get("rule_sig") == rule_sig:
                return r

        new_rule = {
            "rule_sig": rule_sig,
            "exact_sig": exact_sig,
            "jira_title": str(defect.get("jira_title") or "정상 디자인 예외 항목"),
            "detail_kr": str(defect.get("detail_kr") or "")[:140],
            "section_title": str(defect.get("section_title") or ""),
            "page_url": str(defect.get("page_url") or defect.get("location_url") or "").split("#")[0],
            "img_src": str(defect.get("img_src") or ""),
            "created_by": user_label or "QA",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        rules.insert(0, new_rule)
        self._save_json(self.ignore_file, rules)
        return new_rule

    def remove_ignore_rule(self, rule_sig: str) -> bool:
        rules = self.list_ignore_rules()
        filtered = [r for r in rules if r.get("rule_sig") != rule_sig]
        if len(filtered) != len(rules):
            self._save_json(self.ignore_file, filtered)
            return True
        return False

    def get_jira_links(self) -> Dict[str, Dict[str, Any]]:
        data = self._load_json(self.jira_links_file, {})
        return data if isinstance(data, dict) else {}

    def stamp_jira_link(
        self,
        exact_sig: str,
        ticket_key: str,
        ticket_url: str = "",
        user_label: str = "",
        jira_title: str = "",
    ) -> Dict[str, Any]:
        key_clean = (ticket_key or "").strip().upper()
        if not exact_sig or not key_clean:
            return {}
        if not ticket_url:
            ticket_url = f"https://jira.secext.samsung.net/browse/{key_clean}"
        links = self.get_jira_links()
        entry = {
            "exact_sig": exact_sig,
            "ticket_key": key_clean,
            "ticket_url": ticket_url,
            "jira_title": jira_title,
            "created_by": user_label or "QA",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        links[exact_sig] = entry
        self._save_json(self.jira_links_file, links)
        return entry

    def remove_jira_link(self, exact_sig: str) -> bool:
        links = self.get_jira_links()
        if exact_sig in links:
            links.pop(exact_sig, None)
            self._save_json(self.jira_links_file, links)
            return True
        return False

    def apply_triage_to_defects(self, defects: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, int], int]:
        """
        Filters out ignored false-positive defects, attaches exact_sig / rule_sig / jira_ticket info,
        and recalculates summary counts!
        Returns: (visible_defects, recalculated_summary, ignored_count)
        """
        ignore_sigs = {r.get("rule_sig") for r in self.list_ignore_rules() if r.get("rule_sig")}
        jira_links = self.get_jira_links()

        visible: List[Dict[str, Any]] = []
        ignored_count = 0
        counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0}

        for d in defects:
            exact_sig, rule_sig = self.compute_signatures(d)
            d["exact_sig"] = exact_sig
            d["rule_sig"] = rule_sig

            if rule_sig in ignore_sigs:
                ignored_count += 1
                continue

            j_info = jira_links.get(exact_sig)
            if j_info:
                d["jira_stamped_key"] = j_info.get("ticket_key", "")
                d["jira_stamped_url"] = j_info.get("ticket_url", "")
                d["jira_stamped_by"] = j_info.get("created_by", "")
            else:
                d["jira_stamped_key"] = ""
                d["jira_stamped_url"] = ""
                d["jira_stamped_by"] = ""

            sev_k = str(d.get("severity") or "low").lower()
            if sev_k in counts:
                counts[sev_k] += 1
            visible.append(d)

        counts["total"] = len(visible)
        return visible, counts, ignored_count

    # ------------------------------------------------------------------
    # 2. Batch Control & Checkpoint Helpers
    # ------------------------------------------------------------------
    def write_control(self, action: str) -> None:
        self._save_json(self.control_file, {"action": action, "ts": time.time()})

    def read_control(self) -> str:
        d = self._load_json(self.control_file, {"action": "run"})
        return str(d.get("action") or "run")

    def get_checkpoint_summary(self) -> Dict[str, Any]:
        cp = self._load_json(self.checkpoint_file, None)
        if not isinstance(cp, dict) or not cp.get("all_urls"):
            return {"has_checkpoint": False}

        all_urls = cp.get("all_urls", [])
        done_map = cp.get("completed_map") or {}
        error_urls = cp.get("error_urls") or []
        remaining = [u for u in all_urls if u not in done_map]

        if not remaining and not error_urls:
            return {"has_checkpoint": False}

        return {
            "has_checkpoint": True,
            "total_count": len(all_urls),
            "completed_count": len(done_map),
            "remaining_count": len(remaining),
            "error_count": len(error_urls),
            "remaining_urls": remaining,
            "error_urls": error_urls,
            "all_urls": all_urls,
            "device": cp.get("device", "desktop"),
            "headless": cp.get("headless", True),
            "mode": cp.get("mode", "auto"),
            "scenario": cp.get("scenario", "ALL"),
            "concurrency": cp.get("concurrency", 2),
            "updated_at": cp.get("updated_at", ""),
        }

    def clear_checkpoint(self) -> None:
        if self.checkpoint_file.exists():
            try:
                self.checkpoint_file.unlink()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # 3. Styled Excel (.xlsx) Report Generator
    # ------------------------------------------------------------------
    def generate_excel_bytes(
        self,
        defects: List[Dict[str, Any]],
        summary: Dict[str, int],
        meta: Optional[Dict[str, Any]] = None,
        ignored_count: int = 0,
    ) -> bytes:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter

        meta = meta or {}
        wb = Workbook()

        # Shared Styles
        navy_fill = PatternFill("solid", fgColor="0F172A")
        sub_fill = PatternFill("solid", fgColor="1E293B")
        zebra_fill = PatternFill("solid", fgColor="F8FAFC")
        white_bold = Font(name="맑은 고딕", size=11, bold=True, color="FFFFFF")
        title_font = Font(name="맑은 고딕", size=15, bold=True, color="0F172A")
        body_font = Font(name="맑은 고딕", size=10, color="1E293B")
        link_font = Font(name="맑은 고딕", size=10, color="2563EB", underline="single")
        thin_border = Border(
            left=Side(style="thin", color="CBD5E1"),
            right=Side(style="thin", color="CBD5E1"),
            top=Side(style="thin", color="CBD5E1"),
            bottom=Side(style="thin", color="CBD5E1"),
        )

        sev_fills = {
            "CRITICAL": PatternFill("solid", fgColor="FEE2E2"),
            "HIGH": PatternFill("solid", fgColor="FFEDD5"),
            "MEDIUM": PatternFill("solid", fgColor="FEF3C7"),
            "LOW": PatternFill("solid", fgColor="DBEAFE"),
        }
        sev_fonts = {
            "CRITICAL": Font(name="맑은 고딕", size=10, bold=True, color="B91C1C"),
            "HIGH": Font(name="맑은 고딕", size=10, bold=True, color="C2410C"),
            "MEDIUM": Font(name="맑은 고딕", size=10, bold=True, color="B45309"),
            "LOW": Font(name="맑은 고딕", size=10, bold=True, color="1D4ED8"),
        }

        # ================= Sheet 1: 검증 요약 대시보드 =================
        ws1 = wb.active
        ws1.title = "검증 요약 대시보드"

        ws1["A1"] = "Samsung Dotcom QA 자동 검증 결과 보고서"
        ws1["A1"].font = title_font
        ws1["A2"] = f"생성 일시: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  작성자: {meta.get('runner', 'SSQ Studio')}"
        ws1["A2"].font = Font(name="맑은 고딕", size=10, color="64748B")

        # Overall KPI Table
        kpi_headers = ["총 검출 결함", "Critical (치명)", "High (높음)", "Medium (보통)", "Low (낮음)", "오탐 제외(무시) 건수"]
        kpi_vals = [
            summary.get("total", len(defects)),
            summary.get("critical", 0),
            summary.get("high", 0),
            summary.get("medium", 0),
            summary.get("low", 0),
            ignored_count,
        ]
        for col_idx, h_txt in enumerate(kpi_headers, start=1):
            c_h = ws1.cell(row=4, column=col_idx, value=h_txt)
            c_h.fill = navy_fill
            c_h.font = white_bold
            c_h.alignment = Alignment(horizontal="center", vertical="center")
            c_h.border = thin_border

            c_v = ws1.cell(row=5, column=col_idx, value=kpi_vals[col_idx - 1])
            c_v.font = Font(name="맑은 고딕", size=13, bold=True, color="0F172A")
            c_v.alignment = Alignment(horizontal="center", vertical="center")
            c_v.border = thin_border

        ws1.row_dimensions[4].height = 26
        ws1.row_dimensions[5].height = 30

        # Country Breakdown Table
        ws1["A8"] = "국가 / 사이트별 결함 현황"
        ws1["A8"].font = Font(name="맑은 고딕", size=12, bold=True, color="0F172A")

        country_stats: Dict[str, Dict[str, int]] = {}
        for d in defects:
            u = str(d.get("page_url") or d.get("location_url") or "")
            parts = [p for p in urlparse(u).path.split("/") if p]
            cc = parts[0].upper() if parts else "GLOBAL"
            st = country_stats.setdefault(cc, {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "TOTAL": 0})
            sv = str(d.get("severity") or "LOW").upper()
            if sv in st:
                st[sv] += 1
            st["TOTAL"] += 1

        c_headers = ["국가 코드", "Critical", "High", "Medium", "Low", "합계"]
        for col_idx, h_txt in enumerate(c_headers, start=1):
            cell = ws1.cell(row=9, column=col_idx, value=h_txt)
            cell.fill = sub_fill
            cell.font = white_bold
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = thin_border

        if country_stats:
            for r_offset, (cc, st) in enumerate(sorted(country_stats.items(), key=lambda x: -x[1]["TOTAL"]), start=10):
                vals = [cc, st["CRITICAL"], st["HIGH"], st["MEDIUM"], st["LOW"], st["TOTAL"]]
                for col_idx, v in enumerate(vals, start=1):
                    cell = ws1.cell(row=r_offset, column=col_idx, value=v)
                    cell.font = body_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                    cell.border = thin_border
        else:
            cell = ws1.cell(row=10, column=1, value="검출된 결함이 없습니다 (ALL PASS)")
            cell.font = body_font

        for col_idx in range(1, 7):
            ws1.column_dimensions[get_column_letter(col_idx)].width = 20

        # ================= Sheet 2: 상세 결함 목록 =================
        ws2 = wb.create_sheet(title="상세 결함 내역")
        headers2 = [
            "No.",
            "심각도",
            "국가",
            "디바이스",
            "검증 분류",
            "Jira 제목 (Summary)",
            "상세 결함 내용 (한글)",
            "섹션 / 위치 안내",
            "페이지 URL (라이브 이동)",
            "대상 이미지 / 시작 링크",
            "실제 도달 링크",
            "Jira 티켓 상태",
        ]
        for col_idx, h_txt in enumerate(headers2, start=1):
            cell = ws2.cell(row=1, column=col_idx, value=h_txt)
            cell.fill = navy_fill
            cell.font = white_bold
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = thin_border
        ws2.row_dimensions[1].height = 28
        ws2.freeze_panes = "A2"

        for idx, d in enumerate(defects, start=1):
            r_num = idx + 1
            sev_up = str(d.get("severity") or "LOW").upper()
            page_u = str(d.get("location_url") or d.get("page_url") or "")
            parts = [p for p in urlparse(page_u).path.split("/") if p]
            cc = parts[0].upper() if parts else "-"
            loc_desc = " / ".join(filter(None, [d.get("section_title"), d.get("position_str"), d.get("component")]))
            asset_or_start = d.get("img_src") or d.get("start_url") or ""
            jira_status = d.get("jira_stamped_key") or "미등록"

            row_vals = [
                idx,
                sev_up,
                cc,
                d.get("device") or "Desktop",
                d.get("source") or "UI QA",
                d.get("jira_title") or "",
                d.get("detail_kr") or "",
                loc_desc,
                page_u,
                asset_or_start,
                d.get("final_url") or "",
                jira_status,
            ]
            for col_idx, val in enumerate(row_vals, start=1):
                cell = ws2.cell(row=r_num, column=col_idx, value=val)
                cell.border = thin_border
                if idx % 2 == 0 and col_idx != 2:
                    cell.fill = zebra_fill

                if col_idx == 1 or col_idx in (3, 4, 12):
                    cell.font = body_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif col_idx == 2:
                    cell.fill = sev_fills.get(sev_up, zebra_fill)
                    cell.font = sev_fonts.get(sev_up, body_font)
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif col_idx in (9, 10, 11) and isinstance(val, str) and val.startswith("http"):
                    cell.hyperlink = val
                    cell.font = link_font
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                elif col_idx == 12 and d.get("jira_stamped_url"):
                    cell.hyperlink = d["jira_stamped_url"]
                    cell.font = link_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    cell.font = body_font
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

            ws2.row_dimensions[r_num].height = 34

        col_widths = [7, 12, 10, 12, 16, 44, 48, 30, 42, 38, 34, 16]
        for idx, w in enumerate(col_widths, start=1):
            ws2.column_dimensions[get_column_letter(idx)].width = w

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf.getvalue()

    # ------------------------------------------------------------------
    # 4. Storage Inspector & Auto-Cleaner
    # ------------------------------------------------------------------
    def get_storage_settings(self) -> Dict[str, Any]:
        cfg = self._load_json(self.storage_cfg_file, {"auto_clean_days": 30})
        return {"auto_clean_days": int(cfg.get("auto_clean_days", 30))}

    def save_storage_settings(self, auto_clean_days: int) -> Dict[str, Any]:
        cfg = {"auto_clean_days": max(0, int(auto_clean_days))}
        self._save_json(self.storage_cfg_file, cfg)
        return cfg

    def inspect_storage(self) -> Dict[str, Any]:
        ss_dir = self.reports_dir / "screenshots"
        ss_count = 0
        ss_bytes = 0
        if ss_dir.exists():
            for f in ss_dir.rglob("*"):
                if f.is_file():
                    ss_count += 1
                    try:
                        ss_bytes += f.stat().st_size
                    except Exception:
                        pass

        rep_count = 0
        rep_bytes = 0
        if self.reports_dir.exists():
            for f in self.reports_dir.glob("unified_qa_report_*.html"):
                if f.is_file():
                    rep_count += 1
                    try:
                        rep_bytes += f.stat().st_size
                    except Exception:
                        pass

        cfg = self.get_storage_settings()
        total_mb = round((ss_bytes + rep_bytes) / (1024 * 1024), 2)
        return {
            "screenshots_count": ss_count,
            "screenshots_mb": round(ss_bytes / (1024 * 1024), 2),
            "reports_count": rep_count,
            "reports_mb": round(rep_bytes / (1024 * 1024), 2),
            "total_mb": total_mb,
            "auto_clean_days": cfg["auto_clean_days"],
        }

    def clean_storage(self, older_than_days: int = 30, include_reports: bool = False) -> Dict[str, Any]:
        """
        Deletes screenshots (and optionally old HTML reports, keeping at least the latest 5)
        older than `older_than_days`. If `older_than_days == 0`, cleans all cached screenshots!
        """
        cutoff = time.time() - (older_than_days * 86400) if older_than_days > 0 else float("inf")
        removed_files = 0
        freed_bytes = 0

        ss_dir = self.reports_dir / "screenshots"
        if ss_dir.exists():
            for f in list(ss_dir.rglob("*")):
                if f.is_file():
                    try:
                        st = f.stat()
                        if older_than_days == 0 or st.st_mtime < cutoff:
                            freed_bytes += st.st_size
                            f.unlink()
                            removed_files += 1
                    except Exception:
                        pass

        if include_reports and self.reports_dir.exists():
            html_files = sorted(
                self.reports_dir.glob("unified_qa_report_*.html"),
                key=lambda p: p.stat().st_mtime if p.exists() else 0,
                reverse=True,
            )
            # Always keep the 5 most recent reports safe
            for f in html_files[5:]:
                try:
                    st = f.stat()
                    if older_than_days == 0 or st.st_mtime < cutoff:
                        freed_bytes += st.st_size
                        f.unlink()
                        removed_files += 1
                except Exception:
                    pass

        return {
            "removed_files": removed_files,
            "freed_mb": round(freed_bytes / (1024 * 1024), 2),
            "after": self.inspect_storage(),
        }
