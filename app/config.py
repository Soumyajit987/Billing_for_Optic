import os
import secrets
from dotenv import load_dotenv

load_dotenv(override=True)


def _normalize_db_url(raw_url: str | None) -> str:
    if not raw_url:
        return "sqlite:///./monalisa_optic.db"
    if raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql://", 1)
    return raw_url


class Settings:
    APP_TITLE: str = "Monalisa Optic — Billing System"
    SHOP_NAME: str = "Monalisa Optic"
    SHOP_ADDRESS: str = "115 RB Ghosh Road,Khosbagan More,Burdwan,713101"
    SHOP_PHONE: str = "+91 9153366768, +91 8617891036"
    SHOP_EMAIL: str = "monalisaoptic.bwn@gmail.com"
    SHOP_GST_NUMBER: str = "19AACCB6672L1Z7"
    CURRENCY_SYMBOL: str = "₹"

    DATABASE_URL: str = _normalize_db_url(os.getenv("DATABASE_URL"))
    SECRET_KEY: str = os.getenv("SECRET_KEY") or secrets.token_hex(32)
    SESSION_COOKIE_NAME: str = "monalisa_admin_session"
    SESSION_MAX_AGE: int = 60 * 60 * 12  # 12 hours server-side token limit
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
    COOKIE_SECURE: bool = os.getenv("COOKIE_SECURE", "false").lower() == "true"
    REGISTRATION_INVITE_CODE: str = os.getenv("REGISTRATION_INVITE_CODE", "")

    # Loaded strictly from .env / environment variables (never hardcoded)
    ADMIN_NAME: str = os.getenv("ADMIN_NAME", "Monalisa Optic Admin")
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "")
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "")


settings = Settings()
