"""Share the packaged Android companion over a selected local IPv4 address."""

from __future__ import annotations

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from os import fstat
from pathlib import Path
from secrets import token_urlsafe
from threading import Event, Thread

APK_NAME = "Quincy-Mobile-arm64.apk"
APK_RELATIVE_PATH = Path("mobile") / APK_NAME


@contextmanager
def share_android_apk(apk: Path, host: str):
    address = IPv4Address(host)
    if address.is_unspecified or address.is_multicast or address.is_reserved:
        raise ValueError("Select a local IPv4 address")
    if not apk.is_file():
        raise FileNotFoundError(apk)

    endpoint = f"/{token_urlsafe(24)}/{APK_NAME}"
    stopped = Event()

    class ApkDownload(BaseHTTPRequestHandler):
        timeout = 15

        def do_HEAD(self):
            self._send_apk(body=False)

        def do_GET(self):
            self._send_apk(body=True)

        def _send_apk(self, *, body):
            if self.path != endpoint or stopped.is_set():
                self.send_error(404)
                return
            try:
                file = apk.open("rb")
            except OSError:
                self.send_error(404)
                return
            with file:
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/vnd.android.package-archive")
                    self.send_header("Content-Disposition", f'attachment; filename="{APK_NAME}"')
                    self.send_header("Content-Length", str(fstat(file.fileno()).st_size))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    if body:
                        for block in iter(lambda: file.read(256 * 1024), b""):
                            if stopped.is_set():
                                break
                            self.wfile.write(block)
                except (ConnectionError, TimeoutError):
                    return

        def log_message(self, format, *args):
            # The download URL contains the session token.
            pass

    with ThreadingHTTPServer((str(address), 0), ApkDownload) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        worker.start()
        try:
            yield f"http://{address}:{server.server_port}{endpoint}"
        finally:
            stopped.set()
            server.shutdown()
            worker.join()
