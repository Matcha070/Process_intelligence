"""Encrypt secrets at rest (e.g. an organization's LLM API key) with Fernet.

The encryption key comes from ``UPI_SECRET_KEY`` (a Fernet key, see
``python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"``).
If it is not set, a key is generated once and kept in ``UPI_SECRET_KEY_FILE``
(default ``~/.upi/secret.key``, mode 600) so a local install works without
editing any file. Losing that key makes stored secrets unreadable: they must
be entered again.
"""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

DEFAULT_KEY_FILE = Path.home() / ".upi" / "secret.key"


class SecretError(Exception):
    """A stored secret cannot be decrypted (wrong or rotated server key)."""


@cache
def _fernet() -> Fernet:
    env = os.environ.get("UPI_SECRET_KEY", "").strip()
    if env:
        return Fernet(env.encode())
    path = Path(os.environ.get("UPI_SECRET_KEY_FILE", DEFAULT_KEY_FILE))
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(Fernet.generate_key())
    return Fernet(path.read_bytes().strip())


def reset_cache() -> None:
    """For tests: re-read the key source."""
    _fernet.cache_clear()


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise SecretError("stored secret cannot be decrypted with the server key") from exc


def mask(secret: str) -> str:
    """Only the last 4 characters, never the whole value."""
    return "••••" + secret[-4:] if len(secret) > 8 else "••••"
