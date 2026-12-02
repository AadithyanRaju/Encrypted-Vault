import argparse
import functools
import getpass
import os
import sys

from utils.core import cmd_add, cmd_ls, cmd_extract, cmd_init
from utils.dataModels import DEFAULT_T_COST, DEFAULT_M_COST_KiB, DEFAULT_PARALLELISM
from utils.maintain import cmd_rename, cmd_rm, cmd_rotate_master


def cmd_gui(args: argparse.Namespace) -> None:
    """Launch the GUI, importing PyQt6 only when it is actually needed.

    Importing the GUI eagerly made every CLI command require PyQt6 and
    print viewer warnings to stdout, which broke scripted use.
    """
    from ui.gui import cmd_gui as _cmd_gui
    _cmd_gui(args)


PASSPHRASE_ENV = "EFS_PASSPHRASE"
NEW_PASSPHRASE_ENV = "EFS_NEW_PASSPHRASE"
_PASS_HELP = (f"Vault passphrase. Omit it to be prompted (hidden input), or set {PASSPHRASE_ENV} "
              "for scripts. Passing it here leaves it in shell history and process lists.")


def _stdin_is_terminal() -> bool:
    """True only when stdin is an interactive terminal we can prompt on.

    On Windows isatty() is also True for NUL (e.g. `< NUL`), where getpass
    would then block waiting on the console, so ask the console API instead.
    """
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return False
        if sys.platform == "win32":
            import ctypes
            import msvcrt
            handle = msvcrt.get_osfhandle(sys.stdin.fileno())
            mode = ctypes.c_uint32()
            return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))
        return True
    except Exception:
        return False


def _prompt_secret(prompt: str) -> str:
    """Read a secret from the terminal without echoing it."""
    if not _stdin_is_terminal():
        raise SystemExit(
            f"[!] No passphrase given and no terminal to prompt on. "
            f"Use --passphrase or set {PASSPHRASE_ENV}."
        )
    try:
        return getpass.getpass(prompt)
    except (EOFError, KeyboardInterrupt):
        print(file=sys.stderr)
        raise SystemExit("[!] Cancelled.")


def _prompt_new_secret(label: str) -> str:
    """Prompt twice for a new passphrase and make sure both entries match."""
    first = _prompt_secret(f"{label}: ")
    if not first:
        raise SystemExit("[!] Passphrase must not be empty.")
    if _prompt_secret(f"Confirm {label.lower()}: ") != first:
        raise SystemExit("[!] Passphrases do not match.")
    return first


def resolve_passphrase(args: argparse.Namespace, new_vault: bool = False) -> None:
    """Fill args.passphrase from --passphrase, the environment, or a prompt."""
    if args.passphrase is not None:
        print(f"[!] Warning: --passphrase is visible in shell history and process lists. "
              f"Omit it to be prompted, or use {PASSPHRASE_ENV}.", file=sys.stderr)
        return
    env = os.environ.get(PASSPHRASE_ENV)
    if env:
        args.passphrase = env
        return
    if new_vault:
        args.passphrase = _prompt_new_secret("New vault passphrase")
    else:
        args.passphrase = _prompt_secret("Vault passphrase: ")
        if not args.passphrase:
            raise SystemExit("[!] Passphrase must not be empty.")


def resolve_new_passphrase(args: argparse.Namespace) -> None:
    """For rotate-master: --new-passphrase, env, prompt, else keep current."""
    if args.new_passphrase is not None:
        return
    env = os.environ.get(NEW_PASSPHRASE_ENV)
    if env:
        args.new_passphrase = env
        return
    if not _stdin_is_terminal():
        return  # non-interactive: keep the current passphrase (old behaviour)
    first = _prompt_secret("New passphrase (leave empty to keep the current one): ")
    if not first:
        return
    if _prompt_secret("Confirm new passphrase: ") != first:
        raise SystemExit("[!] Passphrases do not match.")
    args.new_passphrase = first


def _with_passphrase(func, new_vault: bool = False, rotate: bool = False):
    """Wrap a command so its passphrase(s) are resolved before it runs."""
    @functools.wraps(func)
    def wrapper(args: argparse.Namespace) -> None:
        resolve_passphrase(args, new_vault=new_vault)
        if rotate:
            resolve_new_passphrase(args)
        func(args)
    return wrapper


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Encrypted File System (GitHub-ready, opaque vault)")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize vault")
    p_init.add_argument("repo", help="Path to repo directory")
    p_init.add_argument("--passphrase", help=_PASS_HELP)
    p_init.add_argument("-t", type=int, default=DEFAULT_T_COST, help=f"Argon2 time cost (iterations), DEFAULT={DEFAULT_T_COST}")
    p_init.add_argument("-m", type=int, default=DEFAULT_M_COST_KiB, help=f"Argon2 memory (KiB), DEFAULT={DEFAULT_M_COST_KiB}")
    p_init.add_argument("-p", type=int, default=DEFAULT_PARALLELISM, help=f"Argon2 parallelism, DEFAULT={DEFAULT_PARALLELISM}")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing vault.enc if present")
    p_init.set_defaults(func=_with_passphrase(cmd_init, new_vault=True))

    p_add = sub.add_parser("add", help="Add a file (encrypt)")
    p_add.add_argument("repo", help="Path to repo directory")
    p_add.add_argument("path", help="Plaintext file to add")
    p_add.add_argument("--relpath", help="Relative path to preserve folder structure", required=False)
    p_add.add_argument("--passphrase", help=_PASS_HELP)
    p_add.set_defaults(func=_with_passphrase(cmd_add))

    p_ls = sub.add_parser("ls", help="List files (after unlock)")
    p_ls.add_argument("repo", help="Path to repo directory")
    p_ls.add_argument("--passphrase", help=_PASS_HELP)
    p_ls.set_defaults(func=_with_passphrase(cmd_ls))

    p_ext = sub.add_parser("extract", help="Decrypt a file by id")
    p_ext.add_argument("repo", help="Path to repo directory")
    p_ext.add_argument("id", help="File id (UUID)")
    p_ext.add_argument("out", help="Output plaintext path")
    p_ext.add_argument("--passphrase", help=_PASS_HELP)
    p_ext.set_defaults(func=_with_passphrase(cmd_extract))

    p_rm = sub.add_parser("rm", help="Remove a file by id")
    p_rm.add_argument("repo", help="Path to repo directory")
    p_rm.add_argument("id", help="File id (UUID)")
    p_rm.add_argument("--passphrase", help=_PASS_HELP)
    p_rm.set_defaults(func=_with_passphrase(cmd_rm))

    p_ren = sub.add_parser("rename", help="Rename a file entry")
    p_ren.add_argument("repo", help="Path to repo directory")
    p_ren.add_argument("id", help="File id (UUID)")
    p_ren.add_argument("name", help="New name")
    p_ren.add_argument("--passphrase", help=_PASS_HELP)
    p_ren.set_defaults(func=_with_passphrase(cmd_rename))

    p_rot = sub.add_parser("rotate-master", help="Rotate/Change master key and/or Argon2 params")
    p_rot.add_argument("repo", help="Path to repo directory")
    p_rot.add_argument("--passphrase", help="Current passphrase. " + _PASS_HELP)
    p_rot.add_argument("--new-passphrase",
                       help=f"New passphrase. Omit it to be prompted (empty keeps the current one), or set {NEW_PASSPHRASE_ENV}")
    p_rot.add_argument("-t", type=int, help="New Argon2 time cost (iterations)")
    p_rot.add_argument("-m", type=int, help="New Argon2 memory (KiB)")
    p_rot.add_argument("-p", type=int, help="New Argon2 parallelism")
    p_rot.set_defaults(func=_with_passphrase(cmd_rotate_master, rotate=True))

    p_gui = sub.add_parser("gui", help="Launch minimal GUI")
    p_gui.add_argument("repo", nargs="?", help="Path to repo directory (optional)")
    p_gui.set_defaults(func=cmd_gui)

    return p
