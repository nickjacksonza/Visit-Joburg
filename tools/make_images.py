#!/usr/bin/env python3
"""Write the site's images into images/ in every width, as WebP and AVIF.

    pip install pillow                      # once
    python3 tools/make_images.py            # everything
    python3 tools/make_images.py hero ...   # only these

Reads src/data/images.json. An entry with "photo" is a real photo: the original is downloaded from photo.file and
cropped to w by h around photo.focus (across and down, 0 to 1). An entry without one gets a placeholder from placehold.co.
Each image is written as <name>.webp and <name>.avif at full size, and <name>-<w>w.webp and .avif for each smaller width.
Pages use <picture>: AVIF first, WebP as the fallback. The hero photo also makes images/og-default.jpg, the picture
shown when someone shares a link (social sites need JPG or PNG).
To use your own photo, save it at the full size as images/<dir>/<name>.webp and run with --no-fetch.
The width list must match the files on disk: a srcset that names a missing file is ignored.
"""
import io, json, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
FETCH = "--no-fetch" not in sys.argv
ONLY = [a for a in sys.argv[1:] if not a.startswith("--")]
COLORS = ["1f5f5b", "6927da", "b54708", "3b4a6b", "18794e"]


def get(url):
    for wait in (10, 20, 40, 0):  # Wikimedia Commons limits how fast you may download
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "visit-joburg-images/0.1 (static site build tool)"}), timeout=60) as r:
                return Image.open(io.BytesIO(r.read()))
        except urllib.error.HTTPError as e:
            if e.code != 429 or not wait:
                raise
            time.sleep(wait)


def original(photo):
    if photo["site"] == "Wikimedia Commons":  # photo.file is already a 1280-pixel copy
        return ImageOps.exif_transpose(get(photo["file"])).convert("RGB")
    size = "fm=jpg&q=90&w=2400&fit=max" if photo["site"] == "Unsplash" else "auto=compress&cs=tinysrgb&w=2400"
    return ImageOps.exif_transpose(get(f"{photo['file']}?{size}")).convert("RGB")


def crop(im, w, h, focus):
    return ImageOps.fit(im, (w, h), Image.LANCZOS, centering=tuple(focus))


for i, e in enumerate(json.loads((ROOT / "src/data/images.json").read_text(encoding="utf-8"))):
    if ONLY and e["name"] not in ONLY:
        continue
    folder = ROOT / "images" / e["dir"]
    folder.mkdir(parents=True, exist_ok=True)
    full = folder / f"{e['name']}.webp"
    photo = e.get("photo")
    if not FETCH and full.exists():
        src, focus = Image.open(full).convert("RGB"), (0.5, 0.5)
    elif photo:
        src, focus = original(photo), photo["focus"]
    else:
        text = urllib.parse.quote(e["text"])
        src, focus = get(f"https://placehold.co/{e['w']}x{e['h']}/{COLORS[i % len(COLORS)]}/ffffff.webp?text={text}").convert("RGB"), (0.5, 0.5)
    for w in sorted({*e["widths"], e["w"]}):
        im = crop(src, w, round(e["h"] * w / e["w"]), focus)
        stem = e["name"] if w == e["w"] else f"{e['name']}-{w}w"
        im.save(folder / f"{stem}.webp", "WEBP", quality=76, method=6)
        im.save(folder / f"{stem}.avif", "AVIF", quality=55)
    if e["name"] == "hero":
        crop(src, 1200, 630, focus).save(ROOT / "images" / "og-default.jpg", "JPEG", quality=82, optimize=True, progressive=True)
    print(f"ok {e['dir']}/{e['name']}")
