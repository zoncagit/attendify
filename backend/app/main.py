import logging

import socketio
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.config import BACKEND_DIR, get_settings
from app.database import engine
from app.realtime.server import sio
from app.routers import auth, classes, sessions, users

logging.basicConfig(level=logging.INFO)
settings = get_settings()

api = FastAPI(title="Attendify API", version="2.0.0")

if settings.cors_origins:
    api.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"]
    )


@api.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


for router in (auth.router, users.router, classes.router, sessions.router):
    api.include_router(router, prefix="/api/v1")


@api.get("/health", tags=["Health"])
def health():
    with engine.connect() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok"}


api.mount("/", StaticFiles(directory=BACKEND_DIR / "frontend", html=True), name="frontend")

# What the server runs: Socket.IO on /socket.io, everything else on FastAPI.
app = socketio.ASGIApp(sio, other_asgi_app=api)
