"""Optional LLM vision check for ambiguous pairs only (tiny thumbnails, batched, cached)."""
from __future__ import annotations

import io
import json
import os
import sqlite3

from PIL import Image, ImageOps

from .grouping import image_sharpness

DEFAULT_MODEL = "gemini-2.5-flash"


class NoApiKeyError(RuntimeError):
    pass


def get_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise NoApiKeyError(
            "No Gemini API key found. Set GEMINI_API_KEY (get one at https://aistudio.google.com/apikey)."
        )
    return key


def make_thumbnail(path: str, max_side: int = 256) -> bytes:
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=70)
        return buf.getvalue()


def pair_key(sha_a: str, sha_b: str) -> str:
    return "|".join(sorted([sha_a, sha_b]))


def compare_pairs(con: sqlite3.Connection, pairs: list[dict], batch_size: int = 4) -> list[dict]:
    """Return pairs (with 'same' and 'reason') judged by the LLM. Cached verdicts are reused."""
    results: list[dict] = []
    todo: list[dict] = []
    for p in pairs:
        row = con.execute(
            "SELECT same, reason FROM llm_verdicts WHERE pair_key=?", (pair_key(p["sha_a"], p["sha_b"]),)
        ).fetchone()
        if row:
            results.append({**p, "same": bool(row[0]), "reason": row[1], "cached": True})
        else:
            todo.append(p)
    if not todo:
        return results

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=get_api_key())
    model = os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)

    for start in range(0, len(todo), batch_size):
        batch = todo[start : start + batch_size]
        parts: list = [
            "For each numbered pair, decide whether A and B are the same photo/image "
            "(allow resize, recompression, minor crop or colour edits). "
            'Reply with JSON only: [{"pair":1,"same":true,"reason":"<=10 words"}]'
        ]
        for n, p in enumerate(batch, 1):
            for label, key in (("A", "a"), ("B", "b")):
                parts.append(f"Pair {n} {label}:")
                parts.append(types.Part.from_bytes(data=make_thumbnail(p[key]), mime_type="image/jpeg"))
        resp = client.models.generate_content(
            model=model,
            contents=parts,
            config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0),
        )
        verdicts = {int(v["pair"]): v for v in json.loads(resp.text)}
        for n, p in enumerate(batch, 1):
            v = verdicts.get(n)
            if v is None:
                continue
            same, reason = bool(v.get("same")), str(v.get("reason", ""))[:200]
            con.execute(
                "REPLACE INTO llm_verdicts VALUES (?,?,?)",
                (pair_key(p["sha_a"], p["sha_b"]), int(same), reason),
            )
            results.append({**p, "same": same, "reason": reason, "cached": False})
        con.commit()
    return results


def verified_groups(results: list[dict], con: sqlite3.Connection, start_index: int = 1) -> list[dict]:
    """Turn LLM-confirmed 'same' pairs into 2-file groups (kind='llm')."""
    groups = []
    n = start_index - 1
    for r in results:
        if not r["same"]:
            continue
        files = []
        for key in ("a", "b"):
            row = con.execute(
                "SELECT path,size,mtime,width,height FROM images WHERE path=?", (r[key],)
            ).fetchone()
            if row:
                files.append({
                    "path": row[0],
                    "size": row[1],
                    "mtime": row[2],
                    "width": row[3],
                    "height": row[4],
                    "sharpness": image_sharpness(row[0], row[1], row[2]),
                })
        if len(files) == 2:
            n += 1
            groups.append({"id": f"L{n}", "kind": "llm", "distance": r["distance"], "files": files})
    return groups
