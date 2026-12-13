from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

import pytest


def test_official_and_test_apks_remain_separate(tmp_path, monkeypatch):
    from hashlib import sha256

    from quincy_studio import android_install

    test_apk = tmp_path / android_install.APK_NAME
    release = tmp_path / "Quincy-Mobile-Android.apk"
    monkeypatch.setattr(android_install, "TEST_APK_SHA256", sha256(b"test").hexdigest())
    monkeypatch.setattr(android_install, "APK_SHA256", sha256(b"release").hexdigest())
    assert android_install.android_builds(test_apk) == []
    test_apk.write_bytes(b"test")
    release.write_bytes(b"wrong file")
    assert [b[1] for b in android_install.android_builds(test_apk)] == [test_apk]
    release.write_bytes(b"release")
    builds = android_install.android_builds(test_apk)
    assert [b[1] for b in builds] == [release, test_apk]
    assert "0.3.3" in builds[0][2]
    assert "0.3.3-test" in builds[1][2]
    assert android_install.android_builds(release) == [builds[0]]


def test_share_serves_only_the_apk_and_stops_on_close(tmp_path):
    from quincy_studio.android_install import share_android_apk

    apk = tmp_path / "app.apk"
    apk.write_bytes(b"companion app")
    opener = build_opener(ProxyHandler({}))
    with share_android_apk(apk, "127.0.0.1") as url:
        with opener.open(url, timeout=2) as response:
            assert response.headers.get_content_type() == "application/vnd.android.package-archive"
            assert response.read() == apk.read_bytes()
        with opener.open(Request(url, method="HEAD"), timeout=2) as response:
            assert int(response.headers["Content-Length"]) == apk.stat().st_size
            assert response.read() == b""
        for invalid_url in (url.rsplit("/", 2)[0] + "/", url + "?other=1"):
            with pytest.raises(HTTPError) as error:
                opener.open(invalid_url, timeout=2)
            assert error.value.code == 404

    with pytest.raises(URLError):
        opener.open(url, timeout=2)


def test_share_rejects_wildcard_address(tmp_path):
    from quincy_studio.android_install import share_android_apk

    apk = tmp_path / "app.apk"
    apk.touch()
    with pytest.raises(ValueError), share_android_apk(apk, "0.0.0.0"):
        pytest.fail("APK must only be shared on a selected address")


def test_studio_action_downloads_apk_until_dialog_closes(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QDialog, QLabel, QPushButton

    from quincy_studio.gui import android_install
    from quincy_studio.gui.app import build_main_window, create_app

    app = create_app()
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"local companion app")
    monkeypatch.setattr(android_install, "_local_addresses", lambda: [("Test", "127.0.0.1")])
    window = build_main_window(android_apk_path=apk)
    action = window.findChild(QAction, "openAndroidInstall")
    assert action is not None
    opener = build_opener(ProxyHandler({}))
    result = {}

    def open_qr():
        dialog = app.activeModalWidget()
        try:
            dialog.findChild(QPushButton, "androidShare").click()
            result["url"] = dialog.findChild(QLabel, "androidDownloadUrl").text()
            with opener.open(result["url"], timeout=2) as response:
                result["apk"] = response.read()
            result["has_qr"] = not dialog.findChild(QLabel, "androidQr").pixmap().isNull()
        except Exception as error:
            result["error"] = error
        finally:
            if isinstance(dialog, QDialog):
                dialog.reject()

    QTimer.singleShot(0, open_qr)
    action.trigger()
    if "error" in result:
        raise result["error"]
    assert result["apk"] == apk.read_bytes()
    assert result["has_qr"]
    with pytest.raises(URLError):
        opener.open(result["url"], timeout=2)
    window.close()
