"""
Samsung QA Studio - Stage 3 Cloud Team Hub, Remote Hot-Config & Scheduled Automation Manager
1. Team Execution Feed & Analytics Sync (ssq_team_runs)
2. Real-time Shared Ignore Rules & Jira Ticket Stamps across all team PCs
3. Remote Hot-Config (Team Notice Banner, Live Verification Scenarios without .exe rebuild, Webhook URL)
4. Background Job Scheduler (One-time / Daily recurring unattended QA runs + Slack/Teams/Webhook notifications)
"""
import time
import json
import uuid
import threading
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse
from typing import Dict, Any, List, Optional, Callable, Tuple
import requests


class Stage3Manager:
    def __init__(self, studio_dir: Path, data_dir: Path, auth_manager: Any, stage2_manager: Any):
        self.studio_dir = Path(studio_dir)
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.auth = auth_manager
        self.s2 = stage2_manager

        self.schema_sql_path = self.studio_dir / "supabase_stage3_schema.sql"
        self.schedules_file = self.data_dir / "schedules.json"
        self.local_webhook_file = self.data_dir / "webhook_config.json"

        self._lock = threading.RLock()
        self._last_triage_sync: float = 0.0
        self._tables_ready_cache: Optional[bool] = None
        self._scheduler_started = False
        self._trigger_callback: Optional[Callable] = None

    # ------------------------------------------------------------------
    # Schema SQL & Cloud Readiness Check
    # ------------------------------------------------------------------
    def get_stage3_sql(self) -> str:
        if self.schema_sql_path.exists():
            try:
                return self.schema_sql_path.read_text(encoding="utf-8")
            except Exception:
                pass
        return ""

    def _get_token_and_base(self) -> Tuple[Optional[str], Optional[str], Optional[Dict[str, str]]]:
        if not self.auth.is_configured():
            return None, None, None
        st = self.auth.get_auth_state()
        if not st.get("authenticated"):
            return None, None, None
        with self.auth._lock:
            sess = self.auth._session
            token = sess.get("access_token") if sess else None
        if not token:
            return None, None, None
        base = self.auth.get_config().get("supabase_url", "")
        headers = self.auth._headers(token)
        return token, base, headers

    def check_tables_ready(self, force: bool = False) -> bool:
        if self._tables_ready_cache is True and not force:
            return True
        token, base, headers = self._get_token_and_base()
        if not token or not base:
            return False
        try:
            res = requests.get(
                f"{base}/rest/v1/ssq_team_runs?select=id&limit=1",
                headers=headers,
                timeout=8,
            )
            if res.status_code == 200:
                self._tables_ready_cache = True
                return True
            body_low = (res.text or "").lower()
            if "pgrst205" in body_low or "42p01" in body_low or "could not find" in body_low or res.status_code == 404:
                self._tables_ready_cache = False
                return False
        except Exception:
            pass
        return False

    # ------------------------------------------------------------------
    # 1. Bidirectional Triage Sync (Shared Ignore Rules & Shared Jira Stamps)
    # ------------------------------------------------------------------
    def sync_team_triage(self, force: bool = False) -> bool:
        now = time.time()
        if not force and (now - self._last_triage_sync < 20.0):
            return True
        if not self.check_tables_ready():
            return False
        token, base, headers = self._get_token_and_base()
        if not token or not base:
            return False

        try:
            # Pull shared ignore rules
            r_ig = requests.get(
                f"{base}/rest/v1/ssq_team_ignore_rules?select=*&order=created_at.desc",
                headers=headers,
                timeout=8,
            )
            if r_ig.status_code == 200 and isinstance(r_ig.json(), list):
                cloud_rules = r_ig.json()
                cloud_sigs = {r.get("rule_sig") for r in cloud_rules if r.get("rule_sig")}
                local_rules = self.s2.list_ignore_rules()

                # Push any purely-local rules created earlier up to cloud once
                unsynced = [lr for lr in local_rules if lr.get("rule_sig") and lr.get("rule_sig") not in cloud_sigs and not lr.get("_cloud_synced")]
                if unsynced:
                    prof = self.auth.get_active_profile() or {}
                    uid = prof.get("id")
                    up_rows = []
                    for lr in unsynced:
                        up_rows.append({
                            "rule_sig": lr["rule_sig"],
                            "exact_sig": lr.get("exact_sig", ""),
                            "jira_title": lr.get("jira_title", ""),
                            "detail_kr": lr.get("detail_kr", ""),
                            "section_title": lr.get("section_title", ""),
                            "page_url": lr.get("page_url", ""),
                            "img_src": lr.get("img_src", ""),
                            "created_by": lr.get("created_by", "QA"),
                            "created_by_id": uid,
                        })
                    up_headers = dict(headers)
                    up_headers["Prefer"] = "resolution=merge-duplicates"
                    requests.post(f"{base}/rest/v1/ssq_team_ignore_rules", headers=up_headers, json=up_rows, timeout=8)
                    cloud_rules = up_rows + cloud_rules

                normalized_rules = []
                for cr in cloud_rules:
                    normalized_rules.append({
                        "rule_sig": cr.get("rule_sig", ""),
                        "exact_sig": cr.get("exact_sig", ""),
                        "jira_title": cr.get("jira_title", ""),
                        "detail_kr": cr.get("detail_kr", ""),
                        "section_title": cr.get("section_title", ""),
                        "page_url": cr.get("page_url", ""),
                        "img_src": cr.get("img_src", ""),
                        "created_by": cr.get("created_by", "QA"),
                        "created_at": str(cr.get("created_at") or "")[:19].replace("T", " "),
                        "_cloud_synced": True,
                    })
                self.s2._save_json(self.s2.ignore_file, normalized_rules)

            # Pull shared Jira stamps
            r_jl = requests.get(
                f"{base}/rest/v1/ssq_team_jira_links?select=*",
                headers=headers,
                timeout=8,
            )
            if r_jl.status_code == 200 and isinstance(r_jl.json(), list):
                cloud_links = r_jl.json()
                merged_links = self.s2.get_jira_links()
                cloud_exact = set()
                for cl in cloud_links:
                    es = cl.get("exact_sig")
                    if es:
                        cloud_exact.add(es)
                        merged_links[es] = {
                            "exact_sig": es,
                            "ticket_key": cl.get("ticket_key", ""),
                            "ticket_url": cl.get("ticket_url", ""),
                            "jira_title": cl.get("jira_title", ""),
                            "created_by": cl.get("created_by", "QA"),
                            "created_at": str(cl.get("created_at") or "")[:19].replace("T", " "),
                            "_cloud_synced": True,
                        }
                self.s2._save_json(self.s2.jira_links_file, merged_links)

            self._last_triage_sync = now
            return True
        except Exception as e:
            print(f"[Stage3Sync] Warning: {e}")
            return False

    def push_ignore_rule_cloud(self, rule: Dict[str, Any]) -> None:
        if not self.check_tables_ready():
            return
        token, base, headers = self._get_token_and_base()
        if not token or not base:
            return
        prof = self.auth.get_active_profile() or {}
        up_headers = dict(headers)
        up_headers["Prefer"] = "resolution=merge-duplicates"
        try:
            requests.post(
                f"{base}/rest/v1/ssq_team_ignore_rules",
                headers=up_headers,
                json={
                    "rule_sig": rule.get("rule_sig", ""),
                    "exact_sig": rule.get("exact_sig", ""),
                    "jira_title": rule.get("jira_title", ""),
                    "detail_kr": rule.get("detail_kr", ""),
                    "section_title": rule.get("section_title", ""),
                    "page_url": rule.get("page_url", ""),
                    "img_src": rule.get("img_src", ""),
                    "created_by": rule.get("created_by", "QA"),
                    "created_by_id": prof.get("id"),
                },
                timeout=8,
            )
            rule["_cloud_synced"] = True
        except Exception:
            pass

    def delete_ignore_rule_cloud(self, rule_sig: str) -> None:
        if not rule_sig or not self.check_tables_ready():
            return
        token, base, headers = self._get_token_and_base()
        if not token or not base:
            return
        try:
            requests.delete(
                f"{base}/rest/v1/ssq_team_ignore_rules?rule_sig=eq.{rule_sig}",
                headers=headers,
                timeout=8,
            )
        except Exception:
            pass

    def push_jira_stamp_cloud(self, entry: Dict[str, Any]) -> None:
        if not entry or not entry.get("exact_sig") or not self.check_tables_ready():
            return
        token, base, headers = self._get_token_and_base()
        if not token or not base:
            return
        prof = self.auth.get_active_profile() or {}
        up_headers = dict(headers)
        up_headers["Prefer"] = "resolution=merge-duplicates"
        try:
            requests.post(
                f"{base}/rest/v1/ssq_team_jira_links",
                headers=up_headers,
                json={
                    "exact_sig": entry["exact_sig"],
                    "ticket_key": entry.get("ticket_key", ""),
                    "ticket_url": entry.get("ticket_url", ""),
                    "jira_title": entry.get("jira_title", ""),
                    "created_by": entry.get("created_by", "QA"),
                    "created_by_id": prof.get("id"),
                },
                timeout=8,
            )
        except Exception:
            pass

    def delete_jira_stamp_cloud(self, exact_sig: str) -> None:
        if not exact_sig or not self.check_tables_ready():
            return
        token, base, headers = self._get_token_and_base()
        if not token or not base:
            return
        try:
            requests.delete(
                f"{base}/rest/v1/ssq_team_jira_links?exact_sig=eq.{exact_sig}",
                headers=headers,
                timeout=8,
            )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # 2. Team Execution Feed & Analytics
    # ------------------------------------------------------------------
    def record_team_run(
        self,
        urls: List[str],
        device: str,
        mode: str,
        summary: Dict[str, int],
        defects: List[Dict[str, Any]],
        stopped: bool = False,
        runner_name: str = "",
        runner_email: str = "",
        user_id: Optional[str] = None,
    ) -> None:
        if not self.check_tables_ready():
            return
        token, base, headers = self._get_token_and_base()
        if not token or not base:
            return

        prof = self.auth.get_active_profile() or {}
        uid = user_id or prof.get("id")
        r_name = runner_name or prof.get("name") or "QA"
        r_email = runner_email or prof.get("email") or ""

        countries_set = set()
        for u in urls:
            parts = [p for p in urlparse(u).path.split("/") if p]
            if parts:
                countries_set.add(parts[0].upper())

        compact_defects = []
        for d in (defects or [])[:60]:
            compact_defects.append({
                "severity": d.get("severity", "Low"),
                "source": d.get("source", "UI QA"),
                "device": d.get("device", ""),
                "jira_title": d.get("jira_title", ""),
                "detail_kr": str(d.get("detail_kr") or "")[:200],
                "location_url": d.get("location_url", ""),
                "page_url": d.get("page_url", ""),
                "section_title": d.get("section_title", ""),
                "jira_stamped_key": d.get("jira_stamped_key", ""),
            })

        payload = {
            "user_id": uid,
            "runner_name": r_name,
            "runner_email": r_email,
            "urls": urls[:150],
            "url_count": len(urls),
            "countries": sorted(countries_set),
            "device": device,
            "mode": mode,
            "stopped": bool(stopped),
            "summary": summary,
            "top_defects": compact_defects,
        }
        try:
            requests.post(f"{base}/rest/v1/ssq_team_runs", headers=headers, json=payload, timeout=10)
        except Exception as e:
            print(f"[Stage3RunSync] Warning: {e}")

    def get_team_dashboard_data(self) -> Dict[str, Any]:
        ready = self.check_tables_ready(force=True)
        if not ready:
            return {
                "tables_ready": False,
                "runs": [],
                "kpi": {"total_urls": 0, "total_defects": 0, "critical_high": 0, "active_members": 0, "ignore_rules": len(self.s2.list_ignore_rules()), "jira_links": len(self.s2.get_jira_links())},
                "country_stats": [],
                "member_stats": [],
                "remote_config": self.get_remote_config(),
            }

        self.sync_team_triage(force=True)
        token, base, headers = self._get_token_and_base()
        runs = []
        try:
            res = requests.get(
                f"{base}/rest/v1/ssq_team_runs?select=*&order=created_at.desc&limit=100",
                headers=headers,
                timeout=10,
            )
            if res.status_code == 200 and isinstance(res.json(), list):
                runs = res.json()
        except Exception:
            pass

        total_urls = 0
        total_defects = 0
        crit_high = 0
        members_map: Dict[str, Dict[str, Any]] = {}
        countries_map: Dict[str, Dict[str, int]] = {}

        for r in runs:
            u_cnt = int(r.get("url_count") or len(r.get("urls") or []))
            sm = r.get("summary") or {}
            d_tot = int(sm.get("total", 0))
            c_cnt = int(sm.get("critical", 0))
            h_cnt = int(sm.get("high", 0))

            total_urls += u_cnt
            total_defects += d_tot
            crit_high += (c_cnt + h_cnt)

            m_key = r.get("runner_email") or r.get("runner_name") or "Unknown"
            m_stat = members_map.setdefault(m_key, {
                "name": r.get("runner_name") or m_key,
                "email": r.get("runner_email") or "",
                "runs": 0,
                "urls": 0,
                "defects": 0,
            })
            m_stat["runs"] += 1
            m_stat["urls"] += u_cnt
            m_stat["defects"] += d_tot

            for cc in (r.get("countries") or []):
                cs = countries_map.setdefault(cc, {"country": cc, "runs": 0, "defects": 0})
                cs["runs"] += 1
                cs["defects"] += d_tot

        return {
            "tables_ready": True,
            "runs": runs,
            "kpi": {
                "total_urls": total_urls,
                "total_defects": total_defects,
                "critical_high": crit_high,
                "active_members": len(members_map),
                "ignore_rules": len(self.s2.list_ignore_rules()),
                "jira_links": len(self.s2.get_jira_links()),
            },
            "country_stats": sorted(countries_map.values(), key=lambda x: (-x["defects"], -x["runs"]))[:12],
            "member_stats": sorted(members_map.values(), key=lambda x: (-x["urls"], -x["runs"])),
            "remote_config": self.get_remote_config(),
        }

    # ------------------------------------------------------------------
    # 3. Remote Hot-Config (Team Notice, Scenarios Sync, Webhook Notification)
    # ------------------------------------------------------------------
    def get_remote_config(self) -> Dict[str, Any]:
        local_wh = self.s2._load_json(self.local_webhook_file, {"webhook_url": "", "team_notice": ""})
        if not self.check_tables_ready():
            return {
                "team_notice": local_wh.get("team_notice", ""),
                "scenarios": None,
                "webhook_url": local_wh.get("webhook_url", ""),
                "updated_by": "",
                "updated_at": "",
            }
        token, base, headers = self._get_token_and_base()
        if not token or not base:
            return {"team_notice": "", "scenarios": None, "webhook_url": "", "updated_by": "", "updated_at": ""}

        try:
            res = requests.get(
                f"{base}/rest/v1/ssq_remote_config?id=eq.1&select=*",
                headers=headers,
                timeout=8,
            )
            if res.status_code == 200 and isinstance(res.json(), list) and res.json():
                row = res.json()[0]
                return {
                    "team_notice": row.get("team_notice") or "",
                    "scenarios": row.get("scenarios"),
                    "webhook_url": row.get("webhook_url") or local_wh.get("webhook_url", ""),
                    "updated_by": row.get("updated_by") or "",
                    "updated_at": str(row.get("updated_at") or "")[:19].replace("T", " "),
                }
        except Exception:
            pass
        return {"team_notice": "", "scenarios": None, "webhook_url": local_wh.get("webhook_url", ""), "updated_by": "", "updated_at": ""}

    def update_remote_config(
        self,
        team_notice: Optional[str] = None,
        scenarios: Optional[List[Dict[str, Any]]] = None,
        webhook_url: Optional[str] = None,
    ) -> Tuple[bool, str]:
        if not self.auth.is_admin():
            return False, "관리자 권한이 필요합니다."

        prof = self.auth.get_active_profile() or {}
        who = prof.get("name") or prof.get("email") or "Admin"

        # Always persist locally too
        local_wh = self.s2._load_json(self.local_webhook_file, {})
        if team_notice is not None:
            local_wh["team_notice"] = team_notice.strip()
        if webhook_url is not None:
            local_wh["webhook_url"] = webhook_url.strip()
        self.s2._save_json(self.local_webhook_file, local_wh)

        if not self.check_tables_ready():
            return True, "로컬 설정에 저장되었습니다. (팀 전체 공유를 위해 3단계 SQL 테이블을 실행해 주세요)"

        token, base, headers = self._get_token_and_base()
        patch_body: Dict[str, Any] = {"updated_by": who, "updated_at": datetime.utcnow().isoformat() + "Z"}
        if team_notice is not None:
            patch_body["team_notice"] = team_notice.strip()
        if scenarios is not None:
            patch_body["scenarios"] = scenarios
        if webhook_url is not None:
            patch_body["webhook_url"] = webhook_url.strip()

        try:
            res = requests.patch(
                f"{base}/rest/v1/ssq_remote_config?id=eq.1",
                headers=headers,
                json=patch_body,
                timeout=10,
            )
            if res.status_code >= 400:
                return False, f"원격 설정 업데이트 실패 (HTTP {res.status_code})"
            return True, "팀 공지 및 원격 설정이 모든 팀원에게 즉시 배포되었습니다!"
        except Exception as e:
            return False, f"통신 오류: {e}"

    def send_webhook_notification(
        self,
        title: str,
        urls_count: int,
        summary: Dict[str, int],
        runner_label: str = "",
        webhook_override: str = "",
    ) -> Tuple[bool, str]:
        rc = self.get_remote_config()
        wh_url = (webhook_override or rc.get("webhook_url") or "").strip()
        if not wh_url or not wh_url.startswith("http"):
            return False, "설정된 웹훅 URL이 없습니다."

        msg_text = (
            f"📢 *[Samsung QA Studio] {title}*\n"
            f"• 실행자: {runner_label or '자동 스케줄러'}\n"
            f"• 점검 대상: 총 {urls_count}개 URL\n"
            f"• 검출 결함: 총 {summary.get('total', 0)}건 "
            f"(Critical: {summary.get('critical', 0)} / High: {summary.get('high', 0)} / "
            f"Medium: {summary.get('medium', 0)} / Low: {summary.get('low', 0)})\n"
            f"• 완료 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )

        # Compatible with Slack, Microsoft Teams (text), Discord (content), and Generic Webhooks
        payload = {
            "text": msg_text,
            "content": msg_text,
        }
        try:
            res = requests.post(wh_url, json=payload, timeout=8)
            if res.status_code < 400:
                return True, "메신저 웹훅 알림이 성공적으로 발송되었습니다!"
            return False, f"웹훅 서버 응답 오류 (HTTP {res.status_code})"
        except Exception as e:
            return False, f"웹훅 발송 실패: {e}"

    # ------------------------------------------------------------------
    # 4. Unattended Background Scheduler (One-time & Daily Recurring)
    # ------------------------------------------------------------------
    def list_schedules(self) -> List[Dict[str, Any]]:
        items = self.s2._load_json(self.schedules_file, [])
        return items if isinstance(items, list) else []

    def add_schedule(
        self,
        name: str,
        time_hhmm: str,
        repeat_type: str,
        urls: List[str],
        device: str = "desktop",
        mode: str = "auto",
        concurrency: int = 2,
        created_by: str = "",
    ) -> Dict[str, Any]:
        items = self.list_schedules()
        new_item = {
            "id": uuid.uuid4().hex[:10],
            "name": (name or "예약 자동 검증").strip(),
            "time_hhmm": (time_hhmm or "02:00").strip(),
            "repeat_type": repeat_type if repeat_type in ("once", "daily") else "once",
            "urls": [u.strip() for u in urls if u.strip().startswith("http")],
            "device": device,
            "mode": mode,
            "concurrency": max(1, min(4, int(concurrency or 2))),
            "enabled": True,
            "last_run_date": "",
            "last_run_at": "",
            "created_by": created_by or "QA",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        items.insert(0, new_item)
        self.s2._save_json(self.schedules_file, items)
        return new_item

    def toggle_schedule(self, sched_id: str, enabled: bool) -> bool:
        items = self.list_schedules()
        changed = False
        for it in items:
            if it.get("id") == sched_id:
                it["enabled"] = bool(enabled)
                changed = True
        if changed:
            self.s2._save_json(self.schedules_file, items)
        return changed

    def delete_schedule(self, sched_id: str) -> bool:
        items = self.list_schedules()
        filtered = [it for it in items if it.get("id") != sched_id]
        if len(filtered) != len(items):
            self.s2._save_json(self.schedules_file, filtered)
            return True
        return False

    def start_scheduler_daemon(self, trigger_fn: Callable) -> None:
        with self._lock:
            if self._scheduler_started:
                return
            self._scheduler_started = True
            self._trigger_callback = trigger_fn

        def _loop():
            while True:
                try:
                    now = datetime.now()
                    curr_hhmm = now.strftime("%H:%M")
                    curr_date = now.strftime("%Y-%m-%d")
                    items = self.list_schedules()
                    modified = False

                    for it in items:
                        if not it.get("enabled"):
                            continue
                        if it.get("time_hhmm") != curr_hhmm:
                            continue
                        if it.get("last_run_date") == curr_date:
                            continue

                        urls = it.get("urls") or []
                        if urls and self._trigger_callback:
                            launched = self._trigger_callback(it)
                            if launched:
                                it["last_run_date"] = curr_date
                                it["last_run_at"] = now.strftime("%Y-%m-%d %H:%M:%S")
                                if it.get("repeat_type") == "once":
                                    it["enabled"] = False
                                modified = True
                                break

                    if modified:
                        self.s2._save_json(self.schedules_file, items)
                except Exception as e:
                    print(f"[Scheduler] Tick error: {e}")
                time.sleep(20)

        t = threading.Thread(target=_loop, daemon=True, name="SSQSchedulerDaemon")
        t.start()
