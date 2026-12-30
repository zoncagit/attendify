import secrets
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Attendance,
    AttendanceSession,
    AttendanceStatus,
    Class,
    ClassUser,
    Group,
    User,
)
from app.schemas import (
    ClassIn,
    ClassOut,
    ClassOverviewOut,
    EnrolledClassOut,
    GroupIn,
    GroupOut,
    MoveStudentIn,
    MyClassesOut,
    SessionIn,
    SessionOut,
    StudentOut,
    TutoredClassOut,
    UserOut,
)
from app.security import get_current_user
from app.services.attendance import not_found, owned_class, with_face
from app.services.report import attendance_workbook

router = APIRouter(prefix="/classes", tags=["Classes"])

# No 0/O or 1/I: codes are read aloud and typed by hand.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _group_in_class(db: Session, class_id: int, group_id: int) -> Group:
    group = db.get(Group, group_id)
    if not group or group.class_id != class_id:
        raise not_found("Group")
    return group


def _enrolment(db: Session, class_id: int, user_id: int) -> ClassUser:
    link = db.get(ClassUser, (class_id, user_id))
    if not link:
        raise not_found("Student")
    return link


@router.post("", response_model=ClassOut, status_code=status.HTTP_201_CREATED)
def create_class(data: ClassIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cls = Class(class_name=data.class_name, created_by=user.user_id)
    db.add(cls)
    db.commit()
    return cls


@router.get("", response_model=MyClassesOut)
def my_classes(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return MyClassesOut(teaching=tutored_classes(user, db), taking=enrolled_classes(user, db))


@router.get("/tutored", response_model=list[TutoredClassOut])
def tutored_classes(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    groups = select(func.count()).where(Group.class_id == Class.class_id).correlate(Class).scalar_subquery()
    students = select(func.count()).where(ClassUser.class_id == Class.class_id).correlate(Class).scalar_subquery()
    rows = db.execute(
        select(Class.class_id, Class.class_name, groups.label("group_count"), students.label("student_count"))
        .where(Class.created_by == user.user_id)
        .order_by(Class.created_at)
    )
    return [TutoredClassOut(**row._mapping) for row in rows]


@router.get("/enrolled", response_model=list[EnrolledClassOut])
def enrolled_classes(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    mine = (
        select(
            AttendanceSession.class_id,
            func.count().label("total_sessions"),
            func.count().filter(Attendance.status == AttendanceStatus.present).label("attendance_count"),
        )
        .join(Attendance, Attendance.session_id == AttendanceSession.session_id)
        .where(Attendance.user_id == user.user_id)
        .group_by(AttendanceSession.class_id)
        .subquery()
    )
    rows = db.execute(
        select(
            Class.class_id,
            Class.class_name,
            Group.group_name,
            func.coalesce(mine.c.attendance_count, 0).label("attendance_count"),
            func.coalesce(mine.c.total_sessions, 0).label("total_sessions"),
        )
        .join(ClassUser, ClassUser.class_id == Class.class_id)
        .outerjoin(Group, Group.group_id == ClassUser.group_id)
        .outerjoin(mine, mine.c.class_id == Class.class_id)
        .where(ClassUser.user_id == user.user_id)
        .order_by(ClassUser.joined_at)
    )
    return [EnrolledClassOut(**row._mapping) for row in rows]


@router.post("/join/{group_code}", response_model=ClassOut)
def join_class(group_code: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Join a class through one of its group codes."""
    group = db.scalar(select(Group).where(Group.group_code == group_code.strip().upper()))
    if not group:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No group has this code")
    cls = db.get(Class, group.class_id)
    if cls.created_by == user.user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You teach this class")
    link = db.get(ClassUser, (cls.class_id, user.user_id))
    if link and link.group_id is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You are already in a group of this class")
    if link:
        link.group_id = group.group_id
    else:
        db.add(ClassUser(class_id=cls.class_id, user_id=user.user_id, group_id=group.group_id))
    db.commit()
    return cls


@router.get("/{class_id}", response_model=ClassOut)
def get_class(class_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return owned_class(db, class_id, user)


@router.get("/{class_id}/overview", response_model=ClassOverviewOut)
def class_overview(class_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cls = owned_class(db, class_id, user)
    return ClassOverviewOut(
        class_id=class_id,
        class_name=cls.class_name,
        groups=list_groups(class_id, user, db),
        students=list_students(class_id, user, db),
        sessions=list_sessions(class_id, user, db),
    )


@router.delete("/{class_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_class(class_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete a class with its groups, sessions and attendance."""
    db.delete(owned_class(db, class_id, user))
    db.commit()


@router.delete("/{class_id}/leave", status_code=status.HTTP_204_NO_CONTENT)
def leave_class(class_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    link = db.get(ClassUser, (class_id, user.user_id))
    if not link:
        raise not_found("Class")
    db.delete(link)
    db.commit()


# --- Groups ---
@router.get("/{class_id}/groups", response_model=list[GroupOut])
def list_groups(class_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owned_class(db, class_id, user)
    rows = db.execute(
        select(Group, func.count(ClassUser.user_id))
        .outerjoin(ClassUser, ClassUser.group_id == Group.group_id)
        .where(Group.class_id == class_id)
        .group_by(Group.group_id)
        .order_by(Group.group_name)
    )
    result = []
    for group, count in rows:
        out = GroupOut.model_validate(group)
        out.student_count = count
        result.append(out)
    return result


@router.post("/{class_id}/groups", response_model=GroupOut, status_code=status.HTTP_201_CREATED)
def create_group(
    class_id: int, data: GroupIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    owned_class(db, class_id, user)
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    group = Group(group_name=data.group_name, group_code=code, class_id=class_id)
    db.add(group)
    db.commit()
    return group


@router.delete("/{class_id}/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_group(
    class_id: int, group_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Delete a group. Its students stay in the class, without a group."""
    owned_class(db, class_id, user)
    group = _group_in_class(db, class_id, group_id)
    in_use = select(AttendanceSession.session_id).where(
        AttendanceSession.group_id == group_id, AttendanceSession.ended_at.is_(None)
    )
    if db.scalar(in_use):
        # Its open session would silently become a whole-class session.
        raise HTTPException(status.HTTP_409_CONFLICT, "End this group's session first")
    db.delete(group)
    db.commit()


# --- Students ---
@router.get("/{class_id}/students", response_model=list[StudentOut])
def list_students(class_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owned_class(db, class_id, user)
    marks: dict[int, dict[int, AttendanceStatus]] = defaultdict(dict)
    for user_id, session_id, value in db.execute(
        select(Attendance.user_id, Attendance.session_id, Attendance.status)
        .join(AttendanceSession, AttendanceSession.session_id == Attendance.session_id)
        .where(AttendanceSession.class_id == class_id)
    ):
        marks[user_id][session_id] = value
    enrolled = with_face(db, class_id)
    rows = db.execute(
        select(User, Group.group_id, Group.group_name)
        .join(ClassUser, ClassUser.user_id == User.user_id)
        .outerjoin(Group, Group.group_id == ClassUser.group_id)
        .where(ClassUser.class_id == class_id)
        .order_by(User.prenom, User.name)
    )
    result = []
    for student, group_id, group_name in rows:
        mine = marks[student.user_id]
        result.append(
            StudentOut(
                **UserOut.model_validate(student).model_dump(),
                group_id=group_id,
                group_name=group_name,
                has_face=student.user_id in enrolled,
                present=sum(m is AttendanceStatus.present for m in mine.values()),
                total=len(mine),
                marks=mine,
            )
        )
    return result


@router.put("/{class_id}/students/{user_id}/group", status_code=status.HTTP_204_NO_CONTENT)
def move_student(
    class_id: int,
    user_id: int,
    data: MoveStudentIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    owned_class(db, class_id, user)
    link = _enrolment(db, class_id, user_id)
    if data.group_id is not None:
        _group_in_class(db, class_id, data.group_id)
    link.group_id = data.group_id
    db.commit()


@router.delete("/{class_id}/students/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_student(
    class_id: int, user_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    owned_class(db, class_id, user)
    db.delete(_enrolment(db, class_id, user_id))
    db.commit()


@router.get("/{class_id}/export")
def export_attendance(class_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cls = owned_class(db, class_id, user)
    return Response(
        attendance_workbook(db, cls),
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="attendance_{class_id}.xlsx"'},
    )


# --- Sessions ---
@router.get("/{class_id}/sessions", response_model=list[SessionOut])
def list_sessions(class_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owned_class(db, class_id, user)
    return db.scalars(
        select(AttendanceSession)
        .where(AttendanceSession.class_id == class_id)
        .order_by(AttendanceSession.started_at.desc())
    ).all()


@router.post("/{class_id}/sessions", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def start_session(
    class_id: int, data: SessionIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    owned_class(db, class_id, user)
    if data.group_id is not None:
        _group_in_class(db, class_id, data.group_id)
    session = AttendanceSession(class_id=class_id, **data.model_dump())
    db.add(session)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This class already has an open session") from None
    return session
