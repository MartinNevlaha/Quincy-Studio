"""Task-based navigation for the desktop Studio."""

from pathlib import Path

_SHELL_STYLE = """
QFrame#studioRail { background: #282443; border: 0; }
QLabel#studioBrand { color: #fffaf0; font-size: 24px; font-weight: 800; }
QLabel#studioBrandDetail { color: #d3cae8; font-size: 13px; }
QPushButton[studioNavigation="true"] {
    text-align: left; padding: 8px 12px; color: #f7f4ff; background: transparent;
    border: 2px solid transparent; border-radius: 9px; font-size: 14px;
}
QPushButton[studioNavigation="true"]:checked { background: #544879; }
QPushButton[studioNavigation="true"]:hover { background: #463c68; }
QPushButton[studioNavigation="true"]:focus { border-color: #e0cfff; }
QTabWidget#studioWorkspace::pane { border: 0; }
QWidget#lessonAuthoring, QGroupBox#sdDashboard, QWidget#cardAuthoring {
    background: #faf8f4; border: 0; color: #2d2447;
}
QGroupBox#sdDashboard::title { color: transparent; }
QWidget#lessonAuthoring QLabel, QGroupBox#sdDashboard QLabel, QWidget#cardAuthoring QLabel {
    color: #393451; font-size: 14px;
}
QWidget#lessonAuthoring QLabel[studioHeading="true"], QGroupBox#sdDashboard QLabel[studioHeading="true"],
QWidget#cardAuthoring QLabel[studioHeading="true"] { color: #2d2447; font-size: 24px; font-weight: 750; }
QWidget#lessonAuthoring QLineEdit, QGroupBox#sdDashboard QLineEdit, QWidget#cardAuthoring QLineEdit,
QWidget#lessonAuthoring QSpinBox, QWidget#lessonAuthoring QComboBox, QGroupBox#sdDashboard QComboBox,
QPlainTextEdit#sdOperationDetails {
    padding: 6px; border: 1px solid #d5cfdf; border-radius: 6px; background: white; color: #29243f;
    selection-background-color: #5b4596; selection-color: white; font-size: 14px;
}
QWidget#lessonAuthoring QComboBox QLineEdit { padding: 0; border: 0; }
QWidget#lessonAuthoring QPushButton, QGroupBox#sdDashboard QPushButton, QWidget#cardAuthoring QPushButton {
    background: #fff; color: #503c81; font-size: 14px; padding: 7px 10px;
    border: 1px solid #d6cde9; border-radius: 7px;
}
QGroupBox#sdDashboard QPushButton[studioPrimary="true"], QWidget#lessonAuthoring QPushButton[studioPrimary="true"],
QWidget#cardAuthoring QPushButton#createCard {
    background: #5b4596; color: white; font-weight: 700; border-color: #5b4596;
}
QWidget#lessonAuthoring QPushButton:hover, QGroupBox#sdDashboard QPushButton:hover,
QWidget#cardAuthoring QPushButton:hover, QGroupBox#sdDashboard QPushButton:checked {
    background: #e9e1fa; color: #392957;
}
QWidget#lessonAuthoring QPushButton:disabled, QGroupBox#sdDashboard QPushButton:disabled,
QWidget#cardAuthoring QPushButton:disabled {
    background: #f0eef2; color: #797483; border-color: #e4e1e7;
}
QWidget#lessonAuthoring QPushButton:focus, QGroupBox#sdDashboard QPushButton:focus,
QWidget#cardAuthoring QPushButton:focus { border: 2px solid #8671bd; padding: 6px 9px; }
QGroupBox#sdDashboard QLabel#sdOperationStatus, QWidget#lessonAuthoring QLabel#lessonExportStatus,
QWidget#cardAuthoring QLabel#cardExportStatus { font-weight: 600; padding: 4px 0; }
"""

_HOME_STYLE = """
QScrollArea#studioHome, QWidget#studioHomeContent { background: #faf8f4; border: 0; }
QFrame#studioWelcome { background: #e9e1fa; border: 0; border-radius: 20px; }
QLabel#studioWelcomeTitle { color: #2d2447; font-size: 28px; font-weight: 800; }
QLabel#studioWelcomeText { color: #51466a; font-size: 15px; }
QFrame[studioTask="true"] { background: white; border: 1px solid #e2dceb; border-radius: 15px; }
QLabel[studioTaskDescription="true"] { color: #514b60; font-size: 14px; }
QPushButton[studioTaskButton="true"] {
    background: #5b4596; color: white; font-size: 15px; font-weight: 700;
    border: 2px solid transparent; border-radius: 10px; padding: 10px 12px;
    text-align: left;
}
QPushButton[studioTaskButton="true"]:hover { background: #493478; }
QPushButton[studioTaskButton="true"]:focus { border-color: #22153e; }
QLabel#recentLabel { color: #393451; font-size: 15px; font-weight: 700; }
QComboBox#recentFiles, QPushButton#openRecent {
    background: white; color: #392957; padding: 8px; border: 1px solid #d5cfdf; border-radius: 7px;
}
QPushButton#openRecent:hover { background: #e9e1fa; }
"""


def build_studio_home(tasks, *, open_recent=None):
    """Show actions and explain what each one does before opening its tool."""
    from PySide6.QtCore import QSettings, QStandardPaths, Qt
    from PySide6.QtWidgets import (
        QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
    )

    page = QScrollArea()
    page.setObjectName("studioHome")
    page.setWidgetResizable(True)
    page.setStyleSheet(_HOME_STYLE)
    content = QWidget()
    content.setObjectName("studioHomeContent")
    page.setWidget(content)
    layout = QVBoxLayout(content)
    layout.setContentsMargins(26, 24, 26, 24)
    layout.setSpacing(18)

    welcome = QFrame()
    welcome.setObjectName("studioWelcome")
    welcome_layout = QVBoxLayout(welcome)
    welcome_layout.setContentsMargins(24, 20, 24, 20)
    title = QLabel("Čo dnes vytvoríme?")
    title.setObjectName("studioWelcomeTitle")
    title.setWordWrap(True)
    welcome_layout.addWidget(title)
    intro = QLabel("Pripravte kresby, kartičky a lekcie pre robota Quincy.")
    intro.setObjectName("studioWelcomeText")
    intro.setWordWrap(True)
    welcome_layout.addWidget(intro)
    layout.addWidget(welcome)

    grid = QGridLayout()
    grid.setSpacing(14)
    grid.setColumnStretch(0, 1)
    grid.setColumnStretch(1, 1)
    layout.addLayout(grid)
    card_status = None
    for index, (object_name, label, description, activate) in enumerate(tasks):
        card = QFrame()
        card.setProperty("studioTask", True)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 16, 16, 16)
        card_layout.setSpacing(10)
        button = QPushButton(label)
        button.setObjectName(object_name)
        button.setProperty("studioTaskButton", True)
        button.setAccessibleDescription(description)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(activate)
        card_layout.addWidget(button)
        detail = QLabel(description)
        detail.setProperty("studioTaskDescription", True)
        detail.setWordWrap(True)
        if object_name == "homePrepareCard":
            card_status = detail
            detail.setTextFormat(Qt.TextFormat.PlainText)
        card_layout.addWidget(detail)
        card_layout.addStretch()
        grid.addWidget(card, index // 2, index % 2)

    def update_card(message):
        if card_status is not None:
            card_status.setText(message)

    page.update_card = update_card
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    settings = QSettings(str(Path(location) / "quincy-recent.ini"), QSettings.Format.IniFormat)
    recent = QWidget()
    row = QHBoxLayout(recent)
    row.setContentsMargins(0, 0, 0, 0)
    choices = QComboBox(objectName="recentFiles")
    choices.setAccessibleName("Nedávne projekty")
    row.addWidget(QLabel("Nedávne projekty", objectName="recentLabel"))
    row.addWidget(choices, 1)
    open_button = QPushButton("Otvoriť", objectName="openRecent")
    open_button.clicked.connect(lambda: open_recent(Path(choices.currentData())))
    row.addWidget(open_button)
    layout.addWidget(recent)

    def refresh_recent():
        choices.clear()
        for path, title in entries:
            choices.addItem(f"{title}  ·  {Path(path).parent.name}", path)
            choices.setItemData(choices.count() - 1, path, Qt.ItemDataRole.ToolTipRole)
        recent.setVisible(bool(entries) and open_recent is not None)

    paths = settings.value("paths", [], type=list)
    titles = settings.value("titles", [], type=list)
    entries = [(p, t) for p, t in zip(paths, titles) if Path(p).is_file()]

    def remember(path, title):
        filename = str(Path(path).absolute())
        entries[:] = [(filename, str(title or Path(path).stem))] + [e for e in entries if e[0] != filename][:5]
        settings.setValue("paths", [p for p, _ in entries])
        settings.setValue("titles", [t for _, t in entries])
        settings.sync()
        refresh_recent()

    page.remember = remember
    refresh_recent()
    layout.addStretch()
    return page


def build_studio_shell(tabs, navigation):
    """Keep the main sections available while a form or preview is open."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

    shell = QWidget()
    shell.setStyleSheet(_SHELL_STYLE)
    layout = QHBoxLayout(shell)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    rail = QFrame()
    rail.setObjectName("studioRail")
    sidebar = QVBoxLayout(rail)
    sidebar.setContentsMargins(14, 22, 14, 16)
    sidebar.setSpacing(3)
    brand = QLabel("Quincy Studio")
    brand.setObjectName("studioBrand")
    sidebar.addWidget(brand)
    brand_detail = QLabel("Pre rodičov a učiteľov")
    brand_detail.setObjectName("studioBrandDetail")
    sidebar.addWidget(brand_detail)
    sidebar.addSpacing(18)
    buttons = {}

    def show_page(page):
        tabs.setCurrentWidget(page)
        update_selection(tabs.currentIndex())

    for name, label, page in navigation:
        button = QPushButton(label)
        button.setObjectName(name)
        button.setProperty("studioNavigation", True)
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False, target=page: show_page(target))
        sidebar.addWidget(button)
        buttons[page] = button
    sidebar.addStretch()

    def update_selection(index):
        active = tabs.widget(index)
        for page, button in buttons.items():
            button.setChecked(page is active)

    tabs.setObjectName("studioWorkspace")
    tabs.tabBar().hide()
    tabs.currentChanged.connect(update_selection)
    update_selection(tabs.currentIndex())
    layout.addWidget(rail)
    layout.addWidget(tabs, 1)
    return shell
