"""
Assignee Resolver (assignee_resolver.py)
Resolves the correct assignee (Name & Corporate Email) based on:
1. "지라 어싸인.xlsx" (Sheet: 'Test Info')
2. Site Code (e.g. HK, PS, DE, UK, US, etc.)
3. Page Type (e.g. PD, OFFER, PROMOTION, HOME, PF, EXPLORE)

Fallback Rule:
If the assignee cannot be found or if Jira rejects the assignee email,
automatically fall back to the Reporter (e.g. mcshin@wisewires.com / MinCheol Shin).
"""

import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

EXCEL_PATH = r"C:\Users\admin\OneDrive\바탕 화면\지라 어싸인.xlsx"
DEFAULT_REPORTER_NAME = "MinCheol Shin"
DEFAULT_REPORTER_EMAIL = "mcshin@wisewires.com"


@dataclass
class ResolvedAssignee:
    name: str
    email: str
    display: str
    region: str
    matched_rule: str
    is_reporter_fallback: bool


# Pre-compiled static mapping from '지라 어싸인.xlsx' (Sheet 'Test Info')
# Ensures instant sub-millisecond lookup and 100% availability even if Excel is locked or offline.
# Formatted as: (Region, Subsidiary/Country tokens, PageType condition or 'ALL', Primary Name, Primary Email)
STATIC_RULES = [
    # US
    ("US", ["US"], "ALL", "Bruno Rosa", "bruno.r@samsung.com"),
    # CIS
    ("CIS", ["RU"], "ALL", "Angelina Tokareva", "a.tokareva@samsung.com"),
    ("CIS", ["AZ"], "ALL", "Ukubassov Nariman", "u.nariman@samsung.com"),
    ("CIS", ["KZ", "UZ"], "ALL", "Elana Tso", "tso.elana@samsung.com"),
    ("CIS", ["MN"], "ALL", "Evgeniya Pyak", "pyak.e@samsung.com"),
    ("CIS", ["GE", "CIS"], "ALL", "Alina Olegovna Koltunova", "a.koltunova@samsung.com"),
    # EU - Specific PD / Pages
    ("EU", ["UK", "IE", "GB"], "PD", "Mateusz Grygorowicz", "m.grygorowic@samsung.com"),
    ("EU", ["DE"], "PD", "Anna Jakóbowska", "a.jakobowska@samsung.com"),
    ("EU", ["FR"], "PD", "Szymon Wyrębski", "s.wyrebski@samsung.com"),
    ("EU", ["BE", "BE_FR", "NL"], "PD", "Wiktor Safarzyński", "w.safarzynsk@samsung.com"),
    ("EU", ["IT"], "PD", "Joanna Kęsik", "j.kesik@samsung.com"),
    ("EU", ["ES", "PT"], "PD", "Dominika Elomari", "d.elomari@samsung.com"),
    ("EU", ["SE", "DK", "NO", "FI"], "PD", "Katarzyna Lelonkiewicz", "katarzyna.l@samsung.com"),
    ("EU", ["CZ", "SK"], "PD", "Julia Olender", "j.olender@samsung.com"),
    ("EU", ["AT"], "PD", "Agnieszka Tyborowska", "a.tyborowska@samsung.com"),
    ("EU", ["EE", "LT", "LV"], "PD", "Kinga Rosciszewska", "k.rosciszews@samsung.com"),
    ("EU", ["PL"], "PD", "Sebastian Gruszka", "s.gruszka@samsung.com"),
    ("EU", ["RO", "BG"], "PD", "Karolina Golab", "k.golab@samsung.com"),
    ("EU", ["HU"], "PD", "Mari-Ann Loosaar", "m.loosar@samsung.com"),
    ("EU", ["AL", "BA", "HR", "RS", "SI", "MK"], "PD", "Piotr Gołębiowski", "piotr.g@samsung.com"),
    ("EU", ["GR"], "PD", "Bartlomiej Księżarczyk", "b.ksiezarczy@samsung.com"),
    ("EU", ["CH", "CH_FR"], "PD", "Jakub Wodnicki", "j.wodnicki@cheil.com"),
    ("EU", ["UA"], "PD", "Viktoriia Lavryc", "v.lavryk@samsung.com"),
    # EU - General / Offer / Non-PD fallback
    ("EU", ["UK", "IE", "FR", "PL", "GR", "DE", "CH", "CH_FR", "AT", "NL", "BE", "BE_FR", "HU", "CZ", "SK", "ES", "PT", "IT", "DK", "FI", "NO", "SE", "LT", "LV", "EE", "RO", "BG", "HR", "RS", "SI", "AL", "MK", "BA", "UA"], "ALL", "Katarzyna Lelonkiewicz", "katarzyna.l@samsung.com"),
    # NALA
    ("NALA", ["BR", "AR", "LATIN", "LATIN_EN", "PY", "UY"], "ALL", "Aline Almeida", "a.almeida@samsung.com"),
    ("NALA", ["CA", "CA_FR", "MX"], "ALL", "Débora Vasconcellos", "debora.v@samsung.com"),
    ("NALA", ["CO", "CL", "PE"], "ALL", "Thaissa Freire", "thaissa.f@samsung.com"),
    ("NALA", ["NALA"], "ALL", "Rodrigo Campos", "rodrigo.cv@samsung.com"),
    # APAC(SEAO)
    ("APAC", ["JP"], "ALL", "Taylor Choi", "taylor.c@samsung.com"),
    ("APAC", ["AU", "NZ", "SG", "MY", "PH", "TH", "VN", "ID", "APAC", "SEAO"], "OFFER", "Jarrett Thia", "jarrett.t@samsung.com"),
    ("APAC", ["AU", "NZ", "SG", "MY", "PH", "TH", "VN", "ID", "APAC", "SEAO"], "ALL", "Duan Qiong", "qiong.duan@cheilpengtai.com"),
    # SWA
    ("SWA", ["IN", "BD"], "ALL", "Yogita Khurd", "yogita.khurd@samsung.com"),
    # MENA
    ("MENA", ["TR"], "HOME_PF_PD", "Alvin Zhang", "alvin.zhang@cheilpengtai.com"),
    ("MENA", ["PS", "IL"], "ALL", "Alvin Zhang", "alvin.zhang@cheilpengtai.com"),
    ("MENA", ["EG", "IRAN"], "ALL", "Krishna Murthy", "krishna.mj@samsung.com"),
    ("MENA", ["AE", "AE_AR"], "HOME_PF_PD", "Melissa Hu", "melissa.hu@cheilpengtai.com"),
    ("MENA", ["AE", "AE_AR", "EG", "IL", "IQ_AR", "IQ_KU", "LEVANT", "LEVANT_AR", "N_AFRICA", "PK", "SA", "SA_EN", "TR"], "OFFER", "Nithin", "nithin.u@samsung.com"),
    ("MENA", ["IQ_AR", "IQ_KU"], "ALL", "Magdalena Wlodarska", "m.wlodarska@cheil.com"),
    ("MENA", ["LEVANT", "LEVANT_AR"], "ALL", "Patrycja Urbaniak", "p.urbaniak@cheil.com"),
    ("MENA", ["LB"], "ALL", "Alicja Szukszto", "a.szukszto@cheil.com"),
    ("MENA", ["N_AFRICA"], "ALL", "Krishna Murthy", "krishna.mj@samsung.com"),
    ("MENA", ["SA", "SA_EN", "MENA"], "ALL", "Suman Vaid", "suman.v@samsung.com"),
    # Africa
    ("Africa", ["AFRICA_EN", "AFRICA_FR", "AFRICA_PT", "ZA", "AFRICA"], "ALL", "Yogita Khurd", "yogita.khurd@samsung.com"),
    # G.CN
    ("G.CN", ["CN"], "ALL", "Jiahui Li", "jiahui3.li@cheilpengtai.com"),
    ("G.CN", ["HK", "HK_EN"], "ALL", "Derek Ho", "derek.ho@cheilpengtai.com"),
    ("G.CN", ["TW"], "ALL", "Calvin Tang", "calvin.t@samsung.com"),
]


def _clean_site_code(site_code: str) -> str:
    """Normalize site code string (e.g. 'hk_en/' -> 'HK_EN')."""
    if not site_code:
        return ""
    s = site_code.strip().strip("/").upper()
    return s


def resolve_assignee(
    site_code: str,
    page_type: Optional[str] = "PD",
    reporter_name: str = DEFAULT_REPORTER_NAME,
    reporter_email: str = DEFAULT_REPORTER_EMAIL,
) -> ResolvedAssignee:
    """
    Find the assigned tester/engineer for the given site code and page type.
    Falls back to reporter_name and reporter_email if no match is found.
    """
    clean_site = _clean_site_code(site_code)
    pt_upper = (page_type or "PD").strip().upper()
    is_offer = any(w in pt_upper for w in ("OFFER", "PROMO", "LOCAL"))
    is_pd_like = not is_offer  # PD, PF, PCD, HOME, EXPLORE, etc.

    # 1. Try matching site code against static rules
    # Check candidates: exact site (e.g. HK_EN), then base country (e.g. HK)
    candidates = [clean_site]
    if "_" in clean_site:
        candidates.append(clean_site.split("_")[0])

    for cand in candidates:
        if not cand:
            continue

        # Priority A: Check page-type specific matches (e.g. OFFER vs PD/HOME_PF_PD)
        for region, tokens, cond, name, email in STATIC_RULES:
            if cand in tokens:
                if is_offer and cond == "OFFER":
                    return ResolvedAssignee(
                        name=name,
                        email=email,
                        display=f"{name} ({email})",
                        region=region,
                        matched_rule=f"{region} - {cand} [Offer]",
                        is_reporter_fallback=False,
                    )
                elif is_pd_like and cond in ("PD", "HOME_PF_PD"):
                    return ResolvedAssignee(
                        name=name,
                        email=email,
                        display=f"{name} ({email})",
                        region=region,
                        matched_rule=f"{region} - {cand} [{cond}]",
                        is_reporter_fallback=False,
                    )

        # Priority B: Check general / ALL matches
        for region, tokens, cond, name, email in STATIC_RULES:
            if cand in tokens and cond == "ALL":
                return ResolvedAssignee(
                    name=name,
                    email=email,
                    display=f"{name} ({email})",
                    region=region,
                    matched_rule=f"{region} - {cand} [General]",
                    is_reporter_fallback=False,
                )

    # 2. Fallback to Reporter
    return ResolvedAssignee(
        name=reporter_name or DEFAULT_REPORTER_NAME,
        email=reporter_email or DEFAULT_REPORTER_EMAIL,
        display=f"{reporter_name} ({reporter_email}) [Reporter Fallback]",
        region="Reporter",
        matched_rule=f"Fallback to Reporter for unknown site '{site_code}'",
        is_reporter_fallback=True,
    )


def apply_assignee_to_jira_issue(
    cloner: Any,
    issue_id: str,
    atl_token: str,
    target_email: str,
    reporter_email: str = DEFAULT_REPORTER_EMAIL,
) -> Tuple[bool, str, Optional[str]]:
    """
    Submits assignee field update to Jira via AjaxIssueAction.jspa singleFieldEdit.
    If target_email fails or user doesn't exist, automatically falls back to reporter_email.
    Returns: (success: bool, final_email: str, error_msg: Optional[str])
    """
    import json
    import urllib.parse
    from jira_client import JIRA_BASE_URL

    emails_to_try = [target_email]
    if reporter_email and reporter_email != target_email:
        emails_to_try.append(reporter_email)

    last_error = None
    for attempt_idx, email in enumerate(emails_to_try):
        if not email:
            continue
        payload = [
            ("issueId", issue_id),
            ("atl_token", atl_token),
            ("singleFieldEdit", "true"),
            ("fieldsToForcePresent", "assignee"),
            ("assignee", email),
        ]
        try:
            st, _, body, _ = cloner._request(
                f"{JIRA_BASE_URL}/secure/AjaxIssueAction.jspa?decorator=none",
                method="POST",
                data=urllib.parse.urlencode(payload).encode("utf-8"),
                extra_headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            resp_data = json.loads(body.decode("utf-8", "ignore"))
            errs = resp_data.get("errorCollection", {}).get("errors", {})
            err_msgs = resp_data.get("errorCollection", {}).get("errorMessages", [])

            if st == 200 and not errs and not err_msgs:
                # Successfully assigned!
                return True, email, None

            err_detail = errs.get("assignee") or (err_msgs[0] if err_msgs else f"HTTP {st}")
            last_error = f"{email}: {err_detail}"
            print(f"[AssigneeResolver] Assignee '{email}' rejected: {err_detail}. Trying fallback...")
        except Exception as e:
            last_error = f"{email}: {e}"
            print(f"[AssigneeResolver] Assignee '{email}' request exception: {e}")

    return False, reporter_email, last_error
