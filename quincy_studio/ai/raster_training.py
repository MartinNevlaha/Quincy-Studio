"""Model construction, warm-start and ONNX export for whole-sketch diffusion."""
from __future__ import annotations

import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from .draw_model import _import_torch
from .raster_drawing import BACKEND_METADATA, RASTER_BACKEND, SUPPORTED_RASTER_SIZES
from .stroke_sequence import CLASS_ORDER_METADATA


def build_raster_denoiser(num_classes: int, *, image_size: int = 64, width: int = 32):
    """Build a class-conditioned U-Net with spatial mixing at the bottleneck."""
    if image_size not in SUPPORTED_RASTER_SIZES:
        raise ValueError(f"unsupported raster size: {image_size}")
    torch, nn = _import_torch()
    from torch.nn import functional as f

    class Block(nn.Module):
        def __init__(self, source, channels):
            super().__init__()
            self.first = nn.Conv2d(source, channels, 3, padding=1)
            self.norm = nn.GroupNorm(8, channels)
            self.condition = nn.Linear(128, 2 * channels)
            self.last = nn.Conv2d(channels, channels, 3, padding=1)
            self.skip = nn.Conv2d(source, channels, 1) if source != channels else nn.Identity()

        def forward(self, sample, condition):
            features = self.norm(self.first(sample))
            scale, bias = self.condition(condition).chunk(2, dim=1)
            features = features * (1 + scale[:, :, None, None]) + bias[:, :, None, None]
            return self.last(f.silu(features)) + self.skip(sample)

    class Denoiser(nn.Module):
        def __init__(self):
            super().__init__()
            self.image_size = image_size
            self.patch_factor = image_size // (64 if image_size >= 128 else 32)
            self.mix_scale = image_size // (32 * self.patch_factor)
            channels = self.patch_factor ** 2
            self.register_buffer("frequency", torch.exp(torch.linspace(0, -math.log(10000), 32)))
            self.labels = nn.Embedding(num_classes + 1, 64)
            self.embedding = nn.Sequential(nn.Linear(128, 128), nn.SiLU(), nn.Linear(128, 128))
            w = width
            self.entry = nn.Conv2d(channels, w, 3, padding=1)
            self.encoder0 = Block(w, w)
            self.down0 = nn.Conv2d(w, 2 * w, 4, stride=2, padding=1)
            self.encoder1 = Block(2 * w, 2 * w)
            self.down1 = nn.Conv2d(2 * w, 3 * w, 4, stride=2, padding=1)
            self.middle0 = Block(3 * w, 3 * w)
            self.mix = nn.Linear(64, 64)
            self.middle1 = Block(3 * w, 3 * w)
            self.decoder1 = Block(5 * w, 2 * w)
            self.decoder0 = Block(3 * w, w)
            self.out = nn.Sequential(nn.GroupNorm(8, w), nn.SiLU(), nn.Conv2d(w, channels, 3, padding=1))

        def forward(self, noisy, step, class_id):
            phase = step[:, None] * self.frequency[None, :]
            cond = self.embedding(torch.cat((phase.sin(), phase.cos(), self.labels(class_id)), dim=1))
            features = f.pixel_unshuffle(noisy, self.patch_factor) if self.patch_factor > 1 else noisy
            level0 = self.encoder0(self.entry(features), cond)
            level1 = self.encoder1(self.down0(level0), cond)
            inner = self.middle0(self.down1(level1), cond)
            pooled = f.avg_pool2d(inner, self.mix_scale) if self.mix_scale > 1 else inner
            mixed = self.mix(pooled.flatten(2)).reshape_as(pooled)
            if self.mix_scale > 1:
                mixed = f.interpolate(mixed, scale_factor=self.mix_scale, mode="bilinear", align_corners=False)
            inner = self.middle1(inner + mixed, cond)
            up1 = self.decoder1(torch.cat((f.interpolate(inner, scale_factor=2), level1), dim=1), cond)
            up0 = self.decoder0(torch.cat((f.interpolate(up1, scale_factor=2), level0), dim=1), cond)
            output = self.out(up0)
            return f.pixel_shuffle(output, self.patch_factor) if self.patch_factor > 1 else output

    return Denoiser()


def warm_start_raster(model, weights, previous_classes, classes) -> None:
    """Copy the learned sketch features and keep label weights attached to their keys."""
    torch, _ = _import_torch()
    source = dict(weights)
    previous_patch = math.isqrt(source["entry.weight"].shape[1])
    if model.patch_factor > previous_patch:
        # Pixel-unshuffle orders channels by their row and column within each patch.
        ratio = model.patch_factor // previous_patch
        entry = source["entry.weight"].unflatten(1, (previous_patch, previous_patch))
        entry = entry.repeat_interleave(ratio, dim=1).repeat_interleave(ratio, dim=2)
        source["entry.weight"] = entry.flatten(1, 2) / ratio**2
        for key in ("out.2.weight", "out.2.bias"):
            output = source[key].unflatten(0, (previous_patch, previous_patch))
            output = output.repeat_interleave(ratio, dim=0).repeat_interleave(ratio, dim=1)
            source[key] = output.flatten(0, 1)

    previous_rows = source["labels.weight"]
    if len(previous_rows) != len(previous_classes) + 1 or model.labels.num_embeddings != len(classes) + 1:
        raise ValueError("class catalogs do not match the embedding sizes")
    previous = {key: i for i, key in enumerate(previous_classes)}
    with torch.no_grad():
        rows = model.labels.weight.detach().clone()
        rows.mul_(0.15).add_(previous_rows[:-1].mean(dim=0).to(rows.device))
        for i, key in enumerate(classes):
            if key in previous:
                rows[i].copy_(previous_rows[previous[key]])
        rows[-1].copy_(previous_rows[-1])
    source["labels.weight"] = rows
    model.load_state_dict(source)


def export_raster_onnx(model, path: Path, classes: list[str], *, verifier=None) -> Path:
    """Save a single local ONNX graph with the embedded class order."""
    torch, nn = _import_torch()
    from torch.nn import functional as f
    import onnx

    class ExportModel(nn.Module):
        def __init__(self):
            super().__init__()
            self.denoiser = model
            self.verifier = verifier

        def forward(self, noisy, step, class_id):
            velocity = self.denoiser(noisy, step, class_id)
            if self.verifier is not None:
                ink = f.interpolate((noisy + 1) * 0.5, (32, 32), mode="bilinear", align_corners=False)
                return velocity, self.verifier(ink.clamp(0, 1))
            return velocity

    if len(classes) + 1 != model.labels.num_embeddings or len(set(classes)) != len(classes):
        raise ValueError("class order does not match the raster denoiser")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    size = model.image_size
    batch = torch.export.Dim("batch", min=1, max=16)
    with TemporaryDirectory(prefix=".quincy-raster-", dir=path.parent) as temp:
        staged = Path(temp) / path.name
        torch.onnx.export(
            ExportModel().cpu().eval(),
            (torch.zeros(2, 1, size, size), torch.zeros(2), torch.zeros(2, dtype=torch.long)),
            staged, input_names=["noisy", "step", "class_id"],
            output_names=["velocity", "class_logits"] if verifier is not None else ["velocity"],
            dynamic_shapes=({0: batch}, {0: batch}, {0: batch}), opset_version=18, external_data=False,
        )
        graph = onnx.load(staged)
        onnx.helper.set_model_props(graph, {
            CLASS_ORDER_METADATA: json.dumps(classes, ensure_ascii=False),
            BACKEND_METADATA: RASTER_BACKEND,
        })
        onnx.checker.check_model(graph)
        onnx.save(graph, staged)
        staged.replace(path)
    return path
