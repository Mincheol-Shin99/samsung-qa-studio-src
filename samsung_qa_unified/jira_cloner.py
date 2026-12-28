"""
Samsung Jira (jira.secext.samsung.net) Auto-Clone & Issue Population Engine
Supports both:
1. Manual QA Mode: Human tester provides a source Jira ticket to clone + screenshot(s) + URL/issue note
2. Automated QA Mode: Clones directly from unified_qa_report defect entries
"""

import http.cookiejar
import json
import mimetypes
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from guide_rules import infer_gbm_from_url
from jira_client import DEFAULT_JIRA_PAT, JIRA_BASE_URL, SamsungJiraClient


def extract_country_from_url(url: str) -> str:
    try:
        parts = [p for p in urllib.parse.urlparse(url).path.strip("/").split("/") if p]
        if parts:
            return parts[0].upper()
    except Exception:
        pass
    return "GLOBAL"

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


# Working Day Rules specified by User:
# Critical -> +1 working day, High -> +2 working days, Medium -> +5 working days, Low -> +10 working days
WORKING_DAYS_BY_SEVERITY = {
    "critical": 1,
    "highest": 1,
    "high": 2,
    "major": 2,
    "medium": 5,
    "minor": 5,
    "low": 10,
    "trivial": 10,
}

# Jira Priority Option Values on jira.secext.samsung.net
JIRA_PRIORITY_ID_MAP = {
    "critical": "1",  # Highest
    "highest": "1",
    "high": "2",      # High
    "major": "2",
    "medium": "3",    # Medium
    "minor": "3",
    "low": "4",       # Low
    "trivial": "4",
}

# Guide Category / Keyword -> Jira Component Name on WSC20200086
COMPONENT_KEYWORD_MAP = {
    "broken_link": "Broken link",
    "broken link": "Broken link",
    "404": "Broken link",
    "cta_landing": "CTA landing",
    "cta landing": "CTA landing",
    "cta_action": "CTA",
    "cta": "CTA",
    "price": "Price",
    "kv": "KV",
    "gnb_landing": "GNB landing",
    "gnb": "GNB",
    "footer_landing": "Footer landing",
    "footer": "Footer",
    "filter_func": "Filter",
    "filter": "Filter",
    "filter_result": "Filter result",
    "filter result": "Filter result",
    "option": "Option",
    "image": "Image",
    "text": "Text",
    "overlap": "Overlap",
    "navigation_landing": "Navigation landing",
    "navigation": "Navigation",
    "anchor": "Anchor",
    "tab": "Tab",
    "video": "Video",
    "duplicated": "Duplicated",
    "duplicate": "Duplicated",
    "carousel": "Carousel",
    "popup": "Popup",
    "breadcrumb": "Breadcrumb",
}

PAGE_TYPE_LABELS = {"PD", "PF", "PCD", "PFS", "HOME", "OFFER", "MKT", "BUY"}


def calculate_working_due_date(severity: str, base_date: Optional[datetime] = None) -> str:
    """
    Calculate Due Date by adding working days (excluding Saturday=5, Sunday=6)
    and formatting as Jira's expected 'd/MMM/yy' (e.g., '19/Oct/26').
    """
    if base_date is None:
        base_date = datetime.now()
    sev_key = (severity or "Medium").strip().lower()
    days_to_add = WORKING_DAYS_BY_SEVERITY.get(sev_key, 5)

    cur = base_date
    added = 0
    while added < days_to_add:
        cur += timedelta(days=1)
        if cur.weekday() < 5:  # Monday(0) ~ Friday(4)
            added += 1

    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    day_str = str(cur.day)  # Jira uses non-zero-padded day like '2/Oct/26' or '19/Oct/26'
    month_str = months[cur.month - 1]
    year_str = cur.strftime("%y")
    return f"{day_str}/{month_str}/{year_str}"


# Static cache for fast Region & Local resolution (eliminates 15s JQL SearchRequest timeout)
_REGION_LOCAL_CACHE: Dict[str, Tuple[Optional[str], Optional[str]]] = {}

STATIC_SITE_REGION_LOCAL_MAP: Dict[str, Tuple[str, str]] = {
    # APAC / SEAO
    "MM": ("APAC", "TSE"),
    "TH": ("APAC", "TSE"),
    "VN": ("APAC", "SAVINA"),
    "ID": ("APAC", "SEIN"),
    "MY": ("APAC", "SME"),
    "PH": ("APAC", "SEPCO"),
    "SG": ("APAC", "SEPCO"),
    "AU": ("APAC", "SEAU"),
    "NZ": ("APAC", "SENZ"),
    "JP": ("APAC", "SEJ"),
    # G.CN
    "CN": ("G.CN", "SCIC"),
    "HK": ("G.CN", "SEHK"),
    "HK_EN": ("G.CN", "SEHK"),
    "TW": ("G.CN", "SET"),
    # SWA
    "IN": ("SWA", "SIEL"),
    "BD": ("SWA", "SIEL"),
    # US
    "US": ("US", "SEA"),
    # NALA
    "CA": ("NALA", "SECA"),
    "CA_FR": ("NALA", "SECA"),
    "MX": ("NALA", "SEM"),
    "BR": ("NALA", "SEDA"),
    "AR": ("NALA", "SEASA"),
    "CL": ("NALA", "SECH"),
    "CO": ("NALA", "SAMCOL"),
    "PE": ("NALA", "SEPR"),
    "PY": ("NALA", "SEASA"),
    "UY": ("NALA", "SEASA"),
    "LATIN": ("NALA", "SELA"),
    "LATIN_EN": ("NALA", "SELA"),
    # EU
    "UK": ("EU", "SEUK"),
    "GB": ("EU", "SEUK"),
    "IE": ("EU", "SEUK"),
    "DE": ("EU", "SEG"),
    "FR": ("EU", "SEF"),
    "IT": ("EU", "SEI"),
    "ES": ("EU", "SESP"),
    "PT": ("EU", "SEPOR"),
    "NL": ("EU", "SENH"),
    "BE": ("EU", "SEB"),
    "BE_FR": ("EU", "SEB"),
    "SE": ("EU", "SENA"),
    "DK": ("EU", "SENA"),
    "NO": ("EU", "SENA"),
    "FI": ("EU", "SENA"),
    "PL": ("EU", "SEPOL"),
    "AT": ("EU", "SEAG"),
    "CH": ("EU", "SEAG"),
    "CH_FR": ("EU", "SEAG"),
    "CZ": ("EU", "SECZ"),
    "SK": ("EU", "SECZ"),
    "HU": ("EU", "SEH"),
    "RO": ("EU", "SEROM"),
    "BG": ("EU", "SEROM"),
    "GR": ("EU", "SEGR"),
    "EE": ("EU", "SEB"),
    "LT": ("EU", "SEB"),
    "LV": ("EU", "SEB"),
    "UA": ("EU", "SEUC"),
    "AL": ("EU", "SEAD"),
    "BA": ("EU", "SEAD"),
    "HR": ("EU", "SEAD"),
    "RS": ("EU", "SEAD"),
    "SI": ("EU", "SEAD"),
    "MK": ("EU", "SEAD"),
    # MENA
    "TR": ("MENA", "SETK"),
    "PS": ("MENA", "SEIL"),
    "IL": ("MENA", "SEIL"),
    "EG": ("MENA", "SEEG"),
    "AE": ("MENA", "SEF-HQ"),
    "AE_AR": ("MENA", "SEF-HQ"),
    "SA": ("MENA", "SESAR"),
    "SA_EN": ("MENA", "SESAR"),
    "IQ_AR": ("MENA", "SEIL"),
    "IQ_KU": ("MENA", "SEIL"),
    "LEVANT": ("MENA", "SEIL"),
    "LEVANT_AR": ("MENA", "SEIL"),
    "LB": ("MENA", "SEIL"),
    "N_AFRICA": ("MENA", "SEEG"),
    "IRAN": ("MENA", "SEIL"),
    "PK": ("MENA", "SEPAK"),
    # CIS
    "RU": ("CIS", "SERK"),
    "KZ": ("CIS", "SEKZ"),
    "UZ": ("CIS", "SEKZ"),
    "AZ": ("CIS", "SEKZ"),
    "GE": ("CIS", "SEKZ"),
    "MN": ("CIS", "SERK"),
    # Africa
    "ZA": ("Africa", "SSA"),
    "AFRICA_EN": ("Africa", "SSA"),
    "AFRICA_FR": ("Africa", "SSA"),
    "AFRICA_PT": ("Africa", "SSA"),
}


class SamsungJiraCloner:
    def __init__(self, pat_token: Optional[str] = None):
        self.pat_token = pat_token or os.environ.get("SAMSUNG_JIRA_PAT", DEFAULT_JIRA_PAT)
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookie_jar))
        self.base_headers = {
            "Authorization": f"Bearer {self.pat_token}",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "X-Atlassian-Token": "no-check",
            "X-Requested-With": "XMLHttpRequest",
        }
        self._cached_tester_name: Optional[str] = None
        self._reporter_email: str = "mcshin@wisewires.com"

    def _request(
        self,
        url: str,
        method: str = "GET",
        data: Optional[bytes] = None,
        extra_headers: Optional[Dict[str, str]] = None,
        timeout: int = 30,
    ) -> Tuple[int, Dict[str, str], bytes, str]:
        headers = dict(self.base_headers)
        if extra_headers:
            headers.update(extra_headers)
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                body = resp.read()
                return resp.status, dict(resp.headers), body, resp.geturl()
        except urllib.error.HTTPError as e:
            body = e.read() if e.fp else b""
            return e.code, dict(e.headers) if e.headers else {}, body, e.geturl()

    def get_tester_name(self) -> str:
        """Fetch the account owner's Display Name from Jira User Profile."""
        if self._cached_tester_name:
            return self._cached_tester_name
        status, _, body, _ = self._request(f"{JIRA_BASE_URL}/secure/ViewProfile.jspa?decorator=none")
        if status == 200:
            html_str = body.decode("utf-8", "ignore")
            m = re.search(r'id="up-user-title-name"[^>]*>\s*([^<]+?)\s*<', html_str)
            if m:
                self._cached_tester_name = m.group(1).strip()
                return self._cached_tester_name
        self._cached_tester_name = "MinCheol Shin"
        return self._cached_tester_name

    def get_issue_xml_info(self, issue_key_or_url: str) -> Dict:
        """Fetch issue metadata (numeric ID, key, summary, labels, links) via XML view."""
        m = re.search(r"([A-Z0-9]+-\d+)", issue_key_or_url.upper())
        issue_key = m.group(1) if m else issue_key_or_url.strip().upper()
        xml_url = f"{JIRA_BASE_URL}/si/jira.issueviews:issue-xml/{issue_key}/{issue_key}.xml"
        status, _, body, _ = self._request(xml_url)
        if status != 200:
            raise RuntimeError(f"Failed to fetch XML for {issue_key} (HTTP {status})")

        root = ET.fromstring(body)
        item = root.find(".//item")
        if item is None:
            raise RuntimeError(f"No <item> found in XML for {issue_key}")

        key_el = item.find("key")
        issue_id = key_el.attrib.get("id", "") if key_el is not None else ""
        labels = [lbl.text.strip() for lbl in item.findall(".//label") if lbl.text and lbl.text.strip()]
        components = [c.text.strip() for c in item.findall("component") if c.text and c.text.strip()]
        raw_summary = (item.findtext("summary") or "").strip()

        # Extract [Site][PageType] Clean Summary from source ticket summary
        brackets = re.findall(r"\[([^\]]+)\]", raw_summary)
        source_page_type = brackets[1].strip() if len(brackets) >= 2 else "PD"
        clean_summary = re.sub(r"^(?:\[[^\]]+\]\s*)+", "", raw_summary).strip()

        # Parse description sections ([Test environment], [Step to reproduce], [Expected result], [Actual result])
        desc_html = item.findtext("description") or ""
        desc_text = re.sub(r"<br\s*/?>", "\n", desc_html, flags=re.I)
        desc_text = re.sub(r"</p>|</li>|</ul>", "\n", desc_text, flags=re.I)
        desc_text = re.sub(r"<[^>]+>", "", desc_text)
        from html import unescape
        desc_text = unescape(desc_text)

        src_env = "All Device (Browser)"
        m_env = re.search(r"\[Test\s*environment\]\s*\n+([^\n\[]+)", desc_text, re.I)
        if m_env and m_env.group(1).strip():
            src_env = m_env.group(1).strip()

        src_steps = []
        m_steps = re.search(r"\[Step\s*to\s*reproduce\]\s*\n+(.*?)(?=\n*\s*\[Expected\s*result\]|\Z)", desc_text, re.I | re.S)
        if m_steps:
            src_steps = [ln.strip() for ln in m_steps.group(1).strip().splitlines() if ln.strip()]

        src_expected = ""
        m_exp = re.search(r"\[Expected\s*result\]\s*\n+(.*?)(?=\n*\s*\[Actual\s*result\]|\Z)", desc_text, re.I | re.S)
        if m_exp:
            src_expected = m_exp.group(1).strip()

        src_actual = ""
        m_act = re.search(r"\[Actual\s*result\]\s*\n+(.*?)(?=\n*\s*\[Tester\s*name\]|\Z)", desc_text, re.I | re.S)
        if m_act:
            src_actual = m_act.group(1).strip()

        # Parse issue links (to find 'Cloners' link for removal)
        links = []
        for link_type in item.findall(".//issuelinktype"):
            lt_id = link_type.attrib.get("id", "")
            lt_name = (link_type.findtext("name") or "").strip()
            for direction in ["outwardlinks", "inwardlinks"]:
                dir_el = link_type.find(direction)
                if dir_el is not None:
                    for il in dir_el.findall("issuelink"):
                        il_id = il.attrib.get("id", "")
                        linked_key_el = il.find("issuekey")
                        linked_key = linked_key_el.text.strip() if linked_key_el is not None and linked_key_el.text else ""
                        linked_id = linked_key_el.attrib.get("id", "") if linked_key_el is not None else ""
                        links.append({
                            "link_id": il_id,
                            "link_type_id": lt_id,
                            "link_type_name": lt_name,
                            "direction": direction,
                            "target_key": linked_key,
                            "target_id": linked_id,
                        })

        return {
            "key": issue_key,
            "id": issue_id,
            "summary": raw_summary,
            "clean_summary": clean_summary,
            "page_type": source_page_type,
            "priority": item.findtext("priority") or "Medium",
            "assignee": item.findtext("assignee") or "",
            "labels": labels,
            "components": components,
            "test_env": src_env,
            "steps": src_steps,
            "expected_result": src_expected,
            "actual_result": src_actual,
            "links": links,
        }

    def _clone_issue_raw(self, source_issue_id: str, new_summary: str, source_ticket_key: str = "") -> str:
        """
        Execute Jira Clone (without cloning old attachments) and return the new Issue Key.
        Handles Jira's asynchronous CloneIssueProgress.jspa background task with a reliable polling loop.
        """
        import time

        before_linked_keys = set()
        if source_ticket_key:
            try:
                pre_info = self.get_issue_xml_info(source_ticket_key)
                for lnk in pre_info.get("links", []):
                    if lnk.get("target_key"):
                        before_linked_keys.add(lnk["target_key"])
            except Exception:
                pass

        get_url = f"{JIRA_BASE_URL}/secure/CloneIssueDetails!default.jspa?id={source_issue_id}&decorator=none"
        status, _, body, _ = self._request(get_url)
        if status != 200:
            raise RuntimeError(f"Failed to load CloneIssueDetails form (HTTP {status})")

        html_str = body.decode("utf-8", "ignore")
        token_match = re.search(r'name="atl_token"[^>]*value="([^"]+)"', html_str)
        if not token_match:
            raise RuntimeError("Could not extract atl_token from CloneIssueDetails form")
        atl_token = token_match.group(1)

        # Deliberately omit 'cloneAttachments' so old screenshots are NOT copied
        form_data = urllib.parse.urlencode({
            "id": source_issue_id,
            "summary": new_summary,
            "atl_token": atl_token,
            "Create": "Create",
        }).encode("utf-8")

        post_url = f"{JIRA_BASE_URL}/secure/CloneIssueDetails.jspa"
        status, headers, resp_body, final_url = self._request(
            post_url,
            method="POST",
            data=form_data,
            extra_headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

        # Check if Jira redirected to an async task progress URL (CloneIssueProgress.jspa?taskId=XXXXX)
        task_id_match = re.search(r"taskId=(\d+)", final_url)
        task_id = task_id_match.group(1) if task_id_match else ""

        candidates = [final_url]
        for hk, hv in (headers or {}).items():
            if hv:
                candidates.append(str(hv))
                if hk.lower() == "x-aissuekey" and re.match(r"^[A-Z0-9]+-\d+$", str(hv).strip()):
                    return str(hv).strip()
        candidates.append(resp_body.decode("utf-8", "ignore"))

        # Poll for completion (up to 15 seconds) because Jira runs cloning as an async task
        for attempt in range(12):
            for candidate in candidates:
                for pat in [
                    r"/browse/([A-Z0-9]+-\d+)",
                    r'data-issue-key="([A-Z0-9]+-\d+)"',
                    r'"issueKey"\s*:\s*"([A-Z0-9]+-\d+)"',
                    r'\[([A-Z0-9]+-\d+)\]',
                ]:
                    for m in re.finditer(pat, candidate):
                        found_key = m.group(1)
                        if found_key and found_key != source_ticket_key.upper() and found_key.startswith("WSC20200086-"):
                            return found_key

            # Fallback check on source ticket's XML for newly linked Cloners ticket
            if source_ticket_key:
                try:
                    post_info = self.get_issue_xml_info(source_ticket_key)
                    for lnk in post_info.get("links", []):
                        t_key = lnk.get("target_key", "")
                        if t_key and t_key != source_ticket_key.upper() and (t_key not in before_linked_keys or "clon" in lnk.get("link_type_name", "").lower()):
                            return t_key
                except Exception:
                    pass

            time.sleep(1.2)
            if task_id:
                prog_url = f"{JIRA_BASE_URL}/issue/CloneIssueProgress.jspa?taskId={task_id}"
                st, _, b_prog, _ = self._request(prog_url)
                candidates = [b_prog.decode("utf-8", "ignore")]
            else:
                candidates = []

        raise RuntimeError(f"Clone POST completed (HTTP {status}), but background task did not finish in time.")

    def remove_clone_link(self, new_issue_key: str, source_issue_id: str) -> bool:
        """
        Delete the 'clones / is cloned by' link between the newly cloned issue and the source issue.
        """
        try:
            info = self.get_issue_xml_info(new_issue_key)
            new_id = info["id"]
            for lnk in info.get("links", []):
                if "clon" in lnk["link_type_name"].lower() or lnk["target_id"] == str(source_issue_id):
                    lt_id = lnk["link_type_id"]
                    target_id = lnk["target_id"]
                    if lnk["direction"] == "outwardlinks":
                        del_query = f"id={new_id}&linkType={lt_id}&destId={target_id}"
                    else:
                        del_query = f"id={new_id}&linkType={lt_id}&sourceId={target_id}"

                    get_del_url = f"{JIRA_BASE_URL}/secure/DeleteLink!default.jspa?{del_query}&decorator=none"
                    st, _, b, _ = self._request(get_del_url)
                    html_s = b.decode("utf-8", "ignore")
                    tok_m = re.search(r'name="atl_token"[^>]*value="([^"]+)"', html_s)
                    atl_token = tok_m.group(1) if tok_m else ""

                    post_params = {
                        "id": new_id,
                        "linkType": lt_id,
                        "confirm": "true",
                        "atl_token": atl_token,
                    }
                    if lnk["direction"] == "outwardlinks":
                        post_params["destId"] = target_id
                    else:
                        post_params["sourceId"] = target_id

                    self._request(
                        f"{JIRA_BASE_URL}/secure/DeleteLink.jspa",
                        method="POST",
                        data=urllib.parse.urlencode(post_params).encode("utf-8"),
                        extra_headers={"Content-Type": "application/x-www-form-urlencoded"},
                    )
                    return True
        except Exception as e:
            print(f"[경고] 클론 링크 삭제 중 예외 발생 (무시 가능): {e}")
        return False

    def upload_attachments(self, issue_id: str, file_paths: List[str]) -> List[str]:
        """
        Upload one or more screenshot files to the issue and return the attached filenames.
        Normalizes non-ASCII/special-character filenames (e.g. Korean or parentheses) to
        clean ASCII names (issue_capture_1.png, etc.) so Jira Wiki '!name|thumbnail!' never breaks.
        """
        valid_paths = [p for p in (file_paths or []) if p and os.path.exists(p)]
        if not valid_paths:
            return []

        # 1. Fetch AttachFile!default.jspa to get formToken and atl_token
        form_url = f"{JIRA_BASE_URL}/secure/AttachFile!default.jspa?id={issue_id}&decorator=none"
        st, _, body, _ = self._request(form_url)
        html_s = body.decode("utf-8", "ignore")
        ft_m = re.search(r'name="formToken"[^>]*value="([^"]+)"', html_s)
        at_m = re.search(r'name="atl_token"[^>]*value="([^"]+)"', html_s)
        form_token = ft_m.group(1) if ft_m else ""
        atl_token = at_m.group(1) if at_m else ""

        uploaded_names = []
        temp_ids = []

        for idx, path in enumerate(valid_paths, 1):
            orig_fname = os.path.basename(path)
            ext = os.path.splitext(orig_fname)[1].lower() or ".png"
            # Ensure filename is pure ASCII without spaces/parentheses so Jira Wiki !name|thumbnail! renders 100% reliably
            if re.match(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9]+$", orig_fname):
                fname = orig_fname
            else:
                fname = f"issue_capture_{idx}{ext}"

            fsize = os.path.getsize(path)
            mime_type = mimetypes.guess_type(path)[0] or "image/png"
            with open(path, "rb") as f:
                raw_bytes = f.read()

            # Upload via AttachTemporaryFile
            q = urllib.parse.urlencode({
                "filename": fname,
                "size": str(fsize),
                "atl_token": atl_token,
                "formToken": form_token,
                "issueId": issue_id,
            })
            temp_url = f"{JIRA_BASE_URL}/rest/internal/2/AttachTemporaryFile?{q}"
            t_st, _, t_body, _ = self._request(
                temp_url,
                method="POST",
                data=raw_bytes,
                extra_headers={"Content-Type": mime_type},
            )
            if t_st in (200, 201):
                try:
                    t_json = json.loads(t_body.decode("utf-8", "ignore"))
                    tid = str(t_json.get("id", ""))
                    if tid:
                        temp_ids.append(tid)
                        uploaded_names.append(t_json.get("name", fname))
                        continue
                except Exception:
                    pass

            # Fallback: classic multipart POST to AttachFile.jspa
            boundary = f"----WebKitFormBoundary{uuid.uuid4().hex[:16]}"
            parts = []
            for k, v in [("id", issue_id), ("formToken", form_token), ("atl_token", atl_token), ("Attach", "Attach")]:
                parts.append(
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8")
                )
            parts.append(
                (
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"tempFilename\"; filename=\"{fname}\"\r\n"
                    f"Content-Type: {mime_type}\r\n\r\n"
                ).encode("utf-8")
                + raw_bytes
                + f"\r\n--{boundary}--\r\n".encode("utf-8")
            )
            mp_data = b"".join(parts)
            m_st, _, _, _ = self._request(
                f"{JIRA_BASE_URL}/secure/AttachFile.jspa",
                method="POST",
                data=mp_data,
                extra_headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            )
            if m_st in (200, 302):
                uploaded_names.append(fname)

        if temp_ids:
            params = [
                ("id", issue_id),
                ("formToken", form_token),
                ("atl_token", atl_token),
                ("Attach", "Attach"),
            ]
            for tid in temp_ids:
                params.append(("filetoconvert", tid))
            self._request(
                f"{JIRA_BASE_URL}/secure/AttachFile.jspa",
                method="POST",
                data=urllib.parse.urlencode(params).encode("utf-8"),
                extra_headers={"Content-Type": "application/x-www-form-urlencoded"},
            )

        return uploaded_names

    def _lookup_region_local_for_site(self, site_code: str) -> Tuple[Optional[str], Optional[str]]:
        """
        Look up standard Region (customfield_14801) and Local (customfield_14802) names.
        First checks STATIC_SITE_REGION_LOCAL_MAP (instant 0.0001s).
        Next checks in-memory cache.
        Lastly falls back to Jira XML JQL search with a strict 3s timeout.
        """
        if not site_code:
            return None, None

        key = site_code.strip().upper()
        # 1. Fast static lookup
        if key in STATIC_SITE_REGION_LOCAL_MAP:
            return STATIC_SITE_REGION_LOCAL_MAP[key]
        base_key = key.split("_")[0] if "_" in key else key
        if base_key in STATIC_SITE_REGION_LOCAL_MAP:
            return STATIC_SITE_REGION_LOCAL_MAP[base_key]

        # 2. In-memory cache
        if key in _REGION_LOCAL_CACHE:
            return _REGION_LOCAL_CACHE[key]

        # 3. Quick Jira search fallback (max 3s timeout)
        try:
            q = urllib.parse.quote(f'project = WSC20200086 AND cf[13611] = "{key}" ORDER BY created DESC')
            url = f"{JIRA_BASE_URL}/sr/jira.issueviews:searchrequest-xml/temp/SearchRequest.xml?jqlQuery={q}&tempMax=3"
            st, _, b, _ = self._request(url, timeout=3)
            if st == 200:
                root = ET.fromstring(b)
                for item in root.findall(".//item"):
                    region_val = None
                    local_val = None
                    for cf in item.findall(".//customfield"):
                        cf_id = cf.attrib.get("id", "")
                        vals = [v.text.strip() for v in cf.findall(".//customfieldvalue") if v.text and v.text.strip()]
                        if cf_id == "customfield_14801" and vals:
                            region_val = vals[0]
                        elif cf_id == "customfield_14802" and vals:
                            local_val = vals[0]
                    if region_val or local_val:
                        _REGION_LOCAL_CACHE[key] = (region_val, local_val)
                        return region_val, local_val
        except Exception:
            pass

        _REGION_LOCAL_CACHE[key] = (None, None)
        return None, None

    def update_cloned_issue_fields(
        self,
        issue_id: str,
        summary: str,
        description_wiki: str,
        site_code: str,
        severity: str,
        component_hint: str,
        page_type: str,
        existing_labels: List[str],
    ) -> Dict[str, str]:
        """
        Fetch AjaxIssueEditAction!default.jspa for the new issue, extract all current required values
        and dynamic option IDs (Site, Region, Local, Component, Priority, Due Date), and submit the update.
        """
        edit_get_url = f"{JIRA_BASE_URL}/secure/AjaxIssueEditAction!default.jspa?issueId={issue_id}&decorator=none"
        st, _, body, _ = self._request(edit_get_url)
        if st != 200:
            raise RuntimeError(f"Failed to fetch AjaxIssueEditAction for issueId={issue_id} (HTTP {st})")

        data = json.loads(body.decode("utf-8", "ignore"))
        atl_token = data.get("atl_token", "")
        fields_map = {f["id"]: f.get("editHtml", "") for f in data.get("fields", [])}

        # 1. Resolve Site Code Option ID (customfield_13611)
        site_html = fields_map.get("customfield_13611", "")
        site_options = {
            label.strip().upper(): opt_id
            for opt_id, label in re.findall(r'<option[^>]*value="(-?\d+)"[^>]*>\s*([^<\n]+?)\s*</option>', site_html)
        }
        cur_site_m = re.search(r'<option[^>]*selected="selected"[^>]*value="(-?\d+)"', site_html) or re.search(
            r'<option[^>]*value="(-?\d+)"[^>]*selected', site_html
        )
        target_site_upper = (site_code or "").strip().upper()
        site_opt_id = site_options.get(target_site_upper)
        if not site_opt_id and "_" in target_site_upper:
            # Fallback to base country if locale variant doesn't exist in Jira dropdown
            site_opt_id = site_options.get(target_site_upper.split("_")[0])
        if not site_opt_id and cur_site_m:
            site_opt_id = cur_site_m.group(1)

        # 1b. Resolve Region (customfield_14801) and Local (customfield_14802) matching Site
        region_html = fields_map.get("customfield_14801", "")
        region_options = {
            label.strip().upper(): opt_id
            for opt_id, label in re.findall(r'<option[^>]*value="(-?\d+)"[^>]*>\s*([^<\n]+?)\s*</option>', region_html)
        }
        local_html = fields_map.get("customfield_14802", "")
        local_options = {
            label.strip().upper(): opt_id
            for opt_id, label in re.findall(r'<option[^>]*value="(-?\d+)"[^>]*>\s*([^<\n]+?)\s*</option>', local_html)
        }
        region_name, local_name = self._lookup_region_local_for_site(target_site_upper)
        region_opt_id = region_options.get(region_name.upper()) if region_name else None
        local_opt_id = local_options.get(local_name.upper()) if local_name else None

        # 2. Resolve Component Option ID (components)
        comp_html = fields_map.get("components", "")
        comp_options = {
            label.strip().lower(): opt_id
            for opt_id, label in re.findall(r'<option[^>]*value="(-?\d+)"[^>]*>\s*([^<\n]+?)\s*</option>', comp_html)
        }
        cur_comp_m = re.search(r'<option[^>]*selected="selected"[^>]*value="(-?\d+)"', comp_html) or re.search(
            r'<option[^>]*value="(-?\d+)"[^>]*selected', comp_html
        )
        hint_lower = (component_hint or "").strip().lower()
        mapped_comp_name = COMPONENT_KEYWORD_MAP.get(hint_lower, component_hint).strip().lower()
        comp_opt_id = comp_options.get(mapped_comp_name)
        if not comp_opt_id:
            for k_kw, v_name in COMPONENT_KEYWORD_MAP.items():
                if k_kw in hint_lower and v_name.lower() in comp_options:
                    comp_opt_id = comp_options[v_name.lower()]
                    break
        if not comp_opt_id and cur_comp_m:
            comp_opt_id = cur_comp_m.group(1)

        # 3. Resolve Priority ID & Working Day Due Date
        priority_id = JIRA_PRIORITY_ID_MAP.get((severity or "Medium").strip().lower(), "3")
        due_date_str = calculate_working_due_date(severity)

        # 4. Update Labels (preserve existing org labels, swap page type label if applicable)
        updated_labels = []
        pt_upper = (page_type or "").strip().upper()
        for lbl in existing_labels:
            if lbl.upper() in PAGE_TYPE_LABELS and pt_upper:
                continue
            updated_labels.append(lbl)
        if pt_upper and pt_upper not in [l.upper() for l in updated_labels]:
            updated_labels.append(pt_upper)

        # 5. Update fields cleanly via singleFieldEdit on AjaxIssueAction.jspa
        single_updates = [
            ("summary", [("summary", summary)]),
            ("description", [("description", description_wiki)]),
            ("priority", [("priority", priority_id)]),
            ("duedate", [("duedate", due_date_str)]),
        ]
        if site_opt_id:
            single_updates.append(("customfield_13611", [("customfield_13611", site_opt_id)]))
        if region_opt_id:
            single_updates.append(("customfield_14801", [("customfield_14801", region_opt_id)]))
        if local_opt_id:
            single_updates.append(("customfield_14802", [("customfield_14802", local_opt_id)]))
        if comp_opt_id:
            single_updates.append(("components", [("components", comp_opt_id)]))
        if updated_labels:
            single_updates.append(("labels", [("labels", l) for l in updated_labels]))

        for field_id, kv_list in single_updates:
            payload = [
                ("issueId", issue_id),
                ("atl_token", atl_token),
                ("singleFieldEdit", "true"),
                ("fieldsToForcePresent", field_id),
            ] + kv_list
            self._request(
                f"{JIRA_BASE_URL}/secure/AjaxIssueAction.jspa?decorator=none",
                method="POST",
                data=urllib.parse.urlencode(payload).encode("utf-8"),
                extra_headers={"Content-Type": "application/x-www-form-urlencoded"},
            )

        # 6. Resolve and Update Assignee (지라 어싸인.xlsx 기반 매칭 및 리포터 Fallback)
        from assignee_resolver import resolve_assignee, apply_assignee_to_jira_issue
        reporter_name = self.get_tester_name()
        reporter_email = getattr(self, "_reporter_email", "mcshin@wisewires.com")
        resolved_assignee = resolve_assignee(
            site_code=target_site_upper,
            page_type=page_type,
            reporter_name=reporter_name,
            reporter_email=reporter_email,
        )
        assign_ok, final_assigned_email, assign_err = apply_assignee_to_jira_issue(
            cloner=self,
            issue_id=issue_id,
            atl_token=atl_token,
            target_email=resolved_assignee.email,
            reporter_email=reporter_email,
        )

        return {
            "site_option_id": site_opt_id or "kept_original",
            "region": region_name or "kept_original",
            "local": local_name or "kept_original",
            "component_option_id": comp_opt_id or "kept_original",
            "priority_id": priority_id,
            "due_date": due_date_str,
            "labels": updated_labels,
            "assignee": final_assigned_email,
            "assignee_name": resolved_assignee.name,
            "assignee_rule": resolved_assignee.matched_rule,
            "is_reporter_fallback": (final_assigned_email == reporter_email and resolved_assignee.email != reporter_email),
        }

    @staticmethod
    def normalize_inherited_steps(source_steps: List[str], target_url: str, fallback_comp: str) -> List[str]:
        """
        Cleanly replace single or multi-line URLs from the source ticket's [Step to reproduce]
        with a single '1. Go to {target_url}' step followed by the remaining action steps.
        """
        if not source_steps:
            return [f"1. Go to {target_url}", f"2. Verify {fallback_comp}"]

        action_lines = []
        for raw_ln in source_steps:
            ln = raw_ln.strip()
            if not ln:
                continue
            # Strip leading numbering like "1. " or "2) "
            no_num = re.sub(r"^\d+[\.\)]\s*", "", ln).strip()
            if not no_num:
                continue
            # Skip lines that are just "Go to" or "Go to <url>" or standalone URLs
            if re.match(r"^go\s+to\s*:?\s*(https?://\S+)?$", no_num, flags=re.I):
                continue
            if re.match(r"^https?://\S+$", no_num, flags=re.I):
                continue
            # If an action step contains an inline URL, swap it with target_url
            if target_url and re.search(r"https?://\S+", no_num):
                no_num = re.sub(r"https?://\S+", target_url, no_num)
            action_lines.append(no_num)

        if not action_lines:
            action_lines = [f"Verify {fallback_comp}"]

        final_steps = [f"1. Go to {target_url}"]
        for idx, act in enumerate(action_lines, 2):
            final_steps.append(f"{idx}. {act}")
        return final_steps

    def build_wiki_description(
        self,
        target_url: str,
        steps: List[str],
        expected_result: str,
        actual_result: str,
        uploaded_filenames: List[str],
        test_env: str = "All Device (Browser)",
        tester_name: Optional[str] = None,
    ) -> str:
        """Format the Jira description using the exact WSC QA standard wiki markup."""
        tester = tester_name or self.get_tester_name()
        steps_lines = []
        for idx, s in enumerate(steps, 1):
            s_clean = re.sub(r"^\d+[\.\)]\s*", "", s.strip())
            steps_lines.append(f"{idx}. {s_clean}")
        if not steps_lines:
            steps_lines = [f"1. Go to {target_url}", "2. Verify the issue area"]

        # Remove any old wiki image tags (!...|thumbnail! or !...png!) from actual_result
        clean_actual = re.sub(r"![^\n!]+!", "", actual_result or "").strip()
        clean_expected = re.sub(r"![^\n!]+!", "", expected_result or "").strip()

        img_markup = ""
        if uploaded_filenames:
            thumbs = "\n".join(f"!{fname}|thumbnail!" for fname in uploaded_filenames)
            img_markup = f"\n{thumbs}"

        return (
            f"*{{color:#de350b}}[Test environment]{{color}}*\n"
            f"{test_env}\n\n"
            f"*{{color:#de350b}}[Step to reproduce]{{color}}*\n"
            + "\n".join(steps_lines)
            + "\n\n"
            f"*{{color:#de350b}}[Expected result]{{color}}*\n"
            f"{clean_expected}\n\n"
            f"*{{color:#de350b}}[Actual result]{{color}}*\n"
            f"{clean_actual}{img_markup}\n\n"
            f"*{{color:#de350b}}[Tester name]{{color}}*\n"
            f"{tester}"
        )

    def create_cloned_ticket(
        self,
        source_ticket_key: str,
        target_url: str,
        issue_summary_en: Optional[str] = None,
        steps: Optional[List[str]] = None,
        expected_result: Optional[str] = None,
        actual_result: Optional[str] = None,
        severity: Optional[str] = None,
        component_hint: Optional[str] = None,
        page_type: Optional[str] = None,
        site_code: Optional[str] = None,
        screenshot_paths: Optional[List[str]] = None,
        test_env: Optional[str] = None,
    ) -> Dict:
        """
        Full end-to-end automated clone pipeline:
        1. Fetch source ticket metadata (and inherit any omitted defect fields directly from source ticket!)
        2. Clone source ticket (excluding old attachments)
        3. Delete 'clones' link to keep source ticket clean
        4. Upload new screenshots (if any)
        5. Update Summary, Description (with thumbnail markup + Tester name),
           Site code (+ Region/Local), Component, Priority, Labels, and Working-Day Due Date.
        """
        source_info = self.get_issue_xml_info(source_ticket_key)
        source_id = source_info["id"]

        resolved_site = (site_code or extract_country_from_url(target_url) or "GLOBAL").upper()
        resolved_pt = (page_type or source_info.get("page_type") or "PD").upper()
        resolved_sev = (severity or source_info.get("priority") or "Medium").strip()
        src_comps = source_info.get("components") or []
        resolved_comp = (component_hint or (src_comps[0] if src_comps else "CTA landing")).strip()
        resolved_env = (test_env or source_info.get("test_env") or "All Device (Browser)").strip()

        raw_title = (issue_summary_en or source_info.get("clean_summary") or f"{resolved_comp} issue").strip()
        clean_title = re.sub(r"^CLONE\s*-\s*", "", raw_title, flags=re.I)
        if not clean_title.startswith("["):
            final_summary = f"[{resolved_site}][{resolved_pt}] {clean_title}"
        else:
            final_summary = re.sub(r"^\[[^\]]+\]", f"[{resolved_site}]", clean_title, count=1)

        # Resolve steps (if omitted, inherit from source ticket and cleanly replace multi-line URLs with target_url)
        if steps:
            resolved_steps = steps
        else:
            resolved_steps = self.normalize_inherited_steps(
                source_info.get("steps", []),
                target_url,
                resolved_comp,
            )

        resolved_expected = (
            expected_result
            or source_info.get("expected_result")
            or f"The {resolved_comp} should be displayed and work properly."
        ).strip()
        resolved_actual = (
            actual_result
            or source_info.get("actual_result")
            or source_info.get("clean_summary")
            or clean_title
        ).strip()

        print(f"[1/4] 원본 티켓({source_info['key']}, ID={source_id}) 기반 클론 생성 중...")
        new_key = self._clone_issue_raw(source_id, final_summary, source_ticket_key=source_info["key"])
        new_info = self.get_issue_xml_info(new_key)
        new_id = new_info["id"]
        print(f"  -> 새 티켓 생성 완료: {new_key} (ID={new_id})")

        print(f"[2/4] 원본 티켓과의 클론 연결 링크(clones) 자동 제거 중...")
        link_removed = self.remove_clone_link(new_key, source_id)
        print(f"  -> 클론 링크 제거 결과: {'성공' if link_removed else '링크 없음/생략'}")

        uploaded_files = []
        if screenshot_paths:
            print(f"[3/4] 이슈 스크린샷 ({len(screenshot_paths)}개) 업로드 중...")
            uploaded_files = self.upload_attachments(new_id, screenshot_paths)
            print(f"  -> 업로드 완료 파일: {uploaded_files}")
        else:
            print("[3/4] 첨부할 스크린샷 없음 (건너뜀)")

        tester_name = self.get_tester_name()
        desc_wiki = self.build_wiki_description(
            target_url=target_url,
            steps=resolved_steps,
            expected_result=resolved_expected,
            actual_result=resolved_actual,
            uploaded_filenames=uploaded_files,
            test_env=resolved_env,
            tester_name=tester_name,
        )

        print(f"[4/4] 새 티켓 필드(Site={resolved_site}, Severity={resolved_sev}, Working-Day Due Date, 본문, 담당자) 업데이트 중...")
        updated_meta = self.update_cloned_issue_fields(
            issue_id=new_id,
            summary=final_summary,
            description_wiki=desc_wiki,
            site_code=resolved_site,
            severity=resolved_sev,
            component_hint=resolved_comp,
            page_type=resolved_pt,
            existing_labels=source_info.get("labels", []),
        )
        fb_note = " (리포터 동일 Fallback)" if updated_meta.get("is_reporter_fallback") else ""
        print(f"  -> 담당자(Assignee): {updated_meta.get('assignee')} ({updated_meta.get('assignee_name')}){fb_note} [규칙: {updated_meta.get('assignee_rule')}]")

        ticket_url = f"{JIRA_BASE_URL}/browse/{new_key}"
        print(f"\n✅ Jira 자동 클론 완료! -> {ticket_url}")
        return {
            "new_key": new_key,
            "new_id": new_id,
            "url": ticket_url,
            "summary": final_summary,
            "site_code": resolved_site,
            "severity": resolved_sev,
            "due_date": updated_meta["due_date"],
            "tester_name": tester_name,
            "assignee": updated_meta.get("assignee"),
            "assignee_name": updated_meta.get("assignee_name"),
            "assignee_rule": updated_meta.get("assignee_rule"),
            "is_reporter_fallback": updated_meta.get("is_reporter_fallback", False),
            "uploaded_files": uploaded_files,
            "clone_link_removed": link_removed,
        }

