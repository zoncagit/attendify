"""Application settings, read from environment variables or backend/.env."""
import logging
import re
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parent.parent


LOCAL_ORIGIN = re.compile(r"https?://(localhost|127\.0\.0\.1)(:\d+)?")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    environment: Literal["development", "production"] = "development"
    # Address people use to reach the app. Used in emails and QR codes. Render
    # tells the app its address, so there it doesn't have to be set.
    public_url: str = Field(
        "http://localhost:8000", validation_alias=AliasChoices("public_url", "render_external_url")
    )
    # Extra origins allowed to call the API, as a JSON list. Not needed when
    # the frontend is served by this app (the default).
    cors_origins: list[str] = []

    database_url: str = "postgresql+psycopg://attendify:attendify@localhost:5432/attendify"

    # May be left empty in development, see _check.
    secret_key: SecretStr = SecretStr("")
    access_token_minutes: int = 480
    verification_code_minutes: int = 10
    reset_token_minutes: int = 15
    qr_token_seconds: int = 60

    # Whether people prove that an email address is theirs when they sign up.
    # Without it anyone can use any address, but no email has to be set up.
    email_verification: bool = True
    smtp_server: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str = ""
    email_from_name: str = "Attendify"

    # Creates two demo accounts with this bcrypt hash of their password, see
    # app/services/demo.py. Empty for none.
    demo_password_hash: str = ""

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
        # Hosts give the address of a database without naming the driver.
        self.database_url = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", self.database_url)
        key = self.secret_key.get_secret_value()
        if self.environment == "production" and self.email_verification and not self.smtp_server:
            raise ValueError("Set SMTP_SERVER in production, or EMAIL_VERIFICATION=false")
        if not key and self.environment == "development":
            logger.warning("SECRET_KEY is not set: using a temporary one. Everyone is logged out on restart.")
            self.secret_key = SecretStr(secrets.token_urlsafe(48))
        elif len(key) < 32:
            raise ValueError("SECRET_KEY must have at least 32 characters")
        return self

    def allows_origin(self, origin: str | None) -> bool:
        """Whether pages from another address may call this app.

        In development that includes any port on this computer, so that the
        pages also work from an editor's preview server such as Live Server.
        """
        if not origin:
            return True
        if origin in self.cors_origins:
            return True
        return self.environment == "development" and bool(LOCAL_ORIGIN.fullmatch(origin))

    def allows_socket(self, origin: str | None, environ: dict) -> bool:
        """The same for Socket.IO, which also asks about pages from this app itself."""
        if self.allows_origin(origin):
            return True
        hosts = {environ.get("HTTP_HOST"), environ.get("HTTP_X_FORWARDED_HOST"), urlsplit(self.public_url).netloc}
        return urlsplit(origin or "").netloc in hosts


@lru_cache
def get_settings() -> Settings:
    return Settings()
