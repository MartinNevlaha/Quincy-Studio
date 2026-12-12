"""Check GitHub Releases asynchronously and offer the installer in the browser."""

from __future__ import annotations

import json
import time

from quincy_studio.updates import RELEASES_URL, find_update, installed_version, update_asset


_CHECK_INTERVAL = 24 * 60 * 60
_REQUEST_TIMEOUT_MS = 6_000
_RESPONSE_LIMIT = 4 * 1024 * 1024


def update_settings():
    from PySide6.QtCore import QSettings

    return QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "Quincy", "Studio")


def build_update_checker(window):
    """Attach the network request and update notice to the desktop window."""
    from PySide6.QtCore import QObject, QTimer, QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
    from PySide6.QtWidgets import QPushButton

    class UpdateChecker(QObject):
        def __init__(self):
            super().__init__(window)
            self.version = installed_version()
            self.asset = update_asset()
            self.settings = update_settings()
            self.manager = QNetworkAccessManager(self)
            self.reply = None
            self.manual = False
            self.offer = None
            self.button = QPushButton(window)
            self.button.setObjectName("downloadStudioUpdate")
            self.button.hide()
            self.button.clicked.connect(self.open_download)
            window.statusBar().addPermanentWidget(self.button)
            self.deadline = QTimer(self, singleShot=True, interval=_REQUEST_TIMEOUT_MS)
            self.deadline.timeout.connect(self.abort)
            self.schedule = QTimer(self, interval=60 * 60 * 1000)
            self.schedule.timeout.connect(self.check_automatically)
            self.startup = QTimer(self, singleShot=True, interval=1500)
            self.startup.timeout.connect(self.check_automatically)

        @property
        def available(self):
            return self.version is not None and self.asset is not None

        def automatic_enabled(self):
            return self.settings.value("updates/automatic", True, type=bool)

        def set_automatic(self, enabled):
            self.settings.setValue("updates/automatic", enabled)

        def start(self):
            if self.available:
                self.startup.start()
                self.schedule.start()

        def check_automatically(self):
            if self.automatic_enabled():
                now = int(time.time())
                last = self.settings.value("updates/last-attempt", 0, type=int)
                if not 0 <= now - last < _CHECK_INTERVAL:
                    self.check(manual=False)

        def check(self, *, manual=True):
            if not self.available:
                return
            if manual:
                window.statusBar().showMessage("Kontrolujem aktualizácie…")
            if self.reply is not None:
                self.manual |= manual
                return
            self.manual = manual
            self.settings.setValue("updates/last-attempt", int(time.time()))
            request = QNetworkRequest(QUrl(RELEASES_URL))
            request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, f"Quincy-Studio/{self.version}")
            request.setRawHeader(b"Accept", b"application/vnd.github+json")
            request.setAttribute(
                QNetworkRequest.Attribute.RedirectPolicyAttribute,
                QNetworkRequest.RedirectPolicy.ManualRedirectPolicy,
            )
            self.reply = self.manager.get(request)
            self.reply.readyRead.connect(self.limit_response)
            self.reply.finished.connect(self.finished)
            self.deadline.start()

        def limit_response(self):
            if self.reply.bytesAvailable() > _RESPONSE_LIMIT:
                self.abort()

        def abort(self):
            if self.reply is not None:
                self.reply.abort()

        def finished(self):
            self.deadline.stop()
            reply, self.reply = self.reply, None
            try:
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                if (reply.error() != QNetworkReply.NetworkError.NoError or status != 200
                        or reply.bytesAvailable() > _RESPONSE_LIMIT):
                    raise ValueError("GitHub release request failed")
                self.offer = find_update(json.loads(bytes(reply.readAll())), self.version, self.asset)
            except (ValueError, UnicodeError):
                if self.manual:
                    window.statusBar().showMessage("Aktualizácie sa nepodarilo overiť. Skúste to znova.", 9000)
                return
            finally:
                reply.deleteLater()
            self.button.setVisible(self.offer is not None)
            if self.offer is not None:
                self.button.setText(f"Stiahnuť verziu {self.offer.version}")
                window.statusBar().clearMessage()
            elif self.manual:
                window.statusBar().showMessage("Novšia verzia pre tento systém zatiaľ nie je dostupná.", 9000)

        def open_download(self):
            if self.offer is not None and not QDesktopServices.openUrl(QUrl(self.offer.url)):
                window.statusBar().showMessage("Nepodarilo sa otvoriť stiahnutie v prehliadači.", 9000)

    return UpdateChecker()
