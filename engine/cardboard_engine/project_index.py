"""The project list (#36): an index built from the project folders, never the other way round.

The project folder's files are the only source of truth. The index keeps, for
each project in the projects location, what the list shows (name, status,
client, quote total, saved time) and a signature of the files it came from
(size and modification time of project.json, settings.json, job.json and
estimate/quote.json). Reading the list checks the signatures and reads again
only the projects whose files changed, so a file edited by hand or by a sync
shows up the next time the list is read. The index lives outside the projects
(in the app's data folder), can be deleted at any time and is rebuilt the
same, and only this module writes it.
"""

from __future__ import annotations

import json
import os
from typing import Callable, Dict, List, Optional

INDEX_SCHEMA = "foldtheory.project-index/1"
INDEX_FILE = "project-index.json"
WATCHED = ("project.json", "settings.json", "job.json", "estimate/quote.json")
MAX_PROJECTS = 2000
MAX_JSON_BYTES = 10 * 1024 * 1024


def _signature(folder: str) -> List[Optional[List[int]]]:
    out: List[Optional[List[int]]] = []
    for rel in WATCHED:
        try:
            st = os.stat(os.path.join(folder, rel))
            out.append([st.st_size, st.st_mtime_ns])
        except OSError:
            out.append(None)
    return out


def _json(path: str):
    try:
        if os.path.getsize(path) > MAX_JSON_BYTES:
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _read_project(folder: str) -> Optional[dict]:
    """What the list shows for one project folder, from its files. None if it is not a project."""
    m = _json(os.path.join(folder, "project.json"))
    if not isinstance(m, dict):
        return None
    settings = _json(os.path.join(folder, "settings.json"))
    client = None
    if isinstance(settings, dict) and isinstance(settings.get("values"), dict):
        v = settings["values"].get("client_name")
        client = v.get("value") if isinstance(v, dict) else None
    quote = _json(os.path.join(folder, "estimate", "quote.json"))
    quote = quote if isinstance(quote, dict) else {}
    total = quote.get("total")
    status = m.get("status")
    return {"name": str(m.get("name") or os.path.basename(folder)), "folder": folder,
            "status": status if isinstance(status, str) and status else "Lead",
            "client": client if isinstance(client, str) else None,
            "total": total if isinstance(total, (int, float)) and not isinstance(total, bool) else None,
            "currency": quote.get("currency") if isinstance(quote.get("currency"), str) else None,
            "saved_at": m.get("saved_at") if isinstance(m.get("saved_at"), str) else None}


class ProjectIndex:
    def __init__(self, base_dir: Callable[[], str], projects_root: Callable[[], str]):
        self._base_dir = base_dir
        self._root = projects_root

    @property
    def path(self) -> str:
        return os.path.join(self._base_dir(), INDEX_FILE)

    def _load(self, root: str) -> Dict[str, dict]:
        data = _json(self.path)
        if not isinstance(data, dict) or data.get("schema") != INDEX_SCHEMA or data.get("root") != root:
            return {}
        entries = data.get("entries")
        return entries if isinstance(entries, dict) else {}

    def _write(self, root: str, entries: Dict[str, dict]) -> None:
        from .project import _write_atomic

        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            _write_atomic(self.path, json.dumps({"schema": INDEX_SCHEMA, "root": root, "entries": entries},
                                                indent=1, ensure_ascii=False) + "\n")
        except OSError:
            pass  # the index is only a cache: the list still comes from the files

    def projects(self, status: Optional[str] = None) -> List[dict]:
        root = self._root()
        cached = self._load(root)
        entries: Dict[str, dict] = {}
        try:
            names = sorted(n for n in os.listdir(root) if not n.startswith("."))
        except OSError:
            names = []
        for n in names[:MAX_PROJECTS]:
            folder = os.path.join(root, n)
            sig = _signature(folder)
            if sig[0] is None:
                continue  # no project.json: not a project
            old = cached.get(folder)
            if isinstance(old, dict) and old.get("sig") == sig and isinstance(old.get("row"), dict):
                entries[folder] = old
                continue
            row = _read_project(folder)
            if row is not None:
                entries[folder] = {"sig": sig, "row": row}
        if entries != cached:
            self._write(root, entries)
        rows = [e["row"] for e in entries.values()]
        if status is not None:
            want = str(status).strip().lower()
            rows = [r for r in rows if r["status"].lower() == want]
        return sorted(rows, key=lambda r: r["name"].lower())
