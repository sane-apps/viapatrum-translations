#!/usr/bin/env python3
"""Build a Greek reading text from machine readings of two scans of ONE printed edition.

Why: a few works quoted on the site have no typed Greek anywhere open (Hippolytus, On Christ and
Antichrist), but two libraries scanned the same public-domain critical edition. Each scan's pages are read
with tesseract (ancient Greek model, word boxes), and the two readings are compared word by word:

  - the main text is told from the notes under it by line spacing (the notes are set tighter);
  - margin line numbers and manuscript folio marks are dropped by their place outside the text column;
  - a word both scans read alike, and that the library's own typed Greek already contains, is accepted;
  - a word the scans read differently is settled by the library's word list when one reading is a known
    word and the other is not; kappa and chi, which this typeface makes look alike, are settled the same way;
  - every other word is a DOUBT. Doubts are listed with page and line and cut out of the page image, so a
    reader checks them in the print (crops of the page image). What is read there goes into a fixes file and is named in the TEI.

Nothing is guessed silently: the report counts each kind, and the TEI header says how the text was made.
The output is a small TEI for `intake_first1k.py --urn tlg... --tei-file`.

  scan_vote_tei.py build --dir IMG_DIR --scans s1:431-475 s2:429-473 --lexicon lexicon.json \
      --chapters 67 --fixes fixes.json --out work.xml --report report.json --doubts doubts.json ...

The page images and their readings (IMG_DIR/<tag>-<leaf>.jpg and .tsv) are made beforehand, e.g.
`tesseract s1-431.jpg s1-431 -l grc --psm 4 tsv`.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import json
import re
import statistics
import sys
import unicodedata
from pathlib import Path
from xml.sax.saxutils import escape

GREEK = re.compile(r"[Ͱ-Ͽἀ-῿]")
LOWER = re.compile("[" + "".join(chr(c) for r in ((0x370, 0x400), (0x1f00, 0x2000)) for c in range(*r)
                                if chr(c).islower()) + "]")   # every lower-case Greek letter, accented or not
PUNCT = ".,;·:!?()[]„“”\"'«»‚‘’`´᾽᾿῾—–-|*†"
SWAP = {"κ": "χ", "χ": "κ"}


def norm(w: str) -> str:
    """One spelling for letters the typeface or the reader writes two ways."""
    w = unicodedata.normalize("NFC", w)
    w = w.replace("ϑ", "θ").replace("ϰ", "κ").replace("ϕ", "φ").replace("|", "")
    w = w.replace("᾿", "᾽").replace("’", "᾽").replace("'", "᾽").replace("ʼ", "᾽")
    return unicodedata.normalize("NFC", w)


def core(w: str) -> str:
    """The word without the punctuation around it (the elision mark stays: κατ᾽)."""
    w = norm(w)
    w = w.strip(".,;·:!?()[]„“”\"«»‚‘`´῾—–-*†")
    return w


def fold(w: str) -> str:
    """For lining two readings up: no accents, no case, kappa and chi alike."""
    w = unicodedata.normalize("NFD", core(w).lower())
    w = "".join(c for c in w if not unicodedata.combining(c) and c not in "᾽")
    return w.replace("ς", "σ").replace("χ", "κ")


def load_page(tsv: Path) -> dict:
    rows = list(csv.DictReader(open(tsv, encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))
    page = next((r for r in rows if r["level"] == "1"), None)
    lines: dict = {}
    for r in rows:
        if r["level"] != "5" or not r["text"].strip():
            continue
        k = (int(r["block_num"]), int(r["par_num"]), int(r["line_num"]))
        lines.setdefault(k, []).append(
            {"t": r["text"], "l": int(r["left"]), "top": int(r["top"]), "w": int(r["width"]), "h": int(r["height"])})
    out = []
    for k, ws in lines.items():
        ws.sort(key=lambda x: x["l"])
        big = [x["h"] for x in ws if len(x["t"]) >= 3] or [x["h"] for x in ws]
        out.append({"words": ws, "top": min(x["top"] for x in ws), "bottom": max(x["top"] + x["h"] for x in ws),
                    "h": statistics.median(big), "block": k[0]})
    out.sort(key=lambda x: x["top"])
    return {"H": int(page["height"]) if page else 0, "W": int(page["width"]) if page else 0, "lines": out}


def two_means(vals: list) -> tuple:
    """Split numbers into a low and a high group; return the two centres."""
    s = sorted(vals)
    lo, hi = s[len(s) // 5], s[4 * len(s) // 5]
    for _ in range(30):
        a = [v for v in vals if abs(v - lo) <= abs(v - hi)]
        b = [v for v in vals if abs(v - lo) > abs(v - hi)]
        if not a or not b:
            break
        lo2, hi2 = statistics.mean(a), statistics.mean(b)
        if abs(lo2 - lo) < 0.01 and abs(hi2 - hi) < 0.01:
            break
        lo, hi = lo2, hi2
    return lo, hi


def is_text_line(line: dict) -> bool:
    """A full line of print: several words, mostly lower-case Greek (not a running head, not specks)."""
    txt = "".join(w["t"] for w in line["words"])
    g = GREEK.findall(txt)
    sizes = sorted(len(GREEK.findall(w["t"])) for w in line["words"] if GREEK.search(w["t"]))
    # Accent marks read as a line of their own give one- and two-letter "words": not a line of print.
    return len(line["words"]) >= 3 and len(g) >= 12 and len(LOWER.findall(txt)) >= 0.7 * len(g) \
        and sum(sizes) >= 3.0 * len(sizes)


def has_word(line: dict) -> bool:
    """At least one real lower-case Greek word (a short last line of a paragraph counts)."""
    return any(len(LOWER.findall(w["t"])) >= 2 for w in line["words"])


def centre(line: dict) -> float:
    ws = [w for w in line["words"] if len(w["t"]) >= 3] or line["words"]
    return statistics.median(w["top"] + w["h"] / 2 for w in ws)


def merge_split_lines(lines: list, pitch: float) -> list:
    """The reader sometimes cuts one printed line in two; put the halves back in reading order."""
    def span(l):
        return min(w["l"] for w in l["words"]), max(w["l"] + w["w"] for w in l["words"])

    def side_by_side(a, b):
        (a0, a1), (b0, b1) = span(a), span(b)
        return min(a1, b1) - max(a0, b0) < 0.2 * min(a1 - a0, b1 - b0)   # halves of a line do not overlap

    out = []
    for l in sorted(lines, key=centre):
        if out and abs(centre(l) - centre(out[-1])) < 0.35 * pitch and side_by_side(out[-1], l):
            ws = sorted(out[-1]["words"] + l["words"], key=lambda w: w["l"])
            out[-1] = dict(out[-1], words=ws, top=min(out[-1]["top"], l["top"]),
                           bottom=max(out[-1]["bottom"], l["bottom"]))
        else:
            out.append(dict(l))
    return out


def note_numbers(line: dict) -> int:
    """Numbers as the notes carry them (19, 14. or 235) inside the line. A lone 1 is the bar of a manuscript
    page turn, and the first and last word may be a margin number, so neither counts."""
    return sum(1 for w in line["words"][1:-1] if re.search(r"\d\d|\d[.,]", w["t"]))


def note_marks(line: dict, left: float, right: float) -> int:
    """Words inside the text column that are capitals or digits only: the notes' manuscript letters (H, ER)
    and line numbers. A line of main text has at most one or two (a chapter numeral, a page-turn bar)."""
    return sum(1 for w in line["words"] if left - 8 <= w["l"] and w["l"] + w["w"] <= right + 14
               and not LOWER.search(w["t"]) and re.search(r"[0-9Α-ΩἈ-Ὧ]", unicodedata.normalize("NFC", w["t"])))


def reads_as_text(line: dict, lex) -> bool:
    """Main text reads as Greek words the library knows and carries no numbers. The notes under it do not:
    Bible references and German come out of a Greek reader as non-words, and the notes are full of digits."""
    ws = [core(w["t"]) for w in line["words"]]
    greek = [w for w in ws if len(LOWER.findall(w)) >= 2]
    digits = note_numbers(line)
    known = sum(1 for w in greek if lex.count(w) >= 2 or any(lex.count(v) >= 3 for v in variants(w)))
    return bool(greek) and known >= 0.6 * len(greek) and digits <= 1


def main_lines(pages: dict, lex, blocks: bool = False) -> tuple:
    """Pick the main-text lines of every page of one scan. Returns ({leaf: [line]}, numbers for the report).

    The main text is the first run of full lines on the page that read as Greek. It ends at the blank gap
    above the notes, at a line full of reference numbers or of the notes' manuscript letters and bars,
    or where three lines running do not read as Greek.
    A short line inside the run is kept if it reads as Greek words.

    blocks=True is for a book of fragments, where the editor's remarks in another language stand between
    stretches of Greek on one page: after the text ends, it starts again at the next three lines running
    that read as Greek and are set at the main text's line spacing (the notes at the foot are set tighter)."""
    pitches = []
    for p in pages.values():
        ls = [l for l in p["lines"] if is_text_line(l)]
        for a, b in zip(ls, ls[1:]):
            d = (centre(b) - centre(a)) / p["H"]
            if 0.012 < d < 0.024:          # one line down; skips doubled lines and gaps
                pitches.append(d)
    tight, loose = two_means(pitches)
    out = {}
    for leaf, p in pages.items():
        P = loose * p["H"]
        every = merge_split_lines([l for l in p["lines"] if has_word(l)], P)
        left, right = column([l for l in every if is_text_line(l) and reads_as_text(l, lex)])

        def plain(l):
            return (is_text_line(l) and reads_as_text(l, lex) and note_marks(l, left, right) < 3
                    and note_numbers(l) < 2)

        def plain_words(l):
            return reads_as_text(l, lex) and note_marks(l, left, right) < 3 and note_numbers(l) < 2

        def resume(i):
            """Where the Greek starts again at or after line i, or -1."""
            for k in range(i, len(every) - 2):
                a, b, c = every[k:k + 3]
                if plain(a) and plain(b) and plain(c) and 1.86 * P <= centre(c) - centre(a) <= 2.4 * P:
                    return k
            return -1

        run, dropped, last, i, closing = [], [], 0.0, -1, set()

        def trim():
            while run and not is_text_line(run[-1]) and id(run[-1]) not in closing:
                run.pop()                  # specks under the last line (a paragraph's last words stay)

        while i + 1 < len(every):
            i += 1
            l = every[i]
            full = is_text_line(l)
            if not run:
                if full and reads_as_text(l, lex):
                    run.append(l)
                    last = centre(l)
                continue
            stop = False
            if centre(l) - last > 1.45 * P and not (centre(l) - last < 2.6 * P and plain(l)):
                stop = True                # the blank gap above the notes (not the space before a new paragraph)
            elif full and note_numbers(l) >= 2:
                stop = True                # the notes have begun: a line full of references
            elif full and note_marks(l, left, right) >= 4:
                stop = True                # manuscript letters, bars and line numbers: the editor's notes
            elif full and not reads_as_text(l, lex):
                after = [m for m in every[i + 1:] if is_text_line(m)][:2]
                if not any(reads_as_text(m, lex) and note_numbers(m) < 2 for m in after):
                    stop = True            # three lines running that do not read as Greek: the notes
            if stop:
                k = resume(i) if blocks else -1
                if k < 0:
                    break
                trim()
                i, l, full = k, every[k], True
                run.append(l)
                last = centre(l)
                continue
            last = centre(l)
            sizes = [len(GREEK.findall(w["t"])) for w in l["words"] if len(GREEK.findall(w["t"])) >= 2]
            long = [w for w in l["words"] if len(LOWER.findall(w["t"])) >= 4]
            ends_para = (2 * len(long) >= len(l["words"]) and long[0]["l"] < left + 0.25 * (right - left)
                         and long[0] is l["words"][0])       # 'προκείμενον τραπῶμεν.': a paragraph's last words
            x0 = min(w["l"] for w in l["words"])
            x1 = max(w["l"] + w["w"] for w in l["words"])
            wide = (x1 - x0 >= 0.8 * (right - left) and len(sizes) >= 8 and sum(sizes) >= 2.5 * len(sizes)
                    and plain_words(l))    # 'τὰ μὲν ἡδὺ ... τὰ δὲ οὐ. εἰ δὲ πάντα τὰ μέρη': a whole line of short words
            if full or ends_para or wide or (
                    sizes and reads_as_text(l, lex) and sum(sizes) >= 3.0 * len(sizes)
                    and any(len(core(w["t"])) >= 4 and lex.count(core(w["t"])) >= 2 for w in l["words"])):
                run.append(l)              # a short line is kept only if it reads as Greek words
                if ends_para and not full:
                    closing.add(id(l))
            else:
                dropped.append(l)
        trim()
        kept = {id(l) for l in run}
        p["short_dropped"] = [" ".join(w["t"] for w in l["words"]) for l in dropped
                              if run and centre(l) < centre(run[-1])
                              and sum(len(LOWER.findall(w["t"])) for w in l["words"]) >= 4]
        p["left_out"] = [" ".join(w["t"] for w in l["words"]) for l in every
                         if id(l) not in kept and is_text_line(l) and reads_as_text(l, lex)
                         and note_marks(l, left, right) < 3 and note_numbers(l) < 2]
        out[leaf] = run
    return out, {"note_line_spacing": round(tight, 5), "text_line_spacing": round(loose, 5)}


def column(lines: list) -> tuple:
    """Left and right edge of the text column on one page (medians over its full lines)."""
    lefts, rights = [], []
    for l in lines:
        ws = [w for w in l["words"] if len(LOWER.findall(w["t"])) >= 2]
        if len(ws) >= 5:
            lefts.append(ws[0]["l"])
            rights.append(ws[-1]["l"] + ws[-1]["w"])
    if not lefts:
        return 0, 0
    return statistics.median(lefts), statistics.median(rights)


NUM_CHARS = set("ΙΠΧΥΝΓΤΗΡ1|lIVXLCΛ!][")
BAR = re.compile(r"^[Ι|1Il!\]\[]$")


def is_numeral(tok: str) -> bool:
    """A chapter number as the Greek reader sees it: 'ΧΙΥΤΙ.' for XLVII. Capitals only, then a stop."""
    if len(tok) < 2 or LOWER.search(tok):
        return False
    if re.fullmatch(r"[0-9]{2,4}\.", tok):
        return True                    # 'LIV.' read as '110.': digits and a stop inside the text column
    stop = tok[-1] in ".,"
    tok = tok.rstrip(".,·")
    s = "".join(c for c in unicodedata.normalize("NFD", tok) if not unicodedata.combining(c))
    if not stop and len(s) < 2:
        return False                   # without its stop, only a numeral of two letters or more is taken
    s = s.replace("᾽", "").replace("᾿", "").replace("῾", "").replace("'", "")
    if len(s) == 1 and s not in "1ΙΥΧIVXL":
        return False
    return 0 < len(s) <= 8 and all(c in NUM_CHARS for c in s)


def page_tokens(leaf: int, lines: list, tag: str) -> list:
    """Words of one page's main text in reading order. Each: text, leaf, line number, boxes."""
    left, right = column(lines)
    toks = []
    for n, l in enumerate(lines, 1):
        for w in l["words"]:
            if w["l"] + w["w"] < left - 8 or w["l"] > right + 14:
                continue          # margin: line number on the left, manuscript folio mark on the right
            t = w["t"].strip()
            if not t or BAR.match(t) or not (GREEK.search(t) or is_numeral(t)):
                continue          # the bar that marks a manuscript page turn; specks; bare digits
            toks.append({"t": t, "leaf": leaf, "line": n, "box": [w["l"], w["top"], w["w"], w["h"]],
                         "lbox": [int(left), l["top"], int(right - left), l["bottom"] - l["top"]], "tag": tag,
                         "num": is_numeral(t)})
    return toks


def join_hyphens(toks: list) -> list:
    """A word split over two lines (δυ- / νηθῇς) becomes one word, kept at its first half's place."""
    out, i = [], 0
    while i < len(toks):
        t = dict(toks[i])
        while t["t"].endswith("-") and len(t["t"]) > 1 and not t["num"] and i + 1 < len(toks) \
                and (toks[i + 1]["line"], toks[i + 1]["leaf"]) != (t["line"], t["leaf"]) and not toks[i + 1]["num"]:
            i += 1
            t["t"] = t["t"][:-1] + toks[i]["t"]
            t["joined"] = True
        out.append(t)
        i += 1
    return out


def split_numerals(toks: list) -> tuple:
    """Take the chapter numerals out of the word list. Returns (words, [index of the word each precedes])."""
    words, starts = [], []
    for t in toks:
        if t["num"]:
            starts.append(len(words))
        else:
            words.append(t)
    return words, starts


def cut_to(words: list, starts: list, first: str, last: str) -> tuple:
    """Keep one work out of pages that hold several: from its first words to its last words (each given as
    three or four words; one of them may be misread). Returns (words, chapter starts moved to match)."""
    def find(phrase, hits):
        want = [fold(x) for x in phrase.split()]
        got = [i for i in range(len(words) - len(want) + 1)
               if sum(fold(words[i + k]["t"]) == want[k] for k in range(len(want))) >= len(want) - 1]
        if not got:
            raise SystemExit(f"not found in the pages: {phrase!r}")
        return hits(got), len(want)
    lo = find(first, min)[0] if first else 0
    hi = sum(find(last, max)) if last else len(words)
    return words[lo:hi], [s - lo for s in starts if lo <= s < hi]


def variants(w: str) -> set:
    """Readings this typeface invites: one or two kappa/chi letters exchanged, or the bar that marks a
    manuscript page turn read as a letter inside the word (αὐ|τοῦ read as αὐϊτοῦ)."""
    idx = [i for i, c in enumerate(w) if c in SWAP]
    out = set()
    for i in idx:
        v = w[:i] + SWAP[w[i]] + w[i + 1:]
        out.add(v)
        for j in idx:
            if j > i:
                out.add(v[:j] + SWAP[v[j]] + v[j + 1:])
    for i, c in enumerate(w):
        if 0 < i < len(w) - 1 and c in "ϊΐΙ|][":
            out.add(w[:i] + w[i + 1:])
    return out


class Lexicon:
    """Word forms the library's typed Greek already contains, with how often each occurs.
    The word list carries no elision marks, so κατ᾽ is looked up as κατ."""

    def __init__(self, path: Path):
        self.n: dict = {}
        for w, c in json.loads(path.read_text(encoding="utf-8")).items():
            k = core(w).rstrip("᾽")
            if k:
                self.n[k] = self.n.get(k, 0) + c
        self.bare: dict = {}        # the word without accents -> its accented spellings
        for k, c in self.n.items():
            self.bare.setdefault(strip_accents(k), {})[k] = c

    def accented(self, w: str) -> str:
        """The usual spelling of a word the list does not know as read, when only its marks are off:
        no accent at all (ονυχες -> ὄνυχες), two accents that cannot stand together (ἕτοίμῶν -> ἑτοίμων), or the
        accent on the same vowel with another breathing or shape (ἤλθεν -> ἦλθεν). An accent is never moved to
        another syllable, and the spelling must carry 4 in 5 of the word's uses in the list."""
        bare = w.rstrip("᾽")
        forms = self.bare.get(strip_accents(bare), {})
        forms = {k: c for k, c in forms.items() if k[:1].isupper() == bare[:1].isupper()} or forms
        total = sum(forms.values())
        if not total:
            return ""
        best = max(forms, key=forms.get)
        if forms[best] < 3 or forms[best] < 0.8 * total:
            return ""
        mine, theirs = accent_places(bare), accent_places(best)
        enclitic = len(mine) == 2 and mine[1][1] == "\u0301" and mine[1][0] > mine[0][0]
        if not mine or (len(mine) >= 2 and not enclitic) or \
                (len(mine) == 1 and len(theirs) == 1 and mine[0][0] == theirs[0][0]
                 and {mine[0][1], theirs[0][1]} != {"\u0300", "\u0301"}):
            return best + ("᾽" if w.endswith("᾽") else "")
        return ""

    def known(self, w: str) -> int:
        """How often the list has the word, also counting it without the second accent it takes before an
        enclitic (ἄνθρωπός ἐστι) and with acute for grave on the last syllable (before a stop)."""
        c = self.count(w)
        if c:
            return c
        d = unicodedata.normalize("NFD", w.rstrip("᾽"))
        marks = [i for i, ch in enumerate(d) if ch in "\u0300\u0301\u0342"]
        if len(marks) == 2 and d[marks[1]] == "\u0301":
            c = self.count(unicodedata.normalize("NFC", d[:marks[1]] + d[marks[1] + 1:]))
        if not c and marks and d[marks[-1]] in "\u0300\u0301":
            swap = "\u0301" if d[marks[-1]] == "\u0300" else "\u0300"
            c = self.count(unicodedata.normalize("NFC", d[:marks[-1]] + swap + d[marks[-1] + 1:]))
        return c

    def count(self, w: str) -> int:
        w = w.rstrip("᾽")
        c = self.n.get(w, 0)
        if not c and w[:1].isupper():
            c = self.n.get(w[:1].lower() + w[1:], 0)   # a capital at the start of a sentence
        return c


class Extra:
    """Further machine readings of the same pages (the libraries' own, made with another program), used only
    as extra votes where the two tesseract readings differ. Looked up by the word before and the word after."""

    def __init__(self, path: Path, first: str, last: str):
        raw = unicodedata.normalize("NFC", path.read_text(encoding="utf-8", errors="replace"))
        s = re.search(first, raw)
        e = re.search(last, raw[s.end():]) if s else None
        if not s or not e:
            raise SystemExit(f"{path.name}: the work's first or last words were not found")
        raw = re.sub(r"-\s*\n\s*", "", raw[s.start():s.end() + e.end()])
        toks = [core(w) for w in raw.split() if GREEK.search(w)]
        toks = [w for w in toks if w]
        f = [fold(w) for w in toks]
        self.mid: dict = {}
        for i in range(1, len(toks) - 1):
            self.mid.setdefault((f[i - 1], f[i + 1]), []).append(toks[i])
        self.words = len(toks)

    def between(self, prev: str, nxt: str, like: str) -> str:
        """The word this reading has between prev and nxt, if it is the same word as `like` (accents aside)."""
        got = {w for w in self.mid.get((fold(prev), fold(nxt)), []) if fold(w) == fold(like)}
        return got.pop() if len(got) == 1 else ""


ROUGH, SMOOTH = "̔", "̓"


def breathing(w: str) -> str:
    d = unicodedata.normalize("NFD", w[:3])
    return "rough" if ROUGH in d else "smooth" if SMOOTH in d else ""


def settle(a: str, b: str, lex: Lexicon) -> tuple:
    """Decide one word from two readings. Returns (word, kind); 'doubt' and 'unknown' go to further votes
    and then to a reader of the page image (a person or an AI model; the fixes file says how each was read)."""
    a, b = re.sub("᾽+", "᾽", a), re.sub("᾽+", "᾽", b)
    ca, cb = lex.count(a), lex.count(b)
    if a == b:
        best = max(sorted(variants(a)), key=lex.count, default="")     # sorted: the same choice on every run
        if best and lex.count(best) >= max(3, 20 * ca):
            return best, "typeface"    # χαὶ, which a few typed texts also carry, is καὶ
        if lex.known(a) >= 2 and not lacks_breathing(a):
            return a, "same"
        fixed = lex.accented(a) or next((x for x in (lex.accented(v) for v in sorted(variants(a))) if x), "")
        if fixed:
            return fixed, "accents"
        return a, "unknown"
    if a.rstrip("᾽") == b.rstrip("᾽") and ca >= 2:
        return (a if a.endswith("᾽") else b), "elision-mark"   # the mark is easily lost, never invented
    hi = a if ca >= cb else b
    chi, clo = max(ca, cb), min(ca, cb)
    if chi >= 3 and clo * 20 <= chi:
        return hi, "word-list"
    if fold(a) == fold(b) and strip_accents(a).replace("χ", "κ") == strip_accents(b).replace("χ", "κ") \
            and strip_accents(a) != strip_accents(b) and chi >= 3 and clo * 3 <= chi:
        return hi, "typeface"          # the readings differ only in kappa/chi
    if not chi:
        cands = sorted(sorted(variants(a) | variants(b)), key=lex.count, reverse=True)   # ties: alphabetical
        if cands and lex.count(cands[0]) >= 3:
            return cands[0], "typeface"
    return hi, "doubt"


def strip_accents(w: str) -> str:
    """Lower case, no accents or breathings. The diaeresis stays: προϊδόντες is not προδόντες."""
    return unicodedata.normalize("NFC", "".join(c for c in unicodedata.normalize("NFD", w.lower())
                                                if not unicodedata.combining(c) or c == "\u0308"))


def accent_places(w: str) -> list:
    """[(which letter, which accent)] for the acute, grave and circumflex marks of a word."""
    out, n = [], -1
    for c in unicodedata.normalize("NFD", w):
        if not unicodedata.combining(c):
            n += 1
        elif c in "\u0300\u0301\u0342":
            out.append((n, c))
    return out


def lacks_breathing(w: str) -> bool:
    """A Greek word that begins with a vowel always carries a breathing; a reading without one is faulty."""
    d = unicodedata.normalize("NFD", w)
    if not d or d[0].lower() not in "αεηιουω":
        return False
    head = d[:6]
    return "\u0313" not in head and "\u0314" not in head


def pair_up(A: list, B: list) -> list:
    """Pair the words of two short runs that the scans read differently (best match by letters).
    Returns [(index in A or None, index in B or None)] in order."""
    def sim(x, y):
        return difflib.SequenceMatcher(None, fold(x["t"]), fold(y["t"])).ratio()
    n, m = len(A), len(B)
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            s = sim(A[i], B[j])
            best[i][j] = max(best[i + 1][j], best[i][j + 1], (best[i + 1][j + 1] + s) if s >= 0.5 else 0)
    out, i, j = [], 0, 0
    while i < n or j < m:
        if i < n and j < m and sim(A[i], B[j]) >= 0.5 and best[i][j] == best[i + 1][j + 1] + sim(A[i], B[j]):
            out.append((i, j)); i += 1; j += 1
        elif j < m and (i == n or best[i][j] == best[i][j + 1]):
            out.append((None, j)); j += 1
        else:
            out.append((i, None)); i += 1
    return out


def vote(t1: list, t2: list, lex: Lexicon, extras: list = ()) -> tuple:
    """Line the two readings up and settle each word.
    Returns (words, where each scan-1 word went, where each scan-2 word went)."""
    f1, f2 = [fold(t["t"]) for t in t1], [fold(t["t"]) for t in t2]
    sm = difflib.SequenceMatcher(None, f1, f2, autojunk=False)
    out, m1, m2 = [], [0] * (len(t1) + 1), [0] * (len(t2) + 1)

    def add(tok, word, kind, r1, r2):
        out.append({"word": word, "kind": kind, "r1": r1, "r2": r2, "leaf": tok["leaf"],
                    "line": tok["line"], "box": tok["box"], "lbox": tok["lbox"], "tag": tok["tag"]})

    def pair(x, y, certain):
        w, kind = settle(core(x["t"]), core(y["t"]), lex)
        if not certain and kind in ("same", "unknown"):
            kind = "doubt"
        add(x, w, kind, x["t"], y["t"])

    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if i2 - i1 == j2 - j1:
            for k in range(i2 - i1):
                m1[i1 + k] = m2[j1 + k] = len(out)
                pair(t1[i1 + k], t2[j1 + k], op == "equal")
            continue
        # The scans split, join or drop words differently here.
        A, B = t1[i1:i2], t2[j1:j2]
        cA, cB = [core(t["t"]) for t in A], [core(t["t"]) for t in B]
        okA = bool(cA) and all(lex.count(x) >= 2 for x in cA)
        okB = bool(cB) and all(lex.count(x) >= 2 for x in cB)
        for i in range(i1, i2):
            m1[i] = len(out)
        for j in range(j1, j2):
            m2[j] = len(out)
        if cA and cB and "".join(fold(x) for x in cA) == "".join(fold(x) for x in cB) and okA != okB:
            src, ws, other = (A, cA, cB) if okA else (B, cB, cA)
            for tok, w in zip(src, ws):
                add(tok, w, "spacing", " ".join(t["t"] for t in A), " ".join(t["t"] for t in B))
            continue
        for i, j in pair_up(A, B):
            if i is not None and j is not None:
                m1[i1 + i] = m2[j1 + j] = len(out)
                pair(A[i], B[j], False)
            else:
                tok = A[i] if i is not None else B[j]
                w = core(tok["t"])
                # A word only one scan shows: a speck, a margin mark, or a word the other scan lost.
                add(tok, w, "one-scan", tok["t"] if i is not None else "", tok["t"] if j is not None else "")
    m1[len(t1)], m2[len(t2)] = len(out), len(out)

    # Second pass: rules that need the neighbours, and the extra readings as further votes.
    for k, w in enumerate(out):
        prev = out[k - 1]["word"] if k else ""
        nxt = out[k + 1]["word"] if k + 1 < len(out) else ""
        a, b = core(w["r1"]), core(w["r2"])
        if w["kind"] == "doubt" and {a, b} == {"οὐκ", "οὐχ"} and breathing(nxt):
            w["word"], w["kind"] = ("οὐχ" if breathing(nxt) == "rough" else "οὐκ"), "elision-rule"
            continue
        if w["kind"] not in ("doubt", "one-scan"):
            continue
        seen = [x for x in (e.between(prev, nxt, w["word"]) for e in extras) if x]
        w["extra"] = seen
        if w["kind"] == "one-scan":
            if seen and lex.count(w["word"]) >= 2:
                w["kind"] = "extra-vote"           # the libraries' readings have the word too
            elif not seen and (len(strip_accents(w["word"])) <= 1 or lex.count(w["word"]) < 2):
                w["word"], w["kind"] = "", "speck"  # not a word, and no other reading has it
            else:
                w["kind"] = "doubt"
            continue
        votes: dict = {}
        for x in [a, b] + seen:
            votes[x] = votes.get(x, 0) + 1
        top = max(votes, key=votes.get)
        if votes[top] >= 3 and lex.count(top) >= 2:
            w["word"], w["kind"] = top, "extra-vote"
    return out, m1, m2


def marks(r1: str, r2: str) -> tuple:
    """Punctuation after the word, kept only where both scans read the same mark."""
    def end(t):
        m = re.search(r"[.,;·:]$", norm(t).rstrip("“”\"«»‘’'᾽)"))
        return m.group(0) if m else ""
    e1, e2 = end(r1), end(r2)
    return e1 if e1 == e2 else (e1 or e2 if "." in (e1, e2) and "" in (e1, e2) else "")


def apply_fixes(words: list, fixes: list) -> int:
    """What a reader (a person or an AI model) saw in the page image. Each fix names the word's number and what the tool had."""
    n = 0
    for f in fixes:
        w = words[f["at"]]
        if w["word"] != f["old"]:
            raise SystemExit(f"fix at {f['at']}: the tool now has {w['word']!r}, the fix expects {f['old']!r}")
        w["word"], w["kind"], w["was"] = f["new"], "read:" + f.get("how", "page image"), f["old"]
        if "mark" in f:
            w["mark"] = f["mark"]
        n += 1
    return n


def chapters(words: list, starts: list, want: int) -> list:
    """Cut the word list at the chapter starts. Returns [(n, text)]."""
    starts = sorted(set(starts))
    if not starts or starts[0] != 0:
        starts = [0] + starts
    if len(starts) != want:
        raise SystemExit(f"found {len(starts)} chapter starts, the work has {want}; "
                         "name the missing or extra ones in the fixes file (chapter_starts / not_chapters)")
    out = []
    for n, (s, e) in enumerate(zip(starts, starts[1:] + [len(words)]), 1):
        parts = []
        for w in words[s:e]:
            if w["word"]:
                parts.append(w["word"] + w.get("mark", marks(w["r1"], w["r2"])))
        text = " ".join(parts).strip()
        if not text:
            raise SystemExit(f"chapter {n} is empty")
        out.append((n, text))
    return out


def build_tei(chaps: list, a, kinds: dict, fixes: list) -> str:
    total = sum(kinds.values())
    by_list = sum(v for k, v in kinds.items() if k in ("word-list", "typeface", "spacing", "elision-mark",
                                                          "elision-rule", "accents"))
    by_vote = kinds.get("extra-vote", 0)
    read = sum(v for k, v in kinds.items() if k.startswith("read:page image"))
    ruled = sum(v for k, v in kinds.items() if k.startswith("read:rule"))
    head = f"""<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
 <teiHeader>
  <fileDesc>
   <titleStmt><title>{escape(a.work)}</title><author>{escape(a.author)}</author></titleStmt>
   <publicationStmt><p>Reading text made {a.stamp} from two library scans of one public-domain print, for
    private study. Scans: {escape(a.scan_note)}. Each page was read by machine once per scan (tesseract,
    ancient Greek) and the two readings were compared word by word: {total} words; {kinds.get('same', 0)} read
    alike in both scans and known to the library's Greek word list; {by_list} settled by that word list where
    the scans differed or the typeface misleads (kappa and chi; the bar marking a manuscript page turn);
    {by_vote} settled by two further machine readings (the libraries' own) agreeing with one scan;
    {read} checked in crops of the page images by the preparer of this file (an AI model, not a human
    proofreader) and {ruled} corrected by a stated spelling rule ({len(fixes)} entries in the fixes file
    beside this file, each with the word the machine had); {kinds.get('unknown', 0)} read alike in both
    scans but not in the word list, kept as read. No one has proofread the whole text against the print:
    a slip the two scans share (most likely a breathing or an accent) can remain.
    The editor's notes, the margin numbers and the manuscript folio marks are left out. Sentence punctuation
    is kept where both scans read the same mark; quotation marks are not kept.</p></publicationStmt>
   <sourceDesc><bibl>{escape(a.bibl)} <date>{a.year}</date></bibl></sourceDesc>
  </fileDesc>
 </teiHeader>
 <text xml:lang="grc"><body>
  <div type="edition" xml:lang="grc" n="urn:cts:greekLit:{a.urn}">
"""
    body = "".join(f'   <div type="textpart" subtype="chapter" n="{n}"><p>{escape(text)}</p></div>\n'
                   for n, text in chaps)
    return head + body + "  </div>\n </body></text>\n</TEI>\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--dir", required=True)
    b.add_argument("--scans", nargs=2, required=True, help="tag:first-last for each scan, same printed pages")
    b.add_argument("--lexicon", required=True)
    b.add_argument("--chapters", type=int, required=True, help="how many chapters the work has")
    b.add_argument("--fixes", default="")
    b.add_argument("--out", default="")
    b.add_argument("--report", default="")
    b.add_argument("--doubts", default="")
    b.add_argument("--words-out", default="", help="every word with its kind and both readings (for checking)")
    b.add_argument("--extra", nargs="*", default=[], help="further machine readings of the same pages (text files)")
    b.add_argument("--extra-from", default="", help="regex: the work's first words in those files")
    b.add_argument("--extra-to", default="", help="regex: the work's last words in those files")
    b.add_argument("--blocks", action="store_true", help="a book of fragments: the Greek stands in several "
                   "stretches on a page, with the editor's remarks between them")
    b.add_argument("--start-at", default="", help="the work's first three or four words (the pages hold "
                   "other texts before it)")
    b.add_argument("--end-at", default="", help="the work's last three or four words")
    for name in ("author", "work", "bibl", "year", "urn", "scan-note", "stamp"):
        b.add_argument("--" + name, default="")
    a = ap.parse_args()

    lex = Lexicon(Path(a.lexicon))
    readings, layout = [], {}
    for spec in a.scans:
        tag, rng = spec.split(":")
        lo, hi = (int(x) for x in rng.split("-"))
        pages = {n: load_page(Path(a.dir) / f"{tag}-{n}.tsv") for n in range(lo, hi + 1)}
        mains, nums = main_lines(pages, lex, a.blocks)
        toks = []
        for n in range(lo, hi + 1):
            toks += page_tokens(n, mains[n], tag)
        words, starts = cut_to(*split_numerals(join_hyphens(toks)), a.start_at, a.end_at)
        layout[tag] = dict(nums, lines=sum(len(v) for v in mains.values()), words=len(words), numerals=len(starts),
                           left_out_lines_that_read_as_text={n: pages[n]["left_out"] for n in pages
                                                             if pages[n].get("left_out")},
                           short_lines_dropped_inside_the_text={n: pages[n]["short_dropped"] for n in pages
                                                                if pages[n].get("short_dropped")},
                           lines_per_page=[len(mains[n]) for n in range(lo, hi + 1)])
        readings.append((words, starts))
    (t1, s1), (t2, s2) = readings
    extras = [Extra(Path(x), a.extra_from, a.extra_to) for x in a.extra]
    words, m1, m2 = vote(t1, t2, lex, extras)
    fx = json.loads(Path(a.fixes).read_text(encoding="utf-8")) if a.fixes and Path(a.fixes).is_file() else {}
    fixes = fx.get("fixes", [])
    apply_fixes(words, fixes)
    kinds: dict = {}
    for w in words:
        kinds[w["kind"]] = kinds.get(w["kind"], 0) + 1
    c1, c2 = {m1[i] for i in s1}, {m2[j] for j in s2}
    both = {x for x in c1 if any(abs(x - y) <= 2 for y in c2)}
    only1 = c1 - both
    only2 = {y for y in c2 if not any(abs(x - y) <= 2 for x in c1)}
    # A numeral both scans show is a chapter start. One only a single scan shows is listed for a reader of the page image.
    starts = (both | set(fx.get("chapter_starts", []))) - set(fx.get("not_chapters", []))
    print("layout:", json.dumps({k: {x: (y if not isinstance(y, (dict, list)) else len(y)) for x, y in v.items()}
                                 for k, v in layout.items()}))
    print("kinds:", json.dumps(dict(sorted(kinds.items(), key=lambda kv: -kv[1])), ensure_ascii=False))
    print(f"chapter numerals: {len(both)} seen in both scans, {len(only1)} only in scan 1, {len(only2)} only in scan 2; "
          f"{len(starts | {0})} starts after the fixes file (the work has {a.chapters})")
    open_doubts = [dict(w, at=i) for i, w in enumerate(words) if w["kind"] in ("doubt", "unknown")]
    if a.doubts:
        Path(a.doubts).write_text(json.dumps(
            {"chapter_starts": [{"at": s, "seen": "both" if s in both else "scan 1" if s in only1 else "scan 2"
                                 if s in only2 else "fixes", "leaf": words[min(s, len(words) - 1)]["leaf"],
                                 "line": words[min(s, len(words) - 1)]["line"],
                                 "next": " ".join(w["word"] for w in words[s:s + 4])} for s in sorted(starts | {0})],
             "one_scan_only": [{"at": s, "scan": 1 if s in only1 else 2, "leaf": words[min(s, len(words) - 1)]["leaf"],
                                "line": words[min(s, len(words) - 1)]["line"],
                                "next": " ".join(w["word"] for w in words[s:s + 4])} for s in sorted(only1 | only2)],
             "doubts": open_doubts}, ensure_ascii=False, indent=0), encoding="utf-8")
    if a.words_out:
        Path(a.words_out).write_text(json.dumps([dict(w, at=i) for i, w in enumerate(words)], ensure_ascii=False),
                                     encoding="utf-8")
    if a.report:
        Path(a.report).write_text(json.dumps({"layout": layout, "kinds": kinds, "fixes": len(fixes),
                                              "open_doubts": sum(1 for w in open_doubts if w["kind"] == "doubt"),
                                              "chapter_starts": len(starts | {0})},
                                             ensure_ascii=False, indent=1), encoding="utf-8")
    if a.out:
        if any(w["kind"] == "doubt" for w in words):
            raise SystemExit(f"{sum(1 for w in words if w['kind'] == 'doubt')} doubts are still open; "
                             "read them in the page image and record them in the fixes file first")
        chaps = chapters(words, sorted(starts), a.chapters)
        kept: dict = {}                    # the header counts only the words that are in the text
        for w in words:
            if w["word"]:
                kept[w["kind"]] = kept.get(w["kind"], 0) + 1
        Path(a.out).write_text(build_tei(chaps, a, kept, fixes), encoding="utf-8")
        print(f"wrote {a.out}: {len(chaps)} chapters, {sum(len(t.split()) for _, t in chaps)} words, "
              f"sha256 {hashlib.sha256(Path(a.out).read_bytes()).hexdigest()[:16]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
