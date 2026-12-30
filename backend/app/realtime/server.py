"""Socket.IO server for camera frames.

Clients connect with `auth: {token}`. Every event replies through its
acknowledgement with `{ok: true, ...}` or `{ok: false, message}`.
"""
import asyncio
import logging
from collections import Counter

import numpy as np
import socketio
from fastapi import HTTPException
from sqlalchemy import delete

from app.config import get_settings
from app.database import SessionLocal
from app.models import CheckInMethod, FaceEmbedding, User
from app.security import user_from_token
from app.services import attendance as rules
from app.services.face import FaceError, decode_image, get_face_service

logger = logging.getLogger(__name__)

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins=get_settings().allows_socket,
    max_http_buffer_size=20_000_000,
)


def _error(message: str) -> dict:
    return {"ok": False, "message": message}


async def _run(func, *args) -> dict:
    """Run blocking database and model work in a thread and turn errors into replies."""
    try:
        return {"ok": True, **await asyncio.to_thread(func, *args)}
    except FaceError as e:
        return _error(str(e))
    except HTTPException as e:
        return _error(e.detail)
    except Exception:
        logger.exception("Real-time handler failed")
        return _error("Something went wrong. Please try again.")


def _authenticate(auth) -> dict | None:
    token = auth.get("token") if isinstance(auth, dict) else None
    if not isinstance(token, str):
        return None
    with SessionLocal() as db:
        user = user_from_token(db, token)
        return {"user_id": user.user_id, "token": token, "busy": False, "streaks": Counter()} if user else None


def _user(db, state: dict) -> User:
    """Check the token again: it may have expired since the client connected."""
    user = user_from_token(db, state["token"])
    if not user:
        raise HTTPException(401, "Your session has expired. Please log in again.")
    return user


@sio.event
async def connect(sid, environ, auth=None):
    state = await asyncio.to_thread(_authenticate, auth)
    if not state:
        raise socketio.exceptions.ConnectionRefusedError("Please log in again.")
    await sio.save_session(sid, state)


def enrol_face(state: dict, images: list[bytes | str]) -> dict:
    """Replace the user's stored face with embeddings of these photos."""
    faces = get_face_service()
    limit = get_settings().face_max_photos
    if not isinstance(images, list) or not 1 <= len(images) <= limit or not all(isinstance(i, (bytes, str)) for i in images):
        raise FaceError(f"Send between 1 and {limit} photos.")
    embeddings = [faces.embed_single(image) for image in images]
    with SessionLocal() as db:
        user = _user(db, state)
        db.execute(delete(FaceEmbedding).where(FaceEmbedding.user_id == user.user_id))
        db.add_all(
            FaceEmbedding(user_id=user.user_id, model_id=faces.model_id, embedding=e) for e in embeddings
        )
        db.commit()
    return {"message": "Face saved", "photos": len(embeddings)}


def scan_frame(state: dict, session_id: int, image: bytes | str) -> dict:
    """Find enrolled students in a camera frame and mark them present.

    `state["streaks"]` counts consecutive frames each student was seen in, so
    that one bad match isn't enough to mark someone present.
    """
    s = get_settings()
    faces = get_face_service()
    if not isinstance(session_id, int) or not isinstance(image, (bytes, str)):
        raise FaceError("Invalid request.")
    with SessionLocal() as db:
        session = rules.owned_session(db, session_id, _user(db, state))
        if session.ended_at:
            raise HTTPException(409, "This session has ended")
        if session.method is not CheckInMethod.face:
            raise HTTPException(409, "This is not a face recognition session")

        frame = decode_image(image)
        boxes = faces.detect(frame)
        embeddings = faces.embed(frame, boxes) if boxes else np.empty((0, 0))
        found: dict[int, tuple[User, float, tuple]] = {}
        unknown: list[tuple[tuple, float | None]] = []
        for box, embedding in zip(boxes, embeddings):
            student, distance = rules.match_face(
                db, session, embedding, faces.model_id, s.face_threshold, s.face_margin
            )
            if student is None:
                unknown.append((box, distance))
                continue
            # One person can't be in a frame twice: keep the closer match.
            if student.user_id in found and found[student.user_id][1] <= distance:
                unknown.append((box, distance))
                continue
            if student.user_id in found:
                unknown.append((found[student.user_id][2], found[student.user_id][1]))
            found[student.user_id] = (student, distance, box)

        previous = state["streaks"]
        state["streaks"] = Counter({(session_id, uid): previous[(session_id, uid)] + 1 for uid in found})

        results = [{"box": box, "status": "unknown", "name": None, "distance": d} for box, d in unknown]
        for uid, (student, distance, box) in found.items():
            if state["streaks"][(session_id, uid)] < s.face_confirm_frames:
                result = "confirming"
            else:
                created = rules.mark_present(db, session, uid, CheckInMethod.face, distance)
                result = "marked" if created else "already_marked"
            results.append({"box": box, "status": result, "name": student.full_name, "distance": distance})
    return {"faces": results, "threshold": s.face_threshold, "width": frame.shape[1], "height": frame.shape[0]}


async def _exclusive(sid, func, *args) -> dict:
    """One job at a time per client, so that a fast camera can't build up a queue."""
    state = await sio.get_session(sid)
    if state["busy"]:
        return _error("Still processing the previous image.")
    state["busy"] = True
    try:
        return await _run(func, state, *args)
    finally:
        state["busy"] = False


@sio.event
async def setup_face(sid, data=None):
    data = data if isinstance(data, dict) else {}
    return await _exclusive(sid, enrol_face, data.get("images"))


@sio.event
async def scan_attendance(sid, data=None):
    data = data if isinstance(data, dict) else {}
    return await _exclusive(sid, scan_frame, data.get("session_id"), data.get("image"))
