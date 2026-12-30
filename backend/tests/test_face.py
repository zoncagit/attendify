import base64
from collections import Counter

import cv2
import numpy as np
import pytest
import tensorflow as tf
from sqlalchemy import select

from app.config import Settings, get_settings
from app.models import Attendance, FaceEmbedding
from app.realtime import server
from app.services import face
from app.services.face import FaceError, FaceService, ModelUnavailable, get_face_service


def vector(angle, size=4):
    v = np.zeros(size, dtype="float32")
    v[0], v[1] = np.cos(angle), np.sin(angle)
    return v


def picture():
    ok, data = cv2.imencode(".jpg", np.zeros((120, 160, 3), np.uint8))
    return "data:image/jpeg;base64," + base64.b64encode(data).decode()


@pytest.fixture
def camera(monkeypatch):
    """Stand-in for detection and the model: `camera.faces` is what the camera sees."""

    class Camera:
        faces = []

    service = get_face_service()
    monkeypatch.setattr(service, "detect", lambda image: [(i * 10, 0, 9, 9) for i in range(len(Camera.faces))])
    monkeypatch.setattr(service, "embed", lambda image, boxes: np.stack(Camera.faces))
    return Camera


def state(person):
    return {"token": person.token, "busy": False, "streaks": Counter()}


def enrol(camera, person, angle):
    camera.faces = [vector(angle)]
    server.enrol_face(state(person), [picture()])


def scan(st, sid):
    return sorted((f["status"], f["name"]) for f in server.scan_frame(st, sid, picture())["faces"])


def test_scan_marks_after_two_frames(classroom, camera, db):
    enrol(camera, classroom.ada, 0)
    enrol(camera, classroom.bob, 1.5)
    sid = classroom.start("face", classroom.a)
    teacher = state(classroom.teacher)
    camera.faces = [vector(0.1), vector(1.4)]  # both students in one frame
    assert {s for s, _ in scan(teacher, sid)} == {"confirming"}
    assert scan(teacher, sid) == [("marked", "Ada Test"), ("marked", "Bob Test")]
    assert {s for s, _ in scan(teacher, sid)} == {"already_marked"}
    assert db.scalars(select(Attendance.face_distance)).all() == pytest.approx([0.1, 0.1], abs=0.01)


def test_a_missed_frame_restarts_confirmation(classroom, camera):
    enrol(camera, classroom.ada, 0)
    sid, teacher = classroom.start("face"), state(classroom.teacher)
    assert scan(teacher, sid) == [("confirming", "Ada Test")]
    camera.faces = [vector(3)]
    assert scan(teacher, sid) == [("unknown", None)]
    camera.faces = [vector(0)]
    assert scan(teacher, sid) == [("confirming", "Ada Test")]


def test_ambiguous_and_off_roster_faces_are_not_marked(classroom, camera):
    enrol(camera, classroom.ada, 0)
    enrol(camera, classroom.bob, 0.2)
    enrol(camera, classroom.cyd, 2)
    sid, teacher = classroom.start("face", classroom.a), state(classroom.teacher)
    camera.faces = [vector(0.1)]  # halfway between Ada and Bob
    assert scan(teacher, sid) == [("unknown", None)]
    camera.faces = [vector(2)]  # Cyd is in the other group
    assert scan(teacher, sid) == [("unknown", None)]


def test_scan_permissions(classroom, camera):
    sid = classroom.start("face")
    with pytest.raises(Exception, match="not found"):
        server.scan_frame(state(classroom.ada), sid, picture())
    classroom.teacher("POST", f"/sessions/{sid}/end", 200)
    with pytest.raises(Exception, match="ended"):
        server.scan_frame(state(classroom.teacher), sid, picture())


def test_new_model_needs_new_enrolment(classroom, camera, monkeypatch, db):
    """Embeddings of another model, even of another size, are ignored rather than compared."""
    enrol(camera, classroom.ada, 0)
    assert classroom.ada("GET", "/users/me")["has_face"]
    monkeypatch.setitem(get_face_service().__dict__, "model_id", "another-model")
    assert not classroom.ada("GET", "/users/me")["has_face"]
    camera.faces = [vector(0, size=8)]
    server.enrol_face(state(classroom.bob), [picture()])
    sid = classroom.start("face")
    assert scan(state(classroom.teacher), sid) == [("confirming", "Bob Test")]
    classroom.ada("DELETE", "/users/me/face", 204)
    assert db.scalars(select(FaceEmbedding.user_id)).all() == [classroom.bob.id]


def make_service(path, **kw):
    return FaceService(Settings(_env_file=None, secret_key="x" * 32, face_model_path=path, **kw))


def test_bundled_model_loads():
    service = get_face_service()
    image = np.random.default_rng(0).integers(0, 255, (200, 200, 3), np.uint8)
    out = service.embed(image, [(0, 0, 150, 150), (20, 20, 150, 150)])
    assert out.shape[0] == 2 and np.linalg.norm(out, axis=1) == pytest.approx(1, abs=1e-4)


@pytest.mark.parametrize("name", ["new.keras", "misnamed.h5"])
def test_a_different_model_can_be_dropped_in(tmp_path, name):
    layers = tf.keras.layers
    model = tf.keras.Sequential([layers.Input((112, 96, 3)), layers.GlobalAveragePooling2D(), layers.Dense(512)])
    model.save(tmp_path / "m.keras")
    path = (tmp_path / "m.keras").rename(tmp_path / name)
    service = make_service(path, face_color_order="rgb", face_pixel_range="-1_1")
    out = service.embed(np.full((100, 100, 3), 200, np.uint8), [(0, 0, 80, 80)])
    assert out.shape == (1, 512)
    assert service.model_id != make_service(path).model_id  # preprocessing is part of the identity


def test_missing_or_broken_model_is_reported(tmp_path):
    with pytest.raises(ModelUnavailable):
        make_service(tmp_path / "missing.keras").load()
    (tmp_path / "bad.keras").write_bytes(b"not a model")
    with pytest.raises(ModelUnavailable):
        make_service(tmp_path / "bad.keras").load()


def test_bad_images():
    service = get_face_service()
    for data in ("", "data:image/png;base64,!!!", b"nope"):
        with pytest.raises(FaceError):
            service.embed_single(data)
    with pytest.raises(FaceError, match="No face"):
        service.embed_single(picture())


def test_enrolment_validates_input(classroom):
    for images in (None, [], ["x"] * (get_settings().face_max_photos + 1), [1]):
        with pytest.raises(FaceError):
            server.enrol_face(state(classroom.ada), images)


def test_converted_model_gives_the_same_embeddings(tmp_path, monkeypatch):
    from ai.scripts.convert_model import convert

    monkeypatch.setattr(face, "CONVERTED_MODELS", tmp_path)
    settings = get_settings()
    boxes = [(0, 0, 160, 160), (20, 20, 100, 100)]
    image = np.random.default_rng(3).integers(0, 255, (160, 160, 3), dtype=np.uint8)
    keras = face.FaceService(settings).embed(image, boxes)
    convert(settings.face_model_path)
    service = face.FaceService(settings)
    lite = service.embed(image, boxes)
    assert isinstance(service._model, face.LiteModel)
    assert np.abs(keras - lite).max() < 1e-4
