"""Regression tests for bugs found while exercising the app end to end."""
import argparse
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from test_constants import FAST_T, FAST_M, FAST_P, TEST_PASSPHRASE
from crypto.secure_bytes import SecureBytes
from utils.core import cmd_add, cmd_extract, unlock, update_file_in_vault
from utils.maintain import cmd_rm, cmd_rename

SRC = Path(__file__).resolve().parent.parent / "src"
EFS = SRC / "efs.py"


def _add(repo: Path, src: Path, relpath: str | None = None) -> str:
    cmd_add(argparse.Namespace(repo=str(repo), path=str(src), passphrase=TEST_PASSPHRASE, relpath=relpath))
    inner, k, _ = unlock(repo, TEST_PASSPHRASE)
    k.wipe()
    return inner.files[-1]["id"]


def _entry(repo: Path, fid: str) -> dict:
    inner, k, _ = unlock(repo, TEST_PASSPHRASE)
    k.wipe()
    return next(f for f in inner.files if f["id"] == fid)


class TestSecureBytesEquality:
    def test_equal_contents_compare_equal(self):
        assert SecureBytes(b"\x01" * 32) == SecureBytes(b"\x01" * 32)
        assert SecureBytes(b"\x01" * 32) == b"\x01" * 32

    def test_different_contents_not_equal(self):
        assert SecureBytes(b"\x01" * 32) != SecureBytes(b"\x02" * 32)

    def test_not_hashable(self):
        with pytest.raises(TypeError):
            hash(SecureBytes(b"k"))


class TestRmOrdering:
    def test_failed_save_keeps_blob(self, tmp_vault: Path, sample_file: Path):
        """If saving metadata fails, the blob must still be there."""
        fid = _add(tmp_vault, sample_file)
        blob = tmp_vault / _entry(tmp_vault, fid)["blob"]
        with patch("utils.maintain.save_vault", side_effect=OSError("disk full")):
            with pytest.raises(OSError):
                cmd_rm(argparse.Namespace(repo=str(tmp_vault), id=fid, passphrase=TEST_PASSPHRASE))
        assert blob.exists()
        assert _entry(tmp_vault, fid)


class TestUpdateFileInVault:
    def test_update_roundtrip_and_old_blob_removed(self, tmp_vault: Path, sample_file: Path, tmp_path: Path):
        fid = _add(tmp_vault, sample_file)
        old_blob = tmp_vault / _entry(tmp_vault, fid)["blob"]
        update_file_in_vault(tmp_vault, fid, b"new content", TEST_PASSPHRASE)
        entry = _entry(tmp_vault, fid)
        assert entry["size"] == len(b"new content")
        assert not old_blob.exists()
        out = tmp_path / "out.txt"
        cmd_extract(argparse.Namespace(repo=str(tmp_vault), id=fid, out=str(out), passphrase=TEST_PASSPHRASE))
        assert out.read_bytes() == b"new content"

    def test_failed_save_leaves_old_content_readable(self, tmp_vault: Path, sample_file: Path, tmp_path: Path):
        """A crash while saving metadata must not make the file undecryptable."""
        fid = _add(tmp_vault, sample_file)
        with patch("utils.core.save_vault", side_effect=OSError("disk full")):
            with pytest.raises(OSError):
                update_file_in_vault(tmp_vault, fid, b"new content", TEST_PASSPHRASE)
        out = tmp_path / "out.txt"
        cmd_extract(argparse.Namespace(repo=str(tmp_vault), id=fid, out=str(out), passphrase=TEST_PASSPHRASE))
        assert out.read_bytes() == sample_file.read_bytes()
        # No stray new blob left behind either
        assert len(list((tmp_vault / "blobs").iterdir())) == 1


class TestRenameUpdatesRelpath:
    def test_relpath_follows_rename(self, tmp_vault: Path, sample_file: Path):
        fid = _add(tmp_vault, sample_file, relpath="docs/sub/hello.txt")
        cmd_rename(argparse.Namespace(repo=str(tmp_vault), id=fid, name="renamed.txt", passphrase=TEST_PASSPHRASE))
        e = _entry(tmp_vault, fid)
        assert e["name"] == "renamed.txt"
        assert e["relpath"] == "docs/sub/renamed.txt"

    def test_no_relpath_stays_none(self, tmp_vault: Path, sample_file: Path):
        fid = _add(tmp_vault, sample_file)
        cmd_rename(argparse.Namespace(repo=str(tmp_vault), id=fid, name="renamed.txt", passphrase=TEST_PASSPHRASE))
        assert _entry(tmp_vault, fid)["relpath"] is None


class TestExtract:
    def test_extract_creates_missing_parent_dirs(self, tmp_vault: Path, sample_file: Path, tmp_path: Path):
        fid = _add(tmp_vault, sample_file)
        out = tmp_path / "a" / "b" / "out.txt"
        cmd_extract(argparse.Namespace(repo=str(tmp_vault), id=fid, out=str(out), passphrase=TEST_PASSPHRASE))
        assert out.read_bytes() == sample_file.read_bytes()


def _run_efs(*args: str, block_pyqt: bool = True) -> subprocess.CompletedProcess:
    """Run efs.py in a subprocess, optionally with PyQt6 made unimportable."""
    env = dict(os.environ)
    code = (
        "import sys, runpy\n"
        + ("sys.modules['PyQt6'] = None\n" if block_pyqt else "")
        + f"sys.argv = ['efs.py'] + {list(args)!r}\n"
        + f"sys.path.insert(0, {str(SRC)!r})\n"
        + f"runpy.run_path({str(EFS)!r}, run_name='__main__')\n"
    )
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120)


class TestCliEntryPoint:
    def test_cli_works_without_pyqt_and_stdout_is_clean(self, tmp_path: Path):
        repo = tmp_path / "v"
        r = _run_efs("init", str(repo), "--passphrase", TEST_PASSPHRASE,
                     "-t", str(FAST_T), "-m", str(FAST_M), "-p", str(FAST_P))
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == f"[+] Initialized vault at {repo}"
        r = _run_efs("ls", str(repo), "--passphrase", TEST_PASSPHRASE)
        assert r.returncode == 0, r.stderr
        assert r.stdout.strip() == "(empty)"

    def test_wrong_passphrase_is_a_clean_error(self, tmp_path: Path):
        repo = tmp_path / "v"
        _run_efs("init", str(repo), "--passphrase", TEST_PASSPHRASE,
                 "-t", str(FAST_T), "-m", str(FAST_M), "-p", str(FAST_P))
        r = _run_efs("ls", str(repo), "--passphrase", "wrong")
        assert r.returncode == 2
        assert "Traceback" not in r.stderr
        assert "wrong passphrase" in r.stderr

    def test_missing_vault_is_a_clean_error(self, tmp_path: Path):
        r = _run_efs("ls", str(tmp_path / "nope"), "--passphrase", "x")
        assert r.returncode == 1
        assert "Traceback" not in r.stderr
        assert "not found" in r.stderr
