"""Android installation dialog for the packaged desktop app."""

from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
from shutil import copy2

from quincy_studio.android_install import android_builds, share_android_apk
from quincy_studio.qr.render import qr_matrix
from quincy_studio.gui.sd_volumes import require_local_export


def _local_addresses():
    from PySide6.QtNetwork import QAbstractSocket, QNetworkInterface

    flag = QNetworkInterface.InterfaceFlag
    addresses = []
    seen = set()
    for interface in QNetworkInterface.allInterfaces():
        flags = interface.flags()
        if not (flags & flag.IsUp and flags & flag.IsRunning) or flags & flag.IsLoopBack:
            continue
        for entry in interface.addressEntries():
            ip = entry.ip()
            if ip.protocol() != QAbstractSocket.NetworkLayerProtocol.IPv4Protocol or ip.isLinkLocal():
                continue
            host = ip.toString()
            if host not in seen:
                seen.add(host)
                addresses.append((interface.humanReadableName(), host))
    return sorted(addresses, key=lambda item: (
        not item[0].lower().startswith(("wl", "wi-fi", "wifi", "en", "eth")),
        not item[0].lower().startswith(("wl", "wi-fi", "wifi")),
    ))


def _qr_pixmap(url):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainter, QPixmap

    matrix = qr_matrix(url)
    module = 256 // len(matrix)
    side = module * len(matrix)
    image = QPixmap(side, side)
    image.fill(Qt.GlobalColor.white)
    with QPainter(image) as painter:
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    painter.fillRect(x * module, y * module, module, module, Qt.GlobalColor.black)
    return image


def build_android_install_dialog(apk: Path, parent=None):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QLabel, QPushButton, QVBoxLayout,
    )

    dialog = QDialog(parent)
    dialog.setWindowTitle("Quincy Mobile pre Android")
    dialog.setMinimumWidth(420)
    layout = QVBoxLayout(dialog)
    builds = android_builds(apk)
    versions = QComboBox(objectName="androidBuild")
    versions.setAccessibleName("Verzia aplikácie pre Android")
    for label, path, filename in builds:
        versions.addItem(label)
    if len(builds) > 1:
        layout.addWidget(versions)
    elif builds:
        layout.addWidget(QLabel(builds[0][0]))
    instructions = QLabel(
        "Android 8 alebo novší · ARM64.\n\n"
        "Pripojte telefón k rovnakej miestnej sieti ako počítač. "
        "Naskenujte QR kód, otvorte stiahnutú APK a potvrďte inštaláciu v Androide. "
        "Počas sťahovania nechajte toto okno otvorené."
    )
    instructions.setWordWrap(True)
    layout.addWidget(instructions)

    notice = QLabel(
        "Verejné a testovacie verzie majú odlišný podpis. "
        "Aplikáciu aktualizujte iba verziou s rovnakým podpisom. "
        "Odinštalovaním by ste mohli stratiť postup v hrách aj galériu."
    )
    notice.setWordWrap(True)
    layout.addWidget(notice)

    online = QLabel(
        '<a href="https://github.com/MartinNevlaha/Quincy-Studio/releases/download/'
        'quincy-mobile-0.3.3/Quincy-Mobile-Android.apk">Stiahnuť Quincy Mobile 0.3.3 z GitHubu</a>'
    )
    online.setOpenExternalLinks(True)
    layout.addWidget(online)
    networks = QComboBox()
    for name, host in _local_addresses():
        networks.addItem(f"{name} ({host})", host)
    network_form = QFormLayout()
    network_form.addRow("Pripojenie", networks)
    layout.addLayout(network_form)
    qr = QLabel()
    qr.setObjectName("androidQr")
    qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
    qr.setAccessibleName("QR kód na stiahnutie aplikácie Quincy Mobile")
    qr.hide()
    layout.addWidget(qr)
    url = QLabel()
    url.setObjectName("androidDownloadUrl")
    url.setAlignment(Qt.AlignmentFlag.AlignCenter)
    url.setWordWrap(True)
    url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    url.hide()
    layout.addWidget(url)
    status = QLabel()
    status.setWordWrap(True)
    status.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(status)

    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.button(QDialogButtonBox.StandardButton.Close).setText("Zavrieť")
    share = buttons.addButton("Zobraziť QR kód", QDialogButtonBox.ButtonRole.ActionRole)
    share.setObjectName("androidShare")
    save = buttons.addButton("Uložiť APK…", QDialogButtonBox.ButtonRole.ActionRole)
    save.setObjectName("androidSave")
    share.setEnabled(networks.count() > 0 and bool(builds))
    save.setEnabled(bool(builds))
    if not builds:
        status.setText("V tejto inštalácii chýba lokálny súbor APK. Použite odkaz na GitHub.")
    elif not networks.count():
        status.setText("Počítač nemá dostupné pripojenie IPv4. APK môžete uložiť do súboru.")
    status.setVisible(bool(status.text()))
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    sharing = ExitStack()
    dialog.finished.connect(sharing.close)

    def show_status(message=""):
        status.setText(message)
        status.setVisible(bool(message))
        dialog.adjustSize()

    def toggle_sharing():
        if not url.isHidden():
            sharing.close()
            qr.hide()
            url.hide()
            networks.setEnabled(True)
            versions.setEnabled(True)
            share.setText("Zobraziť QR kód")
            show_status()
            return
        try:
            selected = builds[versions.currentIndex()][1]
            address = sharing.enter_context(share_android_apk(selected, networks.currentData()))
            qr.setPixmap(_qr_pixmap(address))
        except (OSError, ValueError, ImportError) as error:
            sharing.close()
            show_status(f"Zdieľanie sa nepodarilo spustiť. {error}")
            return
        url.setText(address)
        qr.show()
        url.show()
        networks.setEnabled(False)
        versions.setEnabled(False)
        share.setText("Ukončiť zdieľanie")
        show_status()

    def save_apk():
        _, selected, suggested = builds[versions.currentIndex()]
        filename, _ = QFileDialog.getSaveFileName(dialog, "Uložiť Quincy Mobile", suggested, "Aplikácia Android (*.apk)")
        if not filename:
            return
        destination = Path(filename)
        if destination.suffix.lower() != ".apk":
            show_status("Použite názov súboru s príponou .apk.")
            return
        try:
            require_local_export(destination)
            if destination.resolve() in {item[1].resolve() for item in builds}:
                show_status("Vyberte iné miesto, aby zostala pribalená aplikácia zachovaná.")
                return
            copy2(selected, destination)
        except (OSError, ValueError) as error:
            show_status(f"APK sa nepodarilo uložiť. {error}")
            return
        show_status("APK je uložená. Preneste ju do telefónu a otvorte ju v Androide.")

    share.clicked.connect(toggle_sharing)
    save.clicked.connect(save_apk)
    return dialog
