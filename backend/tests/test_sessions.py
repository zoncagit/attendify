from app.config import get_settings


def qr_token(room, sid):
    return room.teacher("GET", f"/sessions/{sid}/qr", 200)["url"].split("#")[1]


def test_qr_check_in(classroom):
    sid = classroom.start("qr", classroom.a)
    token = {"token": qr_token(classroom, sid)}
    assert classroom.ada("POST", "/sessions/check-in", 200, json=token) == {
        "class_name": "Maths", "already_marked": False,
    }
    assert classroom.ada("POST", "/sessions/check-in", 200, json=token)["already_marked"]
    classroom.cyd("POST", "/sessions/check-in", 403, json=token)  # other group
    classroom.stranger("POST", "/sessions/check-in", 403, json=token)
    classroom.ada("POST", "/sessions/check-in", 400, json={"token": classroom.ada.token})
    assert classroom.statuses(sid) == {"Ada": "present", "Bob": None}

    classroom.teacher("POST", f"/sessions/{sid}/end", 200)
    assert classroom.statuses(sid) == {"Ada": "present", "Bob": "absent"}
    classroom.bob("POST", "/sessions/check-in", 409, json=token)
    classroom.teacher("GET", f"/sessions/{sid}/qr", 409)


def test_qr_code_expires(classroom, monkeypatch):
    monkeypatch.setattr(get_settings(), "qr_token_seconds", -1)
    sid = classroom.start("qr")
    classroom.ada("POST", "/sessions/check-in", 400, json={"token": qr_token(classroom, sid)})


def test_one_open_session_per_class(classroom):
    sid = classroom.start("face")
    classroom.teacher("POST", f"/classes/{classroom.id}/sessions", 409, json={"method": "qr"})
    classroom.teacher("POST", f"/sessions/{sid}/end", 200)
    classroom.teacher("POST", f"/sessions/{sid}/end", 200)  # harmless
    classroom.start("qr")


def test_manual_marks_and_statistics(classroom):
    sid = classroom.start("manual")
    path = f"/sessions/{sid}/attendance"
    classroom.teacher("PUT", f"{path}/{classroom.ada.id}", 204, json={"status": "present"})
    classroom.teacher("PUT", f"{path}/{classroom.stranger.id}", 404, json={"status": "present"})
    classroom.ada("PUT", f"{path}/{classroom.ada.id}", 404, json={"status": "present"})
    classroom.teacher("POST", f"/sessions/{sid}/end", 200)
    classroom.teacher("PUT", f"{path}/{classroom.bob.id}", 204, json={"status": "excused"})

    students = {s["name"]: s for s in classroom.teacher("GET", f"/classes/{classroom.id}/students")}
    assert [(s["present"], s["total"], s["last_status"]) for s in students.values()] == [
        (1, 1, "present"), (0, 1, "excused"), (0, 1, "absent"),
    ]
    assert students["Bob"]["absences"][0]["status"] == "excused"
    [ada] = classroom.ada("GET", "/classes/enrolled")
    assert (ada["attendance_count"], ada["total_sessions"]) == (1, 1)


def test_sessions_are_private_to_the_teacher(classroom):
    sid = classroom.start("qr")
    for path in ("", "/qr"):
        classroom.ada("GET", f"/sessions/{sid}{path}", 404)
    classroom.ada("POST", f"/sessions/{sid}/end", 404)
