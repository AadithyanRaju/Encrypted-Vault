"""Shared UI constants for the Encrypted Vault application."""

# Status message styling constants
MESSAGE_COLORS = {
    "info": "#e3f2fd",      # Light blue
    "warning": "#fff3e0",   # Light orange
    "error": "#ffebee",     # Light red
    "success": "#e8f5e9"    # Light green
}

MESSAGE_BORDER_COLORS = {
    "info": "#2196F3",      # Blue
    "warning": "#FF9800",   # Orange
    "error": "#F44336",     # Red
    "success": "#4CAF50"    # Green
}

MESSAGE_TEXT_COLORS = {
    "info": "#0d47a1",      # Dark blue
    "warning": "#e65100",   # Dark orange
    "error": "#b71c1c",     # Dark red
    "success": "#1b5e20"    # Dark green
}

# Status bar text colours (on the blue VS Code-style status bar)
STATUS_TEXT_COLORS = {
    "info": "#ffffff",
    "success": "#ffffff",
    "warning": "#ffe08a",
    "error": "#ffb3b3",
}

# Dark theme modelled on VS Code's default dark look.
VSCODE_STYLESHEET = """
QMainWindow, QWidget { background-color: #1f1f1f; color: #cccccc; font-size: 13px; }
QMenuBar { background-color: #181818; color: #cccccc; border-bottom: 1px solid #2b2b2b; }
QMenuBar::item { padding: 4px 10px; background: transparent; }
QMenuBar::item:selected { background-color: #2a2d2e; }
QMenu { background-color: #1f1f1f; color: #cccccc; border: 1px solid #454545; padding: 4px; }
QMenu::item { padding: 5px 24px 5px 20px; }
QMenu::item:selected { background-color: #0078d4; color: #ffffff; }
QMenu::item:disabled { color: #6b6b6b; }
QMenu::separator { height: 1px; background: #454545; margin: 4px 8px; }

#sidebar, #sidebar QWidget { background-color: #181818; }
#sideTitle { color: #bbbbbb; font-size: 11px; font-weight: bold; letter-spacing: 1px; }
#vaultLabel { color: #cccccc; font-size: 11px; font-weight: bold; padding: 4px 12px; }
#hint { color: #9d9d9d; }
QToolButton#sideTool { border: none; padding: 3px; border-radius: 4px; }
QToolButton#sideTool:hover { background-color: #2b2b2b; }

QTreeWidget#explorerTree { background-color: #181818; border: none; outline: 0; }
QTreeWidget#explorerTree::item { height: 24px; color: #cccccc; }
QTreeWidget#explorerTree::item:hover { background-color: #2a2d2e; }
QTreeWidget#explorerTree::item:selected { background-color: #04395e; color: #ffffff; }
QTreeWidget QCheckBox { background: transparent; }

QLineEdit { background-color: #313131; color: #cccccc; border: 1px solid #3c3c3c; border-radius: 4px;
            padding: 4px 6px; selection-background-color: #264f78; }
QLineEdit:focus { border: 1px solid #0078d4; }
QLineEdit:disabled { color: #6b6b6b; }

QPushButton { background-color: #313131; color: #cccccc; border: 1px solid #3c3c3c; border-radius: 4px; padding: 5px 12px; }
QPushButton:hover { background-color: #3c3c3c; }
QPushButton:disabled { color: #6b6b6b; }
QPushButton#primary { background-color: #0078d4; color: #ffffff; border: none; }
QPushButton#primary:hover { background-color: #026ec1; }
QPushButton#link { background: transparent; border: none; color: #4daafc; padding: 2px 4px; }
QPushButton#link:disabled { color: #6b6b6b; }

QSplitter#mainSplitter::handle { background-color: #2b2b2b; }

#welcome { background-color: #1f1f1f; color: #cccccc; }
QTabWidget#editorTabs::pane { border: none; border-top: 1px solid #2b2b2b; background-color: #1f1f1f; }
QTabWidget#editorTabs QTabBar { background-color: #181818; }
QTabWidget#editorTabs QTabBar::tab { background-color: #181818; color: #9d9d9d; padding: 7px 10px 7px 12px;
            border: none; border-right: 1px solid #2b2b2b; border-top: 1px solid transparent; min-width: 80px; }
QTabWidget#editorTabs QTabBar::tab:selected { background-color: #1f1f1f; color: #ffffff; border-top: 1px solid #0078d4; }
QTabWidget#editorTabs QTabBar::tab:hover:!selected { background-color: #1f1f1f; }
QToolButton#tabClose { color: #9d9d9d; border: none; border-radius: 3px; padding: 0 3px; font-size: 11px; }
QToolButton#tabClose:hover { background-color: #3c3c3c; color: #ffffff; }

QTextEdit, QPlainTextEdit { background-color: #1f1f1f; color: #cccccc; border: none; selection-background-color: #264f78; }
QScrollArea { border: none; }
QScrollBar:vertical { background: transparent; width: 12px; }
QScrollBar::handle:vertical { background: #424242; min-height: 24px; }
QScrollBar:horizontal { background: transparent; height: 12px; }
QScrollBar::handle:horizontal { background: #424242; min-width: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }

QStatusBar#statusBar { background-color: #0078d4; color: #ffffff; }
QStatusBar#statusBar QLabel { background: transparent; color: #ffffff; padding: 0 8px; }
QStatusBar#statusBar::item { border: none; }
QPushButton#statusButton { background: transparent; color: #ffffff; border: none; padding: 2px 10px; }
QPushButton#statusButton:hover { background-color: #1f8ad2; }

QDialog { background-color: #1f1f1f; }
QToolTip { background-color: #252526; color: #cccccc; border: 1px solid #454545; }
"""
