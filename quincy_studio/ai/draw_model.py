"""Class-conditioned SketchRNN drawing model + ONNX export (torch, lazy import).

This is the *trainer* half of the QuincyDraw pipeline. It defines a small,
class-conditioned SketchRNN (embedding -> GRU -> Gaussian-mixture (dx, dy) head
+ pen-state head -- the standard v1 architecture) and a self-contained CPU
smoke trainer that fabricates tiny per-class stroke sequences, so the whole
loop and the ONNX export can be proven **without real data or a GPU**.

Design notes:
- ``torch`` is imported *inside* the factory/functions, never at module import,
  so ``import quincy_studio.ai.draw_model`` stays torch-free (the AI core is
  Qt/torch-free; only the training/inference paths load it). Enforced by a
  subprocess test.
- The model is deliberately small (configurable ``hidden``) so it fits the
  <=8 GB VRAM budget and trains on CPU in tests.
- ``export_onnx`` traces a static (batch=1, fixed seq len) graph with full
  Gaussian-mixture parameters and pen logits.
"""
from __future__ import annotations

import math
from pathlib import Path

from .stroke_sequence import PEN_DOWN, STOP

_MIXTURES = 5
_DEFAULT_SEQ_LEN = 16


def _import_torch():
    import torch
    import torch.nn as nn

    return torch, nn


def build_sketchrnn(
    num_classes: int, *, hidden: int = 32, mixtures: int = _MIXTURES,
    condition_on_moves: bool = False,
):
    """Construct a class-conditioned SketchRNN (torch module).

    Defined inside a factory so the enclosing module needs no torch import.
    """
    torch, nn = _import_torch()

    class SketchRNN(nn.Module):
        """Class-conditioned sequence generator over (dx, dy, pen) strokes."""

        def __init__(self, num_classes: int, hidden: int, mixtures: int):
            super().__init__()
            self.num_classes = num_classes
            self.hidden = hidden
            self.mixtures = mixtures
            self.seq_len = _DEFAULT_SEQ_LEN
            self.condition_on_moves = condition_on_moves

            self.class_emb = nn.Embedding(num_classes, hidden)
            self.pen_emb = nn.Embedding(3, hidden)  # pen states: 0 stop, 1 up, 2 down
            self.move_emb = nn.Linear(2, hidden) if condition_on_moves else None
            self.gru = nn.GRU(hidden * (3 if condition_on_moves else 2), hidden, batch_first=True)
            self.dropout = nn.Dropout(0.1) if condition_on_moves else nn.Identity()
            self.head_pi = nn.Linear(hidden, mixtures)          # mixture weights
            self.head_mu = nn.Linear(hidden, mixtures * 2)      # (mu_x, mu_y) per mix
            self.head_logsigma = nn.Linear(hidden, mixtures * 2)
            self.head_rho = nn.Linear(hidden, mixtures)         # correlation
            self.head_pen = nn.Linear(hidden, 3)                # pen logits

        def forward(
            self, class_ids: "torch.Tensor", pen_input: "torch.Tensor",
            move_input: "torch.Tensor | None" = None,
        ):
            """Predict each step from class, previous pen state and previous displacement.

            ``class_ids`` is (B,), ``pen_input`` is (B,T), and
            ``move_input`` is (B,T,2) for models conditioned on movement.
            """
            batch, steps = pen_input.shape
            class_features = self.class_emb(class_ids).unsqueeze(1).expand(-1, steps, -1)
            features = [class_features, self.pen_emb(pen_input.long())]
            if self.move_emb is not None:
                if move_input is None:
                    raise ValueError("this SketchRNN expects previous displacements")
                features.append(self.move_emb(move_input * 8).tanh())
            history, _ = self.gru(torch.cat(features, dim=-1))
            history = self.dropout(history)
            return {
                "pi": self.head_pi(history),
                "mu": self.head_mu(history).reshape(batch, steps, self.mixtures, 2),
                "logsigma": self.head_logsigma(history).reshape(batch, steps, self.mixtures, 2),
                "rho": torch.tanh(self.head_rho(history)),
                "pen": self.head_pen(history),
            }

    return SketchRNN(num_classes, hidden, mixtures)


def _gmm_nll(out: dict, dx: "torch.Tensor", dy: "torch.Tensor") -> "torch.Tensor":
    """Per-timestep negative log-likelihood of (dx, dy) under the output GMM."""
    torch, _nn = _import_torch()
    pi = torch.softmax(out["pi"], dim=-1)     # mixture weights -> probabilities
    mu = out["mu"]
    rho = out["rho"]
    logsigma = out["logsigma"]
    sigma = logsigma.clamp(-13.8, 10.0).exp()
    sigma_x, sigma_y = sigma[..., 0], sigma[..., 1]
    rho = torch.clamp(rho, -0.999, 0.999)
    dx = dx.unsqueeze(-1) - mu[..., 0]        # (B,T) -> (B,T,1) broadcast over mixtures
    dy = dy.unsqueeze(-1) - mu[..., 1]
    z = torch.clamp(1.0 - rho * rho, min=1e-6)
    a = (dx * dx) / (sigma_x * sigma_x)
    b = (dy * dy) / (sigma_y * sigma_y)
    c = (2.0 * rho * dx * dy) / (sigma_x * sigma_y)
    exponent = -(a + b - c) / (2.0 * z)
    log_norm = -torch.log(2.0 * math.pi * sigma_x * sigma_y * torch.sqrt(z))
    log_n = log_norm + exponent
    log_pi = torch.log(pi + 1e-8)
    # numerically stable logsumexp over mixtures
    max_log = torch.max(log_pi + log_n, dim=-1, keepdim=True).values
    log_mix = max_log + torch.logsumexp(log_pi + log_n - max_log, dim=-1, keepdim=True)
    return -log_mix.squeeze(-1)     # (B, T)


def _synth_sequences(num_classes: int, seq_len: int, per_class: int, seed: int):
    """Fabricate per-class (dx, dy, pen) stroke sequences with class drift."""
    torch, _nn = _import_torch()
    g = torch.Generator().manual_seed(seed)
    drift = torch.stack([
        torch.tensor([math.cos(i), math.sin(i)], dtype=torch.float32)
        for i in range(num_classes)
    ]) if num_classes else torch.zeros((0, 2))
    seqs, labels = [], []
    for c in range(num_classes):
        for _ in range(per_class):
            dx = drift[c, 0] * 0.15 + 0.05 * torch.randn(seq_len, generator=g)
            dy = drift[c, 1] * 0.15 + 0.05 * torch.randn(seq_len, generator=g)
            pen = torch.ones(seq_len, dtype=torch.float32)   # pen up
            pen[-1] = 0.0                                     # stop at the end
            seqs.append(torch.stack([dx, dy, pen], dim=1))    # (T, 3)
            labels.append(c)
    return torch.stack(seqs), torch.tensor(labels, dtype=torch.long)


def _sequence_loss(model, torch, batch_x, batch_y, *, lengths=None):
    pen_targets = batch_x[:, :, 2].long()                     # (B, T)
    dx_targets = batch_x[:, :, 0]
    dy_targets = batch_x[:, :, 1]
    start = pen_targets.new_full((batch_x.shape[0], 1), PEN_DOWN)
    pen_input = torch.cat([start, pen_targets[:, :-1]], dim=1)       # teacher forcing
    if model.condition_on_moves:
        moves = batch_x[:, :, :2]
        move_input = torch.cat([torch.zeros_like(moves[:, :1]), moves[:, :-1]], dim=1)
        out = model(batch_y, pen_input, move_input)
    else:
        out = model(batch_y, pen_input)
    gmm = _gmm_nll(out, dx_targets, dy_targets)
    if lengths is None:
        gmm_loss = gmm.mean()
        pen_labels = pen_targets
    else:
        active = torch.arange(batch_x.shape[1], device=batch_x.device) < lengths[:, None]
        moving = active & (pen_targets != STOP)
        gmm_loss = gmm.masked_fill(~moving, 0).sum() / moving.sum()
        pen_labels = pen_targets.masked_fill(~active, -100)
    pen_loss = torch.nn.functional.cross_entropy(out["pen"].transpose(1, 2), pen_labels)
    loss = gmm_loss + pen_loss
    if not torch.isfinite(loss):
        raise FloatingPointError("SketchRNN produced a non-finite sequence loss")
    return loss


def _train_step(model, torch, opt, batch_x, batch_y, *, lengths=None) -> float:
    loss = _sequence_loss(model, torch, batch_x, batch_y, lengths=lengths)
    opt.zero_grad(set_to_none=True)
    loss.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 10.0)
    opt.step()
    return loss.item()


def train_on_synthetic(
    epochs: int,
    classes: list[str],
    *,
    hidden: int = 16,
    seq_len: int = 8,
    per_class: int = 32,
    mixtures: int = _MIXTURES,
    lr: float = 1e-2,
    batch_size: int = 16,
):
    """Train a SketchRNN on fabricated per-class strokes; return (model, history).

    ``history`` is ``{"loss": [epoch_loss, ...]}``. This proves the training
    loop + ONNX export end-to-end on CPU before any real/GPU training.
    """
    torch, _nn = _import_torch()
    model = build_sketchrnn(len(classes), hidden=hidden, mixtures=mixtures)
    model.seq_len = seq_len
    model.train()

    seqs, labels = _synth_sequences(len(classes), seq_len, per_class, seed=0)
    dataset = torch.utils.data.TensorDataset(seqs, labels)
    loader = torch.utils.data.DataLoader(dataset, batch_size=batch_size, shuffle=True)
    opt = torch.optim.Adam(model.parameters(), lr=lr)

    history = {"loss": []}
    for _ in range(epochs):
        running, n = 0.0, 0
        for batch_x, batch_y in loader:
            running += _train_step(model, torch, opt, batch_x, batch_y) * batch_x.shape[0]
            n += batch_x.shape[0]
        history["loss"].append(running / n)
    return model, history


def export_onnx(model, path: Path, *, opset: int = 18, seq_len: int | None = None) -> Path:
    """Trace a static ONNX graph (batch=1) and write it to ``path``.

    Inputs: ``class_id`` (1,), ``pen_input`` (1, T) and optionally
    ``move_input`` (1, T, 2). Outputs: ``pi``, ``logsigma``, ``rho``,
    ``mu`` and ``pen``.
    """
    torch, _nn = _import_torch()
    path = Path(path)
    seq_len = seq_len or int(getattr(model, "seq_len", _DEFAULT_SEQ_LEN))
    class_ids = torch.zeros(1, dtype=torch.long)
    pen_input = torch.ones(1, seq_len, dtype=torch.long)      # pen up dummy
    args = (class_ids, pen_input)
    input_names = ["class_id", "pen_input"]
    if getattr(model, "condition_on_moves", False):
        args += (torch.zeros(1, seq_len, 2),)
        input_names.append("move_input")

    class _Wrapper(torch.nn.Module):
        def __init__(self, inner):
            super().__init__()
            self.inner = inner

        def forward(self, cid, pin, move=None):
            o = self.inner(cid, pin) if move is None else self.inner(cid, pin, move)
            # Emit the full GMM so the ONNX backend can *sample* stochastic
            # strokes plus the pen-state logits.
            return o["pi"], o["logsigma"], o["rho"], o["mu"], o["pen"]

    wrapper = _Wrapper(model).eval()
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(
        wrapper,
        args,
        str(path),
        opset_version=opset,
        input_names=input_names,
        output_names=["pi", "logsigma", "rho", "mu", "pen"],
    )
    return path
