"""Recognize the original pixels of a photographed drawing without tracing it."""

from __future__ import annotations

import json
import math
from pathlib import Path

from .vision import Recognition


PHOTO_MODEL_NAME = "quincyvision-photo.onnx"
_IMAGE_SIZE = 224


def photo_pixels(path: Path):
    import numpy as np
    from PIL import Image, ImageOps

    try:
        source = Image.open(path)
    except Image.DecompressionBombError as exc:
        raise ValueError("Fotografia je príliš veľká.") from exc
    with source:
        if source.width * source.height > 64_000_000:
            raise ValueError("Fotografia je príliš veľká. Zmenšite ju na najviac 64 megapixelov.")
        image = ImageOps.exif_transpose(source)
        if "A" in image.getbands() or "transparency" in image.info:
            alpha = image.convert("RGBA")
            image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), alpha)
        image = image.convert("RGB").resize((_IMAGE_SIZE, _IMAGE_SIZE), Image.Resampling.BILINEAR)
        pixels = np.asarray(image, dtype=np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[None] / 127.5 - 1)


class OnnxPhotoClassifier:
    """Photo-specific classifier with a learned rejection score."""

    def __init__(self, path: Path):
        import onnxruntime as ort
        from onnxruntime.capi import onnxruntime_pybind11_state as ort_errors

        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        try:
            self._session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        except (ort_errors.Fail, ort_errors.InvalidArgument, ort_errors.InvalidGraph,
                ort_errors.InvalidProtobuf, ort_errors.NoSuchFile, ort_errors.NotImplemented,
                ort_errors.RuntimeException) as exc:
            raise ValueError(f"Model fotografií sa nepodarilo načítať. {exc}") from exc

        inputs = {item.name: item for item in self._session.get_inputs()}
        outputs = {item.name: item for item in self._session.get_outputs()}
        try:
            metadata = self._session.get_modelmeta().custom_metadata_map
            keys = json.loads(metadata["quincy_photo_labels"])
            threshold = float(metadata["quincy_photo_threshold"])
            if (not isinstance(keys, list) or len(keys) < 2
                    or not all(isinstance(value, str) and value for value in keys)
                    or len(set(keys)) != len(keys) or not math.isfinite(threshold) or not 0 < threshold <= 1
                    or set(inputs) != {"pixels"} or inputs["pixels"].shape != [1, 3, _IMAGE_SIZE, _IMAGE_SIZE]
                    or set(outputs) != {"scores", "confidence"}
                    or outputs["scores"].shape != [1, len(keys)] or outputs["confidence"].shape != [1]
                    or any(item.type != "tensor(float)" for item in (*inputs.values(), *outputs.values()))):
                raise ValueError("Invalid photo model interface")
        except (KeyError, ValueError) as exc:
            raise ValueError("Model fotografií má neplatné metadáta.") from exc
        self.class_keys = tuple(keys)
        self.threshold = threshold

    def classify(self, path: Path) -> tuple[str, float]:
        import numpy as np

        scores, confidence = self._session.run(["scores", "confidence"], {"pixels": photo_pixels(path)})
        if scores.shape != (1, len(self.class_keys)) or not np.isfinite(scores).all() or confidence.shape != (1,):
            raise ValueError("Model fotografií vrátil neplatný výsledok.")
        value = float(confidence[0])
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError("Model fotografií vrátil neplatnú istotu.")
        return self.class_keys[int(scores[0].argmax())], value

    def recognize(self, path: Path) -> Recognition:
        label, confidence = self.classify(path)
        reject = confidence < self.threshold
        return Recognition(None if reject else label, confidence, 1 - confidence, reject)
