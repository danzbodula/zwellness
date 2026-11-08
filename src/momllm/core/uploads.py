"""Files sent from the browser, such as a lab PDF or a book added from her Mac.

The browser sends a file as base64 inside a JSON request, so no upload library is needed. A lab's own file name can
hold a patient's name, so labs are staged under a random name and the original name is never kept (rule 11).
"""

from __future__ import annotations

import base64
import binascii
import re
import secrets
from pathlib import Path

from momllm.core.errors import NotAllowed

MB = 1024 * 1024


def decode(data: str, max_bytes: int) -> bytes:
    """The file's bytes. A data URL's "data:...;base64," prefix is allowed."""
    data = data.split(",", 1)[1] if data.startswith("data:") else data
    if len(data) * 3 // 4 > max_bytes:
        raise NotAllowed(f"That file is too big. The limit is {max_bytes // MB} MB.")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as e:
        raise NotAllowed("That file didn't arrive whole. Try adding it again.") from e
    if not raw:
        raise NotAllowed("That file is empty.")
    return raw


def suffix_of(filename: str, allowed: list[str]) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in allowed:
        raise NotAllowed(f"Only {', '.join(allowed)} files can be added here.")
    return suffix


def stage_private(folder: Path, filename: str, data: str, allowed: list[str], max_bytes: int) -> Path:
    """Writes a patient file under a random name, keeping only its type."""
    suffix = suffix_of(filename, allowed)
    raw = decode(data, max_bytes)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"upload-{secrets.token_hex(8)}{suffix}"
    path.write_bytes(raw)
    return path


def safe_name(filename: str) -> str:
    """A book's own name, made safe for a Windows folder: no path, no reserved characters."""
    name = Path(filename.replace("\\", "/")).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name[:150] or "book"


def save_named(folder: Path, filename: str, data: str, allowed: list[str], max_bytes: int) -> Path:
    """Writes a non-patient file, such as a book, under its own (made-safe) name."""
    suffix_of(filename, allowed)
    raw = decode(data, max_bytes)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / safe_name(filename)
    n = 2
    # A different file with the same name never replaces the first; the same file again is left as it is.
    while path.exists() and path.read_bytes() != raw:
        path = folder / f"{Path(safe_name(filename)).stem}-{n}{path.suffix}"
        n += 1
    path.write_bytes(raw)
    return path
