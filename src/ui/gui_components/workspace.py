"""Private temp folder that holds decrypted copies of files open in the GUI.

Every unlocked session gets one directory (``efs_session_*``) in the system
temp folder. Each open file lives in its own sub-folder so two vault files
with the same name never collide. Files are deleted when their tab closes,
and the whole directory is removed when the vault is locked, closed or the
app exits. A session left behind by a crash is swept on the next start.
"""
from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

SESSION_PREFIX = "efs_session_"
_LOCK_NAME = ".lock"


def _safe_filename(name: str) -> str:
    base = Path(str(name).replace("\\", "/")).name
    return base if base not in ("", ".", "..") else "file"


def _overwrite_and_remove(path: Path) -> bool:
    """Best-effort zero-fill then delete. Returns True when the file is gone."""
    try:
        size = path.stat().st_size
        with path.open("r+b", buffering=0) as f:
            chunk = b"\0" * min(size, 1 << 20)
            remaining = size
            while remaining > 0:
                n = min(remaining, len(chunk))
                f.write(chunk[:n])
                remaining -= n
            os.fsync(f.fileno())
    except FileNotFoundError:
        return True
    except OSError:
        pass  # e.g. still opened by a media backend; try plain delete anyway
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True


def _remove_tree(root: Path) -> bool:
    """Remove *root* and all files under it. Returns True when fully gone."""
    if not root.exists():
        return True
    ok = True
    for p in sorted(root.rglob("*"), key=lambda q: len(q.parts), reverse=True):
        if p.is_dir():
            try:
                p.rmdir()
            except OSError:
                ok = False
        elif not _overwrite_and_remove(p):
            ok = False
    try:
        root.rmdir()
    except OSError:
        ok = False
    return ok


class TempWorkspace:
    """One private temp directory for the decrypted files of a session."""

    def __init__(self, base_dir: str | os.PathLike | None = None):
        self._base = Path(base_dir) if base_dir else Path(tempfile.gettempdir())
        self.root = Path(tempfile.mkdtemp(prefix=SESSION_PREFIX, dir=self._base))
        # Held open for the life of the session; see sweep_stale_sessions().
        self._lock_file = open(self.root / _LOCK_NAME, "w")
        if sys.platform != "win32":
            import fcntl
            fcntl.flock(self._lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        self._pending: list[Path] = []  # dirs that could not be deleted yet
        atexit.register(self.cleanup)

    def new_path(self, name: str) -> Path:
        """Return a fresh path for a decrypted copy of *name*."""
        d = self.root / uuid.uuid4().hex
        d.mkdir()
        return d / _safe_filename(name)

    def write(self, name: str, data: bytes) -> Path:
        path = self.new_path(name)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return path

    def remove(self, path: str | os.PathLike) -> bool:
        """Delete one decrypted file (and its sub-folder)."""
        d = Path(path).parent
        if d.parent != self.root:
            return False  # never delete outside this workspace
        if _remove_tree(d):
            return True
        self._pending.append(d)
        return False

    def retry_pending(self) -> bool:
        self._pending = [d for d in self._pending if not _remove_tree(d)]
        return not self._pending

    def cleanup(self) -> bool:
        """Delete everything in this workspace. Safe to call repeatedly."""
        if self._lock_file is not None:
            try:
                self._lock_file.close()
            except Exception:
                pass
            self._lock_file = None
        self._pending = []
        return _remove_tree(self.root)

    @property
    def is_clean(self) -> bool:
        return not self.root.exists()


def sweep_stale_sessions(base_dir: str | os.PathLike | None = None) -> int:
    """Delete session folders left behind by a crashed or killed app.

    A live session keeps its ``.lock`` file open (and flock'ed on POSIX), so
    it is skipped; only abandoned folders are removed. Returns the count.
    """
    base = Path(base_dir) if base_dir else Path(tempfile.gettempdir())
    removed = 0
    for d in base.glob(SESSION_PREFIX + "*"):
        if not d.is_dir():
            continue
        lock = d / _LOCK_NAME
        if lock.exists():
            if sys.platform == "win32":
                # Windows refuses to delete a file another process holds open.
                try:
                    lock.unlink()
                except OSError:
                    continue
            else:
                import fcntl
                try:
                    with open(lock, "r") as f:
                        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    continue
        if _remove_tree(d):
            removed += 1
    return removed
