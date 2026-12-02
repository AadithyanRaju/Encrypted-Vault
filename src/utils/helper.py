
from pathlib import Path
from typing import Dict

def repo_paths(repo: Path) -> Dict[str, Path]:
    return {
        "vault": repo / "vault.enc",
        "blobs": repo / "blobs",
    }


def rel_time_iso(ts: float | None) -> str:
    import datetime as _dt
    if ts is None:
        dt = _dt.datetime.now(_dt.timezone.utc)
    else:
        dt = _dt.datetime.fromtimestamp(ts, _dt.timezone.utc)
    # Same format as before: naive ISO-8601 with a trailing "Z".
    return dt.replace(microsecond=0, tzinfo=None).isoformat() + "Z"

