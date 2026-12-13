"""Install the pinned upstream runtime once, then launch Studio offline."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from queue import Empty, SimpleQueue
from pathlib import Path, PurePosixPath
import site
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen

APP = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(APP))
from quincy_studio import flux_install

LOCK = Path(__file__).with_name("runtime-lock.json")
READY = sha256(LOCK.read_bytes()).hexdigest()[:16]


def runtime_path():
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "Quincy Studio" / READY
    base = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share")))
    return base / "quincy-studio" / READY


def download(item, directory):
    path = directory / item["name"]
    digest = sha256()
    size = 0
    with urlopen(item["url"], timeout=50) as response, path.open("wb") as target:
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > item["size"]:
                raise ValueError(f"Unexpected size for {path.name}")
            digest.update(chunk)
            target.write(chunk)
    if size != item["size"] or digest.hexdigest() != item["sha256"]:
        raise ValueError(f"Unexpected checksum for {path.name}")
    return path


def phonemizer_data(archive, directory):
    with tarfile.open(archive, "r:bz2") as stream:
        for member in stream:
            parts = PurePosixPath(member.name).parts
            if len(parts) < 3 or parts[1] != "espeak-ng-data" or not member.isfile():
                continue
            if parts[0] != "vits-piper-sk_SK-lili-medium-int8" or ".." in parts:
                raise ValueError(f"Unexpected voice data path {member.name}")
            destination = directory.joinpath(*parts[1:])
            destination.parent.mkdir(parents=True, exist_ok=True)
            data = stream.extractfile(member)
            if data is None:
                raise ValueError(f"Missing voice data {member.name}")
            destination.write_bytes(data.read())
    if not (directory / "espeak-ng-data/sk_dict").is_file():
        raise ValueError("Missing Slovak eSpeak NG dictionary")


def prepare(runtime):
    if (runtime / "ready").is_file():
        return
    runtime.parent.mkdir(parents=True, exist_ok=True)
    metadata = json.loads(LOCK.read_text(encoding="utf-8"))
    recipes = metadata[sys.platform].copy()
    pip_recipe = recipes.pop("pip")
    with tempfile.TemporaryDirectory(prefix="quincy-runtime-", dir=runtime.parent) as temp:
        staging = Path(temp)
        downloads = staging / "downloads"
        downloads.mkdir()
        with ThreadPoolExecutor(max_workers=4) as pool:
            paths = list(pool.map(lambda item: download(item, downloads), recipes.values()))
        pip = download(pip_recipe, downloads)
        private = staging / "runtime"
        private.mkdir()
        command = "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('pip',run_name='__main__')"
        subprocess.run(
            [sys.executable, "-I", "-c", command, str(pip), "--isolated", "install", "--no-index",
             "--ignore-installed", "--no-deps", "--no-compile", "--target", str(private / "packages"), *map(str, paths)],
            check=True,
        )
        phonemizer_data(download(metadata["lili"], downloads), private / "voice")
        (private / "ready").write_text(READY, encoding="ascii")
        try:
            private.rename(runtime)
        except OSError:
            if not (runtime / "ready").is_file():
                raise


def launch(runtime):
    # Piper expects its model, tokens and phonemizer data in one directory.
    model = APP / "models/piper/sk_SK-lili-medium"
    voice = runtime / "voice"
    voice.mkdir(exist_ok=True)
    for name in ("sk_SK-lili-medium.onnx", "tokens.txt"):
        target = voice / name
        if not target.is_file():
            with tempfile.NamedTemporaryFile(dir=voice, delete=False) as staged:
                staged.write((model / name).read_bytes())
            Path(staged.name).replace(target)
    os.environ["QUINCY_PIPER_MODEL_DIR"] = str(voice)
    site.addsitedir(str(runtime / "packages"))
    from quincy_studio.gui.app import main

    return main()


def prepare_models(runtime, progress):
    prepare(runtime)
    flux_install.prepare_flux(flux_install.install_path(), progress)


def prepare_with_progress(runtime):
    if (runtime / "ready").is_file() and flux_install.ready(flux_install.install_path()):
        return
    import tkinter as tk
    from tkinter import messagebox, ttk

    window = tk.Tk()
    window.title("Quincy Studio")
    ttk.Label(window, text="Pripravujem prvé spustenie Quincy Studia").pack(padx=28, pady=(22, 8))
    updates = SimpleQueue()
    label = ttk.Label(window, text="Pripravujem knižnice a FLUX.2 Klein z Hugging Face (5 GB).")
    label.pack(padx=28, pady=(0, 8))
    progress = ttk.Progressbar(window, mode="indeterminate", length=280)
    progress.pack(padx=28, pady=(0, 22))
    progress.start()
    window.protocol("WM_DELETE_WINDOW", lambda: None)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(prepare_models, runtime, lambda *args: updates.put(args))

        def finish():
            try:
                while True:
                    name, done, total = updates.get_nowait()
                    progress.stop()
                    progress.configure(mode="determinate", value=100 * done / total)
                    label.configure(text=f"FLUX.2 Klein   {done/1e9:.2f} / {total/1e9:.2f} GB   ·   {name}")
            except Empty:
                pass
            if not future.done():
                window.after(100, finish)
                return
            if future.exception() is not None:
                messagebox.showerror("Quincy Studio", f"Príprava aplikácie zlyhala.\n{future.exception()}")
            window.quit()

        window.after(100, finish)
        window.mainloop()
        window.destroy()
        # Card generation needs FLUX. Keep backup and recovery usable offline.
        if not (runtime / "ready").is_file():
            future.result()


def main():
    runtime = runtime_path()
    if sys.argv[1:] in (["--prepare"], ["--prepare-flux"]):
        last = -1

        def report(name, done, total):
            nonlocal last
            percent = 100 * done // total
            if percent != last:
                print(f"FLUX.2 Klein   {percent}%   {name}", flush=True)
                last = percent

        if sys.argv[1:] == ["--prepare-flux"]:
            flux_install.prepare_flux(flux_install.SYSTEM, report)
        else:
            prepare_models(runtime, report)
        return 0
    if sys.platform == "linux":
        prepare_with_progress(runtime)
    else:
        prepare(runtime)
    return launch(runtime)


if __name__ == "__main__":
    raise SystemExit(main())
