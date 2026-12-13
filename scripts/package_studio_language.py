"""Build Studio's public voice and lettering resource without copying any stock media."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quincy_formats import build_manifest, parse_ias
from quincy_formats.snd import ensure_robot_snd
from quincy_studio.packaging.quincy_pkg import pack
from quincy_studio.packaging.sd_slovak import _supported_asset, _version, localize_spelling


def build_language(original: Path, voices: Path, letters: Path, words: dict, output: Path):
    """Use only the generated audio and K-series letters. Read stock files for checksums."""
    if _version(original / "Version.txt") != "117":
        raise ValueError("Expected the English 117 reference layout")
    stock = build_manifest(original).entries
    stock_hashes = {v.sha256 for v in stock.values()}
    generated = {}
    for folder, pattern in ((voices, r".+\.snd"), (letters, r"[a-z0-9]{7}/K[0-9]{2}\.pmd")):
        for name, entry in build_manifest(folder).entries.items():
            if not _supported_asset(name) or not re.fullmatch(pattern, name) or entry.sha256 in stock_hashes:
                raise ValueError(f"Unexpected media in generated files: {name}")
            generated[name] = folder / name
    basis, changes, spelling = {}, {}, {}
    used = {"Effects/KeyPressSound.snd", "Effects/CardDetectSound.snd"}
    for ias in sorted(original.glob("*/01.ias")):
        folder = ias.parent.name
        if folder in {"testbur", "testimg", "test123", "ti00000"}:
            continue
        name = f"{folder}/01.ias"
        program = ias.read_bytes()
        used.add(name)
        if folder in words:
            program = localize_spelling(program, folder, words[folder])
            spelling[name] = [words[folder], sha256(program).hexdigest()]
        for line in parse_ias(program.decode("ascii")).lines:
            used.update(op.path.lstrip("/") for op in line.instructions if op.path)
    if len(spelling) != len(words) or not spelling:
        raise ValueError("Reference layout does not contain every spelling activity")
    for name in sorted(used - generated.keys()):
        if name.endswith(".snd") and name not in {
            "Effects/KeyPressSound.snd", "Effects/CardDetectSound.snd", "zzebra0/S0.snd", "zsquirr/S0.snd",
        }:
            raise ValueError(f"Missing Slovak audio for {name}")
        basis[name] = stock[name].sha256
    for name in generated:
        changes[name] = [stock[name].sha256 if name in stock else None]
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "media"
        for name, src in generated.items():
            dest = stage / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if name.endswith(".snd"):
                raw = src.read_bytes()
                converted = ensure_robot_snd(raw)
                if converted != raw:
                    changes[name].append(sha256(raw).hexdigest())
                dest.write_bytes(converted)
            else:
                copyfile(src, dest)
        (stage / "slovak-update.json").write_text(json.dumps({
            "format": 2, "version": "117", "basis": basis, "changes": changes, "spelling": spelling,
        }, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        package = pack(stage, Path(temp) / "language.quincy", title="Slovenčina pre Quincy 117", license={
            "license": "See THIRD_PARTY_NOTICES.md and LICENSES/piper-voice.txt",
            "provenance": "Studio Slovak prompts with Piper Lili and original Studio lettering",
        })
        package.replace(output)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("voices", type=Path)
    parser.add_argument("letters", type=Path)
    parser.add_argument("words", type=Path, help="JSON object mapping card folders to Slovak words")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build_language(args.original, args.voices, args.letters, json.loads(args.words.read_text(encoding="utf-8")), args.output)
