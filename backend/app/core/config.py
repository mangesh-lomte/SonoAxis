import os
from typing import Any, List
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    def model_post_init(self, __context: Any) -> None:
        # Derive dependent paths when BASE_DIR / DATA_DIR / CONFIG_DIR are overridden via env or args.
        self.BASE_DIR = os.path.abspath(self.BASE_DIR)
        base_defaults = {
            "MODELS_DIR": os.path.join(self.BASE_DIR, "models", "whisper"),
            "DATA_DIR": os.path.join(self.BASE_DIR, "data"),
            "REFERENCES_DIR": os.path.join(self.BASE_DIR, "references"),
            "TEMPLATE_UPLOADS_DIR": os.path.join(self.BASE_DIR, "uploads", "templates"),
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

    # Speech Recognition Settings
    DEFAULT_MODEL: str = "base.en"  # "base.en" or "small.en"
    DEVICE: str = "cpu"             # "cuda" or "cpu"
    COMPUTE_TYPE: str = "int8"      # "int8" for CPU, "float16" for GPU
    CPU_THREADS: int = 4
    MAX_UPLOAD_SIZE_MB: int = 50
    ALLOWED_EXTENSIONS: List[str] = [".wav", ".mp3", ".m4a", ".webm", ".ogg"]
    AUDIO_RETENTION_DAYS: int = 30

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug(cls, v):
        if isinstance(v, str):
            return v.lower() in ("true", "1", "yes", "on", "debug")
        return bool(v)

settings = Settings()

# Ensure directories exist
os.makedirs(settings.MODELS_DIR, exist_ok=True)
os.makedirs(settings.DATA_DIR, exist_ok=True)
os.makedirs(settings.AUDIO_DIR, exist_ok=True)
os.makedirs(settings.BACKUP_DIR, exist_ok=True)
