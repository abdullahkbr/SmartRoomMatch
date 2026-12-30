"""Configuration for the 30% milestone backend."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_NAME: str = "RoomFit API"
    APP_VERSION: str = "0.3.0"
    DEBUG: bool = True

    CORS_ORIGINS: list[str] = ["http://localhost:5500", "http://127.0.0.1:5500"]

    DATABASE_URL: str = "postgresql+psycopg2://127.0.0.1:5432/smartroommatch"

    # ── File Storage ─────────────────────────────────────────────────────
    UPLOAD_DIR: str = "storage/uploads"
    PROCESSED_DIR: str = "storage/processed"
    MAX_UPLOAD_SIZE_MB: int = 10
    ALLOWED_IMAGE_TYPES: list[str] = ["image/jpeg", "image/png", "image/webp"]
    ALLOWED_EXTENSIONS: list[str] = [".jpg", ".jpeg", ".png", ".webp"]

    # ── Gemini ────────────────────────────────────────────────────────────
    GEMINI_API_KEY: str = ""
    # gemini-2.0-flash often hits free-tier quota 0; flash-latest stays current
    GEMINI_MODEL: str = "gemini-flash-latest"
    GEMINI_ENABLED: bool = True  # if False or key missing, skip silently

    # ── Groq (Llama 4 Scout Vision — free tier) ──────────────────────────
    # llama-3.2-90b-vision-preview was decommissioned Apr 2025
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "meta-llama/llama-4-scout-17b-16e-instruct"
    GROQ_ENABLED: bool = True

    # ── Hugging Face (Inference Providers) ────────────────────────────────
    # Token must allow "Make calls to the Inference Providers"
    HF_API_KEY: str = ""
    HF_MODEL: str = "meta-llama/Llama-4-Scout-17B-16E-Instruct"
    HF_ENABLED: bool = True
    HF_VISION_MODEL: str = "meta-llama/Llama-4-Scout-17B-16E-Instruct"

    # ── AI Ensemble ──────────────────────────────────────────────────────
    AI_ENSEMBLE_ENABLED: bool = True  # combine all AI models for accuracy

    MARKER_SIZE_CM: float = 20.0
    MAX_EMPTY_ZONES: int = 12
    CEILING_HEIGHT_M: float = 3.0

    MAIL_ENABLED: bool = True
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True      # STARTTLS on port 587
    SMTP_USE_SSL: bool = False     # implicit TLS on port 465
    MAIL_FROM: str = ""
    MAIL_FROM_NAME: str = "RoomFit"

    NAYAPAY_NUMBER: str = ""
    NAYAPAY_ACCOUNT_NAME: str = ""

    SAFEPAY_API_KEY: str = ""          # "sec_…" (sent to Safepay as `client`)
    SAFEPAY_SECRET_KEY: str = ""       # 64 hex characters (v1 secret)
    # Optional: verifies webhooks (X-SFPY-SIGNATURE). Webhooks need a public
    # HTTPS URL, so they are off unless this is set.
    SAFEPAY_WEBHOOK_SECRET: str = ""
    # "sandbox" or "production"; the URLs below must match it.
    SAFEPAY_ENVIRONMENT: str = "sandbox"
    SAFEPAY_API_BASE: str = "https://sandbox.api.getsafepay.com"
    SAFEPAY_CHECKOUT_BASE: str = "https://sandbox.api.getsafepay.com/checkout"
    # Where Safepay sends the customer back (this backend verifies it first).
    SAFEPAY_RETURN_URL: str = "http://127.0.0.1:8000/api/payment/safepay/return"
    SAFEPAY_CANCEL_URL: str = "http://127.0.0.1:8000/api/payment/safepay/cancel"
    SAFEPAY_TIMEOUT_S: float = 30.0
    # Where the callback sends the customer once the payment is settled.
    FRONTEND_URL: str = "http://127.0.0.1:5500"

    # Where rate-limit counters are kept: "postgres" (the rate_limits table, shared
    # by every worker and kept across restarts, with an in-memory fallback if the
    # database is unreachable) or "memory" (this process only). The test suite
    # uses "memory" (tests/conftest.py).
    RATE_LIMIT_BACKEND: Literal["postgres", "memory"] = "postgres"

    # ── Phone verification (OTP at checkout) ──────────────────────────────
    # When True, an order is refused unless the phone was verified by a text
    # message code. Leave False until a real SMS provider is set up: with no
    # provider nobody could get a code, so nobody could order.
    PHONE_OTP_REQUIRED: bool = False
    # "none": no text can be sent. "console": development only, logs the code
    # (needs DEBUG). A real provider is added in app/services/sms.py.
    SMS_PROVIDER: Literal["none", "console"] = "none"
    OTP_TTL_S: int = 300               # a code is good for 5 minutes
    OTP_RESEND_COOLDOWN_S: int = 60    # wait before asking for another to the same phone
    OTP_MAX_SENDS_PER_HOUR: int = 5    # per phone number
    OTP_MAX_ATTEMPTS: int = 5          # wrong tries per code
    OTP_TOKEN_TTL_S: int = 1800        # a verified phone can place an order for 30 minutes

    ORDER_EXPIRY_MINUTES: int = 30
    ORDER_EXPIRY_SWEEP_S: int = 60

    ADMIN_PASSWORD: str = ""
    # Signing key for the session token. Falls back to ADMIN_PASSWORD when
    # unset so a half-filled .env still works.
    ADMIN_TOKEN_SECRET: str = ""

    # ── Logging ──────────────────────────────────────────────────────────
    LOG_LEVEL: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
