#!/usr/bin/env python3
"""Tests for pl_wikisource_tei.py (no network). Run: python3 scripts/test_pl_wikisource_tei.py"""
import argparse
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pl_wikisource_tei as m  # noqa: E402

PAGE = """{{titulus2
|Scriptor= Novatianus
}}
ARGUMENTUM.
Dividitur tractatus in duo capita.

CAPUT PRIMUM. Summarium editoris primi capitis.
Regula exigit veritatis ut primo omnium credamus in Deum Patrem, et verbum caro facttum est.

CAPUT II, al. XV. Summarium secundi.
Super quae omnia ipse continens cuncta, nihil extra se vacuum deserens.
Altera paragraphus capitis secundi.
"""
ARGS = argparse.Namespace(page="De trinitate (Migne)", author="Novatianus", work="De Trinitate", pl="3", year=1844)


class Chapters(unittest.TestCase):
    def test_headings_split_the_page_and_the_front_matter_is_left_out(self):
        c = m.chapters(PAGE)
        self.assertEqual([n for n, _, _ in c], [1, 2])
        self.assertEqual(len(c[1][2]), 2)
        self.assertNotIn("Dividitur", " ".join(p for _, _, ps in c for p in ps))
        self.assertTrue(c[0][1].startswith("CAPUT PRIMUM"))

    def test_a_missing_chapter_is_refused(self):
        with self.assertRaises(SystemExit):
            m.chapters(PAGE.replace("CAPUT II,", "CAPUT III,"))

    def test_wiki_markup_left_in_the_text_is_refused(self):
        with self.assertRaises(SystemExit):
            m.chapters(PAGE.replace("Super quae", "{{Pl|0257A}} Super quae"))

    def test_a_heading_with_no_text_is_refused(self):
        with self.assertRaises(SystemExit):
            m.chapters(PAGE + "\nCAPUT III. Summarium sine textu.\n")


class Fixes(unittest.TestCase):
    def test_a_fix_changes_one_place_and_is_named_in_the_file(self):
        fixes = [{"chapter": 1, "old": "caro facttum est", "new": "caro factum est"}]
        c = m.apply_fixes(m.chapters(PAGE), fixes)
        self.assertIn("caro factum est", c[0][2][0])
        tei = m.build_tei(c, ARGS, 170824, "2026", fixes)
        self.assertIn('chapter 1, "caro facttum est" corrected to "caro factum est"', tei)
        self.assertIn("<date>1844</date>", tei)
        m.xml_fromstring(tei.encode("utf-8"))

    def test_a_fix_that_matches_nowhere_or_twice_is_refused(self):
        for old in ("no such words", "e"):
            with self.assertRaises(SystemExit):
                m.apply_fixes(m.chapters(PAGE), [{"chapter": 1, "old": old, "new": "x"}])


class Compare(unittest.TestCase):
    def check(self, second: str, third: str = ""):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "check.xml"
            f.write_text('<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div type="edition">'
                         '<div type="textpart" subtype="chapter" n="argumentum"><p>Dividitur.</p></div>'
                         f'<div type="textpart" subtype="chapter" n="1"><head>CAPUT PRIMUM</head><p>{second}</p></div>'
                         '<div type="textpart" subtype="chapter" n="2"><p>Super quae omnia ipse continens cuncta, '
                         'nihil extra se vacuum deserens. Altera paragraphus capitis secundi.</p></div>'
                         '</div></body></text></TEI>', encoding="utf-8")
            return m.compare(m.chapters(PAGE), m.tei_chapter_text(f), third)

    def test_line_break_hyphens_notes_and_j_or_v_spelling_are_not_differences(self):
        r = self.check("Regula exigit ueri- tatis ut primo omnium (17) credamus in Deum Patrem, "
                       '<note xmlns="http://www.tei-c.org/ns/1.0">(17) Nota editoris.</note>et uerbum caro facttum est.')
        self.assertEqual(r["places_that_differ"], 0)
        self.assertEqual(r["words_the_same"], r["copy_text_words"])

    def test_an_unread_word_is_counted_apart_and_a_real_difference_is_listed(self):
        r = self.check("Regula exigit veritatis ut primo om(??)um credamus in Deum Patrem, et verbum caro factum est.",
                       "et uerbum caro factum est et habitauit")
        self.assertEqual(r["places_check_copy_unread"], 1)
        self.assertEqual([(x["copy_text"], x["check_copy"]) for x in r["differences"]], [("facttum", "factum")])
        self.assertEqual(r["differences"][0]["third_copy"], "agrees with check copy")


PAGES = {
    10: {"revid": 5, "text": '<noinclude><pagequality level="1" user="x" />{{Rh|1|T|2}}</noinclude>front matter of another work'
                             '<section begin="s1"/>{{Pl|0257A|l}}{{ct|t=1|v=0|{{sc|totius operis argumentum.}}}}\n'
                             '<span class="MiAr" style="font-style:italic;">Summarium totius operis.</span>\n\n'
                             '<span id="I"/>{{Ct|t=1|v=0|CAPUT PRIMUM.}}\n{{Sc|Argumentum.}} — <span class="MiAr">Summarium primi.</span>'
                             '\n\nSi non licet vobis<ref name="a">Nota editoris.</ref>, Romani imperii {{Pt|anti-}}'
                             '<noinclude><references/></noinclude>'},
    11: {"revid": 9, "text": '<noinclude>{{Rh|3|T|4}}</noinclude>{{Pl|0259A|l}} {{Pt|stites|antistites}}, palam dispicere.\n'
                             "{{Ct|t=1|v=0|CAP. {{§|II}}.}}\n<span class=\"MiAr\">Summarium secundi sine fine. Si certum est "
                             "denique nos nocentissimos esse, cur ''aliter'' tractamur?\n\n"
                             '{{Ct|t=1|v=0|CAPUT {{§|III}}.}}\n<span class="MiAr">Summarium tertii.</span>\n\n'
                             '3. Quid? quod ita plerique<noinclude><references/></noinclude>'},
    12: {"revid": 7, "text": '<noinclude>{{Rh|5|T|6}}</noinclude><section begin="s1"/>{{Pl|0261A|l}} clausis oculis.'
                             '<section end="s1"/>\n{{Rule}}\n<section begin="c2"/>{{ct|ALIUD OPUS.}}'
                             '<noinclude><references/></noinclude>'},
}


class Pages(unittest.TestCase):
    def test_a_run_of_scan_pages_becomes_chapters_of_plain_latin(self):
        c = m.page_chapters(m.join_pages(PAGES, "s1"), {"2": "Si certum est"})
        self.assertEqual([n for n, _, _ in c], [1, 2, 3])
        # the footnote and column mark go; the word broken across the page is whole
        self.assertEqual(c[0][2], ["Si non licet vobis, Romani imperii antistites, palam dispicere."])
        # chapter 2 runs its summary into the text on the page: the named first words mark the start
        self.assertEqual(c[1][2], ["Si certum est denique nos nocentissimos esse, cur aliter tractamur?"])
        self.assertIn("Summarium secundi sine fine.", c[1][1])
        # the paragraph number that repeats the chapter number goes; text after the section end is not ours
        self.assertEqual(c[2][2], ["Quid? quod ita plerique clausis oculis."])
        self.assertNotIn("ALIUD", " ".join(p for _, _, ps in c for p in ps))
        self.assertNotIn("front matter", m.join_pages(PAGES, "s1"))

    def test_a_chapter_whose_summary_never_ends_is_refused_until_its_first_words_are_named(self):
        with self.assertRaises(SystemExit):
            m.page_chapters(m.join_pages(PAGES, "s1"))

    def test_a_fix_may_delete_an_editors_remark_but_not_a_whole_chapter(self):
        c = m.chapters(PAGE)
        d = m.apply_fixes(c, [{"chapter": 2, "old": "Altera paragraphus capitis secundi.", "new": ""}])
        self.assertEqual(len(d[1][2]), 1)
        with self.assertRaises(SystemExit):
            m.apply_fixes(c, [{"chapter": 1, "old": c[0][2][0], "new": ""}])


if __name__ == "__main__":
    unittest.main()
