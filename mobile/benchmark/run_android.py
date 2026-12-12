"""Run repeatable offline inference measurements on an explicit adb device."""

import argparse
import hashlib
import json
import re
import shlex
import statistics
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from mobile.benchmark.quality import word_error_counts


_DEVICE_DIR = re.compile(r"/data/local/tmp/quincy-bench\.[A-Za-z0-9]+")
_RSS = re.compile(r"Max RSS \(KiB\):\s*(\d+)")
_WALL = re.compile(r"Real time \(s\):\s*([\d.]+)")
_LOAD = re.compile(r"load time\s*=\s*([\d.]+) ms")


class Android:
    def __init__(self, adb: str, serial: str):
        self.command = [adb, "-s", serial]

    def _run(self, *args, timeout=120):
        result = subprocess.run([*self.command, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", timeout=timeout)
        if result.returncode:
            raise RuntimeError(f"adb {args[0]} failed: {result.stdout.strip()}")
        return result.stdout.strip()

    def shell(self, *args, timeout=120):
        return self._run("shell", shlex.join(args), timeout=timeout)

    def in_directory(self, directory, *args):
        return self.shell("sh", "-c", 'cd "$1" && shift && exec "$@"', "quincy-bench", directory, *args)

    def push(self, path: Path, remote: str):
        self._run("push", str(path), remote)


def _match(pattern, output, caster):
    match = pattern.search(output)
    if match is None:
        raise ValueError(f"Benchmark output is missing {pattern.pattern}:\n{output[-1500:]}")
    return caster(match[1])


def _verify_vision_artifacts(manifest: Path, artifacts: dict[str, Path]) -> dict:
    hashes = json.loads(manifest.read_text())["sha256"]
    for name, path in artifacts.items():
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        if hashes.get(name) != digest:
            raise ValueError(f"Unverified Vision artifact ({name}): {path}. Run prepare_vision verify.")
    return hashes


def _vision(android, remote, args, abi):
    java = args.workspace / "java"
    assets = args.workspace / "assets"
    variants = {
        "onnx_fp32": ("onnx", args.vision_model),
        "litert_fp32": ("litert", assets / "vision-fp32.tflite"),
        "onnx_int8": ("onnx", assets / "vision-int8.onnx"),
        "litert_int8": ("litert", assets / "vision-int8.tflite"),
    }
    artifacts = {name: model for name, (_, model) in variants.items()}
    artifacts["inputs"] = assets / "vision-inputs.f32"
    hashes = _verify_vision_artifacts(assets / "vision-validation.json", artifacts)
    android.push(java / "vision-bench.jar", remote)
    for lib in ("libonnxruntime.so", "libonnxruntime4j_jni.so", "libLiteRt.so"):
        android.push(java / f"jni-{abi}" / lib, remote)
    android.push(artifacts["inputs"], remote)
    runs = {name: [] for name in variants}
    for name, (_, model) in variants.items():
        android.push(model, f"{remote}/{name}.model")
    for _ in range(args.rounds):
        for name, (runtime, model) in variants.items():
            result_path = f"{remote}/{name}.json"
            raw = android.shell(
                "sh", "-c", 'result="$1"; shift; exec "$@" > "$result"', "quincy-bench", result_path,
                "env", f"LD_LIBRARY_PATH={remote}", f"CLASSPATH={remote}/vision-bench.jar",
                "toybox", "time", "-v", "app_process", f"-Djava.library.path={remote}", "/system/bin",
                "quincy.benchmark.VisionBench", runtime, f"{remote}/{name}.model", f"{remote}/vision-inputs.f32",
                str(args.threads), str(args.iterations),
            )
            result = json.loads(android.shell("cat", result_path))
            result["max_rss_kib"] = _match(_RSS, raw, int)
            result["model_bytes"] = model.stat().st_size
            runs[name].append(result)
            print(f"{name}: {result['median_ms']:.3f} ms, {result['active_pss_kib']} KiB PSS", flush=True)
    reference = runs["onnx_fp32"][0]["top1"]
    return {
        name: {**{key: statistics.median(row[key] for row in samples) for key in (
            "load_ms", "first_ms", "median_ms", "p95_ms", "base_pss_kib", "loaded_pss_kib",
            "active_pss_kib", "max_rss_kib", "model_bytes",
        )}, "agrees_with_onnx_fp32": sum(a == b for a, b in zip(samples[0]["top1"], reference, strict=True)),
        "sha256": hashes[name], "input_sha256": hashes["inputs"], "runs": samples}
        for name, samples in runs.items()
    }


def _speech(android, remote, args, abi):
    assets = args.workspace / "assets/speech"
    corpus = json.loads((assets / "corpus.json").read_text())
    clips = corpus["clips"]
    if not clips or not all(re.fullmatch(r"sk-\d{2,}\.wav", row["file"]) for row in clips):
        raise ValueError("Speech manifest must contain prepared clips named sk-NN.wav")
    android.push(args.workspace / f"whisper-{abi}/bin/whisper-cli", f"{remote}/whisper-cli")
    android.shell("chmod", "755", f"{remote}/whisper-cli")
    for row in clips:
        android.push(assets / row["file"], remote)
    results = {}
    for model in args.speech_model:
        android.push(model, f"{remote}/speech.bin")
        measurements = []
        for row in clips:
            source = f"{remote}/{row['file']}"
            output = f"{remote}/{Path(row['file']).stem}"
            raw = android.in_directory(remote, "toybox", "time", "-v", "./whisper-cli", "-ng", "-m", "speech.bin", "-l", "sk",
                                       "-t", str(args.threads), "-nt", "-nf", "-bs", "1", "-bo", "1",
                                       "-ac", str(args.audio_context), "-otxt", "-of", output, "-f", source)
            transcript = android.shell("cat", f"{output}.txt")
            wall = _match(_WALL, raw, float)
            load_ms = _match(_LOAD, raw, float)
            measurements.append({**row, "transcript": transcript, "wall_seconds": wall, "model_load_ms": load_ms,
                                 "rtf": wall / row["seconds"], "max_rss_kib": _match(_RSS, raw, int)})
            print(f"{model.name} {row['file']}: {wall:.2f} s", flush=True)
        quality = word_error_counts([item["reference"] for item in measurements], [item["transcript"] for item in measurements])
        results[model.stem] = {"model_bytes": model.stat().st_size, **quality,
                               "median_wall_seconds": statistics.median(row["wall_seconds"] for row in measurements),
                               "median_load_ms": statistics.median(row["model_load_ms"] for row in measurements),
                               "median_rtf": statistics.median(row["rtf"] for row in measurements),
                               "peak_rss_kib": max(row["max_rss_kib"] for row in measurements), "runs": measurements}
        print(f"{model.name}: {quality['wer']:.1%} WER", flush=True)
    return {"corpus": {name: value for name, value in corpus.items() if name != "clips"},
            "audio_context": args.audio_context, "models": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("vision", "speech", "all"))
    parser.add_argument("--serial", required=True)
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--iterations", type=int, default=300)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--workspace", type=Path, default=Path("output/mobile-benchmark"))
    parser.add_argument("--vision-model", type=Path, default=Path("output/quincyvision/quincyvision-illustration-pilot.onnx"))
    parser.add_argument("--speech-model", type=Path, action="append", default=[])
    parser.add_argument("--audio-context", type=int, default=0, help="Whisper audio context frames; 0 uses the model default")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if min(args.threads, args.iterations, args.rounds) < 1:
        parser.error("threads, iterations and rounds must be positive")
    if not 0 <= args.audio_context <= 1500:
        parser.error("audio context must be between 0 and 1500 frames")
    if args.stage in ("speech", "all") and not args.speech_model:
        parser.error("provide --speech-model for the speech benchmark")
    android = Android(args.adb, args.serial)
    abi = android.shell("getprop", "ro.product.cpu.abi")
    if abi not in ("x86_64", "arm64-v8a"):
        raise ValueError(f"Unsupported Android ABI: {abi}")
    report = {"device": {"name": android.shell("getprop", "ro.product.model"), "abi": abi,
                         "sdk": android.shell("getprop", "ro.build.version.sdk"),
                         "emulator": android.shell("getprop", "ro.kernel.qemu") == "1",
                         "cpus": android.shell("nproc"), "memory": android.shell("grep", "^MemTotal:", "/proc/meminfo"),
                         "airplane_mode": android.shell("settings", "get", "global", "airplane_mode_on") == "1"},
              "threads": args.threads}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    remote = android.shell("mktemp", "-d", "/data/local/tmp/quincy-bench.XXXXXX")
    if not _DEVICE_DIR.fullmatch(remote):
        raise RuntimeError(f"Unexpected device directory: {remote!r}")
    try:
        if args.stage in ("vision", "all"):
            report["vision"] = _vision(android, remote, args, abi)
        if args.stage in ("speech", "all"):
            report["speech"] = _speech(android, remote, args, abi)
    finally:
        android.shell("rm", "-r", remote)
    with TemporaryDirectory(dir=args.report.parent, prefix=".quincy-bench-") as temp:
        staged = Path(temp) / args.report.name
        staged.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        staged.replace(args.report)


if __name__ == "__main__":
    main()
