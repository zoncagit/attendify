from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.models import AttendanceStatus, CheckInMethod


def _bcrypt_limit(value: str) -> str:
    if len(value.encode()) > 72:
        raise ValueError("Password is too long (72 bytes maximum)")
    return value


Email = Annotated[EmailStr, AfterValidator(str.lower)]
Password = Annotated[str, Field(min_length=8), AfterValidator(_bcrypt_limit)]
PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Message(BaseModel):
    message: str


# --- Accounts ---
class SignupIn(BaseModel):
    name: PersonName
    prenom: PersonName
    email: Email
    password: Password


class EmailIn(BaseModel):
    email: Email


class VerifyIn(BaseModel):
    email: Email
    verification_code: str = Field(pattern=r"^\d{6}$")


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    new_password: Password


class ProfileUpdate(BaseModel):
    name: PersonName | None = None
    prenom: PersonName | None = None


class UserOut(Out):
    user_id: int
    name: str
    prenom: str
    email: str


class MeOut(UserOut):
    has_face: bool


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Classes ---
class ClassIn(BaseModel):
    class_name: Title


class GroupIn(BaseModel):
    group_name: Title


class ClassOut(Out):
    class_id: int
    class_name: str


class TutoredClassOut(ClassOut):
    group_count: int
    student_count: int


class EnrolledClassOut(ClassOut):
    group_name: str | None
    attendance_count: int
    total_sessions: int


class GroupOut(Out):
    group_id: int
    group_name: str
    group_code: str
    class_id: int
    student_count: int = 0


class MoveStudentIn(BaseModel):
    group_id: int | None


class StudentOut(UserOut):
    group_id: int | None
    group_name: str | None
    has_face: bool
    present: int
    total: int
    # Session id to status, for the sessions the student was expected in.
    marks: dict[int, AttendanceStatus]


# --- Sessions ---
class SessionIn(BaseModel):
    method: CheckInMethod
    group_id: int | None = None
    topic: str | None = Field(default=None, max_length=255)


class SessionOut(Out):
    session_id: int
    class_id: int
    group_id: int | None
    method: CheckInMethod
    topic: str | None
    started_at: datetime
    ended_at: datetime | None


class RosterEntry(BaseModel):
    user_id: int
    name: str
    status: AttendanceStatus | None
    method: CheckInMethod | None
    marked_at: datetime | None
    has_face: bool


class SessionDetail(SessionOut):
    class_name: str
    group_name: str | None
    present_count: int
    roster: list[RosterEntry]


class MyClassesOut(BaseModel):
    """Everything on the classes page."""

    teaching: list[TutoredClassOut]
    taking: list[EnrolledClassOut]


class ClassOverviewOut(ClassOut):
    """Everything on the page of a class."""

    groups: list[GroupOut]
    students: list[StudentOut]
    sessions: list[SessionOut]


class QrOut(BaseModel):
    image: str
    url: str
    expires_in: int


class CheckInIn(BaseModel):
    token: str = Field(max_length=1000)


class CheckInOut(BaseModel):
    class_name: str
    already_marked: bool


class StatusIn(BaseModel):
    status: AttendanceStatus
