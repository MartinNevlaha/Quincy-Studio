"""Task-based navigation for the desktop Studio."""

_SHELL_STYLE = """
QFrame#studioRail { background: #282443; border: 0; }
QLabel#studioBrand { color: #fffaf0; font-size: 24px; font-weight: 800; }
QLabel#studioBrandDetail { color: #d3cae8; font-size: 13px; }
QPushButton[studioNavigation="true"] {
    text-align: left; padding: 11px 12px; color: #f7f4ff; background: transparent;
    border: 2px solid transparent; border-radius: 9px; font-size: 14px;
}
QPushButton[studioNavigation="true"]:checked { background: #544879; }
QPushButton[studioNavigation="true"]:hover { background: #463c68; }
QPushButton[studioNavigation="true"]:focus { border-color: #e0cfff; }
QTabWidget#studioWorkspace::pane { border: 0; }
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
"""


def build_studio_home(tasks):
    """Show actions and explain what each one does before opening its tool."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QFrame, QGridLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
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
        card_layout.addWidget(detail)
        card_layout.addStretch()
        grid.addWidget(card, index // 2, index % 2)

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
    sidebar.setSpacing(4)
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
