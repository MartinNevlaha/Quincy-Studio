"""Convert the image-pilot network and validate its two Android model formats."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnxruntime.quantization import CalibrationDataReader, QuantFormat, QuantType, quantize_static


def _digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _conversion_receipt(model: Path, dest: Path, files: tuple[str, ...]) -> dict:
    return {"source": _digest(model), "fixtures": _digest(dest / "vision-fixtures.npz"),
            "artifacts": {name: _digest(dest / name) for name in files}}


_FORMATS = {"onnx": ("vision-int8.onnx",), "tflite": ("vision-fp32.tflite", "vision-int8.tflite")}


def _fixtures(project: Path, dest: Path):
    from output.quincyvision.compare_image_input import read_image

    root = project / "output/quincyvision"
    previous = json.loads((root / "flux-original-image-manifest.json").read_text())["items"]
    fresh = json.loads((root / "illustrations/manifest.json").read_text())["items"]
    openmoji = json.loads((root / "openmoji/manifest.json").read_text())["items"]
    calibration = [read_image(root.parent / row["path"]) for row in previous if row["split"] == "candidate_training"]
    calibration += [read_image(root / "illustrations" / row["path"]) for row in fresh if row["split"] == "candidate_training"]
    validation = [("FLUX", row["class_key"], read_image(root / "illustrations" / row["path"]))
                  for row in fresh if row["split"] == "independent_test"]
    validation += [("OpenMoji", row["clean_label"], read_image(root / "openmoji" / row["path"])) for row in openmoji]
    samples = np.stack([item[2] for item in validation]).astype(np.float32) / 255
    np.savez(dest / "vision-fixtures.npz", calibration=np.stack(calibration).astype(np.float32) / 255,
             test=samples, labels=[item[1] for item in validation], source=[item[0] for item in validation])
    samples[[0, 8, 16, 24, 32, 40, 48, 56]].astype("<f4").tofile(dest / "vision-inputs.f32")


class _RepresentativeInputs(CalibrationDataReader):
    def __init__(self, examples):
        self.samples = iter(examples)

    def get_next(self):
        example = next(self.samples, None)
        return {"rgb_ink": example[None]} if example is not None else None


def _quantize_onnx(model: Path, dest: Path, inputs):
    quantize_static(model, dest / "vision-int8.onnx", _RepresentativeInputs(inputs),
                    quant_format=QuantFormat.QDQ, activation_type=QuantType.QInt8, weight_type=QuantType.QInt8,
                    per_channel=True)


def _quantize_tflite(model: Path, dest: Path, inputs):
    import tensorflow as tf

    graph = onnx.load(model).graph
    expected = ["Conv", "Relu", "MaxPool"] * 4 + ["Flatten", "Gemm"]
    if [node.op_type for node in graph.node] != expected:
        raise ValueError("unexpected QuincyVision architecture")
    weights = {entry.name: onnx.numpy_helper.to_array(entry) for entry in graph.initializer}
    conv = [(tf.constant(weights[node.input[1]].transpose(2, 3, 1, 0)), tf.constant(weights[node.input[2]]))
            for node in graph.node if node.op_type == "Conv"]
    dense = graph.node[-1]
    kernel = tf.constant(weights[dense.input[1]].T)
    bias = tf.constant(weights[dense.input[2]])

    @tf.function(input_signature=[tf.TensorSpec([1, 3, 32, 32], tf.float32, name="rgb_ink")])
    def infer(x):
        x = tf.transpose(x, [0, 2, 3, 1])
        for matrix, offset in conv:
            x = tf.nn.conv2d(x, matrix, 1, "SAME")
            x = tf.nn.max_pool2d(tf.nn.relu(tf.nn.bias_add(x, offset)), 2, 2, "VALID")
        x = tf.reshape(tf.transpose(x, [0, 3, 1, 2]), [1, 512])
        return tf.matmul(x, kernel) + bias

    concrete = infer.get_concrete_function()
    converter = tf.lite.TFLiteConverter.from_concrete_functions([concrete])
    (dest / "vision-fp32.tflite").write_bytes(converter.convert())
    converter = tf.lite.TFLiteConverter.from_concrete_functions([concrete])
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    converter.representative_dataset = lambda: ([sample[None]] for sample in inputs)
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    (dest / "vision-int8.tflite").write_bytes(converter.convert())


def _verify(model: Path, dest: Path, fixtures):
    import tensorflow as tf

    for engine, files in _FORMATS.items():
        receipt = json.loads((dest / f"conversion-{engine}.json").read_text())
        if receipt != _conversion_receipt(model, dest, files):
            raise ValueError(f"{engine} conversion does not match the source model, fixtures or artifacts")
    keys = json.loads({p.key: p.value for p in onnx.load(model).metadata_props}["quincy_vision_image_labels"])
    tensor = fixtures["test"]
    truth = fixtures["labels"]

    def evaluate_onnx(path):
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        return np.stack([session.run(["logits"], {"rgb_ink": value[None]})[0][0] for value in tensor])

    def evaluate_lite(path):
        interpreter = tf.lite.Interpreter(model_path=str(path), num_threads=2)
        interpreter.allocate_tensors()
        input_index = interpreter.get_input_details()[0]["index"]
        output_index = interpreter.get_output_details()[0]["index"]
        results = []
        for value in tensor:
            interpreter.set_tensor(input_index, value[None])
            interpreter.invoke()
            results.append(interpreter.get_tensor(output_index)[0])
        return np.stack(results)

    reference = evaluate_onnx(model)
    lite_floats = evaluate_lite(dest / "vision-fp32.tflite")
    np.testing.assert_allclose(lite_floats, reference, rtol=2e-4, atol=5e-4)
    results = {}
    for name, scores, file in (
        ("onnx_fp32", reference, model), ("onnx_int8", evaluate_onnx(dest / "vision-int8.onnx"), dest / "vision-int8.onnx"),
        ("litert_fp32", lite_floats, dest / "vision-fp32.tflite"),
        ("litert_int8", evaluate_lite(dest / "vision-int8.tflite"), dest / "vision-int8.tflite"),
    ):
        predicted = np.take(keys, scores.argmax(axis=1))
        results[name] = {"size_bytes": file.stat().st_size, "agrees_with_onnx_fp32": int((reference.argmax(1) == scores.argmax(1)).sum())}
        for source in ("FLUX", "OpenMoji"):
            mask = fixtures["source"] == source
            results[name][source] = {"samples": int(mask.sum()), "correct": int((predicted[mask] == truth[mask]).sum())}
    results["sha256"] = {"onnx_fp32": _digest(model), "onnx_int8": _digest(dest / "vision-int8.onnx"),
                         "litert_fp32": _digest(dest / "vision-fp32.tflite"), "litert_int8": _digest(dest / "vision-int8.tflite"),
                         "inputs": _digest(dest / "vision-inputs.f32")}
    (dest / "vision-validation.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("fixtures", "onnx", "tflite", "verify"))
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    model = args.project / "output/quincyvision/quincyvision-illustration-pilot.onnx"
    if args.stage == "fixtures":
        _fixtures(args.project, args.output)
    else:
        with np.load(args.output / "vision-fixtures.npz") as fixtures:
            if args.stage == "onnx":
                _quantize_onnx(model, args.output, fixtures["calibration"])
            elif args.stage == "tflite":
                _quantize_tflite(model, args.output, fixtures["calibration"])
            else:
                _verify(model, args.output, fixtures)
            if args.stage in _FORMATS:
                receipt = _conversion_receipt(model, args.output, _FORMATS[args.stage])
                (args.output / f"conversion-{args.stage}.json").write_text(json.dumps(receipt, indent=2) + "\n")


if __name__ == "__main__":
    main()
