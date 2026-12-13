"""Export an offline IAS playback preview from a local Quincy SD directory."""

import argparse
import base64
from io import BytesIO
import json
from pathlib import Path
import wave

from quincy_formats.ias import parse_ias
from quincy_formats.kinematics import angles_to_coord
from quincy_formats.pmd import read_pmd
from quincy_formats.snd import read_snd, snd_to_pcm16
from quincy_studio.qr.payload import format_payload

TITLES = {"apple00": "Jablko", "cherry0": "Čerešňa", "fruit00": "Ovocie",
          "testbur": "Skúška s pauzou"}


def _asset(root: Path, relative: str, *, audio: bool) -> dict:
    asset = (root / relative.lstrip("/")).resolve(strict=True)
    if not asset.is_relative_to(root):
        raise ValueError(f"Súbor je mimo SD karty: {relative}")
    if asset.suffix.lower() == ".pmd":
        drawing = read_pmd(asset)
        paths = [[tuple(round(v, 3) for v in angles_to_coord(p.left_angle_deg, p.right_angle_deg))
                  for p in segment.points] for segment in drawing.segments]
        return {"paths": paths}
    if asset.suffix.lower() != ".snd":
        raise ValueError(f"Nepodporovaný typ súboru: {relative}")
    clip = read_snd(asset)
    payload = {"durationMs": clip.duration_ms}
    if audio:
        buffer = BytesIO()
        with wave.open(buffer, "wb") as target:
            target.setparams((clip.channels, clip.sample_width_bytes, clip.sample_rate, 0,
                              "NONE", "not compressed"))
            target.writeframes(snd_to_pcm16(clip.pcm))
        binary = base64.b64encode(buffer.getvalue()).decode("ascii")
        payload["wav"] = f"data:audio/wav;base64,{binary}"
    return payload


def collect(root: Path, folders: list[str], *, audio: bool) -> dict:
    root = root.resolve(strict=True)
    cards = {}
    assets = {}
    for folder in folders:
        code = format_payload("A", folder).raw
        path = (root / folder / "01.ias").resolve(strict=True)
        if not path.is_relative_to(root):
            raise ValueError(f"Scenár je mimo SD karty: {folder}")
        program = parse_ias(path)
        lines = []
        for line in program.lines:
            lines.append([[instruction.op, instruction.arg] for instruction in line.instructions])
            for instruction in line.instructions:
                relative = instruction.path
                if relative is not None and relative not in assets:
                    assets[relative] = _asset(root, relative, audio=audio)
        cards[folder] = {"title": TITLES.get(folder, folder), "code": code, "lines": lines}
    return {"cards": cards, "assets": assets}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Rozbalený koreň SD karty")
    parser.add_argument("cards", nargs="*", help="Priečinky kariet. Predvolene všetky.")
    parser.add_argument("--dest", type=Path, required=True, help="Cieľový súbor .html alebo .json")
    args = parser.parse_args()
    suffix = args.dest.suffix.lower()
    if suffix not in {".json", ".html"}:
        parser.error("--dest musí byť .html alebo .json")
    folders = args.cards or sorted(path.parent.name for path in args.root.glob("*/01.ias"))
    if not folders:
        parser.error("Na SD karte sa nenašiel žiaden scenár 01.ias")
    is_html = suffix == ".html"
    payload = collect(args.root, folders, audio=is_html)
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if is_html:
        here = Path(__file__).parent
        page = (here / "quincy_sd_simulator.html").read_text(encoding="utf-8")
        script = (here / "quincy_sd_replay.js").read_text(encoding="utf-8")
        safe_data = data.replace("<", r"\u003c")
        data = page.replace("/* REPLAY_SOURCE */", script).replace("/* SD_DATA */", safe_data)
    with args.dest.open("x", encoding="utf-8") as handle:
        handle.write(data + "\n")
    print(f"{len(payload['cards'])} kariet, {len(payload['assets'])} odkazovaných súborov")


if __name__ == "__main__":
    main()
