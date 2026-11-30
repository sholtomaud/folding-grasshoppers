"""Project folders: a saved design that can be opened again.

A project is a plain folder, so it can be zipped, mailed, or synced with
Google Drive or OneDrive as it is::

    ~/Documents/Fold Theory/Projects/<name>/
        project.json            manifest (schema cardboardcad.project/1)
        chat.json               the Design Assistant conversation (written by the app)
        model/model.obj         the 3D model, in mm
        parts/parts.json        cardboardcad.parts/1, with sheet placements
        cut-files/<stem>-sheet<N>.dxf and .svg
        estimate/estimate.json and estimate.csv
        preview/model.svg       a picture of the design

``project.json`` keeps a *recipe*: the method, nesting and estimate inputs.
Opening a project loads ``model/model.obj`` and runs the recipe again, which
gives the same parts and sheets (every step is deterministic). The other
files are outputs for people and machines; they are rewritten on every save.

Files and folders the designer adds (inspiration images, notes) are left
alone. Only files listed in the previous manifest are ever removed.

Any local process can reach the engine, so projects are read and written
only inside the home folder, and a folder that is not empty is only written
to when it already holds a ``project.json``.

The *projects location* (and the library location) can point into a folder
that Google Drive for desktop, OneDrive or iCloud Drive syncs, such as
``~/Library/CloudStorage/GoogleDrive-<account>/My Drive/Fold Theory/Projects``.
The setting is kept per Mac (``$ENGINE_DATA_DIR/locations.json``), because the
synced folder's path differs from Mac to Mac.

Because another Mac can change a synced project, the engine remembers what
each file held when it saved or opened the project (``fingerprint``).
``outside_changes`` compares the folder with that, notices sync-conflict
copies (``project (1).json``) and iCloud placeholders (``.model.obj.icloud``),
and saving over files changed elsewhere is refused unless asked to.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .brand import APP_NAME, documents_dir

MANIFEST = "project.json"
CHAT = "chat.json"
PROJECT_SCHEMA = "cardboardcad.project/1"
MODEL_FILE = "model/model.obj"
MAX_MANIFEST_BYTES = 10 * 1024 * 1024
MAX_CHAT_BYTES = 50 * 1024 * 1024
MAX_MODEL_BYTES = 200 * 1024 * 1024
MAX_NAME = 100
MAX_SVG_TRIANGLES = 40_000


class ProjectError(ValueError):
    """A project that cannot be saved or opened. The message is for the designer."""


class ProjectChangedError(ProjectError):
    """Saving would overwrite files that changed on disk (another Mac, a sync) since this Mac read them."""

    def __init__(self, files: List[str]):
        self.files = list(files)
        shown = ", ".join(self.files[:5]) + (f" and {len(self.files) - 5} more" if len(self.files) > 5 else "")
        super().__init__(
            f"{shown} changed on disk since this project was opened or saved here (perhaps on another Mac). "
            "Open the project again to see those changes, or save again choosing to overwrite them.")


# ---- names and folders -----------------------------------------------------


def default_projects_dir(home: str) -> str:
    return os.path.join(documents_dir(home), "Projects")


def default_library_dir(home: str) -> str:
    return os.path.join(documents_dir(home), "Library")


def safe_project_name(raw) -> str:
    """A folder name that works on macOS, Windows, Google Drive and OneDrive."""
    if not isinstance(raw, str):
        raise ProjectError("The project name must be text")
    s = re.sub(r"[/\\:|]+", " - ", raw)
    s = re.sub(r"[^\w \-().,&'+]", "", s)
    s = re.sub(r"\s+", " ", s)
    pieces = [p.strip() for p in s.split(" - ")]
    pieces = [p for p in pieces if p.strip(" .-_")]
    s = " - ".join(pieces).strip(" .-_")[:MAX_NAME].strip(" .-_")
    if not s:
        raise ProjectError("Give the project a name (letters or numbers)")
    return s


def _inside_home(path: str, home: str, what: str) -> str:
    p = (path or "").strip()
    if p == "~" or p.startswith("~/"):
        p = os.path.join(home, p[2:])
    if not os.path.isabs(p):
        raise ProjectError(f"The {what} must be an absolute path (or start with ~/)")
    home_real = os.path.realpath(home)
    real = os.path.realpath(p)
    if real != home_real and not real.startswith(home_real + os.sep):
        raise ProjectError(f"The {what} must be inside your home folder ({home})")
    return real


def resolve_save_dir(folder: str, name: str, home: str, projects_dir: Optional[str] = None) -> Tuple[str, str]:
    """(folder, name) to save into. No folder: <projects location>/<name>
    (~/Documents/Fold Theory/Projects unless the designer chose another location)."""
    if folder and folder.strip():
        directory = _inside_home(folder, home, "project folder")
        clean = safe_project_name(name) if name and name.strip() else safe_project_name(os.path.basename(directory))
        return directory, clean
    clean = safe_project_name(name)
    return os.path.join(projects_dir or default_projects_dir(home), clean), clean


def resolve_open_dir(path: str, home: str) -> str:
    real = _inside_home(path, home, "project folder")
    if os.path.basename(real) == MANIFEST and os.path.isfile(real):
        real = os.path.dirname(real)
    if not os.path.isfile(os.path.join(real, MANIFEST)):
        raise ProjectError(f"{path} is not a Fold Theory project (it has no {MANIFEST})")
    return real


# ---- locations (per Mac) ---------------------------------------------------

LOCATIONS_FILE = "locations.json"
LOCATIONS_SCHEMA = "foldtheory.locations/1"
LOCATION_KEYS = ("projects", "library")
_LOCATION_WHAT = {"projects": "projects location", "library": "library location"}


def locations_file(home: str, data_dir: Optional[str]) -> str:
    """Where this Mac keeps the setting: the app's ENGINE_DATA_DIR, else ~/Library/Application Support/Fold Theory."""
    base = data_dir or os.path.join(home, "Library", "Application Support", APP_NAME)
    return os.path.join(base, LOCATIONS_FILE)


def _location_defaults(home: str) -> Dict[str, str]:
    return {"projects": default_projects_dir(home), "library": default_library_dir(home)}


def check_location(path: str, home: str, key: str) -> str:
    """The real path of a location the designer chose. The last folder is made if its parent exists."""
    what = _LOCATION_WHAT[key]
    real = _inside_home(path, home, what)
    if os.path.exists(real) and not os.path.isdir(real):
        raise ProjectError(f"The {what} {real} is a file, not a folder")
    if os.path.isfile(os.path.join(real, MANIFEST)):
        raise ProjectError(f"The {what} {real} is a project; choose the folder that holds your projects")
    if not os.path.isdir(real):
        root = _sync_root(real, home)
        if root is not None and not os.path.isdir(root):
            raise ProjectError(
                f"The {what} {real} cannot be made because {root} does not exist. "
                "Check that Google Drive, OneDrive or iCloud Drive is installed and signed in on this Mac.")
        os.makedirs(real, exist_ok=True)
    return real


def _sync_root(real: str, home: str) -> Optional[str]:
    """The sync client's own folder that ``real`` lies in (it must not be made by us), or None.

    ~/Library/CloudStorage/<Provider-account>/ (Google Drive, OneDrive, Dropbox on macOS 12.3+)
    and ~/Library/Mobile Documents/<container>/ (iCloud Drive)."""
    home_real = os.path.realpath(home)
    for base in (("Library", "CloudStorage"), ("Library", "Mobile Documents")):
        prefix = os.path.join(home_real, *base) + os.sep
        if real.startswith(prefix):
            first = real[len(prefix):].split(os.sep, 1)[0]
            return prefix + first
    return None


def read_locations(home: str, data_dir: Optional[str]) -> dict:
    """{projects, library, defaults, is_default}. A missing or bad setting falls back to the defaults."""
    defaults = _location_defaults(home)
    chosen: Dict[str, str] = {}
    path = locations_file(home, data_dir)
    try:
        with open(path, "rb") as fh:
            raw = json.loads(fh.read(64 * 1024).decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        raw = None
    if isinstance(raw, dict) and raw.get("schema") == LOCATIONS_SCHEMA:
        for key in LOCATION_KEYS:
            value = raw.get(key)
            if isinstance(value, str) and value:
                try:
                    chosen[key] = _inside_home(value, home, _LOCATION_WHAT[key])
                except ProjectError:
                    pass  # e.g. the home folder moved: use the default
    out = {key: chosen.get(key, defaults[key]) for key in LOCATION_KEYS}
    out["defaults"] = defaults
    out["is_default"] = {key: key not in chosen for key in LOCATION_KEYS}
    return out


def write_locations(home: str, data_dir: Optional[str], **changes) -> dict:
    """Set some locations (an empty value means the default). All are checked before anything is written."""
    current = read_locations(home, data_dir)
    stored = {key: current[key] for key in LOCATION_KEYS if not current["is_default"][key]}
    for key, value in changes.items():
        if value is None:
            continue
        if key not in LOCATION_KEYS:
            raise ProjectError(f"Unknown location {key!r}")
        if not isinstance(value, str):
            raise ProjectError(f"The {_LOCATION_WHAT[key]} must be text")
        if not value.strip():
            stored.pop(key, None)
            continue
        stored[key] = check_location(value, home, key)
    doc = {"schema": LOCATIONS_SCHEMA}
    doc.update({key: stored[key] for key in LOCATION_KEYS if key in stored})
    _write_atomic(locations_file(home, data_dir), json.dumps(doc, indent=2) + "\n")
    return read_locations(home, data_dir)


# ---- what is on disk, and what another Mac changed ----------------------------

_CONFLICT_COPY = re.compile(r"^project(?: \(\d+\)| \d+|-.+)\.json$")


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def icloud_placeholder(directory: str, rel: str) -> Optional[str]:
    """The ``.name.icloud`` file iCloud Drive leaves while ``rel`` is not downloaded yet, if there is one."""
    head, tail = os.path.split(rel)
    path = os.path.join(directory, head, f".{tail}.icloud")
    return path if os.path.isfile(path) else None


def fingerprint(directory: str, files: Iterable[str]) -> Dict[str, dict]:
    """What each file holds now: {rel: {size, mtime_ns, sha256}}. Files that are not there are left out."""
    out: Dict[str, dict] = {}
    for rel in files:
        rel = _safe_rel(rel)
        if rel is None:
            continue
        path = os.path.join(directory, rel)
        if os.path.isfile(path) and not os.path.islink(path):
            st = os.stat(path)
            out[rel] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": _sha256(path)}
    return out


def outside_changes(directory: str, known: Dict[str, dict]) -> dict:
    """Compare the folder with ``known`` (a ``fingerprint``): {changed, missing, syncing, conflicts}."""
    changed, missing, syncing = [], [], []
    for rel in sorted(known):
        info = known[rel]
        path = os.path.join(directory, rel)
        if not os.path.isfile(path):
            (syncing if icloud_placeholder(directory, rel) else missing).append(rel)
            continue
        st = os.stat(path)
        if st.st_size == info.get("size") and st.st_mtime_ns == info.get("mtime_ns"):
            continue
        if st.st_size != info.get("size") or _sha256(path) != info.get("sha256"):
            changed.append(rel)
    try:
        names = os.listdir(directory)
    except OSError:
        names = []
    conflicts = sorted(n for n in names if n != MANIFEST and _CONFLICT_COPY.match(n))
    return {"changed": changed, "missing": missing, "syncing": syncing, "conflicts": conflicts}


def _safe_rel(rel) -> Optional[str]:
    """A relative path inside the project, or None."""
    if not isinstance(rel, str) or not rel or rel.startswith(("/", "\\")):
        return None
    parts = rel.replace("\\", "/").split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    return "/".join(parts)


# ---- reading and writing ---------------------------------------------------


def _write_atomic(path: str, text) -> None:
    """Write text (UTF-8) or bytes (a PDF) to ``path`` by way of a temporary file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".cardboardcad-", dir=os.path.dirname(path))
    try:
        if isinstance(text, bytes):
            with os.fdopen(fd, "wb") as fh:
                fh.write(text)
        else:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _read_text(path: str, limit: int, what: str) -> str:
    if not os.path.isfile(path):
        head, tail = os.path.split(path)
        if os.path.isfile(os.path.join(head, f".{tail}.icloud")):
            raise ProjectError(
                f"{what} is still syncing from iCloud Drive. Wait for it to download, then open the project again.")
        raise ProjectError(f"The project is missing {what}")
    if os.path.getsize(path) > limit:
        raise ProjectError(f"{what} is larger than {limit // (1024 * 1024)} MB")
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8", errors="replace")


def read_manifest(directory: str) -> dict:
    text = _read_text(os.path.join(directory, MANIFEST), MAX_MANIFEST_BYTES, MANIFEST)
    try:
        m = json.loads(text)
    except ValueError:
        raise ProjectError(f"{MANIFEST} is not valid JSON") from None
    if not isinstance(m, dict) or m.get("schema") != PROJECT_SCHEMA:
        raise ProjectError(f"{MANIFEST} is not a {PROJECT_SCHEMA} manifest")
    return m


def check_writable(directory: str) -> Optional[dict]:
    """The folder's existing manifest (or None). Refuses folders that are someone else's."""
    if os.path.exists(directory) and not os.path.isdir(directory):
        raise ProjectError(f"{directory} is a file, not a folder")
    if not os.path.isdir(directory) or not os.listdir(directory):
        return None
    if not os.path.isfile(os.path.join(directory, MANIFEST)):
        raise ProjectError(
            f"{directory} is not a Fold Theory project and is not empty; choose an empty folder or a new name")
    try:
        return read_manifest(directory)
    except ProjectError:
        return None  # a broken manifest of ours: overwrite it


def read_chat(directory: str):
    path = os.path.join(directory, CHAT)
    if not os.path.isfile(path):
        return None
    try:
        return json.loads(_read_text(path, MAX_CHAT_BYTES, CHAT))
    except ValueError:
        return None


def write_files(directory: str, files: Dict[str, str], previous: Optional[dict], keep=()) -> List[str]:
    """Write ``files`` (relative path -> text), the manifest last; remove stale files of ours.

    ``keep``: files of ours that stay as they are (frozen concept versions are never written again)."""
    keep = set(files) | {CHAT} | set(keep)
    old = previous.get("files", []) if isinstance(previous, dict) else []
    for rel in old if isinstance(old, list) else []:
        rel = _safe_rel(rel)
        if rel is None or rel in keep:
            continue
        path = os.path.join(directory, rel)
        if os.path.isfile(path) and not os.path.islink(path):
            os.unlink(path)
            parent = os.path.dirname(path)
            if parent != directory and os.path.isdir(parent) and not os.listdir(parent):
                os.rmdir(parent)
    for rel in sorted(files, key=lambda r: r == MANIFEST):
        _write_atomic(os.path.join(directory, rel), files[rel])
    return sorted(files)


# ---- estimate as a spreadsheet --------------------------------------------

_ESTIMATE_UNITS = {
    "cut_length_mm": ("cut_length", "mm"),
    "score_length_mm": ("score_length", "mm"),
    "pierce_count": ("pierce_count", "count"),
    "sheet_count": ("sheet_count", "count"),
    "time_min": ("time", "min"),
    "material_cost": ("material_cost", "currency"),
    "machine_cost": ("machine_cost", "currency"),
    "total_cost": ("total_cost", "currency"),
}


def estimate_csv(est: dict) -> str:
    import csv
    import io

    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["item", "value", "unit"])
    for key, value in est.items():
        name, unit = _ESTIMATE_UNITS.get(key, (key, ""))
        if isinstance(value, float):
            value = round(value, 4)
        w.writerow([name, value, unit])
    return buf.getvalue()


# ---- preview picture -------------------------------------------------------

_COS30 = math.cos(math.radians(30))


def model_drawing(triangles: Sequence[Sequence[Sequence[float]]], max_triangles: int = MAX_SVG_TRIANGLES):
    """The isometric picture of the triangles as (view box, [((r, g, b), points)]), back to front.

    Shaded like kraft board (painter's algorithm); y points down, as in SVG."""
    tris = list(triangles)
    if len(tris) > max_triangles:
        step = math.ceil(len(tris) / max_triangles)
        tris = tris[::step]
    light = (-0.45, -0.65, 0.62)
    drawn = []
    for t in tris:
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = t[0], t[1], t[2]
        ux, uy, uz = bx - ax, by - ay, bz - az
        vx, vy, vz = cx - ax, cy - ay, cz - az
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        n = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        shade = abs(nx * light[0] + ny * light[1] + nz * light[2]) / n
        depth = sum(-p[0] - p[1] + p[2] for p in t[:3]) / 3  # towards a viewer at (-1, -1, 1)
        pts = [((p[0] - p[1]) * _COS30, -((p[0] + p[1]) * 0.5 + p[2])) for p in t[:3]]
        drawn.append((depth, shade, pts))
    drawn.sort(key=lambda d: d[0])
    if drawn:
        xs = [x for _, _, pts in drawn for x, _ in pts]
        ys = [y for _, _, pts in drawn for _, y in pts]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    else:
        x0, x1, y0, y1 = 0.0, 1.0, 0.0, 1.0
    pad = 0.05 * max(x1 - x0, y1 - y0, 1e-6)
    vb = (x0 - pad, y0 - pad, (x1 - x0) + 2 * pad, (y1 - y0) + 2 * pad)
    polys = []
    for _, shade, pts in drawn:
        k = 0.55 + 0.45 * shade
        polys.append(((round(196 * k), round(154 * k), round(108 * k)), pts))
    return vb, polys


def model_svg(triangles: Sequence[Sequence[Sequence[float]]], size: int = 800) -> str:
    """An isometric picture of the triangles, shaded like kraft board (painter's algorithm)."""
    vb, polys = model_drawing(triangles)
    scale = size / max(vb[2], vb[3])
    w, h = max(1, round(vb[2] * scale)), max(1, round(vb[3] * scale))
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="{vb[0]:.3f} {vb[1]:.3f} {vb[2]:.3f} {vb[3]:.3f}">',
        f'<rect x="{vb[0]:.3f}" y="{vb[1]:.3f}" width="{vb[2]:.3f}" height="{vb[3]:.3f}" fill="#f7f4ee"/>',
    ]
    stroke = max(vb[2], vb[3]) / 1500
    for (r, g, b), pts in polys:
        p = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        out.append(f'<polygon points="{p}" fill="rgb({r},{g},{b})" stroke="rgb({r},{g},{b})" '
                   f'stroke-width="{stroke:.3f}" stroke-linejoin="round"/>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def flatten(items: Iterable[Iterable]) -> list:
    return [x for it in items for x in it]
