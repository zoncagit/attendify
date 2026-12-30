"""Rules shared by the REST API and the real-time handlers."""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import (
    Attendance,
    AttendanceSession,
    AttendanceStatus,
    CheckInMethod,
    Class,
    ClassUser,
    FaceEmbedding,
    User,
)
from app.services.face import current_model_id


def not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")


def owned_class(db: Session, class_id: int, user: User) -> Class:
    """The class, if this user teaches it. Others get 404, so that class ids can't be probed."""
    cls = db.get(Class, class_id)
    if not cls or cls.created_by != user.user_id:
        raise not_found("Class")
    return cls


def owned_session(db: Session, session_id: int, user: User) -> AttendanceSession:
    session = db.get(AttendanceSession, session_id)
    if not session:
        raise not_found("Session")
    owned_class(db, session.class_id, user)
    return session


def roster_filter(session: AttendanceSession):
    """Conditions on ClassUser for the students expected in a session."""
    conditions = [ClassUser.class_id == session.class_id]
    if session.group_id is not None:
        conditions.append(ClassUser.group_id == session.group_id)
    return conditions


def with_face(db: Session, class_id: int) -> set[int]:
    """Students of a class who have set up their face for the current model."""
    return set(
        db.scalars(
            select(FaceEmbedding.user_id)
            .join(ClassUser, ClassUser.user_id == FaceEmbedding.user_id)
            .where(ClassUser.class_id == class_id, FaceEmbedding.model_id == current_model_id())
        )
    )


def on_roster(db: Session, session: AttendanceSession, user_id: int) -> bool:
    query = select(ClassUser.user_id).where(*roster_filter(session), ClassUser.user_id == user_id)
    return db.scalar(query) is not None


def mark_present(
    db: Session, session: AttendanceSession, user_id: int, method: CheckInMethod, distance: float | None = None
) -> bool:
    """Record a check-in. Returns False if the student already had one.

    The session row is share-locked so that it can't end halfway through.
    """
    open_id = db.scalar(
        select(AttendanceSession.session_id)
        .where(AttendanceSession.session_id == session.session_id, AttendanceSession.ended_at.is_(None))
        .with_for_update(read=True)
    )
    if open_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This session has ended")
    created = db.scalar(
        insert(Attendance)
        .values(
            session_id=session.session_id,
            user_id=user_id,
            status=AttendanceStatus.present,
            method=method,
            face_distance=distance,
        )
        .on_conflict_do_nothing()
        .returning(Attendance.user_id)
    )
    db.commit()
    return created is not None


def set_status(db: Session, session: AttendanceSession, user_id: int, value: AttendanceStatus) -> None:
    """The teacher's manual entry. Overrides whatever was recorded."""
    values = {
        "status": value,
        "method": CheckInMethod.manual,
        "face_distance": None,
        "marked_at": datetime.now(timezone.utc),
    }
    db.execute(
        insert(Attendance)
        .values(session_id=session.session_id, user_id=user_id, **values)
        .on_conflict_do_update(index_elements=["session_id", "user_id"], set_=values)
    )
    db.commit()


def end_session(db: Session, session: AttendanceSession) -> None:
    """Close the session and record everyone who didn't check in as absent."""
    db.refresh(session, with_for_update=True)
    if session.ended_at is not None:
        return
    session.ended_at = datetime.now(timezone.utc)
    missing = select(
        literal(session.session_id),
        ClassUser.user_id,
        literal(AttendanceStatus.absent, Attendance.status.type),
    ).where(*roster_filter(session))
    db.execute(
        insert(Attendance).from_select(["session_id", "user_id", "status"], missing).on_conflict_do_nothing()
    )
    db.commit()


def match_face(
    db: Session, session: AttendanceSession, embedding, model_id: str, threshold: float, margin: float
) -> tuple[User | None, float | None]:
    """The student on the session's roster whose face matches, and the smallest distance found.

    The student is None if nobody is close enough or if it isn't clear who it is.
    The distance is None if nobody on the roster has set up their face.
    """
    distance = func.min(FaceEmbedding.embedding.l2_distance(embedding)).label("distance")
    rows = db.execute(
        select(FaceEmbedding.user_id, distance)
        .join(ClassUser, ClassUser.user_id == FaceEmbedding.user_id)
        .where(*roster_filter(session), FaceEmbedding.model_id == model_id)
        .group_by(FaceEmbedding.user_id)
        .order_by(distance)
        .limit(2)
    ).all()
    if not rows:
        return None, None
    best = float(rows[0].distance)
    if best > threshold:
        return None, best
    if len(rows) > 1 and rows[1].distance - rows[0].distance < margin:
        return None, best
    return db.get(User, rows[0].user_id), best
