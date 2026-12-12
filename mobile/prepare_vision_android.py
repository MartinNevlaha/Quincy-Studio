"""Install the verified QuincyVision INT8 model and LiteRT Android runtime."""

import argparse
import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

import onnx


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_NAME = "litert-2.1.4.aar"
RUNTIME_SHA256 = "29ce4fdc362306f3793b910d759d93867a5c2204bb890ac5f9410c62c3f7482a"
SOURCE_NAME = "quincyvision-illustration-pilot.onnx"
MODEL_NAME = "vision-int8.tflite"
PREPROCESSING = (
    "white_composite, foreground_crop, aspect_fit_52_in_64, invert_rgb, "
    "area_downsample_32, divide_255"
)


def sha256(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def calibration(model: Path) -> dict:
    from quincy_studio.authoring.knowledge import quickdraw_categories

    graph = onnx.load(model)
    metadata = {entry.key: entry.value for entry in graph.metadata_props}
    classes = json.loads(metadata["quincy_vision_image_labels"])
    temperature = float(metadata["quincy_vision_image_temperature"])
    threshold = float(metadata["quincy_vision_image_threshold"])
    class_names = {category.key: category.name_sk for category in quickdraw_categories()}
    if (
        metadata["preprocessing"] != PREPROCESSING
        or len(classes) != 345
        or len(set(classes)) != len(classes)
        or set(classes) != set(class_names)
        or not math.isfinite(temperature)
        or temperature <= 0
        or not 0 < threshold <= 1
    ):
        raise ValueError("Unexpected QuincyVision class list, calibration or preprocessing")
    return {
        "labels": [class_names[key] for key in classes],
        "temperature": temperature,
        "threshold": threshold,
    }


def prepare(app: Path, source: Path, benchmark: Path) -> None:
    assets = benchmark / "assets"
    runtime = benchmark / "deps" / RUNTIME_NAME
    model = assets / MODEL_NAME
    conversion = json.loads((assets / "conversion-tflite.json").read_text())
    verification = json.loads((assets / "vision-validation.json").read_text())
    source_hash = sha256(source)
    model_hash = sha256(model)
    if (
        source_hash != conversion["source"]
        or source_hash != verification["sha256"]["onnx_fp32"]
        or model_hash != conversion["artifacts"][MODEL_NAME]
        or model_hash != verification["sha256"]["litert_int8"]
        or sha256(runtime) != RUNTIME_SHA256
    ):
        raise ValueError("Model or LiteRT artifact differs from the verified Android benchmark")
    metadata = calibration(source)

    destination = app / "src/main/assets/vision"
    destination.mkdir(parents=True, exist_ok=True)
    libs = app / "libs"
    libs.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(model, destination / "model.tflite")
    shutil.copyfile(runtime, libs / RUNTIME_NAME)
    (destination / "calibration.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Installed {len(metadata['labels'])} calibrated QuincyVision classes in {destination}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, default=ROOT / "mobile/quincy_mobile/android/app")
    parser.add_argument("--source", type=Path, default=ROOT / "output/quincyvision" / SOURCE_NAME)
    parser.add_argument("--benchmark", type=Path, default=ROOT / "output/mobile-benchmark")
    args = parser.parse_args()
    try:
        prepare(args.app, args.source, args.benchmark)
    except (OSError, KeyError, ValueError) as error:
        parser.exit(1, f"Unable to prepare Android vision assets: {error}\n")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    main()
