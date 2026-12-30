import bcrypt
import yaml
from sqlalchemy import func, select

from app import pages
from app.config import BACKEND_DIR, get_settings
from app.models import Attendance, User
from app.services.demo import STUDENT, TEACHER, create_demo


def test_service_worker_lists_existing_files_in_production(client, monkeypatch):
    assert "unregister" in client.get("/sw.js").text
    monkeypatch.setattr(get_settings(), "environment", "production")
    script = client.get("/sw.js").text
    assert "__" not in script and "/scripts/utils.js" in script
    for path in yaml.safe_load(script.split("const FILES = ")[1].split(";")[0]):
        assert (pages.FRONTEND / path[1:]).is_file()
    assert client.get("/dashboard.html").headers["cache-control"] == "no-cache"


def test_demo_accounts(client, db):
    hashed = bcrypt.hashpw(b"demo password", bcrypt.gensalt(4)).decode()
    assert create_demo(db, hashed)
    marks = db.scalar(select(func.count()).select_from(Attendance))
    assert not create_demo(db, hashed)
    assert db.scalar(select(func.count()).select_from(Attendance)) == marks > 100

    def mine(email):
        r = client.post("/api/v1/auth/login", data={"username": email, "password": "demo password"})
        headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return headers, client.get("/api/v1/classes", headers=headers).json()

    headers, teacher = mine(TEACHER)
    assert [c["student_count"] for c in teacher["teaching"]] == [13, 13] and teacher["taking"] == []
    overview = client.get(f"/api/v1/classes/{teacher['teaching'][0]['class_id']}/overview", headers=headers).json()
    assert (overview["class_name"], len(overview["groups"]), len(overview["sessions"])) == ("Physics 101", 2, 8)
    assert all(len(s["marks"]) == 8 for s in overview["students"])

    student_headers, student = mine(STUDENT)
    assert [c["total_sessions"] for c in student["taking"]] == [8, 5]
    url = f"/api/v1/classes/{overview['class_id']}/overview"
    assert client.get(url, headers=student_headers).status_code == 404


def test_render_has_a_valid_demo_password_hash():
    env = yaml.safe_load((BACKEND_DIR.parent / "render.yaml").read_text())["services"][0]["envVars"]
    hashed = next(e["value"] for e in env if e["key"] == "DEMO_PASSWORD_HASH")
    assert not bcrypt.checkpw(b"password", hashed.encode())  # raises if it is malformed
