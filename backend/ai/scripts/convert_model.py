"""Convert the models in ai/model/ so that they run without TensorFlow.

The weights stay as they are. Fails if a converted model gives other results.

    python ai/scripts/convert_model.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np
import tensorflow as tf
from tensorflow.python.framework.convert_to_constants import convert_variables_to_constants_v2

from app.config import BACKEND_DIR
from app.services.face import LiteModel, converted_path, load_keras_model


def convert(source: Path) -> Path:
    model = load_keras_model(source)
    # Models that take any size are used at 160 x 160, like in FaceService.
    shape = [1, model.input_shape[1] or 160, model.input_shape[2] or 160, 3]
    run = tf.function(lambda x: model(x, training=False)).get_concrete_function(tf.TensorSpec(shape, tf.float32))
    data = tf.lite.TFLiteConverter.from_concrete_functions([convert_variables_to_constants_v2(run)]).convert()
    target = converted_path(source)
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(data)

    images = np.random.default_rng(0).random((4, *shape[1:]), dtype="float32")
    expected = np.concatenate([np.asarray(model(images[i : i + 1], training=False)) for i in range(4)])
    actual = LiteModel(target)(images)
    difference = np.abs(actual - expected).max() / np.abs(expected).max()
    if not difference < 1e-3:
        target.unlink()
        raise SystemExit(f"{source.name}: the converted model gives other results (difference {difference})")
    print(f"{source.name}: converted, largest difference {difference:.1e}")
    return target


if __name__ == "__main__":
    for path in sorted((BACKEND_DIR / "ai/model").iterdir()):
        if path.suffix in {".keras", ".h5", ".hdf5"}:
            convert(path)
