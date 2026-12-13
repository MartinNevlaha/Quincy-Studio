"""Install the pinned FLUX.2 Klein bundle. Only the standard library is needed."""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import file_digest, sha256
from http.client import HTTPException
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
from urllib.request import Request, urlopen
from zipfile import ZipFile

HF = ("https://huggingface.co/manishdashsharma/flux2-klein-4b-gguf/resolve/"
      "37899b123f28719962abcbd2a259eef6fd28c787/")
WEIGHTS = {
    "flux-2-klein-4b-q4_0.gguf": (2256889280, "9c5939d55e3ac76e3a700029770fcc5e1b873d12c2a6d22c6c3fec217488e718"),
    "Qwen3-4B-Q4_K_S.gguf": (2383310112, "78cea0ccfd5fd7af5761f7dfdeebd2ec8f04328be0f1e6f70e2213a6f1309bc9"),
    "flux2-vae.safetensors": (336211292, "868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3"),
}
RELEASE = "https://github.com/leejet/stable-diffusion.cpp/releases/download/master-1239-786ac39/"
RUNTIMES = {
    "linux": ("sd-master-786ac39-bin-Linux-Ubuntu-24.04-x86_64-vulkan.zip", 45964339,
              "3be2e5200973ac3906ddb4259828820064142d5310d6626b1964d8c2e98a39ba"),
    "win32": ("sd-master-786ac39-bin-win-vulkan-x64.zip", 32666632,
              "a0984c54dafa4b271bfc5e085ccdfdfa66ff6e46fd721e7c109374c13e3281d9"),
}
FOLDER = "flux-klein-4b"
SYSTEM = Path("/var/lib/quincy-studio") / FOLDER
CHUNK = 1024 * 1024


def user_path() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "Quincy Studio" / FOLDER
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "quincy-studio" / FOLDER


def executable(root: Path) -> Path:
    return root / "bin" / ("sd-cli.exe" if sys.platform == "win32" else "sd-cli")


def _version():
    return sha256(repr((WEIGHTS, RUNTIMES[sys.platform])).encode()).hexdigest()


def _stat(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def ready(root: Path) -> bool:
    """Check all installed files without rehashing 5 GB on each launch."""
    try:
        record = json.loads((root / "ready.json").read_text(encoding="utf-8"))
        files = record["files"]
        return (record["version"] == _version()
                and all(files[name][0] == size for name, (size, _) in WEIGHTS.items())
                and executable(root).relative_to(root).as_posix() in files
                and os.access(executable(root), os.X_OK)
                and all(_stat(root / path) == info for path, info in files.items()))
    except (OSError, KeyError, ValueError, TypeError, IndexError):
        return False


def install_path() -> Path:
    return SYSTEM if sys.platform == "linux" and ready(SYSTEM) else user_path()


def _valid(path, size, digest):
    if not path.is_file() or path.stat().st_size != size:
        return False
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest() == digest


def _download(url, path, size, digest, progress):
    if _valid(path, size, digest):
        progress(size)
        return
    part = path.with_suffix(path.suffix + ".part")
    for attempt in range(3):
        try:
            offset = part.stat().st_size if part.is_file() else 0
            if offset < size:
                request = Request(url, headers={"Range": f"bytes={offset}-"} if offset else {})
                with urlopen(request, timeout=60) as response:
                    if response.status == 206:
                        if not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                            raise OSError("Nesprávny rozsah súboru.")
                    else:
                        offset = 0
                    with part.open("ab" if offset else "wb") as stream:
                        while block := response.read(CHUNK):
                            offset += len(block)
                            if offset > size:
                                raise OSError("Nesprávna veľkosť súboru.")
                            stream.write(block)
                            progress(offset)
            if part.stat().st_size < size:
                raise OSError("Neúplné stiahnutie.")
            if not _valid(part, size, digest):
                part.unlink()
                raise OSError("Kontrolný súčet SHA-256 nesúhlasí.")
            part.replace(path)
            return
        except (OSError, HTTPException) as exc:
            if attempt == 2:
                raise OSError(f"Súbor {path.name} sa nepodarilo pripraviť. {exc}") from exc
            time.sleep(2 ** attempt)


@contextmanager
def _lock(root):
    with (root / ".install.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise OSError("Inštalácia FLUX už prebieha v inom okne.") from exc
        yield


def prepare_flux(root: Path, progress=lambda name, done, total: None):
    if ready(root):
        return
    root.mkdir(exist_ok=True, parents=True)
    with _lock(root):
        archive, length, digest = RUNTIMES[sys.platform]
        total = sum(size for size, _ in WEIGHTS.values()) + length
        remaining = sum(size for name, (size, _) in WEIGHTS.items()
                        if not (root / name).is_file() or (root / name).stat().st_size != size)
        if shutil.disk_usage(root).free < remaining + 250 * CHUNK:
            raise OSError(f"Na inštaláciu FLUX uvoľnite aspoň {(remaining + 250 * CHUNK) / 1e9:.1f} GB.")
        (root / "ready.json").unlink(missing_ok=True)
        done = 0
        for name, (size, checksum) in WEIGHTS.items():
            _download(HF + name, root / name, size, checksum,
                      lambda count: progress(name, done + count, total))
            done += size
        bundle = root / archive
        _download(RELEASE + archive, bundle, length, digest,
                  lambda count: progress("sd-cli", done + count, total))
        files = {name: _stat(root / name) for name in WEIGHTS}
        with tempfile.TemporaryDirectory(dir=root) as tmp, ZipFile(bundle) as z:
            binary = root / "bin"
            binary.mkdir(exist_ok=True)
            for name in z.namelist():
                if "/" in name or "\\" in name or name.startswith(("start-server", "sd-server")):
                    continue
                extracted = Path(z.extract(name, tmp))
                target = binary / name
                extracted.replace(target)
                files["bin/" + name] = _stat(target)
            executable(root).chmod(0o755)
            marker = Path(tmp) / "ready.json"
            marker.write_text(json.dumps({"files": files, "version": _version()}), encoding="utf-8")
            marker.replace(root / "ready.json")
        bundle.unlink()
