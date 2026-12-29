"""Tests run against a real PostgreSQL database, whose name must end in _test."""
import os
from pathlib import Path

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://attendify:attendify@localhost:5432/attendify_test"
)
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-123"
os.environ["ENVIRONMENT"] = "development"
os.environ["PUBLIC_URL"] = "http://testserver"
os.environ["SMTP_SERVER"] = ""
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database import Base, SessionLocal, engine
from app.main import api
from app.models import User
from app.routers import auth
from app.security import create_access_token
from app.services import rate_limit

assert engine.url.database.endswith("_test"), "refusing to run tests on a database not named *_test"


@pytest.fixture(scope="session", autouse=True)
def schema():
    config = Config(Path(__file__).parents[1] / "alembic.ini")
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
def clean():
    rate_limit.reset()
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as db:
        db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client():
    with TestClient(api) as c:
        yield c


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(auth, "send_email", lambda to, subject, body: sent.append((to, body)))
    return sent


class Person:
    """A user with an API client that is logged in as them."""

    def __init__(self, client, user):
        self.id, self.name = user.user_id, user.full_name
        self.token = create_access_token(user)
        self._client = client

    def __call__(self, method, path, expect=None, **kw):
        r = self._client.request(method, f"/api/v1{path}", headers={"Authorization": f"Bearer {self.token}"}, **kw)
        if expect is not None:
            assert r.status_code == expect, r.text
        is_json = r.content and r.headers.get("content-type") == "application/json"
        return r.json() if is_json else r


@pytest.fixture
def person(client, db):
    def make(name):
        user = User(name=name, prenom="Test", email=f"{name.lower()}@example.com", password_hash="x")
        db.add(user)
        db.commit()
        return Person(client, user)

    return make


@pytest.fixture
def classroom(person):
    """A teacher with a class of two groups: Ada and Bob in A, Cyd in B."""

    class Room:
        teacher, ada, bob, cyd, stranger = (person(n) for n in ("Teacher", "Ada", "Bob", "Cyd", "Stranger"))

    room = Room()
    room.id = room.teacher("POST", "/classes", 201, json={"class_name": "Maths"})["class_id"]
    room.a, room.b = (
        room.teacher("POST", f"/classes/{room.id}/groups", 201, json={"group_name": n}) for n in "AB"
    )
    for student, group in ((room.ada, room.a), (room.bob, room.a), (room.cyd, room.b)):
        student("POST", f"/classes/join/{group['group_code']}", 200)

    def start(method, group=None):
        body = {"method": method, "group_id": group and group["group_id"]}
        return room.teacher("POST", f"/classes/{room.id}/sessions", 201, json=body)["session_id"]

    room.start = start
    room.statuses = lambda sid: {
        e["name"].split()[0]: e["status"] for e in room.teacher("GET", f"/sessions/{sid}", 200)["roster"]
    }
    return room
