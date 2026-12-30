"""Face detection (OpenCV) and embeddings (Keras).

A model converted by ai/scripts/convert_model.py runs without TensorFlow, with
the same results and a fraction of the memory.

To change the model, replace the file or set FACE_MODEL_PATH. The input size is
read from the model; FACE_COLOR_ORDER and FACE_PIXEL_RANGE must match how it was
trained. It has to output one embedding vector per face.
"""
import base64
import binascii
import hashlib
import logging
import shutil
import tempfile
import zipfile
from functools import cached_property, lru_cache
from pathlib import Path
from threading import Lock

import cv2
import numpy as np

from app.config import BACKEND_DIR, Settings, get_settings

logger = logging.getLogger(__name__)

CONVERTED_MODELS = BACKEND_DIR / "ai/converted"
MAX_IMAGE_BYTES = 3_000_000
MAX_IMAGE_SIDE = 4096
MIN_FACE = 60  # pixels


class FaceError(Exception):
    """A problem the user can be told about."""


class ModelUnavailable(FaceError):
    pass


def load_keras_model(path: Path):
    """Load a Keras model, whatever its extension says it is.

    Keras picks its loader from the extension, but the format is what matters:
    `.keras` files are zip archives and older models are HDF5.
    """
    import h5py
    import tensorflow as tf

    @tf.keras.utils.register_keras_serializable(package="attendify")
    class L2Normalization(tf.keras.layers.Layer):
        def call(self, inputs):
            return tf.math.l2_normalize(inputs, axis=1)

    if zipfile.is_zipfile(path):
        suffix = ".keras"
    elif h5py.is_hdf5(path):
        suffix = ".h5"
    else:
        raise ValueError(f"{path} is neither a .keras archive nor an HDF5 model")

    def load(p: Path):
        return tf.keras.models.load_model(p, custom_objects={"L2Normalization": L2Normalization}, compile=False)

    if path.suffix == suffix:
        return load(path)
    with tempfile.TemporaryDirectory() as tmp:
        # A copy, because Windows doesn't let normal users create symlinks.
        copy = Path(tmp) / f"model{suffix}"
        shutil.copyfile(path, copy)
        return load(copy)


def converted_path(model_path: Path) -> Path:
    """Where the converted copy of a model is. Named after its contents, so it can't be outdated."""
    with model_path.open("rb") as f:
        return CONVERTED_MODELS / f"{hashlib.file_digest(f, 'sha256').hexdigest()[:32]}.tflite"


class LiteModel:
    """A converted model, used like the Keras one."""

    def __init__(self, path: Path):
        from ai_edge_litert.interpreter import Interpreter

        self._interpreter = Interpreter(str(path), num_threads=1)
        self._interpreter.allocate_tensors()
        self._input = self._interpreter.get_input_details()[0]
        self._output = self._interpreter.get_output_details()[0]
        self.input_shape = tuple(int(n) for n in self._input["shape"])
        self.output_shape = tuple(int(n) for n in self._output["shape"])

    def __call__(self, batch: np.ndarray, training: bool = False) -> np.ndarray:
        out = []
        for face in batch:
            self._interpreter.set_tensor(self._input["index"], face[None])
            self._interpreter.invoke()
            out.append(self._interpreter.get_tensor(self._output["index"])[0].copy())
        return np.stack(out)


def decode_image(data: str | bytes) -> np.ndarray:
    """Decode raw image bytes or a base64 data URL into a BGR image."""
    if isinstance(data, str):
        try:
            data = base64.b64decode(data.partition(",")[2] or data, validate=True)
        except (binascii.Error, ValueError):
            raise FaceError("The image could not be read.") from None
    if len(data) > MAX_IMAGE_BYTES:
        raise FaceError("The image is too large.")
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if image is None or max(image.shape[:2]) > MAX_IMAGE_SIDE:
        raise FaceError("The image could not be read.")
    return image


class FaceService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = Lock()
        self._model = None
        self._cascade = None
        self.status = "loading"  # then "ready" or "unavailable"

    @cached_property
    def model_id(self) -> str:
        """Identifies the model and its preprocessing. Changes when either does."""
        s = self.settings
        if not s.face_model_path.is_file():
            raise ModelUnavailable("Face recognition is not available: no model is installed.")
        with s.face_model_path.open("rb") as f:
            h = hashlib.file_digest(f, "sha256")
        h.update(f"{s.face_color_order}|{s.face_pixel_range}".encode())
        return h.hexdigest()[:32]

    def load(self) -> None:
        """Load the model if needed. Raises ModelUnavailable."""
        with self._lock:
            if self._model is not None:
                return
            try:
                self.model_id  # noqa: B018 - checks that the file exists
                path = self.settings.face_model_path
                converted = converted_path(path)
                model = LiteModel(converted) if converted.is_file() else load_keras_model(path)
                shape = model.input_shape
                if len(shape) != 4 or shape[3] != 3 or len(model.output_shape) != 2:
                    raise ValueError(f"unexpected shapes: {shape} -> {model.output_shape}")
            except ModelUnavailable:
                self.status = "unavailable"
                raise
            except Exception:
                self.status = "unavailable"
                logger.exception("Could not load face model %s", self.settings.face_model_path)
                raise ModelUnavailable("Face recognition is not available: the model could not be loaded.") from None
            self._size = (shape[2] or 160, shape[1] or 160)
            self._model = model
            self.status = "ready"
            logger.info("Loaded face model %s, input %s, output %s", self.model_id, shape, model.output_shape)

    def detect(self, image: np.ndarray) -> list[tuple[int, int, int, int]]:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        with self._lock:  # CascadeClassifier is not thread-safe
            if self._cascade is None:
                self._cascade = cv2.CascadeClassifier(str(self.settings.face_cascade_path))
            boxes = self._cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(MIN_FACE, MIN_FACE))
        return [tuple(int(v) for v in box) for box in boxes]

    def embed(self, image: np.ndarray, boxes: list[tuple[int, int, int, int]]) -> np.ndarray:
        """One L2-normalised embedding per box."""
        self.load()
        crops = np.stack([cv2.resize(image[y : y + h, x : x + w], self._size) for x, y, w, h in boxes])
        if self.settings.face_color_order == "rgb":
            crops = crops[..., ::-1]
        batch = crops.astype("float32")
        if self.settings.face_pixel_range == "0_1":
            batch /= 255.0
        elif self.settings.face_pixel_range == "-1_1":
            batch = batch / 127.5 - 1.0
        with self._lock:
            out = np.asarray(self._model(batch, training=False), dtype="float32")
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        if not np.isfinite(out).all() or (norms < 1e-9).any():
            raise FaceError("The face could not be processed. Please try again.")
        return out / norms

    def embed_single(self, data: str | bytes) -> np.ndarray:
        """Embedding of the only face in an image, for enrolment."""
        image = decode_image(data)
        boxes = self.detect(image)
        if not boxes:
            raise FaceError("No face found. Face the camera in good light.")
        if len(boxes) > 1:
            raise FaceError("More than one face found. Only you should be in the picture.")
        return self.embed(image, boxes)[0]


@lru_cache
def get_face_service() -> FaceService:
    return FaceService(get_settings())


def current_model_id() -> str | None:
    try:
        return get_face_service().model_id
    except ModelUnavailable:
        return None
