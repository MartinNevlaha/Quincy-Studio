"""Small pinned files exercise the real installer without downloading model weights."""
from hashlib import sha256
from io import BytesIO
import sys
from zipfile import ZipFile

import pytest

from quincy_studio import flux_install as installer


class Response(BytesIO):
    def __init__(self, data, offset=0):
        super().__init__(data[offset:])
        self.status = 206 if offset else 200
        self.headers = {"Content-Range": f"bytes {offset}-{len(data)-1}/{len(data)}"}


def test_install_resume_verify_offline_and_repair(tmp_path, monkeypatch):
    weights = b"model weights"
    archive = BytesIO()
    name = installer.executable(tmp_path).name
    with ZipFile(archive, "w") as z:
        z.writestr(name, b"runtime")
        z.writestr("lib.dll", b"dependency")
        z.writestr("sd-server.exe", b"server")
    runtime = archive.getvalue()
    monkeypatch.setattr(installer, "WEIGHTS", {"weights": (len(weights), sha256(weights).hexdigest())})
    monkeypatch.setattr(installer, "RUNTIMES", {
        sys.platform: ("sd.zip", len(runtime), sha256(runtime).hexdigest())
    })
    urls = []

    def download(request, **kwargs):
        urls.append(request.full_url)
        if request.full_url.startswith(installer.HF):
            assert request.get_header("Range") == "bytes=3-"
            return Response(weights, 3)
        assert request.full_url == installer.RELEASE + "sd.zip"
        return Response(runtime)

    (tmp_path / "weights.part").write_bytes(weights[:3])
    monkeypatch.setattr(installer, "urlopen", download)
    installer.prepare_flux(tmp_path)
    assert installer.ready(tmp_path)
    assert not (tmp_path / "bin/sd-server.exe").exists()
    assert (tmp_path / "weights").read_bytes() == weights
    installer.prepare_flux(tmp_path)
    assert len(urls) == 2
    (tmp_path / "bin/lib.dll").unlink()
    assert not installer.ready(tmp_path)
    installer.prepare_flux(tmp_path)
    assert installer.ready(tmp_path) and len(urls) == 3
    assert (tmp_path / "bin/lib.dll").read_bytes() == b"dependency"


def test_reject_corrupt_download_before_extraction(tmp_path, monkeypatch):
    monkeypatch.setattr(installer.time, "sleep", lambda _: None)
    monkeypatch.setattr(installer, "urlopen", lambda *args, **kw: Response(b"bad"))
    monkeypatch.setattr(installer, "WEIGHTS", {"test.gguf": (3, sha256(b"abc").hexdigest())})
    with pytest.raises(OSError, match="SHA-256"):
        installer.prepare_flux(tmp_path)
    assert not installer.ready(tmp_path)
    assert not (tmp_path / "test.gguf").exists()
    assert not installer.executable(tmp_path).exists()
