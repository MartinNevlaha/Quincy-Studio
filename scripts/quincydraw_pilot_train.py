"""Train a controlled 32-class QuincyDraw pilot and export local ONNX models."""
from __future__ import annotations

import argparse
import copy
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import tarfile
from time import monotonic

import numpy as np
from PIL import Image
import torch
from torch.nn import functional as F

from quincy_studio.ai.raster_drawing import DIFFUSION_STEPS, alpha_at
from quincy_studio.ai.raster_training import build_raster_denoiser, export_raster_onnx, warm_start_raster

HERE = Path(__file__).parent
CATALOG = json.loads((HERE / "quincydraw_pilot_catalog.json").read_text())
CLASSES = list(CATALOG)
SOURCES = {
    "tabler": ("tabler/tabler-icons", "v3.57.0", "icons/outline", "MIT"),
    "lucide": ("lucide-icons/lucide", "1.89.0", "icons", "ISC and MIT"),
    "iconoir": ("iconoir-icons/iconoir", "v7.12.2", "icons/regular", "MIT"),
}
SVG_SHAPES = {"svg", "g", "path", "line", "circle", "ellipse", "polyline", "polygon", "rect"}
SVG_ATTRS = {
    "width", "height", "x", "y", "x1", "x2", "y1", "y2", "cx", "cy",
    "rx", "ry", "r", "d", "points", "viewBox", "fill", "stroke", "stroke-width",
    "stroke-linecap", "stroke-linejoin", "transform", "class", "stroke-miterlimit",
}


def render_svg(svg: bytes, size: int):
    import cairosvg
    from defusedxml.ElementTree import fromstring, tostring

    root = fromstring(svg, forbid_dtd=True)
    for element in root.iter():
        tag = element.tag.removeprefix("{http://www.w3.org/2000/svg}")
        if tag not in SVG_SHAPES or set(element.attrib) - SVG_ATTRS:
            raise ValueError(f"unsupported SVG element or attributes: {tag} {list(element.attrib)}")
        for paint in ("fill", "stroke"):
            if paint in element.attrib and element.attrib[paint] not in {"none", "currentColor", "#000", "#000000", "black"}:
                raise ValueError(f"unsupported SVG paint: {element.attrib[paint]}")
        if "stroke-width" in element.attrib:
            element.set("stroke-width", "1.05")
    root.set("stroke-width", "1.05")
    data = cairosvg.svg2png(bytestring=tostring(root), unsafe=False, output_width=2 * size, output_height=2 * size)
    alpha = Image.open(BytesIO(data)).convert("RGBA").getchannel("A")
    bounds = alpha.getbbox()
    if bounds is None:
        raise ValueError("empty outline")
    crop = alpha.crop(bounds)
    crop.thumbnail((round(size * 0.81), round(size * 0.81)), Image.Resampling.LANCZOS)
    canvas = Image.new("L", (size, size))
    canvas.paste(crop, ((size - crop.width) // 2, (size - crop.height) // 2))
    return np.asarray(canvas)


def load_outlines(sources, output):
    selected = {name: key for key, names in CATALOG.items() for name in names}
    raw = {}
    manifest = {}
    notices = output / "licenses"
    notices.mkdir(exist_ok=True)
    for source, (repo, tag, subdir, license_name) in SOURCES.items():
        wanted = {f"{subdir}/{name.split(':')[1]}.svg": name for name in selected if name.startswith(source + ":")}
        with tarfile.open(sources / f"{source}.tar.gz", mode="r|gz") as archive:
            for member in archive:
                location = member.name.partition("/")[2]
                if not member.isfile() or not (location == "LICENSE" or location in wanted):
                    continue
                if not 0 < member.size <= 32768:
                    raise ValueError(f"unexpected archive entry size for {member.name}")
                content = archive.extractfile(member).read()
                if location == "LICENSE":
                    (notices / f"{source}.txt").write_bytes(content)
                else:
                    name = wanted[location]
                    raw[name] = content
                    manifest[name] = {
                        "url": f"https://github.com/{repo}/blob/{tag}/{location}",
                        "license": license_name,
                    }
        if not (notices / f"{source}.txt").is_file():
            raise ValueError(f"missing license for {source}")
    authored = json.loads((HERE / "quincydraw_pilot_outlines.json").read_text())
    for name, path in authored.items():
        raw[f"quincy:{name}"] = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" '
            f'stroke-linejoin="round" stroke-linecap="round"><path d="{path}"/></svg>'
        ).encode()
        manifest[f"quincy:{name}"] = {"source": "Quincy Studio original pilot outlines"}
    if set(raw) != set(selected):
        raise ValueError(f"catalog and sources differ: {sorted(set(raw) ^ set(selected))}")
    for name, data in raw.items():
        manifest[name].update(class_key=selected[name], sha256=hashlib.sha256(data).hexdigest())
    (output / "data-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return raw


def load_replay(full, per_class):
    rng = np.random.default_rng(390)
    arrays = []
    for key in CLASSES:
        path = full / "packed64" / f"{key}.train.bits"
        records = np.memmap(path, dtype=np.uint8, mode="r").reshape(-1, 1025)
        ids = np.flatnonzero(records[:, -1])
        rows = records[rng.choice(ids, per_class, replace=False)]
        low_bits = np.unpackbits(rows[:, :512], axis=1)
        high_bits = np.unpackbits(rows[:, 512:1024], axis=1)
        arrays.append(((low_bits + 2 * high_bits) * 85).reshape(-1, 64, 64))
    return torch.as_tensor(np.stack(arrays), device="cuda")


def augment(image, *, size):
    # The denoiser learns drawing style across scale, rotation and translation.
    count = len(image)
    angle = (torch.rand(count, device=image.device) - 0.5) * 0.32
    scale = 0.90 + torch.rand(count, device=image.device) * 0.21
    horizontal = torch.where(torch.rand(count, device=image.device) < 0.2, -1.0, 1.0)
    cosine, sine = angle.cos() * scale, angle.sin() * scale
    shift_x, shift_y = (torch.rand(2, count, device=image.device) - 0.5) * 0.16
    matrix = torch.stack((cosine * horizontal, -sine, shift_x, sine * horizontal, cosine, shift_y), dim=1)
    grid = F.affine_grid(matrix.reshape(-1, 2, 3), (count, 1, size, size), align_corners=False)
    return F.grid_sample(image, grid, align_corners=False)


def train(model, replay, icons, *, size, outlines_ratio, steps, batch, output):
    start = monotonic()
    torch.cuda.reset_peak_memory_stats()
    torch.manual_seed(9917)
    ema = copy.deepcopy(model).eval().requires_grad_(False)
    optimizer = torch.optim.AdamW(model.parameters(), lr=8e-5, fused=True)
    alpha_curve = torch.tensor([alpha_at(t) for t in range(DIFFUSION_STEPS + 1)], device="cuda")
    icon_count = round(batch * outlines_ratio)
    image_count = batch - icon_count
    if icons is not None:
        icon_start, icon_end, icon_images = icons
    losses = torch.zeros((), device="cuda")
    running = None
    checkpoint = output.with_suffix(".pt")
    stage = checkpoint.with_suffix(".partial")
    report = {}
    for step in range(1, steps + 1):
        labels = torch.randint(len(CLASSES), (batch,), device="cuda")
        sample = replay[labels[:image_count], torch.randint(replay.shape[1], (image_count,), device="cuda")]
        image = sample[:, None].float().div_(255)
        if size != 64:
            image = F.interpolate(image, size=(size, size), mode="bilinear", align_corners=False)
        if icon_count:
            icon_class = labels[image_count:]
            choices = icon_start[icon_class] + (torch.rand(icon_count, device="cuda") * (icon_end[icon_class] - icon_start[icon_class])).long()
            image = torch.cat((image, icon_images[choices, None].float().div_(255)))
        image = (augment(image, size=size) * 2 - 1).contiguous(memory_format=torch.channels_last)
        labels = torch.where(torch.rand(batch, device="cuda") < 0.1, len(CLASSES), labels)
        noise = torch.randn_like(image)
        ticks = torch.randint(1, DIFFUSION_STEPS + 1, (batch,), device="cuda")
        alpha = alpha_curve[ticks, None, None, None]
        noisy = alpha.sqrt() * image + (1 - alpha).sqrt() * noise
        target = alpha.sqrt() * noise - (1 - alpha).sqrt() * image
        optimizer.zero_grad(set_to_none=True)
        with torch.autocast("cuda", dtype=torch.bfloat16):
            expected = model(noisy, ticks.float(), labels)
            loss = (expected.float() - target).square().mean()
        loss.backward()
        optimizer.step()
        with torch.no_grad():
            torch._foreach_lerp_(list(ema.parameters()), list(model.parameters()), 0.01)
            losses += loss.detach()
        if step % 100 == 0 or step == steps:
            running = float(losses) / (step % 100 or 100)
            losses.zero_()
            if not math.isfinite(running):
                raise FloatingPointError(f"nonfinite loss at step {step}")
            print(f"{output.stem} {step}/{steps} loss={running:.5f} time={monotonic() - start:.1f}s", flush=True)
        if step % 1000 == 0 or step == steps:
            report = {
                "resolution": size, "train_steps": step, "batch": batch,
                "replay_images": len(CLASSES) * replay.shape[1], "replay_examples_seen": image_count * step,
                "outline_images": len(icon_images) if icons is not None else 0,
                "outline_examples_seen": icon_count * step,
                "peak_cuda_reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20),
                "seconds": round(monotonic() - start, 1), "last_loss": running,
            }
            weights = {name: tensor.cpu() for name, tensor in ema.state_dict().items()}
            torch.save({"classes": CLASSES, "weights": weights, "report": report}, stage)
            stage.replace(checkpoint)
    return report


def training_main(args):
    torch.set_num_threads(2)
    torch.set_float32_matmul_precision("high")
    torch.backends.cudnn.benchmark = True
    args.out.mkdir(parents=True, exist_ok=True)
    raw = load_outlines(args.sources, args.out)
    replay = load_replay(args.full, args.per_class)
    if args.warm_start is not None:
        source = args.warm_start
        initial = torch.load(source, map_location="cpu", weights_only=True)
        initial_classes, initial_weights = initial["classes"], initial["weights"]
    elif args.variant in {"control64", "outlines64"}:
        source = args.full / "checkpoint.pt"
        initial = torch.load(source, map_location="cpu", weights_only=True)
        initial_classes, initial_weights = initial["classes"], initial["ema"]
        if initial["seen"] != 50_166_788:
            raise ValueError("Expected the completed QuickDraw pretraining run")
    else:
        source = args.out / "outlines64.pt"
        initial = torch.load(source, map_location="cpu", weights_only=True)
        initial_classes, initial_weights = initial["classes"], initial["weights"]
    size = int(args.variant.removeprefix("outlines").removeprefix("control"))
    model = build_raster_denoiser(len(CLASSES), image_size=size).to("cuda", memory_format=torch.channels_last)
    warm_start_raster(model, initial_weights, initial_classes, CLASSES)
    icons = None
    if args.variant != "control64":
        outlines = [render_svg(raw[name], size) for key in CLASSES for name in CATALOG[key]]
        bounds = torch.tensor([0] + np.cumsum([len(CATALOG[key]) for key in CLASSES]).tolist(), device="cuda")
        icons = bounds[:-1], bounds[1:], torch.as_tensor(np.stack(outlines), device="cuda")
    target = args.out / args.variant
    report = train(
        model, replay, icons, size=size, outlines_ratio=args.outline_ratio if icons else 0.0,
        steps=args.steps, batch=args.batch, output=target,
    )
    candidate = torch.load(target.with_suffix(".pt"), map_location="cpu", weights_only=True)
    export_model = build_raster_denoiser(len(CLASSES), image_size=size)
    export_model.load_state_dict(candidate["weights"])
    report["model"] = str(export_raster_onnx(export_model, target.with_suffix(".onnx"), CLASSES))
    report["warm_start"] = str(source)
    report["warm_start_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    report["data_manifest_sha256"] = hashlib.sha256((args.out / "data-manifest.json").read_bytes()).hexdigest()
    target.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", choices=("control64", "outlines64", "outlines128", "outlines256"))
    parser.add_argument("--full", type=Path, required=True)
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--steps", type=int, required=True)
    parser.add_argument("--batch", type=int, required=True)
    parser.add_argument("--per-class", type=int, default=1024)
    parser.add_argument("--outline-ratio", type=float, default=0.5)
    parser.add_argument("--warm-start", type=Path)
    args = parser.parse_args()
    if min(args.steps, args.batch, args.per_class) <= 0 or not 0 <= args.outline_ratio <= 1:
        parser.error("steps, batch and samples per class must be positive, and outline ratio must be in [0, 1]")
    training_main(args)


if __name__ == "__main__":
    main()
