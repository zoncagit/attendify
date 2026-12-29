from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Attendance, AttendanceSession, AttendanceStatus, Class, ClassUser, Group, User


def _write(ws, row: int, column: int, value) -> None:
    cell = ws.cell(row=row, column=column, value=value)
    if isinstance(value, str):
        cell.data_type = "s"  # never let a name like "=1+1" become a formula


def attendance_workbook(db: Session, cls: Class) -> bytes:
    """One row per student, one column per finished session."""
    sessions = db.scalars(
        select(AttendanceSession)
        .where(AttendanceSession.class_id == cls.class_id, AttendanceSession.ended_at.is_not(None))
        .order_by(AttendanceSession.started_at)
    ).all()
    students = db.execute(
        select(User, Group.group_name)
        .join(ClassUser, ClassUser.user_id == User.user_id)
        .outerjoin(Group, Group.group_id == ClassUser.group_id)
        .where(ClassUser.class_id == cls.class_id)
        .order_by(User.prenom, User.name)
    ).all()
    marks = {
        (a.session_id, a.user_id): a.status
        for a in db.scalars(select(Attendance).where(Attendance.session_id.in_([s.session_id for s in sessions])))
    }

    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"
    headers = ["ID", "First name", "Last name", "Email", "Group"]
    headers += [_label(s.started_at, s.topic) for s in sessions]
    headers += ["Present", "Absent", "Excused", "Attendance rate"]
    for column, header in enumerate(headers, 1):
        _write(ws, 1, column, header)
        ws.cell(row=1, column=column).font = Font(bold=True)
        ws.column_dimensions[get_column_letter(column)].width = min(max(len(header) + 2, 12), 40)

    for row, (user, group) in enumerate(students, 2):
        statuses = [marks.get((s.session_id, user.user_id)) for s in sessions]
        counts = [statuses.count(x) for x in (AttendanceStatus.present, AttendanceStatus.absent, AttendanceStatus.excused)]
        values = [user.user_id, user.name, user.prenom, user.email, group or ""]
        values += [s.value.capitalize() if s else "" for s in statuses]
        # Excused absences don't count against the student.
        expected = counts[0] + counts[1]
        values += [*counts, counts[0] / expected if expected else None]
        for column, value in enumerate(values, 1):
            _write(ws, row, column, value)
        ws.cell(row=row, column=len(values)).number_format = "0%"
    ws.freeze_panes = "D2"

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _label(started: datetime, topic: str | None) -> str:
    date = started.strftime("%Y-%m-%d %H:%M UTC")
    return f"{date} - {topic}" if topic else date
