"""Environment configuration for tenantrag."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    env: str
    storage_mode: str
    sqlite_path: Path
    supabase_url: str
    supabase_anon_key: str
    server_secret: str
    gemini_api_key: str
    gemini_model: str
    webhook_url: str
    webhook_hmac_secret: str
    ip_salt: str
    is_vercel: bool

    @property
    def is_production(self) -> bool:
        return self.env == "production" or self.is_vercel

    @property
    def use_supabase(self) -> bool:
        return (
            self.storage_mode == "supabase"
            and bool(self.supabase_url)
            and bool(self.supabase_anon_key)
        )


def get_settings() -> Settings:
    is_vercel = os.getenv("VERCEL") == "1"
    default_sqlite = "/tmp/tenantrag.db" if is_vercel else ".tenantrag/tenantrag.db"
    raw_mode = os.getenv("TENANTRAG_STORAGE_MODE", "sqlite").strip().lower()
    if raw_mode not in {"sqlite", "supabase"}:
        raw_mode = "sqlite"
    return Settings(
        env=os.getenv("TENANTRAG_ENV", "production" if is_vercel else "development").strip().lower(),
        storage_mode=raw_mode,
        sqlite_path=Path(os.getenv("TENANTRAG_SQLITE_PATH", default_sqlite)),
        supabase_url=os.getenv("SUPABASE_URL", "").strip().rstrip("/"),
        supabase_anon_key=os.getenv("SUPABASE_ANON_KEY", "").strip(),
        server_secret=os.getenv("TENANTRAG_SERVER_SECRET", "local-dev-ephemeral-secret"),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        webhook_url=os.getenv("TENANTRAG_WEBHOOK_URL", "").strip(),
        webhook_hmac_secret=os.getenv("TENANTRAG_WEBHOOK_HMAC_SECRET", "").strip(),
        ip_salt=os.getenv("TENANTRAG_IP_SALT", "tenantrag-local-ip-salt"),
        is_vercel=is_vercel,
    )
