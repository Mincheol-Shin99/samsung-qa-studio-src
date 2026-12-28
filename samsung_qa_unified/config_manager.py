"""
User Configuration & Credentials Manager (config_manager.py)
Stores per-user settings (Jira PAT token, Tester Display Name)
so different team members can run tickets under their own credentials.
"""

import json
import os
from typing import Dict

DEFAULT_PAT = "MTYyMjIxMDQ0MjIyOpViBLf/b2I55OikzTO73b3wol69"
DEFAULT_TESTER_NAME = "MinCheol Shin"
DEFAULT_JIRA_URL = "https://jira.secext.samsung.net"

CONFIG_FILE = os.path.abspath(os.path.join(os.path.dirname(__file__), "user_config.json"))


def load_config() -> Dict[str, str]:
    """Load configuration from user_config.json or return defaults."""
    cfg = {
        "tester_name": DEFAULT_TESTER_NAME,
        "pat_token": DEFAULT_PAT,
        "jira_url": DEFAULT_JIRA_URL,
    }
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
                if isinstance(saved, dict):
                    cfg.update({k: v for k, v in saved.items() if v})
        except Exception:
            pass
    return cfg


def save_config(tester_name: str, pat_token: str, jira_url: str = DEFAULT_JIRA_URL) -> Dict[str, str]:
    """Save configuration to user_config.json."""
    cfg = {
        "tester_name": tester_name.strip() or DEFAULT_TESTER_NAME,
        "pat_token": pat_token.strip() or DEFAULT_PAT,
        "jira_url": jira_url.strip() or DEFAULT_JIRA_URL,
    }
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[경고] 설정 저장 실패: {e}")
    return cfg
