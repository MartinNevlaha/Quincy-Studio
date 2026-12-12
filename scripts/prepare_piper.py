"""Prepare the pinned Slovak Lili model for the offline sherpa-onnx runtime."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from shutil import copy2, copytree
from urllib.request import urlopen


VOICE = "sk_SK-lili-medium"
REVISION = "0ca208afc2a2ee102b1e961e72e0a7e4907be3d0"
VOICE_URL = f"https://huggingface.co/rhasspy/piper-voices/resolve/{REVISION}/sk/sk_SK/lili/medium"
UPSTREAM_FILES = {
    f"{VOICE}.onnx": "5e157712483b66d99289e663ca5728bceb4b4e48d84d837c58796b2f9690de16",
    f"{VOICE}.onnx.json": "3dd2ed090b681d8ddd9117c8413d9c8a5b56e6845b7bdcae8e2269447917e464",
    "MODEL_CARD": "adabb92f43f3a02b2312e328731cd2d0161126c028988fa77cd4939cf91253d1",
}
SHERPA_MODEL_SHA256 = "13870791c6c9ac89e9e0f1ac9925d85aca9d9452fb35d5aea6f21b98a5ca1dad"


def verify(path: Path, expected: str) -> None:
    with path.open("rb") as file:
        actual = hashlib.file_digest(file, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"{path}: expected SHA-256 {expected}, got {actual}")


def prepare(upstream: Path, espeak_data: Path, destination: Path) -> None:
    import onnx

    for filename, digest in UPSTREAM_FILES.items():
        verify(upstream / filename, digest)
    if not (espeak_data / "sk_dict").is_file():
        raise FileNotFoundError(f"Slovak eSpeak NG dictionary missing from {espeak_data}")
    config = json.loads((upstream / f"{VOICE}.onnx.json").read_text(encoding="utf-8"))
    model = onnx.load(upstream / f"{VOICE}.onnx")
    onnx.helper.set_model_props(model, {
        "model_type": "vits",
        "comment": "piper",
        "language": "Slovak",
        "voice": config["espeak"]["voice"],
        "has_espeak": "1",
        "n_speakers": str(config["num_speakers"]),
        "sample_rate": str(config["audio"]["sample_rate"]),
    })
    onnx.checker.check_model(model)
    destination.mkdir(parents=True, exist_ok=False)
    onnx.save(model, destination / f"{VOICE}.onnx")
    verify(destination / f"{VOICE}.onnx", SHERPA_MODEL_SHA256)

    # sherpa-onnx 1.13.8 phonemizes Slovak into individual Unicode code points.
    # The source config also includes five multi-character English diphthongs.
    tokens = "".join(
        f"{phoneme} {ids[0]}\n"
        for phoneme, ids in sorted(config["phoneme_id_map"].items())
        if len(phoneme) == 1
    )
    (destination / "tokens.txt").write_text(tokens, encoding="utf-8", newline="\n")
    for filename in (f"{VOICE}.onnx.json", "MODEL_CARD"):
        copy2(upstream / filename, destination / filename)
    copytree(espeak_data, destination / "espeak-ng-data")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path, help="Directory holding the original Piper release files")
    parser.add_argument("espeak_data", type=Path, help="Compiled espeak-ng-data directory")
    parser.add_argument("destination", type=Path, help="New directory for the sherpa-onnx voice")
    parser.add_argument("--download", action="store_true", help="Download the pinned upstream voice")
    args = parser.parse_args()
    if args.download:
        args.upstream.mkdir(parents=True, exist_ok=True)
        for filename, digest in UPSTREAM_FILES.items():
            path = args.upstream / filename
            if not path.exists():
                with urlopen(f"{VOICE_URL}/{filename}", timeout=90) as response:
                    data = response.read()
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError(f"Unexpected checksum returned for {filename}")
                path.write_bytes(data)
    prepare(args.upstream, args.espeak_data, args.destination)


if __name__ == "__main__":
    main()
