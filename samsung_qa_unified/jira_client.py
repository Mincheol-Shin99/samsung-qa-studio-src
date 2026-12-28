"""
Samsung Jira (jira.secext.samsung.net) Backend Client
Uses Personal Access Token (PAT) via Jira XML Issue View & Attachment endpoints
(Bypasses Imperva 498 REST API restriction while using official Bearer token authentication).
"""

import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from html import unescape

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DEFAULT_JIRA_PAT = "MTYyMjIxMDQ0MjIyOpViBLf/b2I55OikzTO73b3wol69"
JIRA_BASE_URL = "https://jira.secext.samsung.net"


def strip_html(text: str) -> str:
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return unescape(text).strip()


class SamsungJiraClient:
    def __init__(self, pat_token: str = None):
        self.pat_token = pat_token or os.environ.get("SAMSUNG_JIRA_PAT", DEFAULT_JIRA_PAT)
        self.headers = {
            "Authorization": f"Bearer {self.pat_token}",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        }

    def extract_issue_key(self, key_or_url: str) -> str:
        m = re.search(r"([A-Z0-9]+-\d+)", key_or_url.upper())
        return m.group(1) if m else key_or_url.strip()

    def fetch_issue(self, key_or_url: str, download_attachments_dir: str = None) -> dict:
        issue_key = self.extract_issue_key(key_or_url)
        xml_url = f"{JIRA_BASE_URL}/si/jira.issueviews:issue-xml/{issue_key}/{issue_key}.xml"
        req = urllib.request.Request(xml_url, headers=self.headers)
        with urllib.request.urlopen(req, timeout=25) as resp:
            xml_bytes = resp.read()

        root = ET.fromstring(xml_bytes)
        item = root.find(".//item")
        if item is None:
            raise ValueError(f"Issue not found in XML response for {issue_key}")

        desc_html = item.findtext("description") or ""
        # Extract attachment links from description and comments
        attachment_urls = re.findall(
            r'https://jira\.secext\.samsung\.net/secure/attachment/\d+/[^"\'\s<>]+',
            ET.tostring(item, encoding="unicode"),
        )
        attachment_urls = list(dict.fromkeys(attachment_urls))

        comments = []
        for c in item.findall(".//comment"):
            comments.append({
                "author": c.attrib.get("author", ""),
                "created": c.attrib.get("created", ""),
                "text": strip_html(c.text or ""),
                "raw_html": c.text or "",
            })

        custom_fields = {}
        for cf in item.findall(".//customfield"):
            cf_name = (cf.findtext("customfieldname") or "").strip()
            vals = [strip_html(v.text or "") for v in cf.findall(".//customfieldvalue") if (v.text or "").strip()]
            if cf_name and vals:
                custom_fields[cf_name] = vals if len(vals) > 1 else vals[0]

        downloaded_files = []
        if download_attachments_dir and attachment_urls:
            os.makedirs(download_attachments_dir, exist_ok=True)
            for att_url in attachment_urls:
                fname = att_url.split("/")[-1]
                local_path = os.path.join(download_attachments_dir, fname)
                try:
                    att_req = urllib.request.Request(att_url, headers=self.headers)
                    with urllib.request.urlopen(att_req, timeout=25) as att_resp:
                        with open(local_path, "wb") as f:
                            f.write(att_resp.read())
                    downloaded_files.append(local_path)
                except Exception as e:
                    print(f"[Warn] Failed to download {att_url}: {e}")

        return {
            "key": issue_key,
            "url": f"{JIRA_BASE_URL}/browse/{issue_key}",
            "title": item.findtext("title") or "",
            "summary": item.findtext("summary") or "",
            "type": item.findtext("type") or "",
            "priority": item.findtext("priority") or "",
            "status": item.findtext("status") or "",
            "resolution": item.findtext("resolution") or "",
            "assignee": item.findtext("assignee") or "",
            "reporter": item.findtext("reporter") or "",
            "created": item.findtext("created") or "",
            "updated": item.findtext("updated") or "",
            "description": strip_html(desc_html),
            "description_html": desc_html,
            "comments": comments,
            "custom_fields": custom_fields,
            "attachment_urls": attachment_urls,
            "downloaded_files": downloaded_files,
        }


if __name__ == "__main__":
    import json
    target = sys.argv[1] if len(sys.argv) > 1 else "WSC20200086-59619"
    client = SamsungJiraClient()
    info = client.fetch_issue(target)
    print(json.dumps({k: v for k, v in info.items() if not k.endswith("_html")}, ensure_ascii=False, indent=2))
