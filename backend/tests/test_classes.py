from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.models import User


def test_overview_counts(classroom):
    assert classroom.teacher("GET", "/classes/tutored") == [
        {"class_id": classroom.id, "class_name": "Maths", "group_count": 2, "student_count": 3}
    ]
    assert classroom.ada("GET", "/classes/tutored") == []
    [enrolled] = classroom.ada("GET", "/classes/enrolled")
    assert (enrolled["group_name"], enrolled["total_sessions"]) == ("A", 0)


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", ""), ("DELETE", ""), ("GET", "/groups"), ("POST", "/groups"), ("GET", "/students"),
        ("DELETE", "/students/2"), ("GET", "/export"), ("GET", "/sessions"), ("POST", "/sessions"),
    ],
)
def test_only_the_teacher_can_manage_a_class(classroom, method, path):
    body = {"json": {"group_name": "x", "method": "qr"}} if method == "POST" else {}
    for outsider in (classroom.ada, classroom.stranger):
        outsider(method, f"/classes/{classroom.id}{path}", 404, **body)


def test_join_rules(classroom):
    code = classroom.b["group_code"]
    classroom.ada("POST", f"/classes/join/{code}", 400)  # already in group A
    classroom.teacher("POST", f"/classes/join/{code}", 400)
    classroom.stranger("POST", "/classes/join/NOPE", 404)
    classroom.stranger("POST", f"/classes/join/{code.lower()}", 200)


def test_deleting_a_group_keeps_its_students(classroom):
    base = f"/classes/{classroom.id}"
    sid = classroom.start("manual", classroom.a)
    classroom.teacher("DELETE", f"{base}/groups/{classroom.a['group_id']}", 409)
    classroom.teacher("POST", f"/sessions/{sid}/end", 200)
    classroom.teacher("DELETE", f"{base}/groups/{classroom.a['group_id']}", 204)
    students = {s["name"]: s["group_name"] for s in classroom.teacher("GET", f"{base}/students")}
    assert students == {"Ada": None, "Bob": None, "Cyd": "B"}
    classroom.teacher("PUT", f"{base}/students/{classroom.ada.id}/group", 204, json={"group_id": classroom.b["group_id"]})


def test_groups_of_other_classes_are_rejected(classroom):
    other = classroom.stranger("POST", "/classes", 201, json={"class_name": "Other"})["class_id"]
    group = {"group_id": classroom.a["group_id"], "method": "qr"}
    classroom.stranger("POST", f"/classes/{other}/sessions", 404, json=group)
    classroom.stranger("DELETE", f"/classes/{other}/groups/{classroom.a['group_id']}", 404)


def test_leave_remove_and_delete(classroom):
    classroom.ada("DELETE", f"/classes/{classroom.id}/leave", 204)
    classroom.teacher("DELETE", f"/classes/{classroom.id}/students/{classroom.bob.id}", 204)
    assert len(classroom.teacher("GET", f"/classes/{classroom.id}/students")) == 1
    classroom.start("manual")
    classroom.teacher("DELETE", f"/classes/{classroom.id}", 204)
    assert classroom.cyd("GET", "/classes/enrolled") == []


def test_excel_export(classroom, db):
    db.get(User, classroom.ada.id).name = "=1+1"
    db.commit()
    sid = classroom.start("manual")
    for student, status in ((classroom.ada, "present"), (classroom.bob, "excused")):
        classroom.teacher("PUT", f"/sessions/{sid}/attendance/{student.id}", 204, json={"status": status})
    classroom.teacher("POST", f"/sessions/{sid}/end", 200)
    r = classroom.teacher("GET", f"/classes/{classroom.id}/export", 200)
    ws = load_workbook(BytesIO(r.content)).active
    rows = {row[0].value: row for row in ws.iter_rows(min_row=2)}
    ada = rows[classroom.ada.id]
    assert ada[1].value == "=1+1" and ada[1].data_type == "s"
    assert [c.value for c in ada[5:]] == ["Present", 1, 0, 0, 1]
    assert [c.value for c in rows[classroom.bob.id][5:]] == ["Excused", 0, 0, 1, None]
    assert [c.value for c in rows[classroom.cyd.id][5:]] == ["Absent", 0, 1, 0, 0]
