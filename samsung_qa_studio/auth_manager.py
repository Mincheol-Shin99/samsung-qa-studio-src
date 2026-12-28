"""
Samsung QA Studio - Supabase Cloud Authentication, RBAC & Windows DPAPI Vault Manager
"""
import os
import json
import time
import base64
import threading
from pathlib import Path
from typing import Optional, Dict, Any, Tuple
import requests


# ---------------------------------------------------------------------------
# Windows DPAPI Encryption Helper (OS User-bound Hardware/Login Vault)
# ---------------------------------------------------------------------------
if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ("cbData", wintypes.DWORD),
            ("pbData", ctypes.POINTER(ctypes.c_char)),
        ]

    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32
    CRYPTPROTECT_UI_FORBIDDEN = 0x01

    def _dpapi_encrypt(raw_bytes: bytes) -> bytes:
        buf = ctypes.create_string_buffer(raw_bytes, len(raw_bytes))
        blob_in = _DATA_BLOB(len(raw_bytes), buf)
        blob_out = _DATA_BLOB()
        if not _crypt32.CryptProtectData(
            ctypes.byref(blob_in),
            "SSQStudioVault",
            None,
            None,
            None,
            CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(blob_out),
        ):
            raise RuntimeError("Windows DPAPI 암호화에 실패했습니다.")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            _kernel32.LocalFree(blob_out.pbData)

    def _dpapi_decrypt(enc_bytes: bytes) -> bytes:
        buf = ctypes.create_string_buffer(enc_bytes, len(enc_bytes))
        blob_in = _DATA_BLOB(len(enc_bytes), buf)
        blob_out = _DATA_BLOB()
        if not _crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            None,
            None,
            None,
            CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(blob_out),
        ):
            raise RuntimeError("Windows DPAPI 복호화에 실패했습니다.")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            _kernel32.LocalFree(blob_out.pbData)
else:
    def _dpapi_encrypt(raw_bytes: bytes) -> bytes:
        return base64.b64encode(raw_bytes)

    def _dpapi_decrypt(enc_bytes: bytes) -> bytes:
        return base64.b64decode(enc_bytes)


class AuthManager:
    """
    Manages:
    1. Supabase Cloud Auth (Email Sign-up, Login, Token Refresh, Password Recovery)
    2. Role-Based Access Control (super_admin, admin, member) & Manual Admin Approval (pending/active/blocked/rejected)
    3. Local Windows DPAPI Encrypted Vault (Remember-Me session token & per-user personal Jira PAT)
    """

    def __init__(self, studio_dir: Path, data_dir: Optional[Path] = None):
        self.studio_dir = Path(studio_dir)
        self.data_dir = Path(data_dir) if data_dir else Path(os.environ.get("SSQ_DATA_DIR", str(self.studio_dir)))
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.bundle_config_path = self.studio_dir / "supabase_config.json"
        self.user_config_path = self.data_dir / "supabase_config.json"
        self.schema_sql_path = self.studio_dir / "supabase_schema.sql"
        self.vault_path = self.data_dir / "auth_vault.dat"

        self._lock = threading.RLock()
        self._session: Optional[Dict[str, Any]] = None
        self._profile: Optional[Dict[str, Any]] = None
        self._last_profile_check: float = 0.0
        self._restored_once: bool = False

    # ------------------------------------------------------------------
    # Configuration & Schema SQL
    # ------------------------------------------------------------------
    def get_schema_sql(self) -> str:
        if self.schema_sql_path.exists():
            try:
                return self.schema_sql_path.read_text(encoding="utf-8")
            except Exception:
                pass
        return ""

    @staticmethod
    def _normalize_base_url(raw_url: str) -> str:
        from urllib.parse import urlparse
        u = (raw_url or "").strip()
        if not u:
            return ""
        parsed = urlparse(u)
        if parsed.scheme and parsed.netloc:
            return f"{parsed.scheme}://{parsed.netloc}"
        return u.rstrip("/")

    def get_config(self) -> Dict[str, str]:
        env_url = self._normalize_base_url(os.environ.get("SSQ_SUPABASE_URL", ""))
        env_key = os.environ.get("SSQ_SUPABASE_ANON_KEY", "").strip()
        if env_url and env_key:
            return {"supabase_url": env_url, "supabase_anon_key": env_key}

        for p in (self.user_config_path, self.bundle_config_path):
            if p.exists():
                try:
                    cfg = json.loads(p.read_text(encoding="utf-8"))
                    u = self._normalize_base_url(str(cfg.get("supabase_url") or ""))
                    k = str(cfg.get("supabase_anon_key") or "").strip()
                    if u and k:
                        return {"supabase_url": u, "supabase_anon_key": k}
                except Exception:
                    continue
        return {"supabase_url": "", "supabase_anon_key": ""}

    def is_configured(self) -> bool:
        cfg = self.get_config()
        return bool(cfg["supabase_url"] and cfg["supabase_anon_key"])

    @staticmethod
    def _build_api_headers(api_key: str, access_token: Optional[str] = None) -> Dict[str, str]:
        """
        Matches official @supabase/supabase-js v2 header convention:
        Always sends both 'apikey' and 'Authorization: Bearer <token_or_key>' so Supabase API Gateway
        mints the anon role JWT for PostgREST when using 'sb_publishable_...' keys, and uses the user's
        JWT access_token once signed in.
        """
        bearer = access_token if access_token else api_key
        return {
            "apikey": api_key,
            "Authorization": f"Bearer {bearer}",
            "Content-Type": "application/json",
        }

    def test_connection(self, supabase_url: str, supabase_anon_key: str) -> Tuple[bool, bool, str]:
        """
        Returns (connected_ok, schema_ready, message)
        """
        url = self._normalize_base_url(supabase_url)
        key = (supabase_anon_key or "").strip()
        if not url.startswith("https://") or ".supabase." not in url:
            return False, False, "올바른 Supabase Project URL 형식이 아닙니다. (예: https://xxxx.supabase.co)"
        if key.startswith("sb_secret_"):
            return False, False, "보안 경고: Secret 키가 아닌 위쪽의 Publishable (또는 anon public) 키를 입력해 주세요."
        if len(key) < 15:
            return False, False, "올바른 Supabase Anon / Publishable Key를 입력해 주세요."

        headers_bearer = self._build_api_headers(key)
        headers_key_only = {"apikey": key, "Content-Type": "application/json"}

        try:
            auth_res = requests.get(f"{url}/auth/v1/settings", headers=headers_bearer, timeout=10)
            if auth_res.status_code in (401, 403):
                auth_res = requests.get(f"{url}/auth/v1/settings", headers=headers_key_only, timeout=10)
            if auth_res.status_code in (401, 403):
                return False, False, "API 키(Publishable / Anon Key)가 유효하지 않습니다. 복사한 키를 다시 확인해 주세요."
            if auth_res.status_code >= 400:
                return False, False, f"Supabase 인증 서버 응답 오류 (HTTP {auth_res.status_code})"

            # Check if ssq_profiles table exists via PostgREST
            rest_res = requests.get(
                f"{url}/rest/v1/ssq_profiles?select=id&limit=1",
                headers=headers_bearer,
                timeout=10,
            )
            if rest_res.status_code != 200:
                rest_res2 = requests.get(
                    f"{url}/rest/v1/ssq_profiles?select=id&limit=1",
                    headers=headers_key_only,
                    timeout=10,
                )
                if rest_res2.status_code == 200:
                    rest_res = rest_res2

            if rest_res.status_code == 200:
                return True, True, "Supabase 서버 및 사용자 테이블(ssq_profiles) 연결이 완벽하게 확인되었습니다!"

            body_txt = rest_res.text or ""
            body_low = body_txt.lower()
            print(f"[SupabaseTest] /rest/v1/ssq_profiles status={rest_res.status_code}, body={body_txt[:300]}")

            # PGRST205 / 42P01 specifically indicate the table has not been created yet
            is_table_missing = (
                "pgrst205" in body_low
                or "42p01" in body_low
                or "could not find the table" in body_low
                or "does not exist" in body_low
            )
            if is_table_missing:
                return (
                    True,
                    False,
                    "Supabase 프로젝트 연결은 성공했으나, 아직 SQL 테이블이 감지되지 않았습니다. "
                    "SQL Editor에서 전체 쿼리가 선택된 상태로 [Run] 되었는지 확인해 주세요.",
                )

            # 42501 (permission denied for anon) or other RLS responses confirm the table exists!
            return True, True, "Supabase 서버 및 보안 정책(RLS) 연결이 확인되었습니다!"
        except requests.RequestException as e:
            return False, False, f"네트워크 연결 실패: {e}"

    def save_config(self, supabase_url: str, supabase_anon_key: str) -> Tuple[bool, str]:
        norm_url = self._normalize_base_url(supabase_url)
        ok, schema_ready, msg = self.test_connection(norm_url, supabase_anon_key)
        if not ok:
            return False, msg
        if not schema_ready:
            return False, msg

        payload = {
            "supabase_url": norm_url,
            "supabase_anon_key": supabase_anon_key.strip(),
        }
        txt = json.dumps(payload, ensure_ascii=False, indent=2)

        # Save to user data dir
        self.user_config_path.write_text(txt, encoding="utf-8")
        # Also save to studio source dir if writable so future exe builds automatically bundle it!
        try:
            self.bundle_config_path.write_text(txt, encoding="utf-8")
        except Exception:
            pass

        with self._lock:
            self._session = None
            self._profile = None
            self._last_profile_check = 0.0

        return True, msg

    # ------------------------------------------------------------------
    # Local DPAPI Encrypted Vault
    # ------------------------------------------------------------------
    def _read_vault(self) -> Dict[str, Any]:
        if not self.vault_path.exists():
            return {"session": None, "jira_pats": {}}
        try:
            enc = self.vault_path.read_bytes()
            dec = _dpapi_decrypt(enc)
            data = json.loads(dec.decode("utf-8"))
            if isinstance(data, dict):
                data.setdefault("session", None)
                data.setdefault("jira_pats", {})
                return data
        except Exception:
            pass
        return {"session": None, "jira_pats": {}}

    def _write_vault(self, data: Dict[str, Any]) -> None:
        try:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            enc = _dpapi_encrypt(raw)
            self.vault_path.write_bytes(enc)
        except Exception as e:
            print(f"[AuthVault] Warning: failed to persist vault: {e}")

    def _persist_session_to_vault(self, session_obj: Optional[Dict[str, Any]]) -> None:
        vault = self._read_vault()
        vault["session"] = session_obj
        self._write_vault(vault)

    def save_my_jira_pat(self, pat: str) -> Tuple[bool, str]:
        prof = self.get_active_profile()
        if not prof:
            return False, "로그인이 필요합니다."
        uid = prof["id"]
        vault = self._read_vault()
        pats = vault.setdefault("jira_pats", {})
        clean_pat = (pat or "").strip()
        if clean_pat:
            pats[uid] = clean_pat
        else:
            pats.pop(uid, None)
        self._write_vault(vault)
        return True, "내 전용 Jira 토큰이 Windows 보안 금고에 암호화 저장되었습니다."

    def get_my_jira_pat(self) -> str:
        prof = self.get_active_profile()
        if not prof:
            return ""
        vault = self._read_vault()
        return str((vault.get("jira_pats") or {}).get(prof["id"]) or "")

    # ------------------------------------------------------------------
    # Internal Supabase HTTP Helpers
    # ------------------------------------------------------------------
    def _headers(self, access_token: Optional[str] = None) -> Dict[str, str]:
        cfg = self.get_config()
        return self._build_api_headers(cfg["supabase_anon_key"], access_token)

    @staticmethod
    def _extract_error(res: requests.Response, default_msg: str = "요청 처리 중 오류가 발생했습니다.") -> str:
        try:
            j = res.json()
            err = (
                j.get("msg")
                or j.get("error_description")
                or j.get("message")
                or j.get("error")
                or default_msg
            )
            err_s = str(err)
            low = err_s.lower()
            if "invalid login credentials" in low:
                return "이메일 또는 비밀번호가 올바르지 않습니다."
            if "email not confirmed" in low:
                return (
                    "이메일 인증이 완료되지 않았습니다. 받은편지함의 인증 링크를 클릭하시거나, "
                    "관리자가 Supabase Authentication > Providers > Email 에서 'Confirm email' 옵션을 끄면 이메일 인증 없이 즉시 가입됩니다."
                )
            if "user already registered" in low or "already been registered" in low:
                return "이미 가입 신청되었거나 등록된 이메일 주소입니다. 로그인 탭을 이용해 주세요."
            if "password should be at least" in low:
                return "비밀번호는 최소 6자 이상이어야 합니다."
            if "rate limit" in low or "over_email_send_rate_limit" in low:
                return "단시간에 너무 많은 요청이 발생했습니다. 잠시 후 다시 시도해 주세요."
            return err_s
        except Exception:
            return f"{default_msg} (HTTP {res.status_code})"

    def _fetch_profile(self, access_token: str, user_id: str, touch_login: bool = False) -> Optional[Dict[str, Any]]:
        cfg = self.get_config()
        base = cfg["supabase_url"]
        headers = self._headers(access_token)

        if touch_login:
            try:
                rpc_res = requests.post(
                    f"{base}/rest/v1/rpc/ssq_touch_login",
                    headers=headers,
                    json={},
                    timeout=10,
                )
                if rpc_res.status_code == 200:
                    prof = rpc_res.json()
                    if isinstance(prof, dict) and prof.get("id"):
                        return prof
            except Exception:
                pass

        try:
            res = requests.get(
                f"{base}/rest/v1/ssq_profiles?id=eq.{user_id}&select=*",
                headers=headers,
                timeout=10,
            )
            if res.status_code == 200:
                rows = res.json()
                if isinstance(rows, list) and rows:
                    return rows[0]
        except Exception:
            pass
        return None

    def _refresh_access_token(self, refresh_token: str) -> Optional[Dict[str, Any]]:
        cfg = self.get_config()
        base = cfg["supabase_url"]
        if not base or not refresh_token:
            return None
        try:
            res = requests.post(
                f"{base}/auth/v1/token?grant_type=refresh_token",
                headers=self._headers(),
                json={"refresh_token": refresh_token},
                timeout=10,
            )
            if res.status_code == 200:
                data = res.json()
                if data.get("access_token") and data.get("user"):
                    expires_at = int(data.get("expires_at") or (time.time() + int(data.get("expires_in", 3600))))
                    return {
                        "access_token": data["access_token"],
                        "refresh_token": data.get("refresh_token") or refresh_token,
                        "expires_at": expires_at,
                        "user_id": data["user"]["id"],
                        "email": data["user"].get("email", ""),
                    }
        except Exception:
            pass
        return None

    # ------------------------------------------------------------------
    # Sign Up / Sign In / Sign Out / Session Check
    # ------------------------------------------------------------------
    def sign_up(
        self,
        email: str,
        password: str,
        name: str,
        department: str = "",
        invite_code: str = "",
    ) -> Dict[str, Any]:
        if not self.is_configured():
            return {"status": "error", "message": "Supabase 클라우드 연결 설정이 먼저 필요합니다."}

        email_c = (email or "").strip().lower()
        name_c = (name or "").strip()
        dept_c = (department or "").strip()
        code_c = (invite_code or "").strip()

        if not email_c or "@" not in email_c or "." not in email_c.split("@")[-1]:
            return {"status": "error", "message": "올바른 이메일 주소를 입력해 주세요."}
        if len(password or "") < 6:
            return {"status": "error", "message": "비밀번호는 6자 이상으로 입력해 주세요."}
        if not name_c:
            return {"status": "error", "message": "이름(실명)을 입력해 주세요."}

        cfg = self.get_config()
        base = cfg["supabase_url"]

        try:
            res = requests.post(
                f"{base}/auth/v1/signup",
                headers=self._headers(),
                json={
                    "email": email_c,
                    "password": password,
                    "data": {
                        "name": name_c,
                        "department": dept_c,
                        "invite_code": code_c,
                    },
                },
                timeout=12,
            )
            if res.status_code >= 400:
                return {"status": "error", "message": self._extract_error(res, "회원가입 신청 실패")}

            data = res.json()
            user_obj = data.get("user") if isinstance(data.get("user"), dict) else data
            identities = user_obj.get("identities") if isinstance(user_obj, dict) else None
            if isinstance(identities, list) and len(identities) == 0:
                return {"status": "error", "message": "이미 등록된 이메일 주소입니다. 로그인 화면을 이용해 주세요."}

            access_token = data.get("access_token")
            refresh_token = data.get("refresh_token")
            uid = (user_obj or {}).get("id")

            # Case A: Email confirmation is OFF -> session token returned immediately
            if access_token and uid:
                prof = self._fetch_profile(access_token, uid, touch_login=True)
                expires_at = int(data.get("expires_at") or (time.time() + int(data.get("expires_in", 3600))))
                sess = {
                    "access_token": access_token,
                    "refresh_token": refresh_token,
                    "expires_at": expires_at,
                    "user_id": uid,
                    "email": email_c,
                    "remember_me": True,
                }
                with self._lock:
                    self._session = sess
                    self._profile = prof
                    self._last_profile_check = time.time()
                self._persist_session_to_vault(sess)

                if prof and prof.get("status") == "active":
                    role_msg = (
                        "최초 가입자이므로 [최고 관리자(Super Admin)] 권한이 자동 부여되었습니다!"
                        if prof.get("role") == "super_admin"
                        else "가입 및 자동 승인이 완료되었습니다!"
                    )
                    return {"status": "active", "message": role_msg, "profile": prof}

                return {
                    "status": "pending",
                    "message": "가입 신청이 완료되었습니다! 관리자가 승인하면 즉시 이용하실 수 있습니다.",
                    "profile": prof,
                }

            # Case B: Email confirmation is ON in Supabase settings
            return {
                "status": "email_confirm_required",
                "message": (
                    f"[{email_c}] 메일함으로 본인 확인 링크가 발송되었습니다. "
                    "메일에서 인증 링크를 누른 뒤 로그인하시면 관리자 승인 대기 명단에 등록됩니다."
                ),
            }
        except requests.RequestException as e:
            return {"status": "error", "message": f"서버 통신 오류: {e}"}

    def sign_in(self, email: str, password: str, remember_me: bool = True) -> Dict[str, Any]:
        if not self.is_configured():
            return {"status": "error", "message": "Supabase 클라우드 연결 설정이 먼저 필요합니다."}

        email_c = (email or "").strip().lower()
        if not email_c or not password:
            return {"status": "error", "message": "이메일과 비밀번호를 모두 입력해 주세요."}

        cfg = self.get_config()
        base = cfg["supabase_url"]

        try:
            res = requests.post(
                f"{base}/auth/v1/token?grant_type=password",
                headers=self._headers(),
                json={"email": email_c, "password": password},
                timeout=12,
            )
            if res.status_code >= 400:
                return {"status": "error", "message": self._extract_error(res, "로그인에 실패했습니다.")}

            data = res.json()
            access_token = data.get("access_token")
            refresh_token = data.get("refresh_token")
            user_obj = data.get("user") or {}
            uid = user_obj.get("id")
            if not access_token or not uid:
                return {"status": "error", "message": "인증 토큰을 발급받지 못했습니다."}

            prof = self._fetch_profile(access_token, uid, touch_login=True)
            if not prof:
                return {
                    "status": "error",
                    "message": "사용자 프로필 정보를 찾을 수 없습니다. Supabase에 SQL 스키마가 적용되었는지 확인해 주세요.",
                }

            expires_at = int(data.get("expires_at") or (time.time() + int(data.get("expires_in", 3600))))
            sess = {
                "access_token": access_token,
                "refresh_token": refresh_token,
                "expires_at": expires_at,
                "user_id": uid,
                "email": email_c,
                "remember_me": bool(remember_me),
            }

            with self._lock:
                self._session = sess
                self._profile = prof
                self._last_profile_check = time.time()

            if remember_me:
                self._persist_session_to_vault(sess)
            else:
                self._persist_session_to_vault(None)

            st = prof.get("status", "pending")
            if st == "active":
                return {"status": "active", "message": "로그인 성공", "profile": prof}
            elif st == "pending":
                return {
                    "status": "pending",
                    "message": "현재 관리자 승인 대기 중인 계정입니다. 승인 완료 후 이용해 주세요.",
                    "profile": prof,
                }
            elif st == "rejected":
                return {
                    "status": "rejected",
                    "message": "가입 신청이 반려된 계정입니다. 관리자에게 문의해 주세요.",
                    "profile": prof,
                }
            else:
                return {
                    "status": "blocked",
                    "message": "접근이 차단(잠금)된 계정입니다. 관리자에게 문의해 주세요.",
                    "profile": prof,
                }
        except requests.RequestException as e:
            return {"status": "error", "message": f"인증 서버 연결 오류: {e}"}

    def sign_out(self) -> None:
        with self._lock:
            sess = self._session
            self._session = None
            self._profile = None
            self._last_profile_check = 0.0

        self._persist_session_to_vault(None)

        if sess and sess.get("access_token") and self.is_configured():
            cfg = self.get_config()
            try:
                requests.post(
                    f"{cfg['supabase_url']}/auth/v1/logout",
                    headers=self._headers(sess["access_token"]),
                    timeout=5,
                )
            except Exception:
                pass

    def get_auth_state(self, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Returns current authentication state:
        - configured: bool
        - authenticated: bool (True ONLY when logged in AND profile.status == 'active')
        - account_status: 'unauthenticated' | 'pending' | 'blocked' | 'rejected' | 'active'
        - profile: dict or None
        - has_jira_pat: bool
        """
        if not self.is_configured():
            return {
                "configured": False,
                "authenticated": False,
                "account_status": "unconfigured",
                "profile": None,
                "has_jira_pat": False,
            }

        with self._lock:
            # 1. Restore from DPAPI vault once on app startup
            if self._session is None and not self._restored_once:
                self._restored_once = True
                vault = self._read_vault()
                saved_sess = vault.get("session")
                if isinstance(saved_sess, dict) and saved_sess.get("refresh_token"):
                    refreshed = self._refresh_access_token(saved_sess["refresh_token"])
                    if refreshed:
                        refreshed["remember_me"] = True
                        self._session = refreshed
                        self._persist_session_to_vault(refreshed)
                        self._profile = self._fetch_profile(
                            refreshed["access_token"], refreshed["user_id"], touch_login=True
                        )
                        self._last_profile_check = time.time()
                    else:
                        self._persist_session_to_vault(None)

            if not self._session:
                return {
                    "configured": True,
                    "authenticated": False,
                    "account_status": "unauthenticated",
                    "profile": None,
                    "has_jira_pat": False,
                }

            now = time.time()
            # 2. Refresh JWT if expiring within 90 seconds
            if now >= float(self._session.get("expires_at", 0)) - 90:
                refreshed = self._refresh_access_token(self._session.get("refresh_token", ""))
                if refreshed:
                    refreshed["remember_me"] = bool(self._session.get("remember_me", True))
                    self._session = refreshed
                    if refreshed["remember_me"]:
                        self._persist_session_to_vault(refreshed)
                else:
                    self._session = None
                    self._profile = None
                    self._persist_session_to_vault(None)
                    return {
                        "configured": True,
                        "authenticated": False,
                        "account_status": "unauthenticated",
                        "profile": None,
                        "has_jira_pat": False,
                    }

            # 3. Periodically re-verify profile status from Supabase (every 15s or on force_refresh)
            #    so remote account lock/approval takes effect immediately!
            if force_refresh or self._profile is None or (now - self._last_profile_check >= 15.0):
                fresh_prof = self._fetch_profile(
                    self._session["access_token"], self._session["user_id"], touch_login=False
                )
                if fresh_prof:
                    self._profile = fresh_prof
                    self._last_profile_check = now

            if not self._profile:
                return {
                    "configured": True,
                    "authenticated": False,
                    "account_status": "unauthenticated",
                    "profile": None,
                    "has_jira_pat": False,
                }

            st = self._profile.get("status", "pending")
            is_active = st == "active"
            vault = self._read_vault()
            has_pat = bool((vault.get("jira_pats") or {}).get(self._profile["id"]))

            return {
                "configured": True,
                "authenticated": is_active,
                "account_status": st,
                "profile": self._profile,
                "has_jira_pat": has_pat,
            }

    def get_active_profile(self) -> Optional[Dict[str, Any]]:
        st = self.get_auth_state()
        if st.get("authenticated") and st.get("profile"):
            return st["profile"]
        return None

    def is_admin(self) -> bool:
        prof = self.get_active_profile()
        return bool(prof and prof.get("role") in ("super_admin", "admin"))

    # ------------------------------------------------------------------
    # Self-Service Profile & Password Operations
    # ------------------------------------------------------------------
    def update_my_profile(self, name: str, department: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        with self._lock:
            if not self._session or not self.get_active_profile():
                return False, "로그인이 필요합니다.", None
            token = self._session["access_token"]

        cfg = self.get_config()
        try:
            res = requests.post(
                f"{cfg['supabase_url']}/rest/v1/rpc/ssq_update_my_profile",
                headers=self._headers(token),
                json={"p_name": (name or "").strip(), "p_department": (department or "").strip()},
                timeout=10,
            )
            if res.status_code >= 400:
                return False, self._extract_error(res, "프로필 업데이트 실패"), None
            updated = res.json()
            with self._lock:
                if isinstance(updated, dict) and updated.get("id"):
                    self._profile = updated
            return True, "내 프로필 정보가 저장되었습니다.", self._profile
        except requests.RequestException as e:
            return False, f"서버 통신 오류: {e}", None

    def change_my_password(self, new_password: str) -> Tuple[bool, str]:
        if len(new_password or "") < 6:
            return False, "새 비밀번호는 6자 이상이어야 합니다."
        with self._lock:
            if not self._session or not self.get_active_profile():
                return False, "로그인이 필요합니다."
            token = self._session["access_token"]

        cfg = self.get_config()
        try:
            res = requests.put(
                f"{cfg['supabase_url']}/auth/v1/user",
                headers=self._headers(token),
                json={"password": new_password},
                timeout=10,
            )
            if res.status_code >= 400:
                return False, self._extract_error(res, "비밀번호 변경 실패")
            return True, "비밀번호가 성공적으로 변경되었습니다."
        except requests.RequestException as e:
            return False, f"서버 통신 오류: {e}"

    def send_password_reset_email(self, email: str) -> Tuple[bool, str]:
        if not self.is_configured():
            return False, "Supabase 클라우드 설정이 필요합니다."
        email_c = (email or "").strip().lower()
        if not email_c or "@" not in email_c:
            return False, "올바른 이메일 주소를 입력해 주세요."

        cfg = self.get_config()
        try:
            res = requests.post(
                f"{cfg['supabase_url']}/auth/v1/recover",
                headers=self._headers(),
                json={"email": email_c},
                timeout=10,
            )
            if res.status_code >= 400:
                return False, self._extract_error(res, "비밀번호 재설정 메일 발송 실패")
            return True, f"[{email_c}] 주소로 비밀번호 재설정 안내 메일이 발송되었습니다."
        except requests.RequestException as e:
            return False, f"서버 통신 오류: {e}"

    # ------------------------------------------------------------------
    # Admin Center Operations (Approve / Reject / Block / Role / Settings)
    # ------------------------------------------------------------------
    def admin_list_users(self) -> Tuple[bool, str, list]:
        with self._lock:
            if not self._session or not self.is_admin():
                return False, "관리자 권한이 없습니다.", []
            token = self._session["access_token"]

        cfg = self.get_config()
        try:
            res = requests.get(
                f"{cfg['supabase_url']}/rest/v1/ssq_profiles?select=*&order=created_at.desc",
                headers=self._headers(token),
                timeout=10,
            )
            if res.status_code >= 400:
                return False, self._extract_error(res, "사용자 목록 조회 실패"), []
            rows = res.json()
            return True, "ok", rows if isinstance(rows, list) else []
        except requests.RequestException as e:
            return False, f"서버 통신 오류: {e}", []

    def admin_set_user_status(self, target_id: str, new_status: str) -> Tuple[bool, str]:
        with self._lock:
            if not self._session or not self.is_admin():
                return False, "관리자 권한이 없습니다."
            token = self._session["access_token"]

        cfg = self.get_config()
        try:
            res = requests.post(
                f"{cfg['supabase_url']}/rest/v1/rpc/ssq_admin_set_status",
                headers=self._headers(token),
                json={"p_target_id": target_id, "p_status": new_status},
                timeout=10,
            )
            if res.status_code >= 400:
                return False, self._extract_error(res, "상태 변경 실패")
            return True, "사용자 계정 상태가 즉시 반영되었습니다."
        except requests.RequestException as e:
            return False, f"서버 통신 오류: {e}"

    def admin_set_user_role(self, target_id: str, new_role: str) -> Tuple[bool, str]:
        with self._lock:
            prof = self.get_active_profile()
            if not self._session or not prof or prof.get("role") != "super_admin":
                return False, "최고 관리자(Super Admin)만 권한 등급을 변경할 수 있습니다."
            token = self._session["access_token"]

        cfg = self.get_config()
        try:
            res = requests.post(
                f"{cfg['supabase_url']}/rest/v1/rpc/ssq_admin_set_role",
                headers=self._headers(token),
                json={"p_target_id": target_id, "p_role": new_role},
                timeout=10,
            )
            if res.status_code >= 400:
                return False, self._extract_error(res, "권한 등급 변경 실패")
            return True, "사용자 권한 등급이 변경되었습니다."
        except requests.RequestException as e:
            return False, f"서버 통신 오류: {e}"

    def admin_get_settings(self) -> Tuple[bool, Dict[str, Any]]:
        with self._lock:
            if not self._session or not self.is_admin():
                return False, {"approval_mode": "manual", "invite_code": ""}
            token = self._session["access_token"]

        cfg = self.get_config()
        try:
            res = requests.get(
                f"{cfg['supabase_url']}/rest/v1/ssq_settings?id=eq.1&select=*",
                headers=self._headers(token),
                timeout=10,
            )
            if res.status_code == 200:
                rows = res.json()
                if isinstance(rows, list) and rows:
                    return True, rows[0]
        except Exception:
            pass
        return True, {"approval_mode": "manual", "invite_code": ""}

    def admin_update_settings(self, approval_mode: str, invite_code: str) -> Tuple[bool, str]:
        with self._lock:
            if not self._session or not self.is_admin():
                return False, "관리자 권한이 없습니다."
            token = self._session["access_token"]

        cfg = self.get_config()
        try:
            res = requests.post(
                f"{cfg['supabase_url']}/rest/v1/rpc/ssq_admin_update_settings",
                headers=self._headers(token),
                json={"p_mode": approval_mode, "p_invite_code": (invite_code or "").strip()},
                timeout=10,
            )
            if res.status_code >= 400:
                return False, self._extract_error(res, "설정 저장 실패")
            return True, "가입 승인 정책이 업데이트되었습니다."
        except requests.RequestException as e:
            return False, f"서버 통신 오류: {e}"
