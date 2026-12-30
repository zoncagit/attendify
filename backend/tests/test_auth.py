import re

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings

SIGNUP = {"name": "Ada", "prenom": "Lovelace", "email": "Ada@Example.com", "password": "correct horse"}
AUTH = "/api/v1/auth"


def code_in(mail):
    return re.search(r"\b\d{6}\b", mail[1]).group()


def register(client, outbox):
    r = client.post(f"{AUTH}/signup", json=SIGNUP)
    assert r.status_code == 200, r.text
    code = code_in(outbox[-1])
    assert code not in r.text
    return client.post(f"{AUTH}/verify", json={"email": SIGNUP["email"], "verification_code": code})


def login(client, password=SIGNUP["password"]):
    return client.post(f"{AUTH}/login", data={"username": "ada@example.com", "password": password})


def test_signup_verify_login(client, outbox):
    r = register(client, outbox)
    assert r.status_code == 200, r.text
    me = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).json()
    assert (me["email"], me["has_face"]) == ("ada@example.com", False)
    assert login(client).status_code == 200
    assert login(client, "wrong password").status_code == 401
    assert client.post(f"{AUTH}/signup", json=SIGNUP).status_code == 400


def test_code_locks_after_five_wrong_attempts(client, outbox):
    client.post(f"{AUTH}/signup", json=SIGNUP)
    good = code_in(outbox[-1])
    bad = "000000" if good != "000000" else "111111"
    for _ in range(5):
        r = client.post(f"{AUTH}/verify", json={"email": SIGNUP["email"], "verification_code": bad})
        assert r.status_code == 400
    r = client.post(f"{AUTH}/verify", json={"email": SIGNUP["email"], "verification_code": good})
    assert r.status_code == 400
    # A new code works again, the old one doesn't.
    client.post(f"{AUTH}/resend-verification", json={"email": SIGNUP["email"]})
    r = client.post(f"{AUTH}/verify", json={"email": SIGNUP["email"], "verification_code": code_in(outbox[-1])})
    assert r.status_code == 200


def test_password_reset(client, outbox):
    old = register(client, outbox).json()["access_token"]
    known = client.post(f"{AUTH}/request-password-reset", json={"email": "ada@example.com"})
    mails = len(outbox)
    unknown = client.post(f"{AUTH}/request-password-reset", json={"email": "nobody@example.com"})
    assert known.json() == unknown.json() and len(outbox) == mails
    token = re.search(r"token=(\S+)", outbox[-1][1]).group(1)
    body = {"token": token, "new_password": "a brand new one"}
    assert client.post(f"{AUTH}/reset-password", json=body).status_code == 200
    assert client.post(f"{AUTH}/reset-password", json=body).status_code == 400  # single use
    assert login(client).status_code == 401
    assert login(client, "a brand new one").status_code == 200
    # Tokens from before the reset stop working.
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {old}"}).status_code == 401


def test_login_is_rate_limited(client):
    codes = [login(client).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


def test_password_limits(client):
    for password in ("short", "x" * 73):
        assert client.post(f"{AUTH}/signup", json={**SIGNUP, "password": password}).status_code == 422


def test_qr_token_is_not_an_access_token(client, classroom):
    from app.security import create_qr_token

    token = create_qr_token(classroom.ada.id)
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_production_needs_smtp():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", secret_key="x" * 32, smtp_server="")


def test_secret_key_rules():
    assert len(Settings(_env_file=None, secret_key="").secret_key.get_secret_value()) >= 32
    for environment, key in (("development", "short"), ("production", "")):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, environment=environment, secret_key=key, smtp_server="mail")


def test_signup_without_email_verification(client, outbox, monkeypatch):
    monkeypatch.setattr(get_settings(), "email_verification", False)
    person = {"name": "Ada", "prenom": "L", "email": "ada@example.com", "password": "Passw0rd!x"}
    reply = client.post("/api/v1/auth/signup", json=person)
    assert reply.status_code == 200 and outbox == []
    headers = {"Authorization": f"Bearer {reply.json()['access_token']}"}
    assert client.get("/api/v1/users/me", headers=headers).json()["email"] == "ada@example.com"
    assert client.post("/api/v1/auth/signup", json=person).status_code == 400


def test_settings_on_a_host(monkeypatch):
    monkeypatch.delenv("PUBLIC_URL")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://attendify.example")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db/attendify")
    s = Settings(_env_file=None, environment="production", secret_key="x" * 44, email_verification=False)
    assert s.public_url == "https://attendify.example"
    assert s.database_url == "postgresql+psycopg://u:p@db/attendify"
    monkeypatch.setenv("PUBLIC_URL", "https://own.example")
    assert Settings(_env_file=None).public_url == "https://own.example"
