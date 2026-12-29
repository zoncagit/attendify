"""Application settings, read from environment variables or backend/.env."""
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    environment: Literal["development", "production"] = "development"
    # Address people use to reach the app. Used in emails and QR codes.
    public_url: str = "http://localhost:8000"
    # Extra origins allowed to call the API, as a JSON list. Not needed when
    # the frontend is served by this app (the default).
    cors_origins: list[str] = []

    database_url: str = "postgresql+psycopg://attendify:attendify@localhost:5432/attendify"

    secret_key: SecretStr = Field(min_length=32)
    access_token_minutes: int = 480
    verification_code_minutes: int = 10
    reset_token_minutes: int = 15
    qr_token_seconds: int = 60

    smtp_server: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str = ""
    email_from_name: str = "Attendify"

    # Face recognition. Everything needed to swap the model is here.
    face_model_path: Path = BACKEND_DIR / "ai/model/trained_embedding_model_retrainedv4.keras"
    face_cascade_path: Path = BACKEND_DIR / "ai/haarcascade_frontalface_default.xml"
    face_color_order: Literal["bgr", "rgb"] = "bgr"
    face_pixel_range: Literal["0_1", "-1_1", "0_255"] = "0_1"
    # Largest L2 distance between two embeddings of the same person.
    face_threshold: float = 0.6
    # The best match must beat the runner-up by at least this distance.
    face_margin: float = 0.05
    # Consecutive frames that must agree before attendance is recorded.
    face_confirm_frames: int = 2
    face_max_photos: int = 5

    @model_validator(mode="after")
    def _check(self) -> Self:
        self.public_url = self.public_url.rstrip("/")
        for name in ("face_model_path", "face_cascade_path"):
            path = getattr(self, name)
            if not path.is_absolute():
                setattr(self, name, BACKEND_DIR / path)
        if self.environment == "production" and not self.smtp_server:
            raise ValueError("SMTP_SERVER must be set in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
