"""Extract a reproducible Slovak FLEURS test subset without expanding the archive."""

import argparse
import csv
import io
import json
import random
import tarfile
from pathlib import Path, PurePosixPath


_REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"


def _choose(metadata: Path, per_group: int):
    groups = {"FEMALE": [], "MALE": []}
    with metadata.open(encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(row) == 7 and row[-1] in groups and 96000 <= int(row[-2]) <= 192000:
                groups[row[-1]].append(row)
    rng = random.Random(90130)
    selections = []
    used_sentences = set()
    for group in groups.values():
        accepted = 0
        rng.shuffle(group)
        for sentence_id, name, text, _, _, _, category in group:
            if sentence_id in used_sentences:
                continue
            used_sentences.add(sentence_id)
            accepted += 1
            selections.append({"sentence_id": sentence_id, "source_wav": name, "reference": text, "speaker_group": category})
            if accepted == per_group:
                break
        if accepted != per_group:
            raise ValueError("The source does not contain enough distinct test sentences")
    return selections


def _extract(archive: Path, selections: list[dict], dest: Path):
    import soundfile as sf

    by_name = {row["source_wav"]: row for row in selections}
    with tarfile.open(archive, "r|gz") as packed:
        for member in packed:
            key = PurePosixPath(member.name).name
            if key not in by_name or not member.isfile():
                continue
            with packed.extractfile(member) as stream:
                audio = stream.read()
            row = by_name.pop(key)
            samples, rate = sf.read(io.BytesIO(audio), dtype="float32")
            if rate != 16000 or samples.ndim != 1:
                raise ValueError(f"Unsupported WAV format: {key}")
            row["seconds"] = len(samples) / rate
            sf.write(dest / row["file"], samples, rate, subtype="PCM_16")
            if not by_name:
                return
    raise ValueError(f"Missing audio in archive: {sorted(by_name)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--per-group", type=int, default=6)
    args = parser.parse_args()
    if args.per_group < 1:
        parser.error("--per-group must be positive")
    rows = _choose(args.metadata, args.per_group)
    args.output.mkdir(parents=True, exist_ok=True)
    for index, row in enumerate(rows):
        row["file"] = f"sk-{index:02}.wav"
    _extract(args.archive, rows, args.output)
    report = {"source": "Google FLEURS sk_sk test", "revision": _REVISION, "license": "CC BY 4.0",
              "processing": "Selected clips converted from float WAV to 16 kHz mono PCM_16", "clips": rows}
    (args.output / "corpus.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"{len(rows)} clips, {sum(row['seconds'] for row in rows):.1f} seconds")


if __name__ == "__main__":
    main()
