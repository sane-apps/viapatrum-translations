#!/usr/bin/env python3
"""Offline integrity checks for the PR #40 revision; not a semantic judge.

Run from any directory. Requires the repository's raw TEI and data/en_kjv.json.
No API calls, model calls, publication, or refreshed legacy review stamps.
"""
from pathlib import Path
import ast
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
BOOK = ROOT / "books/origen-philocalia"
NS = {"t": "http://www.tei-c.org/ns/1.0"}
REF = re.compile(r"(?:cf\. )?([1-3]? ?[A-Za-z ]+) (\d+):(\d+)(?:[–-](\d+))?")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def paragraph_text(paragraph):
    # Preserve the text after every apparatus note: dropping tails loses Greek.
    for parent in paragraph.iter():
        for child in list(parent):
            if child.tag == f"{{{NS['t']}}}note":
                siblings = list(parent)
                index = siblings.index(child)
                if index:
                    previous = siblings[index - 1]
                    previous.tail = (previous.tail or "") + (child.tail or "")
                else:
                    parent.text = (parent.text or "") + (child.tail or "")
                parent.remove(child)
    for deletion in paragraph.findall(".//t:del", NS):
        deletion.text = "[" + (deletion.text or "") + "]"
    return re.sub(r"^\d+\.\s*", "", " ".join("".join(paragraph.itertext()).split()))


def main():
    manifest = read(BOOK / "reviews/philoc_02_07_source_edits.json")
    binding = read(BOOK / "reviews/philoc_02_07_revision_binding.json")
    raw = ROOT / manifest["raw_source"]
    require(hashlib.sha256(raw.read_bytes()).hexdigest() == manifest["raw_source_sha256"],
            "Raw Robinson TEI changed; recheck the printed edition")
    for relative, expected in binding["files"].items():
        require(hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == expected,
                f"Review binding is stale: {relative}; perform a fresh review")
    source = {r["section"]: r for r in read(BOOK / "translations/philoc_02_07_source.json")}
    english = {r["section"]: r for r in read(BOOK / "translations/philoc_02_07_english.json")}
    require(len(source) == len(english) == 6 and set(source) == set(english) == set(range(2, 8)),
            "Unexpected chapter coverage")
    for kind, rows in [("source", source), ("english", english)]:
        require(digest(rows[3]) == binding["unchanged_chapter_3"][kind], f"Chapter 3 {kind} changed")
    tree = ET.parse(raw)
    # Read only the literal mapping; importing ref_gate would invoke its runtime.
    syntax = ast.parse((ROOT / "scripts/ref_gate.py").read_text())
    names = next(ast.literal_eval(n.value) for n in syntax.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == "NAMES" for t in n.targets))
    kjv = read(ROOT / "data/en_kjv.json")
    require(len(names) == len(kjv) == 66, "Unexpected Bible dataset structure")
    bible = dict(zip(names, kjv))
    total = references = 0
    for chapter in manifest["chapters"]:
        node = tree.find(f'.//t:div[@subtype="chapter"][@n="{chapter}"]', NS)
        require(node is not None, f"Missing raw chapter {chapter}")
        numbered = node.findall("./t:div", NS)
        expected = manifest["paragraph_counts"][str(chapter)]
        require(len(numbered) == expected, f"Raw paragraph count changed: {chapter}")
        greek = []
        for number, section in enumerate(numbered, 1):
            locus = f"{chapter}.{number}"
            require(section.get("n") == str(number), f"Unexpected locus {locus}")
            paragraphs = section.findall("./t:p", NS)
            require(paragraphs, f"Missing numbered paragraph {locus}")
            text = paragraph_text(paragraphs[0])
            for correction in manifest["corrections"]:
                if correction["locus"] == locus:
                    require(text.count(correction["tei"]) == 1, f"Correction no longer unique: {locus}")
                    text = text.replace(correction["tei"], correction["print"])
            extras = [paragraph_text(p) for p in paragraphs[1:]]
            require(extras == manifest["omitted_compiler_paragraphs"].get(locus, []),
                    f"Unaccounted additional paragraph: {locus}")
            greek.append(text)
        s, e = source[chapter], english[chapter]
        j = read(BOOK / f"reviews/justifications/philoc_{chapter:02}.json")
        require(s["greek"] == greek, f"Incomplete or changed Greek: {chapter}")
        require(j["source_text"] == "\n".join(greek), f"Stale justification source: {chapter}")
        require(len(e["english"]) == expected, f"English paragraph coverage: {chapter}")
        require(j["pass_b_english"] == " ".join(e["english"]), f"Stale Pass B: {chapter}")
        gloss = j["pass_a_gloss"].split("\n\n")
        require(len(gloss) == expected and all(p.startswith(f"{i}. ") for i, p in enumerate(gloss, 1)),
                f"Pass A paragraph coverage: {chapter}")
        for lemma in j["lemmas"]:
            require(all(lemma.get(k) for k in ("form", "lemma", "gloss")) and
                    lemma["form"] in j["source_text"], f"Absent or incomplete lemma: {chapter}")
        for choice in j["choices"]:
            require(choice["phrase"] in j["source_text"], f"Misplaced choice: {chapter}")
        refs = []
        for parenthetical in re.findall(r"\(([^()]+)\)", j["pass_b_english"]):
            for reference in parenthetical.split("; "):
                match = REF.fullmatch(reference)
                if not match:
                    continue
                book, ch, first, last = match.groups()
                ch, first, last = int(ch), int(first), int(last or first)
                chapters = bible[book]["chapters"]
                require(1 <= ch <= len(chapters) and 1 <= first <= last <= len(chapters[ch - 1]),
                        f"Invalid verse bounds: {reference}")
                canonical = reference.removeprefix("cf. ").replace("–", "-")
                if canonical not in refs:
                    refs.append(canonical)
        require(refs == [x["reference"] for x in e["added_allusions"]], f"Allusion metadata mismatch: {chapter}")
        require(refs == [x["ref"] for x in j["bible_links"]], f"Justification citations mismatch: {chapter}")
        total += expected
        references += len(refs)
    sys.path.insert(0, str(ROOT))
    from pipeline.verify_translation_qa import make_audit_packet
    packet = make_audit_packet(
        BOOK / "translations/philoc_02_07_english.json",
        BOOK / "translations/philoc_02_07_source.json",
        raw_sources=[raw], expected_sections=manifest["chapters"],
        selected_sections=manifest["chapters"], sample_size=5,
        identity={"author": "Origen", "work": "Philocalia",
                  "edition": "J. Armitage Robinson, Cambridge 1893, pp. 36–51",
                  "locus_scheme": "chapter.paragraph; chapters 2 and 4–7 only",
                  "source_url": "https://archive.org/details/philocalia00origuoft"})
    require(not packet["structural_errors"], f"Shared audit errors: {packet['structural_errors']}")
    require(packet["unreviewed_extra"] == ["3"], "Unexpected unreviewed scope")
    print(f"PASS: {total} complete Greek/A/B paragraphs; {references} chapter-level references; "
          "source/receipt bindings, local lemmas, and unchanged chapter 3 verified.")
    print(f"Shared audit packet: {packet['packet_id']}; five chapters selected, chapter 3 excluded.")
    print("This checks integrity and reference bounds; the accompanying review records semantic judgments.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        sys.exit(1)
