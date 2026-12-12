"""Generate the FLUX comparison set using the local Studio weights."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from time import monotonic

from quincy_studio.ai.flux_drawing import _IMAGE_SIZE, _SUBJECTS, _WEIGHTS

CATALOG = Path(__file__).with_name("quincydraw_pilot_catalog.json")
SEED = 51209
CANDIDATES = 4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("weights", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "LD_LIBRARY_PATH": str(args.runtime.resolve().parent)}
    for index, key in enumerate(json.loads(CATALOG.read_text())):
        run = args.out / key
        run.mkdir(exist_ok=True)
        if (run / "run.json").is_file() and all((run / f"candidate_{i}.png").is_file() for i in range(CANDIDATES)):
            continue
        subject = _SUBJECTS.get(key, key.replace("_", " "))
        prompt = (
            "Minimal vector line icon for a child's coloring page, thick smooth uniform black "
            f"continuous contour lines on a pure white background. Draw {subject}. "
            "Centered, side margins. Only the object. No shadow, no hatching, "
            "no text, no coloring, no background, no solid fills."
        )
        command = [str(args.runtime.resolve()), "--backend", "vulkan"]
        for flag, name in _WEIGHTS.items():
            command.extend((flag, str(args.weights.resolve() / name)))
        seed = SEED + index
        command += [
            "--diffusion-fa", "--steps", "4", "--cfg-scale", "1.0", "--sampling-method", "euler",
            "-t", "12", "-W", str(_IMAGE_SIZE), "-H", str(_IMAGE_SIZE),
            "-s", str(seed), "-b", str(CANDIDATES), "-p", prompt, "-o", str(run / "candidate.png"),
        ]
        start = monotonic()
        with (run / "run.log").open("w") as log:
            subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=300)
        if any(not (run / f"candidate_{i}.png").is_file() for i in range(CANDIDATES)):
            raise RuntimeError(f"FLUX did not save four candidates for {key}")
        report = {"seed": seed, "prompt": prompt, "seconds": round(monotonic() - start, 3), "backend": "Vulkan"}
        (run / "run.json").write_text(json.dumps(report, indent=2) + "\n")
        print(key, report["seconds"], flush=True)


if __name__ == "__main__":
    main()
