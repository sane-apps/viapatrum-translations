#!/usr/bin/env python3
"""Turn a Latin Wikisource page that carries a Migne Patrologia Latina text (typed for Zurich's Corpus
Corporum, the route the library's Bede and Rabanus Maurus books already use) into a small TEI file that
scripts/intake_first1k.py --tei-file can read, and check it word by word against a second copy.

Why (3 Dec 2026): Novatian's On the Trinity is quoted in the library but has no TEI edition (see
docs/latin-intake-plan.json). The Open Greek and Latin Patrologia Latina file for it is raw OCR with unread
letters marked "(??)"; the Corpus Corporum typing of the same Migne text is clean. So the clean typing is the
copy-text and the OCR file is the check: every place the two disagree is listed for a person to read.

  python3 scripts/pl_wikisource_tei.py --page "De trinitate (Migne)" --author Novatianus \
      --work "De Trinitate" --pl 3 --year 1844 --out outputs/latin-intake/novatian-de-trinitate \
      [--check-tei path/to/PL3_8_NOVA.xml]

Writes into --out: <name>.wiki.txt (the page exactly as served), <name>.xml (the TEI), <name>.report.json
(page revision, sha256 of both files, chapter word counts, and the disagreements with the check copy).
Chapter headings and the editor's chapter summaries go into <head>, which the intake leaves out of the text.
The script refuses a page whose chapter numbers do not run 1, 2, 3 ... without a gap.
"""
import argparse
import difflib
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
try:  # refuse entity tricks in downloaded XML when defusedxml is installed (same rule as intake_first1k.py)
    from defusedxml.ElementTree import fromstring as xml_fromstring
except ImportError:  # stdlib expat does not fetch external entities
    xml_fromstring = ET.fromstring
from pathlib import Path
from xml.sax.saxutils import escape

API = "https://la.wikisource.org/w/api.php"
TEI = "{http://www.tei-c.org/ns/1.0}"
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
HEAD = re.compile(r"^CAPUT\s+(PRIMUM|[IVXLC]+)\b[.,]?\s*(.*)$")


def roman(s: str) -> int:
    if s == "PRIMUM":
        return 1
    total = 0
    for a, b in zip(s, s[1:] + " "):
        v = ROMAN[a]
        total += -v if b in ROMAN and ROMAN[b] > v else v
    return total


def fetch_page(title: str) -> tuple[str, int, str]:
    """(wikitext, revision id, revision time) of the page as it stands now."""
    q = urllib.parse.urlencode({"action": "query", "prop": "revisions", "rvprop": "content|ids|timestamp",
                                "rvslots": "main", "titles": title, "format": "json", "formatversion": "2"})
    req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "library-research/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        page = json.load(r)["query"]["pages"][0]
    if page.get("missing"):
        raise SystemExit(f"no such page: {title}")
    rev = page["revisions"][0]
    return rev["slots"]["main"]["content"], rev["revid"], rev["timestamp"]


def chapters(wikitext: str) -> list[tuple[int, str, list[str]]]:
    """(number, heading line, paragraphs) per chapter. Everything before the first chapter heading (the page
    template and the editor's summary of the whole work) is left out."""
    out: list[tuple[int, str, list[str]]] = []
    for line in wikitext.splitlines():
        line = line.strip()
        m = HEAD.match(line)
        if m:
            out.append((roman(m.group(1)), line, []))
        elif out and line:
            if re.search(r"\{\{|\}\}|\[\[|\]\]|<[a-z/]|''", line):
                raise SystemExit(f"wiki markup left in chapter {out[-1][0]}: {line[:80]}")
            out[-1][2].append(line)
    if not out:
        raise SystemExit("no CAPUT headings found")
    nums = [n for n, _, _ in out]
    if nums != list(range(1, len(out) + 1)):
        raise SystemExit(f"chapter numbers do not run 1..{len(out)}: {nums}")
    empty = [n for n, _, paras in out if not paras]
    if empty:
        raise SystemExit(f"chapters with a heading but no text: {empty}")
    return out


def fetch_pages(index: str, first: int, last: int) -> dict[int, dict]:
    """Proofreading pages first..last of a Latin Wikisource scan index: {page: {revid, text}}."""
    out: dict[int, dict] = {}
    nums = list(range(first, last + 1))
    for i in range(0, len(nums), 40):
        titles = "|".join(f"Pagina:{index}/{n}" for n in nums[i:i + 40])
        q = urllib.parse.urlencode({"action": "query", "prop": "revisions", "rvprop": "content|ids", "rvslots": "main",
                                    "titles": titles, "format": "json", "formatversion": "2"})
        req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "library-research/1.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            for page in json.load(r)["query"]["pages"]:
                n = int(page["title"].rsplit("/", 1)[1])
                if page.get("missing"):
                    raise SystemExit(f"missing page {page['title']}")
                rev = page["revisions"][0]
                out[n] = {"revid": rev["revid"], "text": rev["slots"]["main"]["content"]}
    return out


PAGE_HEAD = re.compile(r"\{\{[Cc]t\|[^{}\n]*?CAP(?:UT)?\.?\s+(?:\{\{§\|([IVXLC]+)\}\}|(PRIMUM))\.?\}\}")
ITALIC = "'" * 2  # wiki italics mark


def join_pages(pages: dict[int, dict], section: str) -> str:
    """The text as Wikisource transcludes it: page headers and footers (noinclude) dropped, the first page from
    where the named section begins, the last page up to where it ends."""
    nums = sorted(pages)
    parts = []
    for n in nums:
        t = re.sub(r"<noinclude>.*?</noinclude>", "", pages[n]["text"], flags=re.S)
        begin, end = f'<section begin="{section}"/>', f'<section end="{section}"/>'
        if n == nums[0] and begin in t:
            t = t[t.index(begin) + len(begin):]
        if n == nums[-1] and end in t:
            t = t[:t.index(end)]
            if n != nums[0] and begin in t:  # the last page marks its share of the section too
                t = t[t.index(begin) + len(begin):]
        parts.append(t)
    return "\n".join(parts)


def unwiki(t: str) -> str:
    """Plain Latin from the page markup. A word broken across two pages ({{Pt|Vic-}} ... {{Pt|torias|Victorias}})
    is taken whole from the second mark; column marks, footnotes and italics marks go."""
    t = re.sub(r"<ref\b[^>]*>.*?</ref>", " ", t, flags=re.S)
    t = re.sub(r"<span[^>]*/>", "", t)
    t = re.sub(r"</?span[^>]*>", "", t)
    t = re.sub(r"\{\{[Pp]l\|[^{}]*\}\}", " ", t)
    for _ in range(3):  # innermost templates first
        t = re.sub(r"\{\{(?:[Ss]c|§)\|([^{}|]*)\}\}", r"\1", t)
        t = re.sub(r"\{\{[Pp]t\|[^{}|]*\|([^{}|]*)\}\}", r"\1", t)
        t = re.sub(r"\{\{[Pp]t\|[^{}|]*\}\}\s*", "", t)
    t = re.sub(r"\{\{(?:[Rr]ule|[Nn]op)[^{}]*\}\}", " ", t)
    t = re.sub(r"</?poem>", "\n", t)
    return t.replace(ITALIC + "'", "").replace(ITALIC, "")


def page_chapters(joined: str, starts: dict | None = None) -> list[tuple[int, str, list[str]]]:
    """(number, heading with the editor's summary, paragraphs) per chapter of a joined page run. A chapter is
    a centred CAPUT heading, the editor's summary (one paragraph, in italics on the page), then the text.
    A paragraph number that only repeats the chapter number ("21. Sed quoniam") is dropped. Where the page
    runs the summary and the text together, starts names the chapter's first words ({24: "Omnis ista"})."""
    starts = {int(k): v for k, v in (starts or {}).items()}
    marks = list(PAGE_HEAD.finditer(joined))
    if not marks:
        raise SystemExit("no CAPUT headings found in the pages")
    out = []
    for k, m in enumerate(marks):
        n = roman(m.group(1) or m.group(2))
        body = joined[m.end():marks[k + 1].start() if k + 1 < len(marks) else len(joined)]
        # the summary runs to the end of its italic block; the text starts at the next blank line
        close = body.rfind("</span>")
        cut = body.find("\n\n", close if close != -1 else 0)
        if n in starts:
            if body.count(starts[n]) != 1:
                raise SystemExit(f"chapter {n}: start words {starts[n]!r} found {body.count(starts[n])} times")
            cut = body.index(starts[n])
        if cut == -1:
            raise SystemExit(f"chapter {n}: no text after the editor's summary")
        summary = re.sub(r"\s+", " ", unwiki(body[:cut])).strip()
        text = unwiki(body[cut:])
        left = re.search(r"\{\{|\}\}|\[\[|\]\]|<[a-z/]", text)
        if left:
            raise SystemExit(f"wiki markup left in chapter {n}: {text[max(0, left.start() - 30):left.start() + 50]!r}")
        # a removed footnote or column mark must not leave a space before the comma that followed it
        paras = [re.sub(r"\s+([,;:.?!])", r"\1", re.sub(r"\s+", " ", x)).strip() for x in re.split(r"\n\s*\n", text)]
        paras = [x for x in paras if x]
        if paras:
            paras[0] = re.sub(rf"^{n}\.\s+", "", paras[0])
        out.append((n, f"CAPUT {m.group(1) or m.group(2)}. {summary}", paras))
    nums = [n for n, _, _ in out]
    if nums != list(range(1, len(out) + 1)):
        raise SystemExit(f"chapter numbers do not run 1..{len(out)}: {nums}")
    empty = [n for n, _, paras in out if not paras]
    if empty:
        raise SystemExit(f"chapters with a heading but no text: {empty}")
    return out


def apply_fixes(chaps, fixes: list[dict]):
    """Correct typing slips in the copy-text. Each fix names its chapter and must match exactly once there,
    so a fix can never land in the wrong place or silently do nothing."""
    by = {n: (h, list(p)) for n, h, p in chaps}
    for f in fixes:
        h, paras = by[f["chapter"]]
        hits = [i for i, p in enumerate(paras) for _ in range(p.count(f["old"]))]
        if len(hits) != 1:
            raise SystemExit(f"fix {f['old']!r} matches {len(hits)} times in chapter {f['chapter']}; need exactly 1")
        paras[hits[0]] = paras[hits[0]].replace(f["old"], f["new"])
    out = [(n, by[n][0], [x for x in (re.sub(r"\s+", " ", p).strip() for p in by[n][1]) if x]) for n, _, _ in chaps]
    gone = [n for n, _, paras in out if not paras]
    if gone:
        raise SystemExit(f"fixes left chapters with no text: {gone}")
    return out


def build_tei(chaps, a, revid: int, stamp: str, fixes=()) -> str:
    url = f"https://la.wikisource.org/w/index.php?title={urllib.parse.quote(a.page.replace(' ', '_'))}&oldid={revid}"
    if getattr(a, "index", ""):
        where = (f'proofreading pages {a.from_page}-{a.to_page} of the scan "{escape(a.index)}", section '
                 f'{escape(a.section)}, each at its latest revision (newest {revid}; all listed in the pages file)')
    else:
        where = f'page "{escape(a.page)}", revision {revid} of {stamp} ({escape(url)})'
    body = []
    for n, head, paras in chaps:
        body.append(f'<div type="textpart" subtype="chapter" n="{n}"><head>{escape(head)}</head>\n'
                    + "\n".join(f"<p>{escape(p)}</p>" for p in paras) + "\n</div>")
    fixnote = (" Corrections (the reason for each is in the fixes file kept beside this one): "
               + "; ".join(f"chapter {f['chapter']}, \"{escape(f['old'])}\" corrected to \"{escape(f['new'])}\""
                           for f in fixes) + ".") if fixes else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<TEI xmlns="http://www.tei-c.org/ns/1.0">
<teiHeader><fileDesc>
<titleStmt><title>{escape(a.work)}</title><author>{escape(a.author)}</author></titleStmt>
<publicationStmt><p>Built by scripts/pl_wikisource_tei.py from Latin Wikisource, {where}. The page gives its source as the University of Zurich's Corpus Corporum (mlat.uzh.ch) typing of Migne. Wikisource text: CC BY-SA 4.0; Migne's printed text is in the public domain. Chapter headings and the editor's chapter summaries are in head elements; the editor's summary of the whole work is left out.{fixnote}</p></publicationStmt>
<sourceDesc><bibl>{escape(a.author)}, {escape(a.work)}. J.-P. Migne, Patrologia Latina, vol. {a.pl} (Paris, <date>{a.year}</date>), via Corpus Corporum / Latin Wikisource</bibl></sourceDesc>
</fileDesc></teiHeader>
<text><body><div type="edition" xml:lang="lat">
{chr(10).join(body)}
</div></body></text>
</TEI>
"""


def words(text: str) -> list[str]:
    """Words for comparing two copies: lower case, no punctuation, no figures, j/i and v/u folded together,
    words the printed line broke with a hyphen rejoined. A word the OCR could not read keeps its "(??)"."""
    text = re.sub(r"(\w)[-­]\s+(?=[a-zæœ])", r"\1", text)
    text = re.sub(r"\(\d+\)", " ", text.lower()).replace("j", "i").replace("v", "u")
    text = text.replace("æ", "ae").replace("œ", "oe")
    toks = re.findall(r"[a-zα-ωἀ-ῼ]+(?:\(\?\?\)[a-z]*)*|\(\?\?\)[a-z]*", text)
    return [t for t in toks if t]


def tei_chapter_text(path: Path) -> dict[int, str]:
    """Chapter number -> text of a TEI check copy, notes and headings left out (numbered in file order,
    because OCR headings such as "CAPUΤ III." cannot be trusted)."""
    root = xml_fromstring(path.read_bytes())
    skip = {"note", "head", "bibl", "ref", "label", "milestone", "pb"}

    def text_of(el) -> str:
        parts = [el.text or ""] if el.tag.replace(TEI, "") not in skip else []
        for ch in el:
            if ch.tag.replace(TEI, "") not in skip:
                parts.append(text_of(ch))
            parts.append(ch.tail or "")
        return "".join(parts)

    divs = [d for d in root.iter(f"{TEI}div") if d.get("subtype") == "chapter" and (d.get("n") or "").isdigit()]
    return {i: text_of(d) for i, d in enumerate(divs, 1)}


def compare(chaps, check: dict[int, str], third: str = "") -> dict:
    """Disagreements between the copy-text and the check copy, chapter by chapter. A third copy (any other
    printing or typing of the work, as plain text) is used only to say which side it agrees with: a
    disagreement where the third copy sides with the check copy is the kind a person must read."""
    rows, unread, same, total = [], 0, 0, 0
    grams = set()
    if third:
        tw = words(re.sub(r"\b\d+\.", " ", third))
        grams = {tuple(tw[i:i + 3]) for i in range(len(tw) - 2)}
    for n, _, paras in chaps:
        a, b = words(" ".join(paras)), words(check.get(n, ""))
        total += len(a)
        sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op == "equal":
                same += i2 - i1
                continue
            ours, theirs = " ".join(a[i1:i2]), " ".join(b[j1:j2])
            if "(??)" in theirs:
                unread += 1
                continue
            row = {"chapter": n, "copy_text": ours, "check_copy": theirs,
                   "context": " ".join(a[max(0, i1 - 4):i2 + 4])}
            if grams:
                mine = tuple(a[max(0, i1 - 1):i2 + 1])
                other = tuple(b[max(0, j1 - 1):j2 + 1])
                hit = lambda g: len(g) >= 3 and all(tuple(g[k:k + 3]) in grams for k in range(len(g) - 2))
                row["third_copy"] = ("agrees with copy-text" if hit(mine) else
                                     "agrees with check copy" if hit(other) else "agrees with neither")
            rows.append(row)
    out = {"copy_text_words": total, "words_the_same": same, "places_check_copy_unread": unread,
           "places_that_differ": len(rows), "differences": rows}
    if grams:
        for k in ("agrees with copy-text", "agrees with check copy", "agrees with neither"):
            out["third_copy " + k] = sum(r["third_copy"] == k for r in rows)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--page", default="", help="Latin Wikisource page title (a work typed on one page)")
    ap.add_argument("--index", default="", help='instead of --page: a scan index, e.g. "Patrologia Latina 001.djvu"')
    ap.add_argument("--from-page", type=int, default=0, help="first proofreading page of the work in --index")
    ap.add_argument("--to-page", type=int, default=0, help="last proofreading page of the work in --index")
    ap.add_argument("--section", default="s1", help="section name the work carries on its first and last page")
    ap.add_argument("--pages-file", default="", help="read the --index pages from this saved JSON, not the network")
    ap.add_argument("--wiki-file", default="", help="read the page from this saved file instead of the network")
    ap.add_argument("--revid", type=int, default=0, help="revision id of --wiki-file")
    ap.add_argument("--author", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--pl", required=True, help="Patrologia Latina volume number")
    ap.add_argument("--year", type=int, required=True, help="year Migne printed the volume")
    ap.add_argument("--out", required=True, help="folder to write into")
    ap.add_argument("--name", default="", help="file stem (default: last part of --out)")
    ap.add_argument("--check-tei", default="", help="second copy (TEI with numbered chapter divs) to compare")
    ap.add_argument("--fixes", default="", help='JSON file {"why": ..., "fixes": [{"chapter", "old", "new"}]} of '
                    "typing slips to correct; each must match exactly once in its chapter")
    ap.add_argument("--third-text", default="", help="a third copy as plain text, used only as a tie-break "
                    "in the report; it is not copied into the book")
    a = ap.parse_args()
    if bool(a.page) == bool(a.index):
        raise SystemExit("give --page (one page) or --index with --from-page and --to-page (a run of scan pages)")
    fixdoc = json.loads(Path(a.fixes).read_text(encoding="utf-8")) if a.fixes else {"fixes": []}
    if a.index:
        if a.pages_file:
            pages = {int(k): v for k, v in json.loads(Path(a.pages_file).read_text(encoding="utf-8")).items()}
        else:
            pages = fetch_pages(a.index, a.from_page, a.to_page)
        pages = {n: {"revid": v["revid"], "text": v["text"]} for n, v in sorted(pages.items())}
        if sorted(pages) != list(range(a.from_page, a.to_page + 1)):
            raise SystemExit(f"pages file does not hold exactly pages {a.from_page}-{a.to_page}")
        wikitext = json.dumps(pages, ensure_ascii=False, indent=0)
        revid, stamp = max(v["revid"] for v in pages.values()), "page run"
        chaps = page_chapters(join_pages(pages, a.section), fixdoc.get("chapter_starts"))
        a.page = f"Pagina:{a.index}/{a.from_page}"
    elif a.wiki_file:
        wikitext, revid, stamp = Path(a.wiki_file).read_text(encoding="utf-8"), a.revid, "saved file"
        chaps = chapters(wikitext)
    else:
        wikitext, revid, stamp = fetch_page(a.page)
        chaps = chapters(wikitext)
    chaps = apply_fixes(chaps, fixdoc["fixes"])
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    name = a.name or out.name
    tei = build_tei(chaps, a, revid, stamp, fixdoc["fixes"])
    xml_fromstring(tei.encode("utf-8"))  # must parse
    (out / (f"{name}.pages.json" if a.index else f"{name}.wiki.txt")).write_text(wikitext, encoding="utf-8")
    (out / f"{name}.xml").write_text(tei, encoding="utf-8")
    report = {"page": a.page, "index": a.index, "pages": [a.from_page, a.to_page] if a.index else [],
              "revision": revid, "revision_time": stamp,
              "wiki_sha256": hashlib.sha256(wikitext.encode("utf-8")).hexdigest(),
              "tei_sha256": hashlib.sha256(tei.encode("utf-8")).hexdigest(),
              "corrections": fixdoc,
              "chapters": [{"n": n, "heading": h[:120], "paragraphs": len(p), "words": len(" ".join(p).split())}
                           for n, h, p in chaps]}
    if a.check_tei:
        check = tei_chapter_text(Path(a.check_tei))
        third = Path(a.third_text).read_text(encoding="utf-8") if a.third_text else ""
        if len(check) != len(chaps):
            raise SystemExit(f"check copy has {len(check)} chapters, copy-text {len(chaps)}")
        report["check_copy"] = {"file": Path(a.check_tei).name,
                                "sha256": hashlib.sha256(Path(a.check_tei).read_bytes()).hexdigest(),
                                **compare(chaps, check, third)}
    (out / f"{name}.report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(c["words"] for c in report["chapters"])
    print(f"{a.page} (revision {revid}): {len(chaps)} chapters, {total} words -> {out}/{name}.xml")
    if a.check_tei:
        c = report["check_copy"]
        print(f"check copy {c['file']}: {c['words_the_same']} of {c['copy_text_words']} words the same; "
              f"{c['places_check_copy_unread']} places the check copy could not read; "
              f"{c['places_that_differ']} places that differ (listed in the report)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
