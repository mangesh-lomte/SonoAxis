import json
import os
from typing import Annotated, Any, List, Literal, Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SONOVOICE_",
        env_file=".env",
        extra="ignore",
    )

    APP_NAME: str = "SonoAxis Clinical Ultrasound Suite"
    VERSION: str = "0.5.0"
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    DEBUG: bool = False

    # Database selection. Workstations/tests remain SQLite unless PostgreSQL is
    # selected explicitly. DATABASE_URL is intentionally optional so no
    # credentials are needed (or committed) for the default local workflow.
    DATABASE_BACKEND: Literal["sqlite", "postgresql"] = "sqlite"
    DATABASE_URL: Optional[str] = None
    PUBLIC_DEMO_MODE: bool = False
    DEMO_STORAGE_QUOTA_MB: int = 250

    # Base Paths (Configurable, project-relative by default)
    BASE_DIR: str = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    MODELS_DIR: str = os.path.join(BASE_DIR, "models", "whisper")
    DATA_DIR: str = os.path.join(BASE_DIR, "data")
    CONFIG_DIR: str = os.path.join(DATA_DIR, "config")
    AUDIO_DIR: str = os.path.join(DATA_DIR, "audio")
    OCR_UPLOAD_DIR: str = os.path.join(DATA_DIR, "ocr_uploads")
    DATABASE_PATH: str = os.path.join(DATA_DIR, "sonovoice.db")
    BACKUP_DIR: str = os.path.join(DATA_DIR, "backups")
    EXPORT_DIR: str = os.path.join(DATA_DIR, "exports")
    AUTH_SECRET_FILE: str = os.path.join(CONFIG_DIR, "auth_secret.key")
    OCR_ALIASES_FILE: str = os.path.join(CONFIG_DIR, "ocr_aliases.json")
    REFERENCES_DIR: str = os.path.join(BASE_DIR, "references")
    TEMPLATE_UPLOADS_DIR: str = os.path.join(BASE_DIR, "uploads", "templates")
    FRONTEND_DIST_DIR: str = os.path.join(BASE_DIR, "frontend", "dist")

    def model_post_init(self, __context: Any) -> None:
        # Derive dependent paths when BASE_DIR / DATA_DIR / CONFIG_DIR are overridden via env or args.
        self.BASE_DIR = os.path.abspath(self.BASE_DIR)
        base_defaults = {
            "MODELS_DIR": os.path.join(self.BASE_DIR, "models", "whisper"),
            "DATA_DIR": os.path.join(self.BASE_DIR, "data"),
            "REFERENCES_DIR": os.path.join(self.BASE_DIR, "references"),
            "TEMPLATE_UPLOADS_DIR": os.path.join(self.BASE_DIR, "uploads", "templates"),
            "FRONTEND_DIST_DIR": os.path.join(self.BASE_DIR, "frontend", "dist"),
        }
        for field, default_path in base_defaults.items():
            resolved = default_path if field not in self.model_fields_set else os.path.abspath(getattr(self, field))
            setattr(self, field, resolved)

        data_defaults = {
            "CONFIG_DIR": os.path.join(self.DATA_DIR, "config"),
            "AUDIO_DIR": os.path.join(self.DATA_DIR, "audio"),
            "OCR_UPLOAD_DIR": os.path.join(self.DATA_DIR, "ocr_uploads"),
            "DATABASE_PATH": os.path.join(self.DATA_DIR, "sonovoice.db"),
            "BACKUP_DIR": os.path.join(self.DATA_DIR, "backups"),
            "EXPORT_DIR": os.path.join(self.DATA_DIR, "exports"),
        }
        for field, default_path in data_defaults.items():
            resolved = default_path if field not in self.model_fields_set else os.path.abspath(getattr(self, field))
            setattr(self, field, resolved)

        config_defaults = {
            "AUTH_SECRET_FILE": os.path.join(self.CONFIG_DIR, "auth_secret.key"),
            "OCR_ALIASES_FILE": os.path.join(self.CONFIG_DIR, "ocr_aliases.json"),
        }
        for field, default_path in config_defaults.items():
            resolved = default_path if field not in self.model_fields_set else os.path.abspath(getattr(self, field))
            setattr(self, field, resolved)

    # Speech Recognition & External Tools Settings
    DEFAULT_MODEL: str = "base.en"  # "base.en" or "small.en"
    DEVICE: str = "cpu"             # "cuda" or "cpu"
    COMPUTE_TYPE: str = "int8"      # "int8" for CPU, "float16" for GPU
    CPU_THREADS: int = 4
    MAX_UPLOAD_SIZE_MB: int = 50
    ALLOWED_EXTENSIONS: List[str] = [".wav", ".mp3", ".m4a", ".webm", ".ogg"]
    AUDIO_RETENTION_DAYS: int = 30
    TESSERACT_CMD: Optional[str] = None
    PDF_BROWSER_PATH: Optional[str] = None

    # CORS & Session Cookie Settings
    ALLOWED_ORIGINS: Annotated[List[str], NoDecode] = [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5173",
    ]
    SECURE_COOKIES: bool = False
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    PROXY_HEADERS: bool = True
    FORWARDED_ALLOW_IPS: str = "127.0.0.1"

    @field_validator("DEBUG", "SECURE_COOKIES", "PROXY_HEADERS", "PUBLIC_DEMO_MODE", mode="before")
    @classmethod
    def parse_bool(cls, v: Any) -> bool:
        if isinstance(v, str):
            return v.lower() in ("true", "1", "yes", "on", "debug")
        return bool(v)

    @field_validator("COOKIE_SAMESITE", mode="before")
    @classmethod
    def normalize_samesite(cls, v: Any) -> str:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("DATABASE_BACKEND", mode="before")
    @classmethod
    def normalize_database_backend(cls, v: Any) -> str:
        value = str(v).strip().lower()
        if value in ("postgres", "postgresql"):
            return "postgresql"
        if value == "sqlite":
            return value
        raise ValueError("DATABASE_BACKEND must be 'sqlite' or 'postgresql'.")

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        value = str(v).strip()
        return value or None

    @field_validator("TESSERACT_CMD", "PDF_BROWSER_PATH", mode="before")
    @classmethod
    def normalize_optional_cmd(cls, v: Any) -> Optional[str]:
        if isinstance(v, str):
            stripped = v.strip()
            return stripped or None
        return v

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_allowed_origins(cls, v: Any) -> List[str]:
        if isinstance(v, str):
            stripped = v.strip()
            if stripped.startswith("["):
                origins = json.loads(stripped)
            else:
                origins = [item.strip() for item in stripped.split(",") if item.strip()]
        elif isinstance(v, (list, tuple)):
            origins = [str(item).strip() for item in v if str(item).strip()]
        else:
            raise ValueError("ALLOWED_ORIGINS must be a list or comma-separated string of origins.")

        normalized = [origin.rstrip("/") for origin in origins if origin.rstrip("/")]
        if not normalized:
            raise ValueError("ALLOWED_ORIGINS must contain at least one explicit origin.")
        if "*" in normalized:
            raise ValueError("Wildcard '*' is not allowed in ALLOWED_ORIGINS with credentialed requests.")
        return normalized

settings = Settings()

# Ensure directories exist
os.makedirs(settings.MODELS_DIR, exist_ok=True)
os.makedirs(settings.DATA_DIR, exist_ok=True)
os.makedirs(settings.AUDIO_DIR, exist_ok=True)
os.makedirs(settings.BACKUP_DIR, exist_ok=True)
