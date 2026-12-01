"""History of the configurable layer (#31).

Every accepted change to a configurable file (a view, formulas, settings, part
operations, a workflow) is kept as a numbered version beside the file, in
``.history/<file name>/000001.json``, with who made it, when and why. Putting
a version back writes it to the file and records that as a new version, so
nothing is lost. Saving content identical to the latest version records
nothing.
"""

import json
import os
import re
from typing import List, Optional

from .settings import now_iso

HISTORY = ".history"
MAX_VERSIONS = 200
_ENTRY = re.compile(r"^(\d{6})\.json$")


class HistoryError(ValueError):
    pass


def _dir(path: str) -> str:
    return os.path.join(os.path.dirname(path), HISTORY, os.path.basename(path))


def _names(hist: str) -> List[str]:
    try:
        return sorted(f for f in os.listdir(hist) if _ENTRY.match(f))
    except OSError:
        return []


def _read(path: str) -> Optional[dict]:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _latest(hist: str) -> Optional[dict]:
    names = _names(hist)
    return _read(os.path.join(hist, names[-1])) if names else None


def record(path: str, content: Optional[str], set_by: str = "", note: str = "") -> Optional[dict]:
    """Keep ``content`` (None: the file was removed) as the next version of ``path``.

    Returns the entry, or None when it matches the latest version."""
    if isinstance(content, bytes):
        content = content.decode("utf-8")
    hist = _dir(path)
    latest = _latest(hist)
    if latest is not None and latest.get("content") == content:
        return None
    if latest is None and content is None:
        return None
    from .project import _write_atomic

    os.makedirs(hist, exist_ok=True)
    names = _names(hist)
    version = int(names[-1][:6]) + 1 if names else 1
    entry = {"version": version, "set_by": (set_by or "designer").strip()[:80], "at": now_iso(),
             "note": note[:200], "content": content}
    _write_atomic(os.path.join(hist, f"{version:06d}.json"), json.dumps(entry, ensure_ascii=False) + "\n")
    for stale in names[:-(MAX_VERSIONS - 1)] if len(names) >= MAX_VERSIONS else []:
        os.remove(os.path.join(hist, stale))
    return {k: v for k, v in entry.items() if k != "content"}


def record_file(path: str, set_by: str = "", note: str = "") -> Optional[dict]:
    """Record what is on disk at ``path`` now."""
    try:
        with open(path, encoding="utf-8") as fh:
            content: Optional[str] = fh.read()
    except OSError:
        content = None
    return record(path, content, set_by, note)


def entries(path: str) -> List[dict]:
    out = []
    hist = _dir(path)
    for name in _names(hist):
        e = _read(os.path.join(hist, name))
        if e is not None:
            out.append({"version": int(name[:6]), "set_by": e.get("set_by", ""), "at": e.get("at", ""),
                        "note": e.get("note", ""), "removed": e.get("content") is None})
    return out


def content(path: str, version: int) -> Optional[str]:
    """The text of a version (None if that version removed the file). Raises HistoryError."""
    if isinstance(version, bool) or not isinstance(version, int):
        raise HistoryError("version must be a whole number")
    e = _read(os.path.join(_dir(path), f"{version:06d}.json")) if version > 0 else None
    if e is None:
        have = ", ".join(f"v{x['version']}" for x in entries(path)) or "none yet"
        raise HistoryError(f"There is no version {version} of {os.path.basename(path)}. Versions: {have}")
    return e.get("content")


def revert(path: str, version: int, set_by: str = "") -> dict:
    """Put version ``version`` back on disk and record it as a new version."""
    from .project import _write_atomic

    text = content(path, version)
    if text is None:
        if os.path.exists(path):
            os.remove(path)
    else:
        _write_atomic(path, text)
    return record(path, text, set_by, f"put back v{version}") or {"version": entries(path)[-1]["version"],
                                                                   "note": f"v{version} is already current"}
