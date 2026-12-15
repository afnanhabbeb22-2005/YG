
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):

    # Application configuration
    APP_NAME: str = "Historical Document AI"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True

    # Database configuration
    DATABASE_URL: str
    REDIS_URL: str

    # Celery configuration
    CELERY_BROKER_URL: str
    CELERY_RESULT_BACKEND: str

    # File storage configuration
    STORAGE_ROOT: Path = BASE_DIR.parent / "storage"
    MAX_UPLOAD_SIZE_MB: int = 100
    BULK_MAX_FILES: int = 2000
    BULK_MAX_AGGREGATE_SIZE_MB: int = 20000
    BULK_MAX_CONCURRENT_UPLOADS: int = 3
    BULK_MIN_FREE_DISK_GB: int = 10
    BATCH_MAX_CONCURRENT_DOCUMENTS: int = 2
    BATCH_MAX_CONCURRENT_RENDER: int = 2
    BATCH_MAX_CONCURRENT_PREPROCESS: int = 2
    BATCH_MAX_CONCURRENT_OCR: int = 1
    BATCH_MAX_CONCURRENT_EXTRACTION: int = 1
    PROCESS_CPU_MAX_PERCENT: int = 85
    PROCESS_RAM_MAX_PERCENT: int = 85
    PROCESS_DISK_MIN_GB: int = 10
    PROCESS_GPU_MAX_PERCENT: int = 85
    PROCESS_VRAM_MAX_PERCENT: int = 85
    PROCESS_QUEUE_MAX_DEPTH: int = 100

    AUTH_COOKIE_SECURE: bool = False
    AUTH_SESSION_HOURS: int = 12

    # Environment configuration
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8"
    )


settings = Settings()
