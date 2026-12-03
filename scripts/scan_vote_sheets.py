#!/usr/bin/env python3
"""Cut the doubtful lines of scan_vote_tei.py out of the page images, so a reader can check the print.

Each sheet stacks the printed lines that hold a doubt. The doubtful word is underlined in red and the line
is labelled with a row number; a text table beside the sheet gives, for each row, the word's number (`at`),
what each scan's machine reading was, and what the tool chose. The reader (a person or an AI model) reads the print and writes the
word into the fixes file ({"at": N, "old": tool's word, "new": word in the print}).

  scan_vote_sheets.py --doubts doubts.json --dir IMG_DIR --out SHEET_DIR [--kinds doubt,unknown] [--per 14]
  scan_vote_sheets.py --doubts words.json --only 291,963 --window 380 --scale 1.0 ...   (any words, close up)

Needs Pillow (not a pipeline dependency: run it from a small venv that has it).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    from PIL import Image, ImageDraw   # imported here so the module loads without Pillow

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--doubts", required=True)
    ap.add_argument("--dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--kinds", default="doubt")
    ap.add_argument("--per", type=int, default=14)
    ap.add_argument("--scale", type=float, default=0.66)
    ap.add_argument("--only", default="", help="comma list of word numbers (at) to show, instead of --kinds")
    ap.add_argument("--window", type=int, default=0,
                    help="show only this many pixels each side of the word (for small words, at a larger scale)")
    a = ap.parse_args()
    kinds = set(a.kinds.split(","))
    only = {int(x) for x in a.only.split(",") if x}
    data = json.loads(Path(a.doubts).read_text(encoding="utf-8"))
    data = data["doubts"] if isinstance(data, dict) else data      # doubts.json, or the full words.json
    ds = [d for d in data if d.get("box") and (d["at"] in only if only else d["kind"] in kinds)]
    rows: dict = {}
    for d in ds:
        rows.setdefault((d["tag"], d["leaf"], d["line"]), []).append(d)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    keys = list(rows)
    table, cache = [], {}
    for s in range(0, len(keys), a.per):
        crops = []
        for r, key in enumerate(keys[s:s + a.per], 1):
            tag, leaf, _ = key
            if (tag, leaf) not in cache:
                cache.clear()
                cache[(tag, leaf)] = Image.open(Path(a.dir) / f"{tag}-{leaf}.jpg").convert("RGB")
            img = cache[(tag, leaf)]
            x, y, w, h = rows[key][0]["lbox"]
            pad = 22
            box = (max(0, x - 30), max(0, y - pad), min(img.width, x + w + 40), min(img.height, y + h + pad))
            if a.window:
                bx, _, bw, _ = rows[key][0]["box"]
                box = (max(0, bx - a.window), box[1], min(img.width, bx + bw + a.window), box[3])
            crop = img.crop(box)
            dr = ImageDraw.Draw(crop)
            for d in rows[key]:
                bx, by, bw, bh = d["box"]
                yy = min(crop.height - 3, by + bh + 4 - box[1])
                dr.line([(bx - box[0], yy), (bx + bw - box[0], yy)], fill=(220, 0, 0), width=5)
                table.append(f"sheet {s // a.per + 1:02d} row {r:2d} | at {d['at']:5d} | {d['kind']:7s} | "
                             f"scan1 {d['r1']} | scan2 {d['r2']} | chose {d['word']}")
            crop = crop.resize((int(crop.width * a.scale), int(crop.height * a.scale)))
            crops.append((r, crop))
        W = max(c.width for _, c in crops) + 70
        sheet = Image.new("RGB", (W, sum(c.height + 6 for _, c in crops)), "white")
        dr, yy = ImageDraw.Draw(sheet), 0
        for r, c in crops:
            dr.text((8, yy + c.height // 2 - 6), str(r), fill=(0, 0, 160))
            sheet.paste(c, (70, yy))
            yy += c.height + 6
        sheet.save(out / f"sheet-{s // a.per + 1:02d}.jpg", quality=82)
    (out / "table.txt").write_text("\n".join(table) + "\n", encoding="utf-8")
    print(f"{len(ds)} words on {len(keys)} lines, {(len(keys) + a.per - 1) // a.per} sheets in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
