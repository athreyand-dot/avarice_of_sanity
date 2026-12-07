import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
if os.getenv("PYTHON_DOTENV_DISABLED", "").strip().lower() not in {"1", "true", "yes", "on"}:
    load_dotenv(BASE_DIR / ".env", override=False)


class Settings:
    APP_NAME = "Kalai AI Guiding System"
    PROJECT_NAME = "kalai"
    ENVIRONMENT = os.getenv("ENVIRONMENT", "development").lower()
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./kalai.db")
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-me")
    if ENVIRONMENT in {"production", "prod"} and (
        SECRET_KEY == "dev-secret-key-change-me" or len(SECRET_KEY) < 32
    ):
        raise RuntimeError("Production requires a SECRET_KEY of at least 32 characters")
    if ENVIRONMENT in {"production", "prod"} and not DATABASE_URL.startswith(("postgresql://", "postgresql+psycopg://")):
        raise RuntimeError("Production requires a PostgreSQL DATABASE_URL")
    ALGORITHM = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
    STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local")
    STORAGE_PATH = os.getenv("STORAGE_PATH", str(BASE_DIR / "storage" / "uploads"))
    EMBEDDING_CACHE_DIR = os.getenv("EMBEDDING_CACHE_DIR", str(BASE_DIR / "storage" / "embeddings"))
    S3_ENDPOINT_URL = os.getenv("S3_ENDPOINT_URL")
    S3_BUCKET = os.getenv("S3_BUCKET", "kalai-uploads")
    S3_REGION = os.getenv("S3_REGION", "us-east-1")
    S3_ACCESS_KEY_ID = os.getenv("S3_ACCESS_KEY_ID")
    S3_SECRET_ACCESS_KEY = os.getenv("S3_SECRET_ACCESS_KEY")
    CORS_ORIGINS = [origin.strip() for origin in os.getenv(
        "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",") if origin.strip()]
    MAX_FILE_SIZE = int(os.getenv("MAX_FILE_SIZE", str(50 * 1024 * 1024)))
    ALLOWED_EXTENSIONS = {
        "md",
        "png",
        "jpg",
        "jpeg",
    }
    MEKANIC_EMAIL = os.getenv("MEKANIC_EMAIL")
    MEKANIC_PASSWORD = os.getenv("MEKANIC_PASSWORD")
    DEFAULT_TENANT_NAME = os.getenv("DEFAULT_TENANT_NAME", "Kalai")
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")
    GROQ_VISION_TIMEOUT_SECONDS = float(os.getenv("GROQ_VISION_TIMEOUT_SECONDS", "60"))
    GROQ_TIMEOUT_SECONDS = float(os.getenv("GROQ_TIMEOUT_SECONDS", "30"))
    SEMANTIC_EVIDENCE_VERIFICATION_ENABLED = os.getenv(
        "SEMANTIC_EVIDENCE_VERIFICATION_ENABLED", "true"
    ).strip().lower() in {"1", "true", "yes", "on"}
    PASSIVE_AI_PER_APP_HOUR = min(500, max(0, int(os.getenv("PASSIVE_AI_PER_APP_HOUR", "30"))))
    PASSIVE_AI_COOLDOWN_SECONDS = min(3600, max(1, int(os.getenv("PASSIVE_AI_COOLDOWN_SECONDS", "30"))))
    PASSIVE_DEBOUNCE_SECONDS = min(120, max(0, int(os.getenv("PASSIVE_DEBOUNCE_SECONDS", "3"))))


settings = Settings()
