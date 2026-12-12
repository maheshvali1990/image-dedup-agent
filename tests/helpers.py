import os
import random

from PIL import Image, ImageDraw


def make_structured(seed: int, size=(400, 300)) -> Image.Image:
    rnd = random.Random(seed)
    im = Image.new("RGB", size, (rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)))
    d = ImageDraw.Draw(im)
    for _ in range(25):
        x0, y0 = rnd.randrange(size[0]), rnd.randrange(size[1])
        x1, y1 = x0 + rnd.randrange(20, 200), y0 + rnd.randrange(20, 150)
        col = tuple(rnd.randrange(256) for _ in range(3))
        if rnd.random() < 0.5:
            d.rectangle([x0, y0, x1, y1], fill=col)
        else:
            d.ellipse([x0, y0, x1, y1], fill=col)
    return im


def build(folder):
    """Folder with: orig, exact copy, resized copy, jpeg-recompressed copy, and a different image."""
    folder.mkdir(parents=True, exist_ok=True)
    a = make_structured(1)
    a.save(folder / "orig.png")
    (folder / "copy.png").write_bytes((folder / "orig.png").read_bytes())
    a.resize((200, 150)).save(folder / "small.png")
    a.save(folder / "recomp.jpg", quality=40)
    make_structured(999).save(folder / "other.png")
    return folder


def build_parent(parent):
    """parent/A = build(); parent/B = different image + exact copy + a copy of A/orig.png (cross-folder)."""
    a = build(parent / "A")
    b = parent / "B"
    b.mkdir()
    make_structured(500).save(b / "b1.png")
    (b / "b2.png").write_bytes((b / "b1.png").read_bytes())
    (b / "x.png").write_bytes((a / "orig.png").read_bytes())
    return a, b


def names(groups):
    return [{os.path.basename(f["path"]) for f in g["files"]} for g in groups]
