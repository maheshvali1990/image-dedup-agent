"""Zero-token duplicate grouping: exact (SHA-256) and near (perceptual hash)."""
from __future__ import annotations

import sqlite3
from functools import lru_cache

from PIL import Image, ImageFilter, ImageOps

from .scanner import in_scope


def _hd(a: int, b: int) -> int:
    return (a ^ b).bit_count()


@lru_cache(maxsize=None)
def image_sharpness(path: str, size: int | None = None, mtime: float | None = None) -> float:
    """Return bounded Laplacian-variance sharpness, or 0 when it cannot be read."""
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((512, 512))
            gray = im.convert("L")
            edges = gray.filter(
                ImageFilter.Kernel(
                    (3, 3),
                    (-1, -1, -1, -1, 8, -1, -1, -1, -1),
                    1,
                    0,
                )
            )
            histogram = edges.histogram()
            count = sum(histogram)
            mean = sum(value * frequency for value, frequency in enumerate(histogram)) / count
            variance = sum(
                (value - mean) ** 2 * frequency
                for value, frequency in enumerate(histogram)
            ) / count
            return float(variance)
    except Exception:
        return 0.0


class BKTree:
    """Simple BK-tree over integer hashes for fast Hamming-radius search."""

    def __init__(self) -> None:
        self.root: tuple[int, int, dict] | None = None  # (hash, idx, children)

    def add(self, h: int, idx: int) -> None:
        if self.root is None:
            self.root = (h, idx, {})
            return
        node = self.root
        while True:
            d = _hd(h, node[0])
            child = node[2].get(d)
            if child is None:
                node[2][d] = (h, idx, {})
                return
            node = child

    def search(self, h: int, radius: int) -> list[tuple[int, int]]:
        out: list[tuple[int, int]] = []
        if self.root is None:
            return out
        stack = [self.root]
        while stack:
            node = stack.pop()
            d = _hd(h, node[0])
            if d <= radius:
                out.append((node[1], d))
            for k, c in node[2].items():
                if d - radius <= k <= d + radius:
                    stack.append(c)
        return out


def _info(row) -> dict:
    return {
        "path": row[0],
        "size": row[1],
        "mtime": row[2],
        "width": row[3],
        "height": row[4],
        "sharpness": image_sharpness(row[0], row[1], row[2]),
    }


def choose_keeper(group: dict) -> dict:
    """Highest pixels > highest sharpness > largest size > oldest mtime > shortest path."""
    return min(
        group["files"],
        key=lambda f: (
            -(f["width"] or 0) * (f["height"] or 0),
            -(f["sharpness"] if f.get("sharpness") is not None else 0),
            -(f["size"] or 0),
            f["mtime"] or 0,
            len(f["path"]),
            f["path"],
        ),
    )


def tied_keepers(group: dict) -> list[dict]:
    """Return candidates tied at the highest resolution and sharpness."""
    if not group.get("files"):
        return []
    resolution = max((f["width"] or 0) * (f["height"] or 0) for f in group["files"])
    candidates = [
        f for f in group["files"]
        if (f["width"] or 0) * (f["height"] or 0) == resolution
    ]
    sharpness = max(f.get("sharpness") or 0 for f in candidates)
    return [f for f in candidates if (f.get("sharpness") or 0) == sharpness]


def exact_groups(con: sqlite3.Connection, scope: str | None = None, recursive: bool = True) -> list[dict]:
    rows = con.execute(
        "SELECT path,size,mtime,width,height,sha256 FROM images "
        "WHERE sha256 IS NOT NULL AND error IS NULL ORDER BY path"
    ).fetchall()
    by_sha: dict[str, list] = {}
    for r in rows:
        if in_scope(r[0], scope, recursive):
            by_sha.setdefault(r[5], []).append(r)
    groups = []
    n = 0
    for sha in sorted(by_sha):
        if len(by_sha[sha]) > 1:
            n += 1
            groups.append({"id": f"E{n}", "kind": "exact", "distance": 0, "files": [_info(r) for r in by_sha[sha]]})
    return groups


def near_groups(
    con: sqlite3.Connection,
    threshold: int = 6,
    ambiguous_max: int = 12,
    scope: str | None = None,
    recursive: bool = True,
):
    """Return (near_groups, ambiguous_pairs).

    Files with identical SHA are collapsed to one representative first, so exact
    duplicates never show up as near duplicates.
    """
    rows = con.execute(
        "SELECT path,size,mtime,width,height,sha256,phash FROM images "
        "WHERE phash IS NOT NULL AND error IS NULL ORDER BY path"
    ).fetchall()
    # one representative per sha, and the other members tag along
    by_sha: dict[str, list] = {}
    for r in rows:
        if in_scope(r[0], scope, recursive):
            by_sha.setdefault(r[5], []).append(r)
    reps = [v[0] for v in by_sha.values()]

    tree = BKTree()
    hashes = [int(r[6], 16) for r in reps]
    for i, h in enumerate(hashes):
        tree.add(h, i)

    parent = list(range(len(reps)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    maxd: dict[int, int] = {}
    ambiguous = []
    pair_d: list[tuple[int, int, int]] = []
    for i, h in enumerate(hashes):
        for j, d in tree.search(h, ambiguous_max):
            if j <= i:
                continue
            if d <= threshold:
                pair_d.append((i, j, d))
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[rj] = ri
            else:
                ambiguous.append((i, j, d))

    comps: dict[int, list[int]] = {}
    for i in range(len(reps)):
        comps.setdefault(find(i), []).append(i)
    for i, j, d in pair_d:
        r = find(i)
        maxd[r] = max(maxd.get(r, 0), d)

    groups = []
    n = 0
    for root, members in sorted(comps.items()):
        if len(members) < 2:
            continue
        n += 1
        files = []
        for m in members:
            for r in by_sha[reps[m][5]]:
                files.append(_info(r))
        groups.append({"id": f"N{n}", "kind": "near", "distance": maxd.get(root, 0), "files": files})

    # ambiguous pairs that are not already in the same group
    amb = []
    for i, j, d in ambiguous:
        if find(i) == find(j):
            continue
        a, b = reps[i], reps[j]
        amb.append({"a": a[0], "b": b[0], "sha_a": a[5], "sha_b": b[5], "distance": d})
    return groups, amb
