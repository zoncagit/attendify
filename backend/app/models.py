import enum
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Enum, Float, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class CheckInMethod(str, enum.Enum):
    face = "face"
    qr = "qr"
    manual = "manual"


class AttendanceStatus(str, enum.Enum):
    present = "present"
    absent = "absent"
    excused = "excused"


def _fk(target: str, ondelete: str = "CASCADE", **kw):
    return mapped_column(ForeignKey(target, ondelete=ondelete), **kw)


def _now():
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    prenom: Mapped[str] = mapped_column(String(50))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    # Bumped on password change so that older access tokens stop working.
    token_version: Mapped[int] = mapped_column(default=0, server_default="0")
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    created_at: Mapped[datetime] = _now()
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def full_name(self) -> str:
        return f"{self.name} {self.prenom}"


class PreVerification(Base):
    """A signup waiting for its email code."""

    __tablename__ = "pre_verifications"

    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    prenom: Mapped[str] = mapped_column(String(50))
    password_hash: Mapped[str] = mapped_column(String(255))
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(default=0, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = _fk("users.user_id", index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FaceEmbedding(Base):
    __tablename__ = "face_embeddings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = _fk("users.user_id", index=True)
    # Embeddings from different models can't be compared, so each one records
    # the model that made it. No fixed dimension: a new model may change it.
    model_id: Mapped[str] = mapped_column(String(32), index=True)
    embedding: Mapped[list[float]] = mapped_column(Vector())
    created_at: Mapped[datetime] = _now()


class Class(Base):
    __tablename__ = "classes"

    class_id: Mapped[int] = mapped_column(primary_key=True)
    class_name: Mapped[str] = mapped_column(String(100))
    created_by: Mapped[int] = _fk("users.user_id", index=True)
    created_at: Mapped[datetime] = _now()


class Group(Base):
    __tablename__ = "groups"

    group_id: Mapped[int] = mapped_column(primary_key=True)
    group_name: Mapped[str] = mapped_column(String(100))
    group_code: Mapped[str] = mapped_column(String(10), unique=True)
    class_id: Mapped[int] = _fk("classes.class_id", index=True)
    created_at: Mapped[datetime] = _now()


class ClassUser(Base):
    """A student's enrolment. The teacher is Class.created_by, not listed here."""

    __tablename__ = "class_users"

    class_id: Mapped[int] = _fk("classes.class_id", primary_key=True)
    user_id: Mapped[int] = _fk("users.user_id", primary_key=True, index=True)
    group_id: Mapped[int | None] = _fk("groups.group_id", "SET NULL", index=True)
    joined_at: Mapped[datetime] = _now()

    user: Mapped[User] = relationship()


class AttendanceSession(Base):
    __tablename__ = "sessions"
    __table_args__ = (
        # A class has at most one open session.
        Index("uq_sessions_open", "class_id", unique=True, postgresql_where=text("ended_at IS NULL")),
    )

    session_id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = _fk("classes.class_id", index=True)
    # Null means the whole class.
    group_id: Mapped[int | None] = _fk("groups.group_id", "SET NULL")
    method: Mapped[CheckInMethod] = mapped_column(Enum(CheckInMethod, name="check_in_method"))
    topic: Mapped[str | None] = mapped_column(String(255))
    started_at: Mapped[datetime] = _now()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Attendance(Base):
    __tablename__ = "attendance"

    session_id: Mapped[int] = _fk("sessions.session_id", primary_key=True)
    user_id: Mapped[int] = _fk("users.user_id", primary_key=True, index=True)
    status: Mapped[AttendanceStatus] = mapped_column(Enum(AttendanceStatus, name="attendance_status"))
    # Null for students recorded as absent when the session ended.
    method: Mapped[CheckInMethod | None] = mapped_column(Enum(CheckInMethod, name="check_in_method"))
    # Embedding distance of the match, for face check-ins.
    face_distance: Mapped[float | None] = mapped_column(Float)
    marked_at: Mapped[datetime] = _now()
