"""Release selection and the production menu flow for desktop updates."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from time import monotonic, sleep

import pytest


ROOT = "https://github.com/MartinNevlaha/Quincy-Studio"
WINDOWS = "Quincy-Studio-Offline-Setup-x64.exe"
LINUX = "Quincy-Studio-Offline-amd64.deb"


def release(tag, *names, **overrides):
    record = {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "assets": [{
            "name": name, "state": "uploaded", "size": 42,
            "browser_download_url": f"{ROOT}/releases/download/{tag}/{name}",
        } for name in names],
    }
    return record | overrides


def test_selects_latest_stable_release_with_an_installer_for_this_platform():
    from quincy_studio.updates import find_update

    records = [
        release("v0.9.2", LINUX),
        release("v0.9.1", WINDOWS),
        release("v0.9.10", WINDOWS),
        release("v0.9.20", WINDOWS, prerelease=True),
        release("v0.9.30", WINDOWS, draft=True),
        release("v0.9.40"),
        release("mobile-v1.2.0", "Quincy-Mobile.apk"),
    ]
    assert find_update(records, "0.9.0", WINDOWS).url == f"{ROOT}/releases/download/v0.9.10/{WINDOWS}"
    assert find_update(records, "0.9.0", LINUX).version == "0.9.2"
    assert find_update(records, "0.9.10", WINDOWS) is None


def test_rejects_mismatched_download_urls_invalid_tags_and_incomplete_uploads():
    from quincy_studio.updates import find_update

    wrong = release("v1.0.0", WINDOWS)
    wrong["assets"][0]["browser_download_url"] = f"https://example.org/{WINDOWS}"
    incomplete = release("v1.1.0", WINDOWS)
    incomplete["assets"][0]["state"] = "new"
    assert find_update([wrong, incomplete, release("v1.1.2-beta", WINDOWS)], "0.9.0", WINDOWS) is None
    with pytest.raises(ValueError):
        find_update({"message": "API rate limit exceeded"}, "0.9.0", WINDOWS)


@pytest.mark.parametrize(("legacy", "full"), [
    (WINDOWS, "Quincy-Studio-0.9.2-Full-Setup-x64.exe"),
    (LINUX, "Quincy-Studio-0.9.2-Full-amd64.deb"),
])
def test_prefers_the_full_installer_and_requires_the_release_version(legacy, full):
    from quincy_studio.updates import find_update

    records = [release("v0.9.3", full), release("v0.9.2", legacy, full)]
    assert find_update(records, "0.9.1", legacy).url == f"{ROOT}/releases/download/v0.9.2/{full}"
    assert find_update([release("v0.9.2", full)], "0.9.1", legacy).version == "0.9.2"


def test_build_revision_is_compared_numerically():
    from quincy_studio.updates import find_update

    assert find_update([release("v0.9.0-10", LINUX)], "0.9.0-9", LINUX).version == "0.9.0-10"
    assert find_update([release("v0.8.9-99", LINUX)], "0.9.0", LINUX) is None


def test_uses_the_installer_version_in_preference_to_source_metadata(tmp_path):
    from quincy_studio.updates import installed_version

    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.9.0"\n', encoding="utf-8")
    (tmp_path / "quincy-studio-version.txt").write_text("0.9.0-3\n", encoding="utf-8")
    assert installed_version(tmp_path) == "0.9.0-3"


@pytest.mark.parametrize("http_status", [200, 503])
def test_update_menu_offers_download_only_after_matching_release(app_settings, monkeypatch, http_status):
    core = pytest.importorskip("PySide6.QtCore")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    gui = pytest.importorskip("PySide6.QtGui")
    from quincy_studio.gui.app import build_main_window
    from quincy_studio.gui import updates

    full = "Quincy-Studio-0.9.1-Full-amd64.deb"
    response = json.dumps([release("v0.9.1", LINUX, full)]).encode()
    calls = []

    class ReleasesHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.path)
            self.send_response(http_status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), ReleasesHandler)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    opened = []
    monkeypatch.setattr(updates, "RELEASES_URL", f"http://127.0.0.1:{server.server_port}/releases")
    monkeypatch.setattr(updates, "update_asset", lambda: LINUX)
    monkeypatch.setattr(updates, "installed_version", lambda: "0.9.0")
    monkeypatch.setattr(gui.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    window = build_main_window()
    try:
        window.show()
        action = window.findChild(gui.QAction, "checkStudioUpdates")
        button = window.findChild(widgets.QPushButton, "downloadStudioUpdate")
        assert action is not None and button is not None
        assert button.isHidden()
        action.trigger()
        deadline = monotonic() + 5
        while window.update_checker.reply is not None and monotonic() < deadline:
            core.QCoreApplication.processEvents()
            sleep(0.01)
        assert window.update_checker.reply is None
        assert calls == ["/releases"]
        assert opened == []
        if http_status == 200:
            assert not button.isHidden()
            assert "0.9.1" in button.text()
            button.click()
            assert opened == [f"{ROOT}/releases/download/v0.9.1/{full}"]
        else:
            assert button.isHidden()
            assert "nepodarilo overiť" in window.statusBar().currentMessage()
    finally:
        window.close()
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)


def test_automatic_check_respects_last_attempt_and_the_menu_preference(app_settings, monkeypatch):
    gui = pytest.importorskip("PySide6.QtGui")
    from quincy_studio.gui.app import build_main_window
    from quincy_studio.gui import updates

    _application, settings = app_settings
    monkeypatch.setattr(updates, "update_asset", lambda: LINUX)
    monkeypatch.setattr(updates.time, "time", lambda: 200_000)
    settings.setValue("updates/last-attempt", 199_999)
    window = build_main_window()
    try:
        calls = []
        checker = window.update_checker
        monkeypatch.setattr(checker, "check", lambda *, manual: calls.append(manual))
        checker.check_automatically()
        assert calls == []
        settings.setValue("updates/last-attempt", 100_000)
        auto = window.findChild(gui.QAction, "automaticStudioUpdates")
        auto.setChecked(False)
        checker.check_automatically()
        assert calls == []
        auto.setChecked(True)
        checker.check_automatically()
        assert calls == [False]
        assert settings.value("updates/automatic", type=bool)
    finally:
        window.close()


@pytest.fixture
def app_settings(tmp_path, monkeypatch):
    core = pytest.importorskip("PySide6.QtCore")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    app = widgets.QApplication.instance() or widgets.QApplication([])
    from quincy_studio.gui import updates

    settings = core.QSettings(str(tmp_path / "test-settings.ini"), core.QSettings.Format.IniFormat)
    monkeypatch.setattr(updates, "update_settings", lambda: settings)
    return app, settings
