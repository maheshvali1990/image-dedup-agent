"""Folder scanner: hashes images and stores results in SQLite (incremental)."""
from __future__ import annotations

import hashlib
import os
import sqlite3

import imagehash
from PIL import Image, ImageOps

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except Exception:  # pragma: no cover - optional
    pass

EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff", ".tif", ".heic", ".heif"}
SKIP_DIRS = {"_duplicates"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS images(
    path TEXT PRIMARY KEY, size INT, mtime REAL, sha256 TEXT,
    phash TEXT, dhash TEXT, width INT, height INT, error TEXT);
CREATE TABLE IF NOT EXISTS llm_verdicts(
    pair_key TEXT PRIMARY KEY, same INT, reason TEXT);
"""


def connect(db_path: str) -> sqlite3.Connection:
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    return con


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_image(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in EXTS


def _iter_images(root: str, recursive: bool = True):
    if recursive:
        for dirpath, dirnames, files in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for f in files:
                if _is_image(f):
                    yield os.path.join(dirpath, f)
    else:
        with os.scandir(root) as it:
            for e in it:
                if e.is_file() and _is_image(e.name):
                    yield e.path


def find_image_dirs(root: str) -> list[str]:
    """Sorted absolute dirs that directly contain at least one image."""
    root = os.path.abspath(root)
    out = []
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        if any(_is_image(f) for f in files):
            out.append(dirpath)
    return sorted(out, key=lambda p: os.path.normcase(p))


def in_scope(path: str, scope: str | None, recursive: bool) -> bool:
    if scope is None:
        return True
    p, s = os.path.normcase(path), os.path.normcase(os.path.abspath(scope))
    if recursive:
        return p.startswith(s.rstrip("\\/") + os.sep)
    return os.path.dirname(p) == s


def scan(root: str, db_path: str, recursive: bool = True) -> dict:
    root = os.path.abspath(root)
    con = connect(db_path)
    seen: set[str] = set()
    stats = {"total": 0, "new_or_changed": 0, "removed": 0, "errors": 0}
    pending = 0

    for p in _iter_images(root, recursive):
        seen.add(p)
        stats["total"] += 1
        st = os.stat(p)
        row = con.execute("SELECT mtime, size, error FROM images WHERE path=?", (p,)).fetchone()
        if row and row[0] == st.st_mtime and row[1] == st.st_size:
            if row[2]:
                stats["errors"] += 1
            continue
        stats["new_or_changed"] += 1
        sha = ph = dh = err = None
        w = h = None
        try:
            sha = _sha256(p)
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im)
                w, h = im.size
                ph = str(imagehash.phash(im))
                dh = str(imagehash.dhash(im))
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {e}"
            stats["errors"] += 1
        con.execute(
            "REPLACE INTO images VALUES (?,?,?,?,?,?,?,?,?)",
            (p, st.st_size, st.st_mtime, sha, ph, dh, w, h, err),
        )
        pending += 1
        if pending >= 200:
            con.commit()
            pending = 0

    # remove rows for files that vanished, only within this scan's scope
    for (p,) in con.execute("SELECT path FROM images").fetchall():
        if p not in seen and in_scope(p, root, recursive):
            con.execute("DELETE FROM images WHERE path=?", (p,))
            stats["removed"] += 1
    con.commit()
    con.close()
    return stats
