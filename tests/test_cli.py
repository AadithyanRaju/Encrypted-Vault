"""Integration tests for the CLI parser and command dispatch."""
import argparse
import sys
import types
import pytest

from pathlib import Path
from io import StringIO
from unittest.mock import patch, MagicMock

# ---------------------------------------------------------------------------
# Mock PyQt6 and the GUI module before any vault imports trigger them.
# This allows CLI tests to run in environments without a display or PyQt6.
# ---------------------------------------------------------------------------
_gui_mock = MagicMock()
sys.modules.setdefault("PyQt6", MagicMock())
sys.modules.setdefault("PyQt6.QtWidgets", MagicMock())
sys.modules.setdefault("PyQt6.QtCore", MagicMock())
sys.modules.setdefault("PyQt6.QtGui", MagicMock())
sys.modules.setdefault("ui.gui", _gui_mock)
sys.modules.setdefault("ui.gui_components", MagicMock())
sys.modules.setdefault("ui.gui_components.dialogs", MagicMock())
sys.modules.setdefault("ui.gui_components.tree_operations", MagicMock())
sys.modules.setdefault("ui.gui_components.file_operations", MagicMock())
sys.modules.setdefault("ui.gui_components.vault_operations", MagicMock())

from test_constants import FAST_T, FAST_M, FAST_P, TEST_PASSPHRASE
from ui.cli import build_parser
from utils.core import cmd_init, cmd_add, unlock


def _run_cli(argv: list[str]) -> tuple[int, str]:
    """Run the CLI with the given argv and capture stdout, returning (exit_code, output)."""
    parser = build_parser()
    buf = StringIO()
    try:
        with patch("sys.stdout", buf):
            args = parser.parse_args(argv)
            args.func(args)
        return 0, buf.getvalue()
    except SystemExit as e:
        # sys.exit("message") carries a string code, which means exit status 1
        code = e.code if isinstance(e.code, int) or e.code is None else 1
        return int(code or 0), buf.getvalue()


class TestBuildParser:
    def test_parser_returns_argument_parser(self):
        parser = build_parser()
        assert isinstance(parser, argparse.ArgumentParser)

    def test_init_subcommand_parsed(self):
        parser = build_parser()
        args = parser.parse_args(["init", "/tmp/testvault", "--passphrase", "pw"])
        assert args.cmd == "init"
        assert args.passphrase == "pw"

    def test_add_subcommand_parsed(self):
        parser = build_parser()
        args = parser.parse_args(["add", "/tmp/v", "/tmp/f.txt", "--passphrase", "pw"])
        assert args.cmd == "add"

    def test_ls_subcommand_parsed(self):
        parser = build_parser()
        args = parser.parse_args(["ls", "/tmp/v", "--passphrase", "pw"])
        assert args.cmd == "ls"

    def test_extract_subcommand_parsed(self):
        parser = build_parser()
        args = parser.parse_args(["extract", "/tmp/v", "some-id", "/tmp/out", "--passphrase", "pw"])
        assert args.cmd == "extract"
        assert args.id == "some-id"

    def test_rm_subcommand_parsed(self):
        parser = build_parser()
        args = parser.parse_args(["rm", "/tmp/v", "some-id", "--passphrase", "pw"])
        assert args.cmd == "rm"

    def test_rename_subcommand_parsed(self):
        parser = build_parser()
        args = parser.parse_args(["rename", "/tmp/v", "some-id", "newname.txt", "--passphrase", "pw"])
        assert args.cmd == "rename"
        assert args.name == "newname.txt"

    def test_rotate_master_subcommand_parsed(self):
        parser = build_parser()
        args = parser.parse_args(["rotate-master", "/tmp/v", "--passphrase", "pw"])
        assert args.cmd == "rotate-master"

    def test_init_defaults(self):
        from utils.dataModels import DEFAULT_T_COST, DEFAULT_M_COST_KiB, DEFAULT_PARALLELISM
        parser = build_parser()
        args = parser.parse_args(["init", "/tmp/v", "--passphrase", "pw"])
        assert args.t == DEFAULT_T_COST
        assert args.m == DEFAULT_M_COST_KiB
        assert args.p == DEFAULT_PARALLELISM

    def test_passphrase_is_optional_at_parse_time(self):
        # A missing --passphrase is resolved later (env var or hidden prompt).
        parser = build_parser()
        args = parser.parse_args(["init", "/tmp/v"])
        assert args.passphrase is None

    def test_unknown_subcommand_exits(self):
        parser = build_parser()
        with pytest.raises(SystemExit):
            parser.parse_args(["nonexistent"])


class TestCliInitCommand:
    def test_cli_init_creates_vault(self, tmp_path: Path):
        code, out = _run_cli(["init", str(tmp_path), "--passphrase", TEST_PASSPHRASE,
                               "-t", str(FAST_T), "-m", str(FAST_M), "-p", str(FAST_P)])
        assert code == 0
        assert (tmp_path / "vault.enc").exists()

    def test_cli_init_prints_confirmation(self, tmp_path: Path):
        _, out = _run_cli(["init", str(tmp_path), "--passphrase", TEST_PASSPHRASE,
                            "-t", str(FAST_T), "-m", str(FAST_M), "-p", str(FAST_P)])
        assert "Initialized" in out or "[+]" in out

    def test_cli_init_twice_exits(self, tmp_path: Path):
        _run_cli(["init", str(tmp_path), "--passphrase", TEST_PASSPHRASE,
                  "-t", str(FAST_T), "-m", str(FAST_M), "-p", str(FAST_P)])
        code, _ = _run_cli(["init", str(tmp_path), "--passphrase", TEST_PASSPHRASE,
                             "-t", str(FAST_T), "-m", str(FAST_M), "-p", str(FAST_P)])
        assert code != 0


class TestCliAddAndLs:
    def test_cli_add_and_ls(self, tmp_vault: Path, sample_file: Path):
        code, out = _run_cli(["add", str(tmp_vault), str(sample_file), "--passphrase", TEST_PASSPHRASE])
        assert code == 0
        assert sample_file.name in out or "[+]" in out

        code2, ls_out = _run_cli(["ls", str(tmp_vault), "--passphrase", TEST_PASSPHRASE])
        assert code2 == 0
        assert sample_file.name in ls_out

    def test_cli_ls_empty_vault(self, tmp_vault: Path):
        code, out = _run_cli(["ls", str(tmp_vault), "--passphrase", TEST_PASSPHRASE])
        assert code == 0
        assert "(empty)" in out


class TestCliExtract:
    def test_cli_extract(self, tmp_vault: Path, sample_file: Path, tmp_path: Path):
        _run_cli(["add", str(tmp_vault), str(sample_file), "--passphrase", TEST_PASSPHRASE])
        inner, _, _ = unlock(tmp_vault, TEST_PASSPHRASE)
        fid = inner.files[0]["id"]
        out = tmp_path / "out.txt"
        code, _ = _run_cli(["extract", str(tmp_vault), fid, str(out), "--passphrase", TEST_PASSPHRASE])
        assert code == 0
        assert out.read_bytes() == sample_file.read_bytes()


class TestCliRmAndRename:
    def test_cli_rm(self, tmp_vault: Path, sample_file: Path):
        _run_cli(["add", str(tmp_vault), str(sample_file), "--passphrase", TEST_PASSPHRASE])
        inner, _, _ = unlock(tmp_vault, TEST_PASSPHRASE)
        fid = inner.files[0]["id"]
        code, out = _run_cli(["rm", str(tmp_vault), fid, "--passphrase", TEST_PASSPHRASE])
        assert code == 0
        inner2, _, _ = unlock(tmp_vault, TEST_PASSPHRASE)
        assert inner2.files == []

    def test_cli_rename(self, tmp_vault: Path, sample_file: Path):
        _run_cli(["add", str(tmp_vault), str(sample_file), "--passphrase", TEST_PASSPHRASE])
        inner, _, _ = unlock(tmp_vault, TEST_PASSPHRASE)
        fid = inner.files[0]["id"]
        code, _ = _run_cli(["rename", str(tmp_vault), fid, "renamed.txt", "--passphrase", TEST_PASSPHRASE])
        assert code == 0
        inner2, _, _ = unlock(tmp_vault, TEST_PASSPHRASE)
        assert inner2.files[0]["name"] == "renamed.txt"


class TestPassphrasePrompt:
    """--passphrase is optional: env var, then a hidden prompt."""

    def _init(self, tmp_path):
        return ["init", str(tmp_path / "v"), "-t", str(FAST_T), "-m", str(FAST_M), "-p", str(FAST_P)]

    def _tty(self, answers):
        it = iter(answers)
        return (patch("ui.cli._stdin_is_terminal", return_value=True),
                patch("ui.cli.getpass.getpass", side_effect=lambda prompt="": next(it)))

    def test_init_prompts_twice_and_creates_vault(self, tmp_path, monkeypatch):
        monkeypatch.delenv("EFS_PASSPHRASE", raising=False)
        a, b = self._tty([TEST_PASSPHRASE, TEST_PASSPHRASE])
        with a, b:
            code, _ = _run_cli(self._init(tmp_path))
        assert code == 0
        inner, k, _ = unlock(tmp_path / "v", TEST_PASSPHRASE)
        k.wipe()

    def test_init_mismatched_confirmation_exits(self, tmp_path, monkeypatch):
        monkeypatch.delenv("EFS_PASSPHRASE", raising=False)
        a, b = self._tty([TEST_PASSPHRASE, "different"])
        with a, b:
            code, _ = _run_cli(self._init(tmp_path))
        assert code != 0
        assert not (tmp_path / "v" / "vault.enc").exists()

    def test_empty_prompt_rejected(self, tmp_vault, monkeypatch):
        monkeypatch.delenv("EFS_PASSPHRASE", raising=False)
        a, b = self._tty([""])
        with a, b:
            code, _ = _run_cli(["ls", str(tmp_vault)])
        assert code != 0

    def test_ls_with_prompt(self, tmp_vault, monkeypatch):
        monkeypatch.delenv("EFS_PASSPHRASE", raising=False)
        a, b = self._tty([TEST_PASSPHRASE])
        with a, b:
            code, out = _run_cli(["ls", str(tmp_vault)])
        assert code == 0 and "(empty)" in out

    def test_env_var_used_without_prompt(self, tmp_vault, monkeypatch):
        monkeypatch.setenv("EFS_PASSPHRASE", TEST_PASSPHRASE)
        with patch("ui.cli.getpass.getpass", side_effect=AssertionError("should not prompt")):
            code, out = _run_cli(["ls", str(tmp_vault)])
        assert code == 0 and "(empty)" in out

    def test_no_tty_and_no_passphrase_exits(self, tmp_vault, monkeypatch):
        monkeypatch.delenv("EFS_PASSPHRASE", raising=False)
        with patch("ui.cli._stdin_is_terminal", return_value=False):
            code, _ = _run_cli(["ls", str(tmp_vault)])
        assert code != 0

    def test_flag_still_works_and_warns(self, tmp_vault, capsys):
        code, out = _run_cli(["ls", str(tmp_vault), "--passphrase", TEST_PASSPHRASE])
        assert code == 0 and "(empty)" in out
        assert "shell history" in capsys.readouterr().err

    def test_rotate_prompts_for_new_passphrase(self, tmp_vault, monkeypatch):
        monkeypatch.delenv("EFS_PASSPHRASE", raising=False)
        monkeypatch.delenv("EFS_NEW_PASSPHRASE", raising=False)
        a, b = self._tty([TEST_PASSPHRASE, "new-pass-1", "new-pass-1"])
        with a, b:
            code, _ = _run_cli(["rotate-master", str(tmp_vault)])
        assert code == 0
        _, k, _ = unlock(tmp_vault, "new-pass-1")
        k.wipe()

    def test_rotate_empty_new_keeps_current(self, tmp_vault, monkeypatch):
        monkeypatch.delenv("EFS_PASSPHRASE", raising=False)
        monkeypatch.delenv("EFS_NEW_PASSPHRASE", raising=False)
        a, b = self._tty([TEST_PASSPHRASE, ""])
        with a, b:
            code, _ = _run_cli(["rotate-master", str(tmp_vault)])
        assert code == 0
        _, k, _ = unlock(tmp_vault, TEST_PASSPHRASE)
        k.wipe()
