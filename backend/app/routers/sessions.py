import base64
from io import BytesIO

import qrcode
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Attendance, AttendanceSession, AttendanceStatus, CheckInMethod, Class, ClassUser, Group, User
from app.schemas import CheckInIn, CheckInOut, QrOut, RosterEntry, SessionDetail, SessionOut, StatusIn
from app.security import create_qr_token, get_current_user, read_qr_token
from app.services import attendance as rules

router = APIRouter(prefix="/sessions", tags=["Sessions"])


@router.post("/check-in", response_model=CheckInOut)
def check_in(data: CheckInIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """A student checks in with the token from the QR code on the teacher's screen."""
    session_id = read_qr_token(data.token)
    session = db.get(AttendanceSession, session_id) if session_id else None
    if not session or session.method is not CheckInMethod.qr:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This QR code has expired. Scan the current one.")
    if not rules.on_roster(db, session, user.user_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not in the class or group this session is for")
    created = rules.mark_present(db, session, user.user_id, CheckInMethod.qr)
    return CheckInOut(class_name=db.get(Class, session.class_id).class_name, already_marked=not created)


@router.get("/{session_id}", response_model=SessionDetail)
def get_session(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    session = rules.owned_session(db, session_id, user)
    faces = rules.with_face(db, session.class_id)
    group = db.get(Group, session.group_id) if session.group_id else None
    rows = db.execute(
        select(User.user_id, User.name, User.prenom, Attendance.status, Attendance.method, Attendance.marked_at)
        .join(ClassUser, ClassUser.user_id == User.user_id)
        .outerjoin(Attendance, and_(Attendance.user_id == User.user_id, Attendance.session_id == session_id))
        .where(*rules.roster_filter(session))
        .order_by(User.prenom, User.name)
    ).all()
    roster = [
        RosterEntry(
            user_id=r.user_id,
            name=f"{r.name} {r.prenom}",
            status=r.status,
            method=r.method,
            marked_at=r.marked_at,
            has_face=r.user_id in faces,
        )
        for r in rows
    ]
    return SessionDetail(
        **SessionOut.model_validate(session).model_dump(),
        class_name=db.get(Class, session.class_id).class_name,
        group_name=group.group_name if group else None,
        present_count=sum(e.status is AttendanceStatus.present for e in roster),
        roster=roster,
    )


@router.post("/{session_id}/end", response_model=SessionOut)
def end_session(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    session = rules.owned_session(db, session_id, user)
    rules.end_session(db, session)
    return session


@router.get("/{session_id}/qr", response_model=QrOut)
def session_qr(session_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The current QR code. It expires quickly, so a shared photo of it is of little use."""
    session = rules.owned_session(db, session_id, user)
    if session.ended_at or session.method is not CheckInMethod.qr:
        raise HTTPException(status.HTTP_409_CONFLICT, "This is not an open QR session")
    s = get_settings()
    url = f"{s.public_url}/checkin.html#{create_qr_token(session_id)}"
    buffer = BytesIO()
    qrcode.make(url, box_size=8, border=4).save(buffer, format="PNG")
    image = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    return QrOut(image=image, url=url, expires_in=s.qr_token_seconds)


@router.put("/{session_id}/attendance/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def set_attendance(
    session_id: int,
    user_id: int,
    data: StatusIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Manual entry and corrections by the teacher, including after the session."""
    session = rules.owned_session(db, session_id, user)
    if not db.get(ClassUser, (session.class_id, user_id)):
        raise rules.not_found("Student")
    if not rules.on_roster(db, session, user_id) and not db.get(Attendance, (session_id, user_id)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This student is not in the group this session is for")
    rules.set_status(db, session, user_id, data.status)
