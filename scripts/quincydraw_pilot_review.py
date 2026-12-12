"""Measure and display the drawings decoded from an equal-budget PMD comparison."""
from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
import random
import re
from statistics import median
import sys
from time import monotonic

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from quincy_formats.pmd import parse_pmd, serialize_pmd
from quincy_studio.ai.dataset import decode_pmd_to_strokes, normalize_label
from quincy_studio.ai.flux_drawing import _robot_paths
from quincy_studio.ai.onnx_drawing import load_drawing_model
from quincy_studio.ai.raster_drawing import RasterDrawingModel, trace_ink
from quincy_studio.authoring.quincydraw import fit_drawing_to_cm
from quincy_studio.authoring.validation import validate_drawing
from quincy_studio.importers.trace_to_pmd import join_junctions, paths_to_pmd

from scripts.quincydraw_pilot_flux import CANDIDATES, CATALOG, SEED

REPO = CATALOG.parent.parent
LABELS = {
    normalize_label(row[0]): row[1] for line in (REPO / "quincy_studio/authoring/quickdraw_categories.tsv").read_text().splitlines()
    if len(row := line.split("\t")) >= 2
}
SAMPLE_KEYS = (
    "bicycle", "ambulance", "cat", "house", "the_great_wall_of_china", "guitar",
    "squirrel", "windmill", "train", "lighthouse", "butterfly", "scissors",
)
PMD_EDGE_INSET_CM = 0.1


def pmd_sample(paths):
    if not paths or validate_drawing(paths := join_junctions(paths)):
        return None
    # All generators place 6 cm drawings around x=3. Keep the left edge away
    # from x=0, where rounding in the motor-angle LUT can move a point outside.
    paths = [[(x + PMD_EDGE_INSET_CM, y) for x, y in path] for path in paths]
    data = serialize_pmd(paths_to_pmd(paths))
    decoded = decode_pmd_to_strokes(parse_pmd(data))
    if [len(path) for path in decoded] != [len(path) for path in paths] or validate_drawing(decoded):
        return None
    return data, decoded


def render(paths, size=228):
    image = Image.new("RGB", (size, size), "#ffffff")
    draw = ImageDraw.Draw(image)
    scale = size * 0.125
    for path in paths:
        pixels = [(size / 2 + (x - 3) * scale, size / 2 + (y - 14) * scale) for x, y in path]
        if len(pixels) == 1:
            x, y = pixels[0]
            draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill="#1e293b")
        else:
            draw.line(pixels, fill="#1e293b", width=max(2, round(size / 88)), joint="curve")
    return image


def evaluate(model_name, targets, recognizer, as_bitmap, image_root, pmd_root):
    all_times = []
    summaries = {}
    for key, candidates, seconds in targets:
        all_times.append(seconds)
        annotations = []
        for index, paths in enumerate(candidates):
            sample = pmd_sample(paths)
            if sample is None:
                annotations.append({"valid": False})
                continue
            data, decoded = sample
            name = f"{model_name}-{key}-{index}"
            (pmd_root / f"{name}.pmd").write_bytes(data)
            render(decoded).save(image_root / f"{name}.png")
            scores = recognizer.predict([as_bitmap(decoded)])[0]
            top = np.argsort(-scores)[:3]
            annotations.append({
                "valid": True, "strokes": len(decoded), "points": sum(map(len, decoded)),
                "top3": [recognizer.labels[i] for i in top], "sample": name,
            })
        annotations += [{"valid": False}] * (CANDIDATES - len(annotations))
        summaries[key] = {"candidates": annotations, "generate_seconds": round(seconds, 3)}
        print(model_name, key, sum(c["valid"] for c in annotations), flush=True)
    total = sum(len(row["candidates"]) for row in summaries.values())
    valid = sum(c["valid"] for row in summaries.values() for c in row["candidates"])
    top1 = sum(c.get("top3", [None])[0] == key for key, row in summaries.items() for c in row["candidates"])
    coverage = sum(any(c.get("top3", [None])[0] == key for c in row["candidates"]) for key, row in summaries.items())
    first = sum(row["candidates"][0].get("top3", [None])[0] == key for key, row in summaries.items())
    return {
        "summary": {
            "requested": total, "valid": valid, "top1_candidates": top1, "top1_first_candidates": first,
            "classes_with_at_least_one_top1": coverage, "median_seconds_per_four": round(median(all_times), 3),
        },
        "by_class": summaries,
    }


def onnx_targets(path, classes):
    model = load_drawing_model(path)
    if not isinstance(model, RasterDrawingModel):
        raise ValueError(f"Expected a raster model in {path}")
    for index, key in enumerate(classes):
        start = monotonic()
        # Compare the first four raw candidates of each model without ranking or retries.
        rasters = model._sample(model.class_map[key], np.random.default_rng(SEED + index), CANDIDATES)
        variants = [fit_drawing_to_cm(trace_ink(raster), model.target_cm) for raster in rasters]
        yield key, variants, monotonic() - start


def flux_targets(path, classes):
    for key in classes:
        start = monotonic()
        run = path / key
        variants = [_robot_paths(run / f"candidate_{i}.png") for i in range(CANDIDATES)]
        metrics = json.loads((run / "run.json").read_text())
        yield key, variants, metrics["seconds"] + monotonic() - start


def write_gallery(output, models, classes):
    rng = random.Random(315)
    keys = {}
    cards = []
    blind_images = output / "review-images"
    blind_images.mkdir(exist_ok=True)
    referenced_images = set()
    for question, key in enumerate(classes, start=1):
        order = list(models)
        rng.shuffle(order)
        for option, name in enumerate(order, start=1):
            card = f"{question:02d}-{chr(64 + option)}"
            keys[card] = {"model": name, "class": key, "slovak": LABELS.get(key, key)}
            tags = []
            for index, candidate in enumerate(models[name]["by_class"][key]["candidates"]):
                if not candidate["valid"]:
                    tags.append('<div class="missing">Bez platnej kresby</div>')
                    continue
                target = f"{card}-{index + 1}.png"
                with Image.open(output / "previews" / (candidate["sample"] + ".png")) as image:
                    image.save(blind_images / target)
                referenced_images.add(target)
                tags.append(f'<img src="review-images/{target}" alt="Kresba {index + 1}" loading="lazy">')
            cards.append(f'<section><h2>{escape(card)}</h2><div class="samples">{"".join(tags)}</div></section>')
    (output / "review-key.json").write_text(json.dumps(keys, ensure_ascii=False, indent=2) + "\n")
    (output / "blind-review.html").write_text(
        '<!doctype html><html lang="sk"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<title>Rozpoznateľnosť kresieb Quincy</title><style>body{font:16px system-ui;margin:32px auto;'
        'padding:0 20px;max-width:1080px;color:#0f172a;background:#f8fafc}h2{font-size:18px}'
        '.samples{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}img,.missing{width:100%;'
        'box-sizing:border-box;aspect-ratio:1;border:1px solid #d6dee8;border-radius:8px}'
        '.missing{display:grid;place-items:center;text-align:center;background:#e2e8f0}'
        'section{padding:10px 0 20px;border-bottom:1px solid #d6dee8}</style>'
        '<h1>Rozpoznateľnosť kresieb Quincy</h1><p>Ku každému kódu si zapíš motív, ktorý vidíš. '
        'Ak ho nevieš určiť, zapíš otáznik. V každej skupine sú najviac štyri kresby z jedného modelu.</p>'
        + "".join(cards), encoding="utf-8",
    )
    for path in blind_images.iterdir():
        if path.name not in referenced_images and path.is_file() and re.fullmatch(r"\d{2,}-[A-Z]-[1-4]\.png", path.name):
            path.unlink()


def write_contact_sheets(output, models):
    columns = list(models)
    cell = 172
    label_w = 182
    font = ImageFont.truetype("DejaVuSans.ttf", 15)
    title = ImageFont.truetype("DejaVuSans.ttf", 21)
    for page, start in enumerate(range(0, len(SAMPLE_KEYS), 6), start=1):
        rows = SAMPLE_KEYS[start:start + 6]
        image = Image.new("RGB", (label_w + cell * len(columns) + 10, 58 + cell * len(rows)), "#edf2f7")
        draw = ImageDraw.Draw(image)
        draw.text((12, 14), "Kresby z PMD", fill="#0f172a", font=title)
        for col, model in enumerate(columns):
            draw.text((label_w + col * cell + 9, 20), model, fill="#0f172a", font=font)
        for row, key in enumerate(rows):
            top = 54 + row * cell
            label = LABELS.get(key, key)
            if len(label) > 20:
                words = label.split()
                label = " ".join(words[:-1]) + "\n" + words[-1]
            draw.multiline_text((12, top + 18), label, fill="#0f172a", font=font)
            for col, model in enumerate(columns):
                left = label_w + col * cell
                candidate = models[model]["by_class"][key]["candidates"][0]
                if not candidate["valid"]:
                    draw.text((left + 10, top + 15), "Bez platnej kresby", fill="#475569", font=font)
                    continue
                with Image.open(output / "previews" / (candidate["sample"] + ".png")) as preview:
                    image.paste(preview.resize((cell - 8, cell - 8), Image.Resampling.LANCZOS), (left, top))
        image.save(output / f"prvy-kandidat-{page}.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", type=Path, required=True)
    parser.add_argument("--flux", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--models", nargs="+", required=True, metavar="NAME=PATH")
    parser.add_argument("--prior-results", type=Path, help="Append to a comparison already in the output directory")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    image_root, pmd_root = (args.out / name for name in ("previews", "pmd"))
    image_root.mkdir(exist_ok=True)
    pmd_root.mkdir(exist_ok=True)
    sys.path[:0] = [str(args.full / "litert"), str(args.full)]
    from quality import Recognizer, robot_bitmap

    recognizer = Recognizer()
    classes = list(json.loads(CATALOG.read_text()))
    results = json.loads(args.prior_results.read_text()) if args.prior_results else {}
    for entry in args.models:
        name, separator, path = entry.partition("=")
        if not separator or not name.isidentifier() or name == "FLUX" or name in results:
            parser.error(f"invalid model name: {entry}")
        results[name] = evaluate(name, onnx_targets(Path(path), classes), recognizer, robot_bitmap, image_root, pmd_root)
    if "FLUX" not in results:
        results["FLUX"] = evaluate("FLUX", flux_targets(args.flux, classes), recognizer, robot_bitmap, image_root, pmd_root)
    (args.out / "comparison.json").write_text(json.dumps(results, indent=2) + "\n")
    write_gallery(args.out, results, classes)
    write_contact_sheets(args.out, results)


if __name__ == "__main__":
    main()
