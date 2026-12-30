import logging
import sys
import threading
from contextlib import asynccontextmanager

import socketio
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import BACKEND_DIR, LOCAL_ORIGIN, get_settings
from app.database import engine
from app.realtime.server import sio
from app.routers import auth, classes, sessions, users
from app.services.face import ModelUnavailable, get_face_service

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("attendify")
settings = get_settings()


def _load_model() -> None:
    try:
        get_face_service().load()
    except ModelUnavailable as e:
        logger.error("%s QR and manual sessions still work.", e)


def _open_database() -> bool:
    """Bring the tables up to date. False if the database can't be used."""
    try:
        command.upgrade(Config(BACKEND_DIR / "alembic.ini"), "head")
    except SQLAlchemyError as e:
        logger.critical(
            "Could not open the database at %s. Is PostgreSQL running, with pgvector installed?\n%s",
            engine.url.render_as_string(hide_password=True),
            getattr(e, "orig", None) or e,
        )
        return False
    return True


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not _open_database():
        sys.exit(1)
    # In the background, so that the pages are available straight away.
    threading.Thread(target=_load_model, daemon=True).start()
    logger.info("Attendify is ready. Open %s", settings.public_url)
    yield


app = FastAPI(title="Attendify API", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=LOCAL_ORIGIN.pattern if settings.environment == "development" else None,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


for router in (auth.router, users.router, classes.router, sessions.router):
    app.include_router(router, prefix="/api/v1")


@app.get("/health", tags=["Health"])
def health():
    with engine.connect() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok", "face_recognition": get_face_service().status}


app.mount("/socket.io", socketio.ASGIApp(sio))
app.mount("/", StaticFiles(directory=BACKEND_DIR / "frontend", html=True), name="frontend")
