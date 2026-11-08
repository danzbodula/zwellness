"""The app password, stored only as a salted scrypt hash in the secrets folder.

Kept outside core and api so `momllm set-password` can write it without importing the backend.
"""

import hashlib
import json
import secrets
from pathlib import Path

from momllm.config import Settings

MIN_PASSWORD = 9  # the app sits behind the SSH tunnel, and locks for five minutes after five wrong tries
SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def password_path(settings: Settings) -> Path:
    return settings.secrets_dir / "app-password.json"


def hash_password(password: str, salt: bytes | None = None) -> dict:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, **SCRYPT)
    return {"salt": salt.hex(), "hash": digest.hex()}


def set_password(settings: Settings, password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Use at least {MIN_PASSWORD} characters.")
    path = password_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(hash_password(password)), encoding="utf-8")
