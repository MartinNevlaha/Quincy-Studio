#!/usr/bin/env bash
# Opt-in environment for real (GPU) Slovak TTS synthesis — see docs/decisions/010.
# --system-site-packages reuses the system CUDA stack (torch/torchaudio 2.11+cu128),
# so no multi-GB wheels are duplicated. The base env is never modified: every
# command below uses the explicit "$VENV_DIR/bin/python" interpreter.
# Safe to re-run: pip install is skipped when the pinned versions already match.
set -euo pipefail

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

REPO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="$REPO_ROOT/.venv-audio"
VENV_PY="$VENV_DIR/bin/python"

printf 'VIRTUAL_ENV=%s\n' "${VIRTUAL_ENV:-<unset>}"
if [[ -n "${VIRTUAL_ENV:-}" ]]; then
    active="$(cd -- "$VIRTUAL_ENV" 2>/dev/null && pwd -P || printf '%s' "$VIRTUAL_ENV")"
    target="$(cd -- "$VENV_DIR" 2>/dev/null && pwd -P || printf '%s' "$VENV_DIR")"
    [[ "$active" == "$target" ]] || die "a different virtual environment is active (VIRTUAL_ENV=$VIRTUAL_ENV); deactivate it first — refusing to modify it."
fi

command -v python3 >/dev/null 2>&1 || die 'python3 not found on PATH.'
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
    || die 'Python >= 3.10 required by omnivoice 0.2.1.'

if [[ ! -x "$VENV_PY" ]]; then
    printf 'Creating %s (--system-site-packages: reuse system CUDA torch/torchaudio)...\n' "$VENV_DIR"
    python3 -m venv --system-site-packages "$VENV_DIR" || die 'venv creation failed.'
fi

if ! "$VENV_PY" - 2>/dev/null <<'PY'
from importlib.metadata import version
from packaging.version import Version
assert version("omnivoice") == "0.2.1"
assert version("transformers") == "5.3.0"
assert Version("1.3") <= Version(version("huggingface-hub")) < Version("2")
PY
then
    printf 'Installing pins: omnivoice==0.2.1 transformers==5.3.0 huggingface-hub>=1.3,<2\n'
    "$VENV_PY" -m pip install omnivoice==0.2.1 transformers==5.3.0 'huggingface-hub>=1.3,<2' \
        || die 'pip install failed; see output above (the base env was not touched).'
else
    printf 'Pinned versions already satisfied; skipping pip install (idempotent).\n'
fi

printf 'Verifying runtime in %s ...\n' "$VENV_DIR"
"$VENV_PY" - <<'PY' || die 'version verification failed.'
from importlib.metadata import version
from packaging.version import Version
import torch, transformers, omnivoice
from omnivoice import OmniVoice

assert transformers.__version__ == "5.3.0", transformers.__version__
assert version("omnivoice") == "0.2.1", version("omnivoice")
assert Version("1.3") <= Version(version("huggingface-hub")) < Version("2")
assert hasattr(OmniVoice, "from_pretrained"), "OmniVoice.from_pretrained missing"
print(f"omnivoice={version('omnivoice')} transformers={transformers.__version__} "
      f"huggingface-hub={version('huggingface-hub')} torch={torch.__version__}")
print(f"CUDA available: {torch.cuda.is_available()}")
PY

printf '\nHotovo. Použitie (reálna syntéza je opt-in):\n'
printf '  source %s/bin/activate\n' "$VENV_DIR"
printf '  python -c "import transformers; print(transformers.__version__)"  # -> 5.3.0\n'
