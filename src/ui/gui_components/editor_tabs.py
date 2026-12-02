"""Tabbed editor area (centre pane) for the VS Code-style main window.

Each open vault file is decrypted into the session's TempWorkspace and shown
in its own tab using the existing viewer widgets. Closing a tab deletes that
file's decrypted copy; close_all() is used on lock, close and exit.
"""
from __future__ import annotations

import mimetypes
from dataclasses import dataclass, field
from pathlib import Path

from PyQt6 import QtWidgets, QtCore, QtGui

from ui.gui_components.workspace import TempWorkspace


@dataclass
class OpenFile:
    fid: str
    name: str
    relpath: str
    temp_path: Path
    widget: QtWidgets.QWidget
    kind: str
    closed: bool = field(default=False)


def _viewer_kind(name: str) -> str:
    mime, _ = mimetypes.guess_type(name)
    if mime:
        if mime.startswith("image/"):
            return "image"
        if mime == "application/pdf":
            return "pdf"
        if mime.startswith("video/"):
            return "video"
        if mime.startswith("audio/"):
            return "audio"
    return "text"


def _create_viewer(kind: str, path: str) -> QtWidgets.QWidget:
    # Imported lazily so a missing multimedia/WebEngine backend only affects
    # the file types that need it.
    if kind == "image":
        from ui.ImageViewer import ImageViewer
        return ImageViewer(path, None)
    if kind == "pdf":
        from ui.PDFViewer import PDFViewer
        return PDFViewer(path, None)
    if kind == "video":
        from ui.VideoPlayer import VideoPlayer
        return VideoPlayer(path, None)
    if kind == "audio":
        from ui.AudioPlayer import AudioPlayer
        return AudioPlayer(path, None)
    from ui.TextEditor import TextEditor
    return TextEditor(path, None)


def _embed(viewer: QtWidgets.QWidget) -> None:
    """Turn a viewer dialog into a plain child widget suitable for a tab."""
    viewer.setWindowFlags(QtCore.Qt.WindowType.Widget)
    viewer.setMinimumSize(0, 0)
    original_key_press = viewer.keyPressEvent

    def key_press(event: QtGui.QKeyEvent) -> None:
        # QDialog closes on Escape; inside a tab that would silently drop
        # the file (and any unsaved edits), so swallow it.
        if event.key() == QtCore.Qt.Key.Key_Escape:
            event.ignore()
            return
        original_key_press(event)

    viewer.keyPressEvent = key_press

    # The tab's own close button replaces the viewers' "Close" buttons.
    for btn in viewer.findChildren(QtWidgets.QPushButton):
        if btn.text().replace("&", "").strip().lower() == "close":
            btn.hide()


class EditorArea(QtWidgets.QStackedWidget):
    """Welcome page when empty, a QTabWidget of open files otherwise."""

    file_closed = QtCore.pyqtSignal(str)  # fid

    def __init__(self, parent=None):
        super().__init__(parent)
        self.workspace: TempWorkspace | None = None
        self._open: dict[str, OpenFile] = {}

        self.welcome = QtWidgets.QLabel()
        self.welcome.setObjectName("welcome")
        self.welcome.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.welcome.setWordWrap(True)
        self.addWidget(self.welcome)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setObjectName("editorTabs")
        self.tabs.setTabsClosable(False)  # custom close buttons per tab
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.setElideMode(QtCore.Qt.TextElideMode.ElideMiddle)
        self.tabs.tabCloseRequested.connect(self._on_tab_close_requested)
        self.addWidget(self.tabs)

        # Ctrl+W closes the current tab, Ctrl+Tab / Ctrl+Shift+Tab cycle tabs
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+W"), self, activated=self.close_current)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+Tab"), self, activated=lambda: self._cycle(1))
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+Shift+Tab"), self, activated=lambda: self._cycle(-1))
        self._icons = QtWidgets.QFileIconProvider()
        self.set_welcome_text("")
        self._sync_page()

    # ------------------------------------------------------------------
    def set_welcome_text(self, html: str) -> None:
        self.welcome.setText(html)

    def is_open(self, fid: str) -> bool:
        return fid in self._open

    def open_ids(self) -> list[str]:
        return list(self._open)

    def open_count(self) -> int:
        return len(self._open)

    def temp_paths(self) -> list[Path]:
        return [o.temp_path for o in self._open.values()]

    def focus_file(self, fid: str) -> bool:
        of = self._open.get(fid)
        if not of:
            return False
        self.tabs.setCurrentWidget(of.widget)
        return True

    def open_file(self, fid: str, name: str, relpath: str, data: bytes, on_text_saved=None) -> None:
        """Show decrypted *data* in a new tab (or focus the existing one)."""
        if self.focus_file(fid):
            return
        if self.workspace is None:
            raise RuntimeError("Vault is locked")
        temp_path = self.workspace.write(name, data)
        kind = _viewer_kind(name)
        try:
            viewer = _create_viewer(kind, str(temp_path))
        except Exception:
            self.workspace.remove(temp_path)
            raise
        _embed(viewer)
        of = OpenFile(fid, name, relpath, temp_path, viewer, kind)
        self._open[fid] = of

        viewer.finished.connect(lambda _=0, f=fid: self._dispose(f))
        if kind == "text":
            QtGui.QShortcut(QtGui.QKeySequence.StandardKey.Save, viewer,
                            activated=viewer.save_file,
                            context=QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        if kind == "text" and on_text_saved is not None:
            viewer.file_saved.connect(lambda _p, content, f=fid: on_text_saved(f, content))
            viewer.text_edit.textChanged.connect(lambda f=fid: self._update_title(f))
            viewer.file_saved.connect(lambda *_a, f=fid: self._update_title(f))

        icon = self._icons.icon(QtCore.QFileInfo(name))
        idx = self.tabs.addTab(viewer, icon, name)
        self.tabs.setTabToolTip(idx, relpath or name)
        close_btn = QtWidgets.QToolButton()
        close_btn.setObjectName("tabClose")
        close_btn.setText("✕")
        close_btn.setAutoRaise(True)
        close_btn.setToolTip("Close (Ctrl+W)")
        close_btn.clicked.connect(lambda _=False, f=fid: self.close_file(f))
        self.tabs.tabBar().setTabButton(idx, QtWidgets.QTabBar.ButtonPosition.RightSide, close_btn)
        self.tabs.setCurrentIndex(idx)
        self._sync_page()

    def close_file(self, fid: str) -> bool:
        """Close one tab. Returns False if the viewer refused (unsaved edits)."""
        of = self._open.get(fid)
        if of is None:
            return True
        # Make it current so prompts are shown in context and QDialog's close
        # path (which only runs for visible dialogs) behaves normally.
        self.tabs.setCurrentWidget(of.widget)
        if not of.widget.close():
            return False
        self._dispose(fid)
        return True

    def close_current(self) -> None:
        w = self.tabs.currentWidget()
        for fid, of in list(self._open.items()):
            if of.widget is w:
                self.close_file(fid)
                return

    def close_all(self) -> bool:
        """Close every tab. Stops (returns False) if the user cancels one."""
        for fid in list(self._open):
            if not self.close_file(fid):
                return False
        return True

    def force_close_all(self) -> None:
        """Close every tab without prompting (used when the app is exiting)."""
        for fid, of in list(self._open.items()):
            try:
                if hasattr(of.widget, "original_content"):
                    of.widget.original_content = of.widget.text_edit.toPlainText()
                of.widget.close()
            except Exception:
                pass
            self._dispose(fid)

    def drop_file(self, fid: str) -> None:
        """Close a tab whose file no longer exists in the vault (no prompt)."""
        of = self._open.get(fid)
        if of is None:
            return
        if hasattr(of.widget, "original_content"):
            of.widget.original_content = of.widget.text_edit.toPlainText()
        of.widget.close()
        self._dispose(fid)

    # ------------------------------------------------------------------
    def _dispose(self, fid: str) -> None:
        of = self._open.pop(fid, None)
        if of is None or of.closed:
            return
        of.closed = True
        idx = self.tabs.indexOf(of.widget)
        if idx >= 0:
            self.tabs.removeTab(idx)
        of.widget.deleteLater()
        if self.workspace is not None and not self.workspace.remove(of.temp_path):
            # A media backend may still hold the file for a moment.
            QtCore.QTimer.singleShot(1500, self._retry_pending)
        self._sync_page()
        self.file_closed.emit(fid)

    def _retry_pending(self) -> None:
        if self.workspace is not None:
            self.workspace.retry_pending()

    def _on_tab_close_requested(self, index: int) -> None:
        w = self.tabs.widget(index)
        for fid, of in list(self._open.items()):
            if of.widget is w:
                self.close_file(fid)
                return

    def _update_title(self, fid: str) -> None:
        of = self._open.get(fid)
        if of is None or of.kind != "text":
            return
        dirty = of.widget.text_edit.toPlainText() != of.widget.original_content
        idx = self.tabs.indexOf(of.widget)
        if idx >= 0:
            self.tabs.setTabText(idx, ("● " if dirty else "") + of.name)

    def _cycle(self, step: int) -> None:
        n = self.tabs.count()
        if n:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + step) % n)

    def _sync_page(self) -> None:
        self.setCurrentWidget(self.tabs if self._open else self.welcome)
