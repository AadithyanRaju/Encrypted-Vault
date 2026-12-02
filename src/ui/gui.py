import argparse
import sys
from pathlib import Path

# Import modular GUI components
from ui.gui_components.dialogs import show_startup_dialog, show_change_master_password_dialog
from ui.gui_components.tree_operations import (
    populate_tree, filter_tree_items, set_descendants_checked,
)
from ui.gui_components.file_operations import (
    add_single_file, add_folder, remove_selected_files,
    extract_selected_files
)
from ui.gui_components.vault_operations import (
    unlock_vault, lock_vault, close_repository,
    change_master_password, save_text_file_to_vault
)
from ui.constants import STATUS_TEXT_COLORS, VSCODE_STYLESHEET

# Tree columns (kept for the shared tree helpers): only Select/Name are shown.
COL_SELECT, COL_ID, COL_NAME, COL_SIZE, COL_RELPATH = range(5)


def _human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def cmd_gui(args: argparse.Namespace) -> None:
    try:
        from PyQt6 import QtWidgets, QtGui, QtCore
    except Exception:
        print("[!] PyQt6 not installed. pip install PyQt6")
        sys.exit(1)

    from ui.gui_components.editor_tabs import EditorArea
    from ui.gui_components.workspace import TempWorkspace, sweep_stale_sessions
    from utils.core import decrypt_entry

    class VaultApp(QtWidgets.QMainWindow):
        def __init__(self, repo: Path = None):
            super().__init__()
            self.repo = repo
            self.setWindowTitle("Encrypted Vault")
            self.resize(1200, 760)

            self.inner = None
            self.kmaster = None
            self.current_editor = None
            self.current_file_id = None
            self._first_populate = True
            self._icons = QtWidgets.QFileIconProvider()

            self._build_actions()
            self._build_menu()

            # ---------------- sidebar (explorer) ----------------
            self.sidebar = QtWidgets.QFrame()
            self.sidebar.setObjectName("sidebar")
            side = QtWidgets.QVBoxLayout(self.sidebar)
            side.setContentsMargins(0, 0, 0, 0)
            side.setSpacing(0)

            header = QtWidgets.QHBoxLayout()
            header.setContentsMargins(12, 8, 6, 4)
            title = QtWidgets.QLabel("EXPLORER")
            title.setObjectName("sideTitle")
            header.addWidget(title)
            header.addStretch()
            self._toolbar_buttons = []
            for action in (self.act_add_file, self.act_add_folder, self.act_extract,
                           self.act_remove, self.act_collapse):
                b = QtWidgets.QToolButton()
                b.setDefaultAction(action)
                b.setAutoRaise(True)
                b.setObjectName("sideTool")
                header.addWidget(b)
                self._toolbar_buttons.append(b)
            side.addLayout(header)

            self.vault_label = QtWidgets.QLabel("")
            self.vault_label.setObjectName("vaultLabel")
            side.addWidget(self.vault_label)

            # Locked page: passphrase prompt. Unlocked page: search + tree.
            self.side_stack = QtWidgets.QStackedWidget()
            side.addWidget(self.side_stack, 1)

            unlock_page = QtWidgets.QWidget()
            ul = QtWidgets.QVBoxLayout(unlock_page)
            ul.setContentsMargins(12, 12, 12, 12)
            lock_hint = QtWidgets.QLabel("This vault is locked.\nEnter the master passphrase to open it.")
            lock_hint.setObjectName("hint")
            lock_hint.setWordWrap(True)
            ul.addWidget(lock_hint)
            self.pass_edit = QtWidgets.QLineEdit()
            self.pass_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
            self.pass_edit.setPlaceholderText("Master passphrase…")
            self.pass_edit.returnPressed.connect(self.unlock)
            ul.addWidget(self.pass_edit)
            self.open_vault_btn = QtWidgets.QPushButton("Unlock Vault")
            self.open_vault_btn.setObjectName("primary")
            self.open_vault_btn.clicked.connect(self.unlock)
            ul.addWidget(self.open_vault_btn)
            ul.addStretch()
            self.side_stack.addWidget(unlock_page)

            explorer_page = QtWidgets.QWidget()
            el = QtWidgets.QVBoxLayout(explorer_page)
            el.setContentsMargins(0, 0, 0, 0)
            el.setSpacing(4)
            self.search_edit = QtWidgets.QLineEdit()
            self.search_edit.setPlaceholderText("Search files")
            self.search_edit.setClearButtonEnabled(True)
            self.search_edit.textChanged.connect(self.filter_files)
            search_wrap = QtWidgets.QHBoxLayout()
            search_wrap.setContentsMargins(8, 0, 8, 0)
            search_wrap.addWidget(self.search_edit)
            el.addLayout(search_wrap)

            sel_row = QtWidgets.QHBoxLayout()
            sel_row.setContentsMargins(8, 0, 8, 0)
            self.select_all_btn = QtWidgets.QPushButton("Select All")
            self.select_all_btn.setObjectName("link")
            self.select_all_btn.clicked.connect(self.select_all)
            self.deselect_all_btn = QtWidgets.QPushButton("Deselect All")
            self.deselect_all_btn.setObjectName("link")
            self.deselect_all_btn.clicked.connect(self.deselect_all)
            sel_row.addWidget(self.select_all_btn)
            sel_row.addWidget(self.deselect_all_btn)
            sel_row.addStretch()
            el.addLayout(sel_row)

            self.tree = QtWidgets.QTreeWidget()
            self.tree.setObjectName("explorerTree")
            self.tree.setColumnCount(5)
            self.tree.setHeaderLabels(["", "ID", "Name", "Size", "Relpath"])
            self.tree.setHeaderHidden(True)
            # VS Code-style explorer: only the name column is shown, with the
            # folder hierarchy drawn on it. Multi-select is Ctrl/Shift+click
            # (native selection) instead of the old checkbox column.
            for col in (COL_SELECT, COL_ID, COL_SIZE, COL_RELPATH):
                self.tree.setColumnHidden(col, True)
            self.tree.setTreePosition(COL_NAME)
            self.tree.header().setStretchLastSection(False)
            self.tree.header().setSectionResizeMode(COL_NAME, QtWidgets.QHeaderView.ResizeMode.Stretch)
            self.tree.setIndentation(14)
            self.tree.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
            self.tree.setExpandsOnDoubleClick(True)
            self.tree.installEventFilter(self)
            self.tree.itemDoubleClicked.connect(self._on_tree_item_double_clicked)
            self.tree.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            self.tree.customContextMenuRequested.connect(self._tree_context_menu)
            # Delete removes files only while the explorer has focus, never
            # while typing in an open text file.
            self.act_remove.setShortcutContext(QtCore.Qt.ShortcutContext.WidgetShortcut)
            self.tree.addAction(self.act_remove)
            el.addWidget(self.tree, 1)
            self.side_stack.addWidget(explorer_page)

            # ---------------- editor area (centre) ----------------
            self.editor = EditorArea()
            self.editor.file_closed.connect(lambda _fid: self._update_status_counts())
            self.editor.tabs.currentChanged.connect(lambda _i: self._sync_tree_to_tab())

            splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
            splitter.setObjectName("mainSplitter")
            splitter.addWidget(self.sidebar)
            splitter.addWidget(self.editor)
            splitter.setStretchFactor(0, 0)
            splitter.setStretchFactor(1, 1)
            splitter.setSizes([300, 900])
            splitter.setHandleWidth(1)
            self.setCentralWidget(splitter)

            # ---------------- status bar ----------------
            sb = QtWidgets.QStatusBar()
            sb.setObjectName("statusBar")
            sb.setSizeGripEnabled(False)
            self.setStatusBar(sb)
            self.lock_state_label = QtWidgets.QLabel("")
            self.lock_state_label.setObjectName("statusItem")
            sb.addWidget(self.lock_state_label)
            self.status_label = QtWidgets.QLabel("")
            self.status_label.setObjectName("statusMessage")
            sb.addWidget(self.status_label, 1)
            self.count_label = QtWidgets.QLabel("")
            self.count_label.setObjectName("statusItem")
            sb.addPermanentWidget(self.count_label)
            self.lock_btn = QtWidgets.QPushButton("Lock Vault")
            self.lock_btn.setObjectName("statusButton")
            self.lock_btn.clicked.connect(self.lock_vault)
            sb.addPermanentWidget(self.lock_btn)
            self._status_timer = QtCore.QTimer(self)
            self._status_timer.setSingleShot(True)
            self._status_timer.timeout.connect(lambda: self.status_label.setText(""))

            # Aliases kept for the shared GUI helpers.
            self.add_btn = self.act_add_file
            self.add_folder_btn = self.act_add_folder
            self.save_btn = self.act_extract
            self.open_btn = self.act_open
            self.remove_btn = self.act_remove
            self.rotate_btn = self.act_rotate
            self.close_btn = self.act_close

            self.set_unlocked(False)
            self.pass_edit.setFocus()

        # ------------------------------------------------------------------
        # Construction helpers
        # ------------------------------------------------------------------
        def _build_actions(self):
            st = self.style()
            SP = QtWidgets.QStyle.StandardPixmap

            def act(text, slot, shortcut=None, icon=None, tip=None):
                a = QtGui.QAction(text, self)
                if icon is not None:
                    a.setIcon(st.standardIcon(icon))
                if shortcut:
                    a.setShortcut(QtGui.QKeySequence(shortcut))
                a.setToolTip(tip or text)
                a.triggered.connect(slot)
                return a

            self.act_add_file = act("Add File…", self.add_file, "Ctrl+N", SP.SP_FileIcon, "Add file to vault")
            self.act_add_folder = act("Add Folder…", self.add_folder, "Ctrl+Shift+N", SP.SP_DirIcon, "Add folder to vault")
            self.act_open = act("Open Selected", self.open_file, "Ctrl+O", None)
            self.act_extract = act("Extract Selected…", self.extract_selected, "Ctrl+E", SP.SP_DialogSaveButton, "Extract selected files")
            self.act_remove = act("Remove Selected", self.remove_files, "Delete", SP.SP_TrashIcon, "Remove selected files")
            self.act_collapse = act("Collapse All", lambda: self.tree.collapseAll(), None, SP.SP_TitleBarShadeButton, "Collapse folders")
            self.act_rotate = act("Change Master Password…", self.change_master_password, None)
            self.act_lock = act("Lock Vault", self.lock_vault, "Ctrl+L")
            self.act_close = act("Close Vault", self.close_repo, None)
            self.act_exit = act("Exit", self.close, "Ctrl+Q")

        def _build_menu(self):
            mb = self.menuBar()
            m = mb.addMenu("&File")
            for a in (self.act_add_file, self.act_add_folder, None, self.act_open, self.act_extract,
                      self.act_remove, None, self.act_rotate, self.act_lock, self.act_close, None, self.act_exit):
                m.addSeparator() if a is None else m.addAction(a)
            v = mb.addMenu("&View")
            v.addAction(self.act_collapse)
            exp = QtGui.QAction("Expand All", self)
            exp.triggered.connect(lambda: self.tree.expandAll())
            v.addAction(exp)

        # ------------------------------------------------------------------
        # State
        # ------------------------------------------------------------------
        def set_unlocked(self, unlocked: bool) -> None:
            """Switch every control between the locked and unlocked layout."""
            if unlocked and self.editor.workspace is None:
                self.editor.workspace = TempWorkspace()
            self.side_stack.setCurrentIndex(1 if unlocked else 0)
            for a in (self.act_add_file, self.act_add_folder, self.act_open, self.act_extract,
                      self.act_remove, self.act_rotate, self.act_lock, self.act_collapse):
                a.setEnabled(unlocked)
            for w in (self.select_all_btn, self.deselect_all_btn, self.search_edit):
                w.setEnabled(unlocked)
            self.act_close.setEnabled(bool(self.repo))
            self.lock_btn.setVisible(unlocked)
            if not unlocked:
                self.tree.clear()
                self.search_edit.clear()
                self._first_populate = True
            name = self.repo.name if self.repo else ""
            self.vault_label.setText(name.upper() if name else "")
            self.vault_label.setToolTip(str(self.repo) if self.repo else "")
            self.lock_state_label.setText(("🔓 " if unlocked else "🔒 ") + (name or "No vault"))
            self.setWindowTitle(f"{name} — Encrypted Vault" if name else "Encrypted Vault")
            self.editor.set_welcome_text(self._welcome_html(unlocked))
            self._update_status_counts()
            if not unlocked:
                self.pass_edit.setFocus()

        def end_session(self) -> bool:
            """Close all tabs, delete the session's temp files, wipe the key.

            Returns False (and changes nothing else) if the user cancelled
            closing a tab with unsaved changes.
            """
            if not self.editor.close_all():
                return False
            self._destroy_session()
            return True

        def _destroy_session(self) -> None:
            self.editor.force_close_all()
            if self.editor.workspace is not None:
                self.editor.workspace.cleanup()
                self.editor.workspace = None
            if self.kmaster is not None:
                try:
                    self.kmaster.wipe()
                except Exception:
                    pass
            self.inner = None
            self.kmaster = None
            self.current_editor = None
            self.current_file_id = None

        def closeEvent(self, event: 'QtGui.QCloseEvent') -> None:
            # Exiting the app: give unsaved editors a chance, then make sure
            # no decrypted file is left on disk.
            if not self.editor.close_all():
                event.ignore()
                return
            self._destroy_session()
            event.accept()

        def _welcome_html(self, unlocked: bool) -> str:
            if not unlocked:
                return ("<div style='font-size:28px;color:#6b6b6b'>🔒</div>"
                        "<p style='font-size:16px'>Vault is locked</p>"
                        "<p style='color:#8a8a8a'>Enter your passphrase in the Explorer to unlock it.</p>")
            return ("<p style='font-size:18px'>No file open</p>"
                    "<p style='color:#8a8a8a'>Double-click a file in the Explorer to open it in a tab.<br>"
                    "Decrypted copies are deleted when you close the tab, lock the vault or exit.</p>"
                    "<p style='color:#6b6b6b'>Ctrl+W close tab &nbsp;·&nbsp; Ctrl+Tab next tab &nbsp;·&nbsp; "
                    "Ctrl+L lock vault</p>")

        def _update_status_counts(self) -> None:
            if self.inner is None:
                self.count_label.setText("")
                return
            self.count_label.setText(f"{len(self.inner.files)} files  ·  {self.editor.open_count()} open")

        def show_message(self, message: str, message_type: str = "info"):
            """Show a message in the status bar (info/success auto-clear)."""
            color = STATUS_TEXT_COLORS.get(message_type, STATUS_TEXT_COLORS["info"])
            self.status_label.setStyleSheet(f"color: {color};")
            self.status_label.setText(message.replace("\n", "  "))
            self.status_label.setToolTip(message)
            self._status_timer.stop()
            if message_type in ("info", "success"):
                self._status_timer.start(5000)

        def show_startup_dialog(self):
            """Show dialog to create new repo or select existing one."""
            show_startup_dialog(self)
            self.set_unlocked(self.kmaster is not None)

        # ------------------------------------------------------------------
        # Vault actions
        # ------------------------------------------------------------------
        def unlock(self):
            if not self.repo:
                self.show_message("Please select a repository first", "warning")
                return
            previous = self.kmaster
            result = unlock_vault(self, self.repo, self.pass_edit.text(), self.populate)
            if result[0] is not None:
                self.inner, self.kmaster = result
                if previous is not None and previous is not self.kmaster:
                    previous.wipe()

        def _adopt(self, result):
            """Take the fresh (inner, kmaster) from a vault operation and redraw.

            The shared helpers used to call populate() *before* returning the
            new metadata, so the tree was rebuilt from the stale file list and
            added/removed files did not show up. Refreshing here, after the
            new metadata is stored, fixes that and closes tabs of removed files.
            """
            if result[0] is not None:
                old = self.kmaster
                self.inner, self.kmaster = result
                if old is not None and old is not self.kmaster:
                    old.wipe()
                self.populate()

        @staticmethod
        def _noop():
            pass

        def populate(self):
            expanded = set()
            it = QtWidgets.QTreeWidgetItemIterator(self.tree)
            while it.value():
                item = it.value()
                if item.childCount() and item.isExpanded():
                    expanded.add(item.text(COL_RELPATH))
                it += 1

            populate_tree(self.tree, self.inner, self.__set_descendants_checked)

            folder_icon = self._icons.icon(QtWidgets.QFileIconProvider.IconType.Folder)
            it = QtWidgets.QTreeWidgetItemIterator(self.tree)
            while it.value():
                item = it.value()
                if item.childCount():
                    item.setIcon(COL_NAME, folder_icon)
                    item.setExpanded(self._first_populate or item.text(COL_RELPATH) in expanded)
                else:
                    item.setIcon(COL_NAME, self._icons.icon(QtCore.QFileInfo(item.text(COL_NAME))))
                    try:
                        item.setToolTip(COL_NAME, f"{item.text(COL_RELPATH)}\n{_human_size(int(item.text(COL_SIZE)))}")
                    except ValueError:
                        pass
                it += 1
            self._first_populate = False
            if self.search_edit.text():
                self.filter_files()

            # Tabs whose file was removed from the vault are closed.
            present = {f["id"] for f in self.inner.files}
            for fid in self.editor.open_ids():
                if fid not in present:
                    self.editor.drop_file(fid)
            self._update_status_counts()

        def filter_files(self):
            filter_tree_items(self.tree, self.search_edit.text())

        def __set_descendants_checked(self, item: 'QtWidgets.QTreeWidgetItem', checked: bool) -> None:
            set_descendants_checked(self.tree, item, checked)

        def eventFilter(self, obj, event):
            # Enter in the explorer opens the selected files, like VS Code.
            if obj is self.tree and event.type() == QtCore.QEvent.Type.KeyPress                     and event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
                self.open_file()
                return True
            return super().eventFilter(obj, event)

        def _on_tree_item_double_clicked(self, item: 'QtWidgets.QTreeWidgetItem', column: int) -> None:
            if item.text(COL_ID):
                self.open_files([(item.text(COL_ID), item.text(COL_NAME), item.text(COL_RELPATH))])

        def _tree_context_menu(self, pos):
            item = self.tree.itemAt(pos)
            if item is None or self.inner is None:
                return
            if not item.isSelected():
                # Right-clicking outside the selection targets just that item.
                self.tree.clearSelection()
                item.setSelected(True)
            menu = QtWidgets.QMenu(self)
            if item.text(COL_ID):
                menu.addAction("Open", lambda: self._on_tree_item_double_clicked(item, COL_NAME))
            menu.addAction(self.act_extract)
            menu.addAction(self.act_remove)
            menu.exec(self.tree.viewport().mapToGlobal(pos))

        def _sync_tree_to_tab(self):
            """Highlight the file of the current tab in the explorer."""
            w = self.editor.tabs.currentWidget()
            for of in list(self.editor._open.values()):
                if of.widget is w:
                    items = self.tree.findItems(of.fid, QtCore.Qt.MatchFlag.MatchExactly | QtCore.Qt.MatchFlag.MatchRecursive, COL_ID)
                    if items:
                        self.tree.setCurrentItem(items[0])
                        self.current_file_id = of.fid
                    return

        def select_all(self):
            self.tree.selectAll()

        def deselect_all(self):
            self.tree.clearSelection()

        def get_selected_files(self):
            """Selected files as (id, name, relpath); a selected folder means all files in it."""
            out, seen = [], set()

            def add(item):
                if item.isHidden():
                    return
                if item.text(COL_ID):
                    if item.text(COL_ID) not in seen:
                        seen.add(item.text(COL_ID))
                        out.append((item.text(COL_ID), item.text(COL_NAME), item.text(COL_RELPATH)))
                for i in range(item.childCount()):
                    add(item.child(i))

            for item in self.tree.selectedItems():
                add(item)
            return out

        def add_file(self):
            self._adopt(add_single_file(self, self.repo, self.pass_edit.text(), self._noop))

        def add_folder(self):
            self._adopt(add_folder(self, self.repo, self.pass_edit.text(), self._noop))

        def remove_files(self):
            self._adopt(remove_selected_files(self, self.repo, self.pass_edit.text(), self.get_selected_files(), self._noop))

        def close_repo(self):
            close_repository(self)

        def lock_vault(self):
            lock_vault(self)

        def on_text_file_saved(self, fid: str, content: str):
            """Re-encrypt an edited text file back into the vault."""
            self.current_file_id = fid
            self._adopt(save_text_file_to_vault(self, self.repo, fid, content, self.pass_edit.text(), self._noop))

        def open_files(self, selected):
            """Decrypt each selected file into the session temp folder and open a tab."""
            if self.inner is None or self.kmaster is None:
                self.show_message("Unlock the vault first", "warning")
                return
            by_id = {f["id"]: f for f in self.inner.files}
            failed = []
            for fid, name, relpath in selected:
                if self.editor.focus_file(fid):
                    continue
                entry = by_id.get(fid)
                if entry is None:
                    failed.append((name, "not found in vault"))
                    continue
                try:
                    data = decrypt_entry(self.repo, entry, self.kmaster)
                    self.editor.open_file(fid, entry.get("name", name), entry.get("relpath") or name,
                                          data, on_text_saved=self.on_text_file_saved)
                    del data
                except Exception as e:
                    failed.append((name, str(e) or type(e).__name__))
            if failed:
                self.show_message("Failed to open: " + "; ".join(f"{n} ({e})" for n, e in failed), "error")
            self._update_status_counts()

        def open_file(self):
            selected = self.get_selected_files()
            if not selected:
                self.show_message("Select a file to open", "warning")
                return
            self.open_files(selected)

        def extract_selected(self):
            extract_selected_files(self, self.repo, self.pass_edit.text(), self.get_selected_files())

        def change_master_password(self):
            curr, newp, confirmed = show_change_master_password_dialog(self)
            if confirmed:
                change_master_password(self, self.repo, curr, newp, self.unlock)

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(VSCODE_STYLESHEET)

    # Remove decrypted files left behind if a previous run crashed.
    sweep_stale_sessions()

    if not args.repo:
        v = VaultApp()
        v.show_startup_dialog()
        if not v.repo:
            sys.exit(0)
    else:
        v = VaultApp(Path(args.repo))
        v.show()

    # Last line of defence if the window is torn down without closeEvent.
    app.aboutToQuit.connect(v._destroy_session)
    app.exec()
