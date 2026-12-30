"""Demo accounts with a class to look around in, see DEMO_PASSWORD_HASH."""
import random
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Attendance, AttendanceSession, AttendanceStatus, CheckInMethod, Class, ClassUser, Group, User
from app.security import hash_password

TEACHER = "teacher@demo.example"
STUDENT = "student@demo.example"
NAMES = [
    ("Amel", "Benali"), ("Karim", "Diallo"), ("Lina", "Haddad"), ("Yanis", "Morel"), ("Sara", "Tazi"), ("Omar", "Kaya"),
    ("Ines", "Roche"), ("Noah", "Petit"), ("Maya", "Silva"), ("Adam", "Lopez"), ("Nour", "Said"), ("Hugo", "Martin"),
]
CLASSES = [
    ("Physics 101", ["Waves", "Optics", "Heat", "Motion", "Energy", "Lab work", "Magnetism", "Revision"]),
    ("Mathematics", ["Limits", "Derivatives", "Integrals", "Series", "Vectors"]),
]


def create_demo(db: Session, password_hash: str) -> bool:
    """Create the demo accounts and their classes. Does nothing if they exist."""
    if db.scalar(select(User.user_id).where(User.email.in_([TEACHER, STUDENT])).limit(1)):
        return False
    rng = random.Random(7)
    nobody = hash_password(secrets.token_urlsafe(32))  # the classmates can't log in
    teacher = User(name="Demo", prenom="Teacher", email=TEACHER, password_hash=password_hash)
    students = [User(name="Demo", prenom="Student", email=STUDENT, password_hash=password_hash)]
    for name, prenom in NAMES:
        email = f"{name}.{prenom}@demo.example".lower()
        students.append(User(name=name, prenom=prenom, email=email, password_hash=nobody))
    db.add_all([teacher, *students])
    db.flush()

    today = datetime.now(timezone.utc).replace(hour=9, minute=0, second=0, microsecond=0)
    for title, topics in CLASSES:
        cls = Class(class_name=title, created_by=teacher.user_id)
        db.add(cls)
        db.flush()
        groups = [
            Group(group_name=f"Group {letter}", group_code=secrets.token_hex(4).upper(), class_id=cls.class_id)
            for letter in "AB"
        ]
        db.add_all(groups)
        db.flush()
        for i, student in enumerate(students):
            db.add(ClassUser(class_id=cls.class_id, user_id=student.user_id, group_id=groups[i % 2].group_id))
        for i, topic in enumerate(topics):
            start = today - timedelta(days=3 * (len(topics) - i))
            method = CheckInMethod.qr if i % 3 else CheckInMethod.manual
            session = AttendanceSession(
                class_id=cls.class_id, method=method, topic=topic, started_at=start, ended_at=start + timedelta(minutes=15)
            )
            db.add(session)
            db.flush()
            for student in students:
                chance = rng.random()
                status = (
                    AttendanceStatus.present if chance < 0.86
                    else AttendanceStatus.absent if chance < 0.95
                    else AttendanceStatus.excused
                )
                db.add(
                    Attendance(
                        session_id=session.session_id,
                        user_id=student.user_id,
                        status=status,
                        method=method if status is AttendanceStatus.present else None,
                        marked_at=start,
                    )
                )
    db.commit()
    return True
