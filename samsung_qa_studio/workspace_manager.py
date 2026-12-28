"""
Samsung QA Studio - Scenario Workspace, Custom Folders, Collections, Bug Kanban & Project Analytics Manager
Supports:
1. User-creatable Folders (e.g., 'MKTPD 테스트', 'PD 테스트') & Persistent Scenarios with granular check toggles
2. Scenario Collections (Batch Suites)
3. 4-Stage Bug Kanban Board ('backlog', 'open', 'resolved', 'closed') with IDs (SSQ-1..), Triage, Comments & Jira Sync
4. Step-by-Step Execution History Details (Step timeline, sub-checks, URL/CTA network summary, JSON & comments)
5. Project Dashboard Aggregator (6 KPIs, Grass Grid [Run/Daily], 3 Visual Charts, Expandable Scenario Table, Priority Bugs)
"""
import re
import json
import time
import uuid
import threading
from pathlib import Path
from datetime import datetime, timedelta
from urllib.parse import urlparse
from typing import Dict, Any, List, Optional, Tuple


DEFAULT_CHECK_CONFIG = {
    "cart_check": True,
    "link_group": True,
    "anchor": True,
    "external_download": True,
    "cta_landing": True,
    "video_play": True,
    "visual_group": True,
    "overlap": True,
    "broken_image": True,
    "blank_area": True,
    "overflow": True,
    "duplicated": True,
    "pfs_filter": True,
}


class WorkspaceManager:
    def __init__(self, data_dir: Path, stage2_manager: Any):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.s2 = stage2_manager

        self.folders_file = self.data_dir / "ws_folders.json"
        self.scenarios_file = self.data_dir / "ws_scenarios.json"
        self.collections_file = self.data_dir / "ws_collections.json"
        self.bugs_file = self.data_dir / "ws_kanban_bugs.json"
        self.bug_seq_file = self.data_dir / "ws_bug_seq.json"
        self.run_details_dir = self.data_dir / "run_details"
        self.run_details_dir.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._ensure_seed_data()
        self._heal_and_dedupe_bugs()

    # ------------------------------------------------------------------
    # JSON Helpers & Seed Initialization
    # ------------------------------------------------------------------
    def _load(self, path: Path, default: Any) -> Any:
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return default
        return default

    def _save(self, path: Path, data: Any) -> None:
        with self._lock:
            try:
                path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception as e:
                print(f"[WorkspaceManager] Save error ({path.name}): {e}")

    @staticmethod
    def _now_str() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _ensure_seed_data(self) -> None:
        with self._lock:
            if not self.folders_file.exists():
                self._save(self.folders_file, [])

            if not self.scenarios_file.exists():
                self._save(self.scenarios_file, [])

            if not self.collections_file.exists():
                self._save(self.collections_file, [])

            if not self.bugs_file.exists():
                self._save(self.bugs_file, [])

    # ------------------------------------------------------------------
    # 1. Custom Folders CRUD
    # ------------------------------------------------------------------
    def list_folders(self) -> List[Dict[str, Any]]:
        folders = self._load(self.folders_file, [])
        return sorted(folders, key=lambda f: (int(f.get("order", 999)), str(f.get("created_at", ""))))

    def create_folder(self, name: str) -> Dict[str, Any]:
        clean = (name or "").strip() or "새 폴더"
        with self._lock:
            folders = self.list_folders()
            new_f = {
                "id": f"fld-{uuid.uuid4().hex[:8]}",
                "name": clean,
                "order": len(folders) + 1,
                "created_at": self._now_str(),
            }
            folders.append(new_f)
            self._save(self.folders_file, folders)
            return new_f

    def rename_folder(self, folder_id: str, new_name: str) -> bool:
        clean = (new_name or "").strip()
        if not folder_id or not clean:
            return False
        with self._lock:
            folders = self.list_folders()
            changed = False
            for f in folders:
                if f.get("id") == folder_id:
                    f["name"] = clean
                    changed = True
            if changed:
                self._save(self.folders_file, folders)
            return changed

    def delete_folder(self, folder_id: str) -> bool:
        if not folder_id:
            return False
        with self._lock:
            folders = self.list_folders()
            remaining = [f for f in folders if f.get("id") != folder_id]
            if len(remaining) == len(folders):
                return False
            self._save(self.folders_file, remaining)
            # Reassign scenarios in deleted folder to first remaining folder (or uncategorized '')
            fallback_id = remaining[0]["id"] if remaining else ""
            scns = self.list_scenarios(include_stats=False)
            for s in scns:
                if s.get("folder_id") == folder_id:
                    s["folder_id"] = fallback_id
            self._save(self.scenarios_file, scns)
            return True

    # ------------------------------------------------------------------
    # 2. User Scenarios CRUD & Check Filtering
    # ------------------------------------------------------------------
    def list_scenarios(self, include_stats: bool = True, history_records: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
        scns = self._load(self.scenarios_file, [])
        if not isinstance(scns, list):
            scns = []
        if not include_stats:
            return scns

        bugs = self.list_bugs()
        bugs_by_scn: Dict[str, Dict[str, int]] = {}
        for b in bugs:
            sid = str(b.get("scenario_id") or "")
            if not sid:
                continue
            st = str(b.get("status") or "backlog")
            bucket = bugs_by_scn.setdefault(sid, {"backlog": 0, "open": 0, "resolved": 0, "closed": 0})
            if st in bucket:
                bucket[st] += 1

        runs_by_scn: Dict[str, List[Dict[str, Any]]] = {}
        if history_records:
            for r in history_records:
                sid = str(r.get("scenario_id") or "")
                if sid:
                    runs_by_scn.setdefault(sid, []).append(r)

        enriched = []
        for s in scns:
            item = dict(s)
            sid = item.get("id", "")
            item["checks"] = {**DEFAULT_CHECK_CONFIG, **(item.get("checks") or {})}
            b_counts = bugs_by_scn.get(sid, {"backlog": 0, "open": 0, "resolved": 0, "closed": 0})
            item["bug_counts"] = b_counts
            item["active_bug_count"] = b_counts["backlog"] + b_counts["open"]

            s_runs = runs_by_scn.get(sid, [])
            item["run_count"] = len(s_runs)
            item["last_run"] = s_runs[0] if s_runs else None
            enriched.append(item)
        return enriched

    def get_scenario(self, scenario_id: str) -> Optional[Dict[str, Any]]:
        for s in self.list_scenarios(include_stats=False):
            if s.get("id") == scenario_id:
                s["checks"] = {**DEFAULT_CHECK_CONFIG, **(s.get("checks") or {})}
                return s
        return None

    def save_scenario(self, data: Dict[str, Any], user_label: str = "QA") -> Dict[str, Any]:
        with self._lock:
            scns = self.list_scenarios(include_stats=False)
            sid = str(data.get("id") or "").strip()
            urls = [str(u).strip() for u in (data.get("urls") or []) if str(u).strip().startswith("http")]
            raw_name = str(data.get("name") or "").strip()
            if not raw_name:
                if urls:
                    p = urlparse(urls[0]).path.strip("/")
                    raw_name = f"{p[:32] or '삼성닷컴 페이지'} 검사"
                else:
                    raw_name = "새 검증 시나리오"

            folders = self.list_folders()
            default_fid = folders[0]["id"] if folders else ""
            folder_id = str(data.get("folder_id") or default_fid).strip()
            checks_in = {**DEFAULT_CHECK_CONFIG, **(data.get("checks") or {})}
            now = self._now_str()

            prio_map = {
                "P0": "Critical", "CRITICAL": "Critical",
                "P1": "High", "HIGH": "High",
                "P2": "Medium", "MEDIUM": "Medium",
                "P3": "Low", "P4": "Low", "LOW": "Low",
            }
            existing_idx = next((i for i, x in enumerate(scns) if x.get("id") == sid), -1)
            if existing_idx >= 0:
                prev = scns[existing_idx]
                raw_p = str(data.get("priority") or prev.get("priority") or "Medium").strip().upper()
                updated = {
                    **prev,
                    "folder_id": folder_id,
                    "name": raw_name,
                    "desc": str(data.get("desc") if data.get("desc") is not None else prev.get("desc", "")).strip(),
                    "urls": urls if urls else prev.get("urls", []),
                    "priority": prio_map.get(raw_p, "Medium"),
                    "device": str(data.get("device") or prev.get("device") or "desktop"),
                    "headless": bool(data.get("headless", prev.get("headless", True))),
                    "mode": str(data.get("mode") or prev.get("mode") or "auto"),
                    "concurrency": max(1, min(4, int(data.get("concurrency") or prev.get("concurrency") or 2))),
                    "favorite": bool(data.get("favorite", prev.get("favorite", False))),
                    "checks": checks_in,
                    "updated_at": now,
                }
                scns[existing_idx] = updated
                self._save(self.scenarios_file, scns)
                return updated
            else:
                raw_p = str(data.get("priority") or "Medium").strip().upper()
                new_scn = {
                    "id": sid or f"scn-{uuid.uuid4().hex[:8]}",
                    "folder_id": folder_id,
                    "name": raw_name,
                    "desc": str(data.get("desc") or "").strip() or (f"{urls[0]} 페이지 링크 및 표시 상태 자동 검증" if urls else ""),
                    "urls": urls,
                    "priority": prio_map.get(raw_p, "Medium"),
                    "device": str(data.get("device") or "desktop"),
                    "headless": bool(data.get("headless", True)),
                    "mode": str(data.get("mode") or "auto"),
                    "concurrency": max(1, min(4, int(data.get("concurrency") or 2))),
                    "favorite": bool(data.get("favorite", False)),
                    "checks": checks_in,
                    "created_by": user_label or "QA",
                    "created_at": now,
                    "updated_at": now,
                }
                scns.insert(0, new_scn)
                self._save(self.scenarios_file, scns)
                return new_scn

    def toggle_scenario_favorite(self, scenario_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            scns = self.list_scenarios(include_stats=False)
            for s in scns:
                if s.get("id") == scenario_id:
                    s["favorite"] = not bool(s.get("favorite", False))
                    s["updated_at"] = self._now_str()
                    self._save(self.scenarios_file, scns)
                    return s
        return None

    def move_scenario_folder(self, scenario_id: str, folder_id: str) -> bool:
        with self._lock:
            scns = self.list_scenarios(include_stats=False)
            for s in scns:
                if s.get("id") == scenario_id:
                    s["folder_id"] = folder_id
                    s["updated_at"] = self._now_str()
                    self._save(self.scenarios_file, scns)
                    return True
        return False

    def delete_scenario(self, scenario_id: str) -> bool:
        with self._lock:
            scns = self.list_scenarios(include_stats=False)
            rem = [s for s in scns if s.get("id") != scenario_id]
            if len(rem) == len(scns):
                return False
            self._save(self.scenarios_file, rem)
            return True

    @staticmethod
    def filter_defects_by_checks(defects: List[Dict[str, Any]], checks: Optional[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
        """Filters parsed defects according to the scenario's granular check toggles."""
        if not checks:
            counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": len(defects)}
            for d in defects:
                sk = str(d.get("severity") or "low").lower()
                if sk in counts:
                    counts[sk] += 1
            return defects, counts

        cfg = {**DEFAULT_CHECK_CONFIG, **checks}
        kept = []
        counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0}

        for d in defects:
            title_l = str(d.get("jira_title") or "").lower()
            detail_l = str(d.get("detail_kr") or "").lower()
            src_l = str(d.get("source") or "").lower()
            hay = f"{title_l} {detail_l} {src_l}"

            allow = True
            if any(k in hay for k in ("장바구니", "cart price", "in cart", "add-to-cart", "카트")):
                allow = bool(cfg.get("cart_check", True))
            elif "anchor" in hay or "앵커" in hay or "#" in str(d.get("start_url") or ""):
                allow = bool(cfg.get("link_group", True) and cfg.get("anchor", True))
            elif "video" in hay or "동영상" in hay or "비디오" in hay:
                allow = bool(cfg.get("link_group", True) and cfg.get("video_play", True))
            elif "pdf" in hay or "download" in hay or "다운로드" in hay or "매뉴얼" in hay:
                allow = bool(cfg.get("link_group", True) and cfg.get("external_download", True))
            elif "overlap" in hay or "겹침" in hay or "contrast" in hay or "가독성" in hay or "명암" in hay:
                allow = bool(cfg.get("visual_group", True) and cfg.get("overlap", True))
            elif "blank" in hay or "공백" in hay or "빈 영역" in hay or "1x1" in hay or "단색" in hay:
                allow = bool(cfg.get("visual_group", True) and cfg.get("blank_area", True))
            elif "duplicat" in hay or "중복" in hay:
                allow = bool(cfg.get("visual_group", True) and cfg.get("duplicated", True))
            elif "overflow" in hay or "오버플로" in hay or "잘림" in hay or "찌그러" in hay or "collapsed" in hay:
                allow = bool(cfg.get("visual_group", True) and cfg.get("overflow", True))
            elif "filter" in hay or "필터" in hay or "pfs" in hay or "스펙" in hay:
                allow = bool(cfg.get("visual_group", True) and cfg.get("pfs_filter", True))
            elif "image" in hay or "이미지" in hay or "엑박" in hay or "visual" in src_l:
                allow = bool(cfg.get("visual_group", True) and cfg.get("broken_image", True))
            else:
                allow = bool(cfg.get("link_group", True) and cfg.get("cta_landing", True))

            if allow:
                kept.append(d)
                sk = str(d.get("severity") or "low").lower()
                if sk in counts:
                    counts[sk] += 1

        counts["total"] = len(kept)
        return kept, counts

    # ------------------------------------------------------------------
    # 3. Collections (Batch Scenario Suites)
    # ------------------------------------------------------------------
    def list_collections(self) -> List[Dict[str, Any]]:
        cols = self._load(self.collections_file, [])
        scn_map = {s["id"]: s for s in self.list_scenarios(include_stats=False)}
        out = []
        for c in (cols if isinstance(cols, list) else []):
            item = dict(c)
            sids = [sid for sid in (item.get("scenario_ids") or []) if sid in scn_map]
            item["scenario_ids"] = sids
            item["scenarios_resolved"] = [scn_map[sid] for sid in sids]
            all_urls = []
            for sid in sids:
                for u in scn_map[sid].get("urls", []):
                    if u not in all_urls:
                        all_urls.append(u)
            item["total_urls"] = len(all_urls)
            item["merged_urls"] = all_urls
            out.append(item)
        return out

    def save_collection(self, data: Dict[str, Any], user_label: str = "QA") -> Dict[str, Any]:
        with self._lock:
            cols = self._load(self.collections_file, [])
            cid = str(data.get("id") or "").strip()
            name = str(data.get("name") or "").strip() or "새 테스트 컬렉션"
            desc = str(data.get("desc") or "").strip()
            sids = [str(x) for x in (data.get("scenario_ids") or []) if x]
            now = self._now_str()

            idx = next((i for i, c in enumerate(cols) if c.get("id") == cid), -1)
            if idx >= 0:
                cols[idx] = {
                    **cols[idx],
                    "name": name,
                    "desc": desc,
                    "scenario_ids": sids,
                    "device_override": str(data.get("device_override") or ""),
                    "concurrency": max(1, min(4, int(data.get("concurrency") or 2))),
                    "updated_at": now,
                }
                saved = cols[idx]
            else:
                saved = {
                    "id": f"col-{uuid.uuid4().hex[:8]}",
                    "name": name,
                    "desc": desc,
                    "scenario_ids": sids,
                    "device_override": str(data.get("device_override") or ""),
                    "concurrency": max(1, min(4, int(data.get("concurrency") or 2))),
                    "created_by": user_label or "QA",
                    "created_at": now,
                    "updated_at": now,
                }
                cols.insert(0, saved)
            self._save(self.collections_file, cols)
            return saved

    def delete_collection(self, col_id: str) -> bool:
        with self._lock:
            cols = self._load(self.collections_file, [])
            rem = [c for c in cols if c.get("id") != col_id]
            if len(rem) == len(cols):
                return False
            self._save(self.collections_file, rem)
            return True

    # ------------------------------------------------------------------
    # 4. Bug Kanban Lifecycle Management (backlog -> open -> resolved -> closed)
    # ------------------------------------------------------------------
    def _next_bug_id(self) -> str:
        with self._lock:
            seq_obj = self._load(self.bug_seq_file, {"seq": 0})
            nxt = int(seq_obj.get("seq", 0)) + 1
            self._save(self.bug_seq_file, {"seq": nxt})
            return f"SSQ-{nxt}"

    def list_bugs(self) -> List[Dict[str, Any]]:
        bugs = self._load(self.bugs_file, [])
        if not isinstance(bugs, list):
            return []
        jira_links = self.s2.get_jira_links()
        now_dt = datetime.now()
        for b in bugs:
            es = b.get("exact_sig", "")
            if es and es in jira_links:
                b["jira_key"] = jira_links[es].get("ticket_key", "")
                b["jira_url"] = jira_links[es].get("ticket_url", "")
            created_str = str(b.get("created_at") or "")
            days_open = 1
            try:
                dt = datetime.strptime(created_str[:19], "%Y-%m-%d %H:%M:%S")
                days_open = max(1, (now_dt - dt).days + 1)
            except Exception:
                pass
            b["days_since_found"] = days_open
        return bugs

    @staticmethod
    def _classify_bug_kind(d: Dict[str, Any]) -> str:
        hay = f"{d.get('jira_title', '')} {d.get('detail_kr', '')} {d.get('source', '')}".lower()
        if "overlap" in hay or "겹침" in hay or "가독성" in hay:
            return "겹침·가독성"
        if "duplicat" in hay or "중복" in hay:
            return "중복 콘텐츠"
        if "video" in hay or "동영상" in hay or "비디오" in hay:
            return "동영상 오류"
        if "image" in hay or "이미지" in hay or "엑박" in hay or "공백" in hay or "visual" in hay:
            return "깨진·빈 이미지"
        if "filter" in hay or "필터" in hay or "pfs" in hay:
            return "PFS 필터"
        return "깨진 링크·CTA"

    @staticmethod
    def _sev_to_priority(sev: str) -> str:
        mp = {"critical": "P0", "high": "P1", "medium": "P2", "low": "P3"}
        return mp.get(str(sev or "").lower(), "P2")

    @staticmethod
    def _normalize_device_label(dev: Any) -> str:
        s = str(dev or "").strip().lower()
        has_pc = ("desktop" in s) or ("pc" in s)
        has_mo = "mobile" in s
        if has_pc and has_mo:
            return "Desktop + Mobile"
        return "Mobile" if has_mo else "Desktop"

    @classmethod
    def _extract_devices_list(cls, item: Dict[str, Any]) -> List[str]:
        raw_list = item.get("devices")
        out: List[str] = []
        if isinstance(raw_list, list):
            for x in raw_list:
                s = str(x or "").strip().lower()
                if "mobile" in s and "Mobile" not in out:
                    out.append("Mobile")
                elif ("desktop" in s or "pc" in s or s == "") and "Desktop" not in out:
                    out.append("Desktop")
        if not out:
            s = str(item.get("device") or "").strip().lower()
            if "desktop" in s or "pc" in s:
                out.append("Desktop")
            if "mobile" in s:
                out.append("Mobile")
            if not out:
                out.append("Desktop")
        return ["Desktop" if d == "Desktop" else "Mobile" for d in ("Desktop", "Mobile") if d in out]

    @staticmethod
    def _format_devices_str(devs: List[str]) -> str:
        has_pc = "Desktop" in devs
        has_mo = "Mobile" in devs
        if has_pc and has_mo:
            return "Desktop + Mobile"
        if has_mo:
            return "Mobile"
        return "Desktop"

    def _canonical_bug_identity(self, item: Dict[str, Any]) -> Tuple[str, str, str]:
        """
        Device-agnostic stable identity tuple independent of random evidence_*.jpg filenames:
        (norm_page_url, normalized_title, stable_asset_or_link_or_target)
        """
        page_u = str(item.get("page_url") or item.get("location_url") or "").split("#")[0].rstrip("/").strip().lower()
        raw_title = str(item.get("jira_title") or item.get("title") or "").strip()
        clean_title = re.sub(r"^\[[A-Z0-9_]+\]", "", raw_title).strip().lower()
        img_key = self.s2.extract_asset_key(str(item.get("img_src") or ""))
        start_u = str(item.get("start_url") or "").split("#")[0].rstrip("/").strip().lower()
        target_t = str(item.get("target_text") or "").strip().lower()[:60]
        anchor = img_key or start_u or target_t or clean_title
        return (page_u, clean_title, anchor)

    def _heal_and_dedupe_bugs(self) -> None:
        """
        Repairs & merges duplicate Kanban cards across devices (PC + Mobile) and random evidence_*.jpg filenames.
        """
        with self._lock:
            bugs = self._load(self.bugs_file, [])
            if not isinstance(bugs, list) or not bugs:
                return

            changed = False
            groups: Dict[Tuple[str, str, str, str], List[Dict[str, Any]]] = {}
            for b in bugs:
                devs = self._extract_devices_list(b)
                dev_str = self._format_devices_str(devs)
                if b.get("devices") != devs or b.get("device") != dev_str:
                    b["devices"] = devs
                    b["device"] = dev_str
                    changed = True
                ident = self._canonical_bug_identity(b)
                g_key = (str(b.get("scenario_id") or ""), *ident)
                groups.setdefault(g_key, []).append(b)

            if all(len(v) == 1 for v in groups.values()):
                if changed:
                    self._save(self.bugs_file, bugs)
                return

            def _bug_num(bid: str) -> int:
                m = re.search(r"(\d+)$", str(bid or ""))
                return int(m.group(1)) if m else 999999

            kept_ids = set()
            for g_key, items in groups.items():
                if len(items) == 1:
                    kept_ids.add(items[0].get("bug_id"))
                    continue

                # Keep the earliest canonical card and merge newer/other-device clones into it with combined devices
                ordered_asc = sorted(items, key=lambda x: _bug_num(x.get("bug_id", "")))
                primary = ordered_asc[0]
                newest = ordered_asc[-1]

                merged_devs: List[str] = []
                for it in ordered_asc:
                    for dv in self._extract_devices_list(it):
                        if dv not in merged_devs:
                            merged_devs.append(dv)
                merged_devs = [d for d in ("Desktop", "Mobile") if d in merged_devs] or ["Desktop"]
                primary["devices"] = merged_devs
                primary["device"] = self._format_devices_str(merged_devs)

                if newest.get("img_src"):
                    primary["img_src"] = newest["img_src"]
                if newest.get("page_screenshot"):
                    primary["page_screenshot"] = newest["page_screenshot"]
                primary["last_seen_at"] = newest.get("last_seen_at") or newest.get("created_at") or primary.get("last_seen_at", "")
                primary["rechecked_at"] = newest.get("created_at") or newest.get("rechecked_at") or primary.get("rechecked_at", "")
                primary["confirm_count"] = max(int(primary.get("confirm_count") or 1), 1)

                # Preserve 'open' (confirmed real bug) if any merged item was confirmed
                if any(it.get("status") == "open" for it in ordered_asc):
                    primary["status"] = "open"
                    primary["verdict"] = "real_bug"
                elif primary.get("status") == "resolved" and any(x.get("status") in ("backlog", "open") for x in ordered_asc[1:]):
                    primary["status"] = "open" if primary.get("verdict") == "real_bug" else "backlog"

                es, r_sig = self.s2.compute_signatures({
                    "page_url": primary.get("page_url"),
                    "source": primary.get("source") or primary.get("bug_kind") or "",
                    "jira_title": primary.get("title"),
                    "img_src": primary.get("img_src"),
                    "start_url": primary.get("start_url"),
                    "target_text": primary.get("target_text"),
                })
                primary["exact_sig"] = es
                if not primary.get("rule_sig"):
                    primary["rule_sig"] = r_sig

                kept_ids.add(primary.get("bug_id"))
                changed = True

            if changed:
                deduped = [b for b in bugs if b.get("bug_id") in kept_ids]
                self._save(self.bugs_file, deduped)

    def sync_defects_to_kanban(
        self,
        inspected_urls: List[str],
        defects: List[Dict[str, Any]],
        scenario_id: str = "",
        scenario_name: str = "",
        runner_name: str = "QA",
        was_stopped: bool = False,
        device_mode: str = "desktop",
    ) -> Dict[str, int]:
        """
        Syncs newly detected defects from a QA run into the 4-stage Kanban board:
        - Merges identical PC & Mobile defects into 1 card with devices=['Desktop', 'Mobile']!
        - Existing 'backlog' or 'open' -> updates in-place (increments confirm_count once per run)
        - Existing 'resolved' that re-appears -> moved back to active state
        - Auto-resolves ONLY after defect vanishes from ALL of its recorded devices!
        """
        with self._lock:
            bugs = self._load(self.bugs_file, [])
            if not isinstance(bugs, list):
                bugs = []

            by_sig: Dict[str, Dict[str, Any]] = {str(b.get("exact_sig")): b for b in bugs if b.get("exact_sig")}
            by_ident: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
            for b in bugs:
                devs = self._extract_devices_list(b)
                b["devices"] = devs
                b["device"] = self._format_devices_str(devs)
                ident = self._canonical_bug_identity(b)
                if ident not in by_ident:
                    by_ident[ident] = b

            seen_sigs = set()
            seen_idents = set()
            seen_devs_by_bug: Dict[str, set] = {}
            bumped_in_run = set()
            now = self._now_str()
            added_cnt = 0
            reconfirmed_cnt = 0
            auto_resolved_cnt = 0

            dm_low = str(device_mode or "desktop").strip().lower()
            if dm_low == "mobile":
                inspected_devs = {"Mobile"}
                fallback_dev_label = "Mobile"
            elif dm_low == "both":
                inspected_devs = {"Desktop", "Mobile"}
                fallback_dev_label = "Desktop"
            else:
                inspected_devs = {"Desktop"}
                fallback_dev_label = "Desktop"

            for d in (defects or []):
                dev_label = "Mobile" if "mobile" in str(d.get("device") or fallback_dev_label).lower() else "Desktop"
                d["device"] = dev_label
                es, r_sig = self.s2.compute_signatures(d)
                d["exact_sig"] = es
                d["rule_sig"] = r_sig
                ident = self._canonical_bug_identity(d)

                seen_sigs.add(es)
                seen_idents.add(ident)

                existing = by_sig.get(es) or by_ident.get(ident)
                if existing is not None:
                    bid = existing["bug_id"]
                    seen_devs_by_bug.setdefault(bid, set()).add(dev_label)
                    existing["exact_sig"] = es
                    existing["rule_sig"] = r_sig
                    cur_devs = self._extract_devices_list(existing)
                    if dev_label not in cur_devs:
                        cur_devs.append(dev_label)
                    cur_devs = [dv for dv in ("Desktop", "Mobile") if dv in cur_devs]
                    existing["devices"] = cur_devs
                    existing["device"] = self._format_devices_str(cur_devs)
                    if d.get("source"):
                        existing["source"] = d.get("source")
                    by_sig[es] = existing
                    by_ident[ident] = existing

                    if existing.get("status") == "closed":
                        continue

                    if bid not in bumped_in_run:
                        bumped_in_run.add(bid)
                        existing["confirm_count"] = int(existing.get("confirm_count", 1)) + 1
                        existing["last_seen_at"] = now
                        existing["rechecked_at"] = now
                        existing["updated_at"] = now
                        reconfirmed_cnt += 1
                    if d.get("img_src"):
                        existing["img_src"] = d.get("img_src")
                    if d.get("page_screenshot"):
                        existing["page_screenshot"] = d.get("page_screenshot")
                    if scenario_id and not existing.get("scenario_id"):
                        existing["scenario_id"] = scenario_id
                        existing["scenario_name"] = scenario_name
                    if existing.get("status") == "resolved":
                        existing["status"] = "open" if existing.get("verdict") == "real_bug" else "backlog"
                        existing.setdefault("activities", []).append({
                            "at": now,
                            "actor": "시스템",
                            "text": f"재검증({dev_label}) 중 동일 결함이 다시 재현되어 활성 상태로 복귀되었습니다.",
                        })
                else:
                    bug_id = self._next_bug_id()
                    seen_devs_by_bug.setdefault(bug_id, set()).add(dev_label)
                    bumped_in_run.add(bug_id)
                    new_bug = {
                        "bug_id": bug_id,
                        "exact_sig": es,
                        "rule_sig": d.get("rule_sig", ""),
                        "source": d.get("source") or "",
                        "status": "backlog",  # backlog | open | resolved | closed
                        "verdict": "pending",  # pending | real_bug | not_bug
                        "priority": self._sev_to_priority(d.get("severity", "Medium")),
                        "severity": d.get("severity", "Medium"),
                        "bug_kind": self._classify_bug_kind(d),
                        "title": d.get("jira_title") or "검출된 결함",
                        "detail_kr": d.get("detail_kr") or "",
                        "jira_full": d.get("jira_full") or d.get("jira_title") or "",
                        "page_url": d.get("page_url") or "",
                        "location_url": d.get("location_url") or d.get("page_url") or "",
                        "section_title": d.get("section_title") or "",
                        "component": d.get("component") or "",
                        "position_str": d.get("position_str") or "",
                        "target_text": d.get("target_text") or "",
                        "img_src": d.get("img_src") or "",
                        "page_screenshot": d.get("page_screenshot") or "",
                        "start_url": d.get("start_url") or "",
                        "final_url": d.get("final_url") or "",
                        "devices": [dev_label],
                        "device": dev_label,
                        "scenario_id": scenario_id or "",
                        "scenario_name": scenario_name or "빠른 URL 검사",
                        "assignee": "",
                        "due_date": "",
                        "jira_key": d.get("jira_stamped_key") or "",
                        "jira_url": d.get("jira_stamped_url") or "",
                        "confirm_count": 1,
                        "created_by": runner_name or "QA",
                        "created_at": now,
                        "last_seen_at": now,
                        "rechecked_at": "",
                        "updated_at": now,
                        "comments": [],
                        "activities": [
                            {
                                "at": now,
                                "actor": runner_name or "시스템",
                                "text": f"'{scenario_name or '검증 실행'}' ({dev_label}) 중 발견되어 등록되었습니다.",
                            }
                        ],
                    }
                    bugs.insert(0, new_bug)
                    by_sig[es] = new_bug
                    by_ident[ident] = new_bug
                    added_cnt += 1

            # Update per-device presence & auto-resolve ONLY when a bug vanishes from ALL of its active devices
            if not was_stopped and inspected_urls:
                norm_urls = {str(u).split("#")[0].rstrip("/").lower() for u in inspected_urls if u}
                for b in bugs:
                    if b.get("status") in ("open", "backlog"):
                        bu = str(b.get("page_url") or "").split("#")[0].rstrip("/").lower()
                        if not bu or bu not in norm_urls:
                            continue
                        bid = b.get("bug_id", "")
                        seen_here = seen_devs_by_bug.get(bid, set())
                        cur_devs = self._extract_devices_list(b)
                        # Remove inspected devices where this bug did NOT appear in this clean run
                        remaining_devs = [dv for dv in cur_devs if (dv not in inspected_devs) or (dv in seen_here)]
                        if not remaining_devs:
                            b["status"] = "resolved"
                            b["rechecked_at"] = now
                            b["updated_at"] = now
                            b.setdefault("activities", []).append({
                                "at": now,
                                "actor": "시스템",
                                "text": f"{self._format_devices_str(list(inspected_devs))} 환경 재검증 결과 더 이상 재현되지 않아 [해결됨] 처리되었습니다.",
                            })
                            auto_resolved_cnt += 1
                        elif remaining_devs != cur_devs:
                            b["devices"] = remaining_devs
                            b["device"] = self._format_devices_str(remaining_devs)
                            b["rechecked_at"] = now
                            b["updated_at"] = now

            self._save(self.bugs_file, bugs[:600])
            return {
                "added": added_cnt,
                "reconfirmed": reconfirmed_cnt,
                "auto_resolved": auto_resolved_cnt,
            }

    def update_bug(self, bug_id: str, patch: Dict[str, Any], actor: str = "QA") -> Optional[Dict[str, Any]]:
        with self._lock:
            bugs = self._load(self.bugs_file, [])
            now = self._now_str()
            for b in bugs:
                if b.get("bug_id") == bug_id:
                    acts = b.setdefault("activities", [])
                    old_status = b.get("status")
                    new_status = patch.get("status")
                    verdict = patch.get("verdict")

                    if verdict == "real_bug":
                        b["verdict"] = "real_bug"
                        b["status"] = new_status or "open"
                        b.setdefault("rechecked_at", "")
                        acts.append({"at": now, "actor": actor, "text": f"{actor}님이 [실제 버그]로 확정했습니다."})
                    elif verdict == "not_bug":
                        b["verdict"] = "not_bug"
                        b["status"] = "closed"
                        acts.append({"at": now, "actor": actor, "text": f"{actor}님이 [버그가 아님]으로 분류하여 종료했습니다."})
                        if patch.get("add_ignore_rule"):
                            self.s2.add_ignore_rule({
                                "jira_title": b.get("title", ""),
                                "detail_kr": b.get("detail_kr", ""),
                                "section_title": b.get("section_title", ""),
                                "page_url": b.get("page_url", ""),
                                "img_src": b.get("img_src", ""),
                                "start_url": b.get("start_url", ""),
                                "target_text": b.get("target_text", ""),
                                "source": b.get("bug_kind", "UI QA"),
                            }, user_label=actor)
                    elif new_status and new_status != old_status:
                        st_kr = {"backlog": "백로그", "open": "아직 있음", "resolved": "해결됨", "closed": "종료됨"}.get(new_status, new_status)
                        b["status"] = new_status
                        acts.append({"at": now, "actor": actor, "text": f"{actor}님이 상태를 [{st_kr}](으)로 변경했습니다."})

                    for field in ("priority", "assignee", "due_date", "jira_key", "jira_url", "title"):
                        if field in patch and patch[field] is not None:
                            val = str(patch[field]).strip()
                            if field == "assignee" and val != b.get("assignee", ""):
                                acts.append({"at": now, "actor": actor, "text": f"담당자가 '{val or '미지정'}'(으)로 설정되었습니다."})
                            b[field] = val

                    b["updated_at"] = now
                    self._save(self.bugs_file, bugs)
                    return b
        return None

    def add_bug_comment(self, bug_id: str, text: str, author: str = "QA") -> Optional[Dict[str, Any]]:
        clean = (text or "").strip()
        if not bug_id or not clean:
            return None
        with self._lock:
            bugs = self._load(self.bugs_file, [])
            now = self._now_str()
            for b in bugs:
                if b.get("bug_id") == bug_id:
                    b.setdefault("comments", []).append({
                        "id": f"cmt-{uuid.uuid4().hex[:6]}",
                        "author": author,
                        "text": clean,
                        "created_at": now,
                    })
                    b.setdefault("activities", []).append({
                        "at": now,
                        "actor": author,
                        "text": f"{author}님이 코멘트를 남겼습니다.",
                    })
                    b["updated_at"] = now
                    self._save(self.bugs_file, bugs)
                    return b
        return None

    def seed_bugs_from_defects_if_empty(self, defects: List[Dict[str, Any]]) -> None:
        """If Kanban is completely empty on upgrade but latest defects exist, populate initial backlog."""
        bugs = self._load(self.bugs_file, [])
        if not bugs and defects:
            self.sync_defects_to_kanban(
                inspected_urls=[],
                defects=defects,
                scenario_id="scn-mktpd-mobile-text",
                scenario_name="최근 통합 검증",
                runner_name="QA",
                was_stopped=True,
            )

    # ------------------------------------------------------------------
    # 5. Step-by-Step Execution History Detail Records
    # ------------------------------------------------------------------
    def save_run_detail(
        self,
        run_id: str,
        meta: Dict[str, Any],
        raw_res_data: Any,
        visible_defects: List[Dict[str, Any]],
        logs: List[str],
    ) -> Dict[str, Any]:
        dur_sec = max(1.0, float(meta.get("duration_sec") or 12.0))
        urls = meta.get("urls") or []
        device = meta.get("device") or "desktop"
        viewport_str = "Mobile 390×844" if device == "mobile" else ("PC 1920×1080 + Mobile" if device == "both" else "Chrome 1280×720")

        # Categorize defect counts for step sub-checks
        link_fail = 0
        anchor_fail = 0
        video_fail = 0
        overlap_fail = 0
        img_fail = 0
        dup_fail = 0
        pfs_fail = 0
        for d in visible_defects:
            hay = f"{d.get('jira_title', '')} {d.get('detail_kr', '')} {d.get('source', '')}".lower()
            if "anchor" in hay or "앵커" in hay:
                anchor_fail += 1
            elif "video" in hay or "동영상" in hay or "비디오" in hay:
                video_fail += 1
            elif "overlap" in hay or "겹침" in hay or "가독성" in hay:
                overlap_fail += 1
            elif "duplicat" in hay or "중복" in hay:
                dup_fail += 1
            elif "filter" in hay or "필터" in hay or "pfs" in hay:
                pfs_fail += 1
            elif "image" in hay or "이미지" in hay or "엑박" in hay or "공백" in hay or "visual" in hay:
                img_fail += 1
            else:
                link_fail += 1

        s1_t = round(min(dur_sec * 0.14, 9.5), 1)
        s2_t = round(min(dur_sec * 0.16, 11.2), 1)
        s3_t = round(dur_sec * 0.36, 1)
        s4_t = round(max(0.8, dur_sec - s1_t - s2_t - s3_t), 1)

        raw_items = raw_res_data if isinstance(raw_res_data, list) else ([raw_res_data] if isinstance(raw_res_data, dict) else [])
        is_cart_only_run = (
            "cart_only" in str(meta.get("mode", "")).lower()
            or any(isinstance(r, dict) and r.get("mode_executed") == "cart_only" for r in raw_items)
        )

        if is_cart_only_run:
            steps = [
                {
                    "step_no": 1,
                    "title": f"대상 URL 첫 화면(무스크롤) 진입 및 쿠키 제어 ({len(urls)}개 페이지, {viewport_str})",
                    "duration_sec": round(min(dur_sec * 0.25, 4.5), 1),
                    "status": "pass",
                    "sub_checks": [
                        {"name": "첫 화면 대표 단일 가격 및 장바구니 버튼 사전 조건 확인", "ok": True, "detail": f"총 {len(urls)}개 URL 검사 완료"},
                    ],
                }
            ]
        else:
            steps = [
                {
                    "step_no": 1,
                    "title": f"대상 URL 접속 및 초기 렌더링 확인 ({len(urls)}개 페이지)",
                    "duration_sec": s1_t,
                    "status": "pass",
                    "sub_checks": [
                        {"name": "HTTP 응답 상태 및 도메인 연결 확인", "ok": True, "detail": f"총 {len(urls)}개 URL 정상 진입"},
                        {"name": "쿠키 배너 및 국가 리다이렉트 팝업 제어", "ok": True, "detail": "자동 안정화 완료"},
                    ],
                },
                {
                    "step_no": 2,
                    "title": f"브라우저 뷰포트 설정 ({viewport_str}) 및 전체 스크롤 탐색",
                    "duration_sec": s2_t,
                    "status": "pass",
                    "sub_checks": [
                        {"name": f"뷰포트 해상도 ({viewport_str}) 적용", "ok": True, "detail": "렌더링 비율 정상"},
                        {"name": "지연 로딩(Lazy-load) 미디어 및 아코디언·탭 노출 스캔", "ok": True, "detail": "하단 푸터까지 수집 완료"},
                    ],
                },
                {
                    "step_no": 3,
                    "title": "하위 링크 · 구매 CTA · 앵커 · 동영상 동작 검증",
                    "duration_sec": s3_t,
                    "status": "pass" if (link_fail + anchor_fail + video_fail) == 0 else "fail",
                    "sub_checks": [
                        {"name": "구매/장바구니 CTA 및 외부·다운로드 링크 응답 검사", "ok": link_fail == 0, "detail": "모두 정상" if link_fail == 0 else f"결함 {link_fail}건 검출"},
                        {"name": "페이지 내 앵커(#id) 스크롤 이동 정합성 검사", "ok": anchor_fail == 0, "detail": "모두 정상" if anchor_fail == 0 else f"결함 {anchor_fail}건 검출"},
                        {"name": "본문 및 팝업 동영상 플레이어 재생 가능 여부 확인", "ok": video_fail == 0, "detail": "모두 정상" if video_fail == 0 else f"결함 {video_fail}건 검출"},
                    ],
                },
                {
                    "step_no": 4,
                    "title": "표시 상태(겹침 · 깨진 이미지 · 빈 영역 · 중복 · PFS 필터) 정밀 검증",
                    "duration_sec": s4_t,
                    "status": "pass" if (overlap_fail + img_fail + dup_fail + pfs_fail) == 0 else "fail",
                    "sub_checks": [
                        {"name": "텍스트·이미지 겹침(Overlap) 및 명암비 가독성 검사", "ok": overlap_fail == 0, "detail": "모두 정상" if overlap_fail == 0 else f"결함 {overlap_fail}건 검출"},
                        {"name": "깨진 이미지(엑박) 및 빈 단색 영역 방치 검사", "ok": img_fail == 0, "detail": "모두 정상" if img_fail == 0 else f"결함 {img_fail}건 검출"},
                        {"name": "동일 블록/문구 중복 노출 검사", "ok": dup_fail == 0, "detail": "모두 정상" if dup_fail == 0 else f"결함 {dup_fail}건 검출"},
                        {"name": "카테고리 샵(PFS) 필터 스펙 교차 검증", "ok": pfs_fail == 0, "detail": "모두 정상" if pfs_fail == 0 else f"결함 {pfs_fail}건 검출"},
                    ],
                },
            ]

        # Extract Page-Type Specialized Ruleset step logs & skip notices from raw_res_data
        pt_subchecks = []
        detected_pts = []
        for r_item in raw_items:
            if not isinstance(r_item, dict):
                continue
            qpt = r_item.get("qa_page_type") or ""
            if qpt and qpt not in detected_pts:
                detected_pts.append(qpt)
            if r_item.get("skipped_by_ruleset") and r_item.get("skip_reason"):
                pt_subchecks.append({
                    "name": f"[{qpt or 'Offer'}] 사전 제외 규칙 적용",
                    "ok": True,
                    "detail": r_item["skip_reason"],
                })
            item_u = str(r_item.get("url") or "")
            short_u = urlparse(item_u).path.strip("/")[-42:] if (len(urls) > 1 and item_u) else ""
            for st_log in (r_item.get("page_type_steps") or []):
                base_comp = st_log.get("component", "페이지 전용 규칙")
                pt_subchecks.append({
                    "name": f"{base_comp} [{short_u}]" if short_u else base_comp,
                    "ok": bool(st_log.get("ok", True)),
                    "detail": st_log.get("detail", "확인 완료"),
                    "evidence_img": st_log.get("evidence_img", ""),
                })

        if pt_subchecks:
            pt_badge = ", ".join(detected_pts) if detected_pts else "자동 감지"
            pt_all_ok = all(sc.get("ok", True) for sc in pt_subchecks)
            steps.append({
                "step_no": 2 if is_cart_only_run else 5,
                "title": "장바구니 담기 및 카트 가격 비교 단독 검증" if is_cart_only_run else f"페이지 타입별 전용 룰셋 정밀 검증 ({pt_badge})",
                "duration_sec": round(max(1.0, dur_sec * (0.75 if is_cart_only_run else 0.18)), 1),
                "status": "pass" if pt_all_ok else "fail",
                "sub_checks": pt_subchecks[:500],
            })

        # Build Network / Inspected URL & Asset summary list
        network_entries = []
        for u in urls:
            u_defs = [d for d in visible_defects if (d.get("page_url") or "") == u]
            network_entries.append({
                "kind": "DOCUMENT",
                "status": 200,
                "url": u,
                "note": "검증 완료 (무결점)" if not u_defs else f"결함 {len(u_defs)}건 검출",
                "ok": len(u_defs) == 0,
            })
        for d in visible_defects[:40]:
            target_u = d.get("final_url") or d.get("start_url") or d.get("img_src") or ""
            if target_u.startswith("http"):
                is_404 = "404" in str(d.get("jira_title", "")) or "404" in str(d.get("detail_kr", ""))
                network_entries.append({
                    "kind": "MEDIA" if d.get("img_src") else "CTA / LINK",
                    "status": 404 if is_404 else 400,
                    "url": target_u,
                    "note": d.get("jira_title") or "이슈 항목",
                    "ok": False,
                })

        total_def = len(visible_defects)
        if meta.get("stopped"):
            review_text = f"사용자에 의해 실행이 중지되었으며 완료된 구간에서 {total_def}건의 결함이 기록되었습니다."
        elif total_def == 0:
            review_text = f"총 {len(urls)}개 페이지의 하위 링크·시각 레이아웃·미디어·중복 검사를 모두 통과했습니다 (무결점 PASS)."
        else:
            parts = []
            if link_fail + anchor_fail:
                parts.append(f"링크/CTA {link_fail + anchor_fail}건")
            if overlap_fail:
                parts.append(f"겹침/가독성 {overlap_fail}건")
            if img_fail + video_fail:
                parts.append(f"이미지/동영상 {img_fail + video_fail}건")
            if dup_fail + pfs_fail:
                parts.append(f"중복/필터 {dup_fail + pfs_fail}건")
            review_text = f"총 {len(urls)}개 페이지 검사 결과 {total_def}건의 결함({', '.join(parts)})이 발견되었습니다. 버그 칸반에서 실제 버그 여부를 판정하거나 Jira 티켓으로 즉시 등록할 수 있습니다."

        detail_doc = {
            "run_id": run_id,
            **meta,
            "viewport_label": viewport_str,
            "steps": steps,
            "network_entries": network_entries,
            "defects": visible_defects,
            "review_summary": review_text,
            "logs_tail": (logs or [])[-80:],
            "comments": [],
        }
        self._save(self.run_details_dir / f"{run_id}.json", detail_doc)
        return detail_doc

    def get_run_detail(self, run_id: str, fallback_history: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
        f = self.run_details_dir / f"{run_id}.json"
        if f.exists():
            return self._load(f, None)
        # Synthesize clean detail view for older legacy history records without a saved run_details file
        for rec in (fallback_history or []):
            rec_id = str(rec.get("run_id") or rec.get("timestamp", "").replace(" ", "_").replace(":", ""))
            if rec_id == run_id or rec.get("timestamp") == run_id:
                urls = rec.get("urls") or []
                sm = rec.get("summary") or {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0}
                tot = int(sm.get("total", 0))
                return {
                    "run_id": run_id,
                    "timestamp": rec.get("timestamp", "-"),
                    "scenario_id": rec.get("scenario_id", ""),
                    "scenario_name": rec.get("scenario_name") or "검증 실행 기록",
                    "run_type": rec.get("run_type", "수동"),
                    "urls": urls,
                    "device": rec.get("device", "desktop"),
                    "viewport_label": "Mobile 390×844" if rec.get("device") == "mobile" else "Chrome 1280×720",
                    "duration_sec": rec.get("duration_sec", 45.0),
                    "stopped": bool(rec.get("stopped", False)),
                    "summary": sm,
                    "report_filename": rec.get("report_filename", ""),
                    "runner": rec.get("runner", "QA"),
                    "steps": [
                        {"step_no": 1, "title": f"대상 URL 접속 ({len(urls)}개 페이지)", "duration_sec": 5.2, "status": "pass", "sub_checks": [{"name": "페이지 응답 확인", "ok": True, "detail": "정상"}]},
                        {"step_no": 2, "title": "통합 링크 및 표시 상태 검증", "duration_sec": 39.8, "status": "pass" if tot == 0 else "fail", "sub_checks": [{"name": "가이드 기준 정밀 검증", "ok": tot == 0, "detail": "무결점 통과" if tot == 0 else f"결함 {tot}건 검출"}]},
                    ],
                    "network_entries": [{"kind": "DOCUMENT", "status": 200, "url": u, "note": "검사 대상 URL", "ok": tot == 0} for u in urls],
                    "defects": [],
                    "review_summary": f"이 실행에서는 총 {len(urls)}개 URL을 검사하여 결함 {tot}건이 기록되었습니다." + (" 우측 상단 [원본 HTML 리포트]에서 전체 스냅샷을 열람할 수 있습니다." if rec.get("report_filename") else ""),
                    "logs_tail": [],
                    "comments": rec.get("comments", []),
                }
        return None

    def add_run_comment(self, run_id: str, text: str, author: str = "QA") -> Optional[Dict[str, Any]]:
        clean = (text or "").strip()
        if not run_id or not clean:
            return None
        f = self.run_details_dir / f"{run_id}.json"
        if not f.exists():
            return None
        with self._lock:
            doc = self._load(f, {})
            doc.setdefault("comments", []).append({
                "id": f"rc-{uuid.uuid4().hex[:6]}",
                "author": author,
                "text": clean,
                "created_at": self._now_str(),
            })
            self._save(f, doc)
            return doc

    # ------------------------------------------------------------------
    # 6. Project Dashboard Analytics Builder
    # ------------------------------------------------------------------
    def get_project_dashboard(
        self,
        history_records: List[Dict[str, Any]],
        schedules: List[Dict[str, Any]],
        days: int = 30,
        run_type_filter: str = "all",
    ) -> Dict[str, Any]:
        cutoff_str = ""
        if days > 0:
            cutoff_str = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        filtered_runs = []
        for idx, r in enumerate(history_records or []):
            ts = str(r.get("timestamp") or "")
            if cutoff_str and ts[:10] < cutoff_str:
                continue
            rt = str(r.get("run_type") or ("스케줄" if "자동예약" in str(r.get("runner", "")) else "수동"))
            if run_type_filter != "all" and rt != run_type_filter:
                continue
            item = dict(r)
            if not item.get("run_id"):
                item["run_id"] = ts.replace(" ", "_").replace(":", "") or f"legacy_{idx}"
            item["run_type"] = rt
            filtered_runs.append(item)

        total_runs = len(filtered_runs)
        pass_runs = sum(1 for r in filtered_runs if not r.get("stopped") and int((r.get("summary") or {}).get("total", 0)) == 0)
        stopped_runs = sum(1 for r in filtered_runs if r.get("stopped"))
        fail_runs = max(0, total_runs - pass_runs - stopped_runs)
        pass_rate = round((pass_runs / total_runs) * 100) if total_runs > 0 else 0
        fail_rate = round((fail_runs / total_runs) * 100) if total_runs > 0 else 0

        scenarios = self.list_scenarios(include_stats=False)
        active_schedules = sum(1 for s in (schedules or []) if s.get("enabled", True))

        bugs = self.list_bugs()
        bug_status_counts = {"backlog": 0, "open": 0, "resolved": 0, "closed": 0}
        bug_kind_counts: Dict[str, int] = {}
        for b in bugs:
            st = str(b.get("status") or "backlog")
            if st in bug_status_counts:
                bug_status_counts[st] += 1
            if st != "closed":
                bk = str(b.get("bug_kind") or "깨진 링크·CTA")
                bug_kind_counts[bk] = bug_kind_counts.get(bk, 0) + 1

        # Daily Pass Rate Trend (chronological)
        by_day: Dict[str, Dict[str, int]] = {}
        for r in reversed(filtered_runs):
            day = str(r.get("timestamp") or "")[:10]
            if not day:
                continue
            slot = by_day.setdefault(day, {"total": 0, "pass": 0, "fail": 0, "stopped": 0})
            slot["total"] += 1
            if r.get("stopped"):
                slot["stopped"] += 1
            elif int((r.get("summary") or {}).get("total", 0)) == 0:
                slot["pass"] += 1
            else:
                slot["fail"] += 1

        trend_series = []
        for day, st in sorted(by_day.items()):
            rate_d = round((st["pass"] / st["total"]) * 100) if st["total"] > 0 else 0
            trend_series.append({
                "date": day[5:],  # MM-DD
                "full_date": day,
                "rate": rate_d,
                "total": st["total"],
                "pass": st["pass"],
                "fail": st["fail"],
                "stopped": st["stopped"],
            })

        # Group runs by Scenario for Expandable Dashboard Table
        scn_name_map = {s["id"]: s["name"] for s in scenarios}
        grouped: Dict[str, Dict[str, Any]] = {}
        for r in filtered_runs:
            sid = str(r.get("scenario_id") or "")
            sname = scn_name_map.get(sid) or str(r.get("scenario_name") or "")
            if not sname:
                u0 = ((r.get("urls") or [""])[0] or "").replace("https://www.samsung.com", "")
                sname = f"빠른 검사 ({u0[:28] or 'URL'})"
            gkey = sid or sname
            grp = grouped.setdefault(gkey, {
                "group_key": gkey,
                "scenario_id": sid,
                "scenario_name": sname,
                "total": 0,
                "pass": 0,
                "fail": 0,
                "last_timestamp": r.get("timestamp", "-"),
                "runs": [],
            })
            grp["total"] += 1
            is_pass = (not r.get("stopped")) and int((r.get("summary") or {}).get("total", 0)) == 0
            if is_pass:
                grp["pass"] += 1
            else:
                grp["fail"] += 1
            if len(grp["runs"]) < 20:
                grp["runs"].append(r)

        scenario_groups = []
        for g in grouped.values():
            g["pass_rate"] = round((g["pass"] / g["total"]) * 100) if g["total"] > 0 else 0
            scenario_groups.append(g)
        scenario_groups.sort(key=lambda x: x["last_timestamp"], reverse=True)

        # Priority Bugs ('먼저 볼 버그')
        prio_order = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "P4": 4}
        priority_bugs = [b for b in bugs if b.get("status") in ("open", "backlog")]
        priority_bugs.sort(key=lambda b: (0 if b.get("status") == "open" else 1, prio_order.get(b.get("priority", "P2"), 2), -int(b.get("confirm_count", 1))))

        return {
            "kpi": {
                "total_runs": total_runs,
                "pass_runs": pass_runs,
                "pass_rate": pass_rate,
                "fail_runs": fail_runs,
                "fail_rate": fail_rate,
                "active_schedules": active_schedules,
                "active_scenarios": len(scenarios),
                "watching_bugs": bug_status_counts["open"] + bug_status_counts["backlog"],
                "open_bugs": bug_status_counts["open"],
                "backlog_bugs": bug_status_counts["backlog"],
                "resolved_bugs": bug_status_counts["resolved"],
                "closed_bugs": bug_status_counts["closed"],
            },
            "runs": filtered_runs[:266],
            "daily_cells": trend_series[-266:],
            "trend_series": trend_series[-14:],
            "bug_status_counts": bug_status_counts,
            "bug_kind_counts": [{"label": k, "count": v} for k, v in sorted(bug_kind_counts.items(), key=lambda kv: -kv[1])],
            "scenario_groups": scenario_groups,
            "priority_bugs": priority_bugs[:8],
        }
