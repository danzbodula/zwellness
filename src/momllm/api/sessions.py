"""Her password login for the app. The CLI keeps using the token file instead."""

import hmac
import json
import secrets
import threading
import time

from fastapi import HTTPException

from momllm.config import Settings
from momllm.passwords import hash_password, password_path

SESSION_COOKIE = "momllm_session"
SESSION_HOURS = 12
MAX_FAILURES = 5
LOCKOUT_SECONDS = 300


class Sessions:
    """Sessions live in memory, so restarting the backend signs everyone out."""

    def __init__(self, settings: Settings) -> None:
        self.path = password_path(settings)
        self._sessions: dict[str, float] = {}
        self._failures: list[float] = []
        self._lock = threading.Lock()

    def sign_in(self, password: str) -> str:
        with self._lock:
            now = time.time()
            self._failures = [t for t in self._failures if now - t < LOCKOUT_SECONDS]
            if len(self._failures) >= MAX_FAILURES:
                raise HTTPException(status_code=429, detail="Too many tries. Wait five minutes, then try again.")
            if not self.path.exists():
                raise HTTPException(status_code=409, detail="No app password is set yet. Run: momllm set-password")
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            attempt = hash_password(password, bytes.fromhex(stored["salt"]))["hash"]
            if not hmac.compare_digest(attempt, stored["hash"]):
                self._failures.append(now)
                raise HTTPException(status_code=401, detail="That password isn't right.")
            session = secrets.token_urlsafe(32)
            self._sessions[session] = now + SESSION_HOURS * 3600
            return session

    def valid(self, session: str) -> bool:
        with self._lock:
            expires = self._sessions.get(session)
            if expires is None:
                return False
            if expires < time.time():
                del self._sessions[session]
                return False
            return True

    def sign_out(self, session: str) -> None:
        with self._lock:
            self._sessions.pop(session, None)
