import os
from dotenv import load_dotenv

load_dotenv()


def _get(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


class Settings:
    # ---- Neon PostgreSQL -------------------------------------------------
    # Paste your Neon connection string (Dashboard -> Connect). Use the
    # *pooled* one (host contains "-pooler") and keep ?sslmode=require.
    DATABASE_URL = _get("DATABASE_URL")

    # ---- LLM intent parser (any OpenAI-compatible API; Groq by default) ----
    LLM_API_KEY = _get("LLM_API_KEY")
    LLM_BASE_URL = _get("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    LLM_MODEL = _get("LLM_MODEL", "llama-3.3-70b-versatile")

    # ---- Speech-to-text (Whisper via Groq by default) ----------------------
    STT_API_KEY = _get("STT_API_KEY") or _get("LLM_API_KEY")
    STT_BASE_URL = _get("STT_BASE_URL", "https://api.groq.com/openai/v1")
    STT_MODEL = _get("STT_MODEL", "whisper-large-v3")

    # ---- App --------------------------------------------------------------
    SHOP_NAME = _get("SHOP_NAME", "Hamari Kirana Dukaan")
    DISTRIBUTOR_PHONE = _get("DISTRIBUTOR_PHONE")  # e.g. 919876543210
    CONFIDENCE_THRESHOLD = float(_get("CONFIDENCE_THRESHOLD", "0.7"))
    TIMEZONE = _get("TIMEZONE", "Asia/Kolkata")
    CORS_ORIGINS = [o.strip() for o in _get("CORS_ORIGINS", "*").split(",") if o.strip()]
    SEED_ON_STARTUP = _get("SEED_ON_STARTUP", "true").lower() == "true"


settings = Settings()
