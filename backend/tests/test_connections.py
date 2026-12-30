"""The app over a real port: Socket.IO and calls from other origins."""
import asyncio
import socket
import threading
import time

import httpx
import pytest
import socketio
import uvicorn

from app.config import Settings
from app.main import app

LIVE_SERVER = "http://127.0.0.1:5502"


@pytest.fixture(scope="module")
def url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)


def call(url, token, event, data, origin=None):
    async def go():
        async with socketio.AsyncSimpleClient() as client:
            headers = {"Origin": origin or url}
            await client.connect(url, headers=headers, auth={"token": token}, transports=["websocket"])
            return await client.call(event, data, timeout=30)

    return asyncio.run(go())


@pytest.mark.parametrize("origin", [None, LIVE_SERVER])
def test_socket_answers(url, person, origin):
    reply = call(url, person("Ada").token, "setup_face", {"images": [b"junk"]}, origin)
    assert reply == {"ok": False, "message": "The image could not be read."}


def test_long_polling_fallback(url):
    """What Socket.IO uses where WebSockets are blocked."""
    def handshake(origin):
        return httpx.get(f"{url}/socket.io/", params={"EIO": 4, "transport": "polling"}, headers={"Origin": origin})

    assert handshake(url).status_code == handshake(LIVE_SERVER).status_code == 200
    assert handshake("https://evil.example").status_code == 400


def test_socket_refuses_bad_tokens_and_foreign_origins(url, person):
    with pytest.raises(socketio.exceptions.ConnectionError):
        call(url, "bad", "setup_face", {})
    with pytest.raises(socketio.exceptions.ConnectionError):
        call(url, person("Ada").token, "setup_face", {}, origin="https://evil.example")


def test_api_from_a_preview_server(url):
    def allowed(origin):
        r = httpx.post(f"{url}/api/v1/auth/login", data={"username": "a", "password": "b"}, headers={"Origin": origin})
        assert r.status_code == 401
        return r.headers.get("access-control-allow-origin")

    assert allowed(LIVE_SERVER) == LIVE_SERVER
    assert allowed("https://evil.example") is None


def test_production_only_allows_configured_origins():
    s = Settings(
        _env_file=None, environment="production", secret_key="x" * 32, smtp_server="mail",
        public_url="https://attend.example", cors_origins=["https://other.example"],
    )
    env = {"HTTP_HOST": "internal:8000"}
    assert not s.allows_socket(LIVE_SERVER, env)
    assert s.allows_socket("https://attend.example", env)
    assert s.allows_socket("https://other.example", env)


def test_health(url):
    assert httpx.get(f"{url}/health").json()["face_recognition"] in {"loading", "ready"}
