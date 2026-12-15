"""Runtime settings from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

BACKEND_DIR = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    database_url: str
    # "dev": org id from the X-Organization-Id header (local development only).
    # "disabled": every tenant endpoint answers 401 until real auth exists.
    auth_mode: Literal["dev", "disabled"] = "disabled"
    domain_config_dir: Path = BACKEND_DIR / "domain_config"
    max_upload_bytes: int = 50 * 1024 * 1024
    cors_origins: list[str] = field(default_factory=list)

    @classmethod
    def from_env(cls) -> Settings:
        url = os.environ.get("DATABASE_URL")
        if not url:
            raise RuntimeError("Set DATABASE_URL, e.g. postgresql+psycopg://upi:pw@localhost/upi")
        mode = os.environ.get("UPI_AUTH_MODE", "disabled")
        if mode not in ("dev", "disabled"):
            raise RuntimeError("UPI_AUTH_MODE must be 'dev' or 'disabled'")
        origins = [
            o.strip() for o in os.environ.get("UPI_CORS_ORIGINS", "").split(",") if o.strip()
        ]
        return cls(
            database_url=url,
            auth_mode=mode,  # type: ignore[arg-type]
            domain_config_dir=Path(
                os.environ.get("UPI_DOMAIN_CONFIG_DIR", BACKEND_DIR / "domain_config")
            ),
            max_upload_bytes=int(os.environ.get("UPI_MAX_UPLOAD_MB", "50")) * 1024 * 1024,
            cors_origins=origins,
        )
