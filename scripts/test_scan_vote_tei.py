#!/usr/bin/env python3
"""Tests for scan_vote_tei.py (no network, no images). Run: python3 scripts/test_scan_vote_tei.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scan_vote_tei as m  # noqa: E402

WORDS = {"καὶ": 900, "κέρας": 40, "ἑαυτὸν": 60, "ὁ": 800, "θεὸς": 300, "λόγος": 200, "ἦλθεν": 50, "ἐκ": 400,
         "κατ": 90, "προϊδόντες": 6, "προδόντες": 9, "τέκνον": 30, "ἔτεκεν": 12, "ὄνυχες": 5, "πέρδιξ": 3,
         "γὰρ": 500, "οὗτος": 120, "ἐν": 700, "ἀρχῇ": 80, "ἦν": 600}


def lexicon() -> m.Lexicon:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "lex.json"
        p.write_text(json.dumps(WORDS, ensure_ascii=False), encoding="utf-8")
        return m.Lexicon(p)


def tok(t, line=1, leaf=1, tag="s1"):
    return {"t": t, "leaf": leaf, "line": line, "box": [0, 0, 1, 1], "lbox": [0, 0, 1, 1], "tag": tag,
            "num": m.is_numeral(t)}


class Numerals(unittest.TestCase):
    def test_roman_numbers_as_the_greek_reader_sees_them(self):
        for t in ("ΧΙΥΤΙ.", "Υ.", "ΧΙ,.", "ΧΡ.", "110.", "ΧΙ"):
            self.assertTrue(m.is_numeral(t), t)

    def test_words_and_single_letters_are_not_numbers(self):
        for t in ("Χριστῷ.", "Ἐν", "Η", "καὶ", "1", "5", "Δανιήλ."):
            self.assertFalse(m.is_numeral(t), t)

    def test_numerals_leave_the_word_list_and_mark_the_next_word(self):
        words, starts = m.split_numerals([tok("ΧΙ."), tok("καὶ"), tok("λόγος"), tok("ΧΙΙ."), tok("ὁ")])
        self.assertEqual([w["t"] for w in words], ["καὶ", "λόγος", "ὁ"])
        self.assertEqual(starts, [0, 2])


class Hyphens(unittest.TestCase):
    def test_a_word_split_over_two_lines_is_joined(self):
        out = m.join_hyphens([tok("θε-", 1), tok("ὸς", 2), tok("καὶ", 2)])
        self.assertEqual([t["t"] for t in out], ["θεὸς", "καὶ"])

    def test_a_dash_inside_a_line_is_left_alone(self):
        out = m.join_hyphens([tok("κέρας", 1), tok("-", 1), tok("ὁ", 1)])
        self.assertEqual(len(out), 3)


class Settle(unittest.TestCase):
    def setUp(self):
        self.lex = lexicon()

    def test_both_scans_alike_and_known(self):
        self.assertEqual(m.settle("λόγος", "λόγος", self.lex), ("λόγος", "same"))

    def test_chi_for_kappa_in_both_scans_is_the_typeface(self):
        self.assertEqual(m.settle("χαὶ", "χαὶ", self.lex), ("καὶ", "typeface"))
        self.assertEqual(m.settle("χέρας", "κέρας", self.lex)[0], "κέρας")

    def test_the_word_list_settles_a_misread_letter(self):
        self.assertEqual(m.settle("ϑεὸς".replace("ϑ", "θ"), "θεὸο", self.lex), ("θεὸς", "word-list"))

    def test_two_unknown_readings_stay_a_doubt(self):
        self.assertEqual(m.settle("ἀβγδ", "ἀβγε", self.lex)[1], "doubt")

    def test_alike_but_unknown_is_kept_and_named(self):
        self.assertEqual(m.settle("ἰσόψηφα", "ἰσόψηφα", self.lex), ("ἰσόψηφα", "unknown"))

    def test_an_accent_is_never_moved_and_the_diaeresis_is_kept(self):
        self.assertEqual(m.strip_accents("προϊδόντες"), "προϊδοντες")
        self.assertNotEqual(m.strip_accents("προϊδόντες"), m.strip_accents("προδόντες"))
        self.assertEqual(self.lex.accented("ονυχες"), "ὄνυχες")
        self.assertEqual(self.lex.accented("λογός"), "")       # λόγος is not offered: the accent would move

    def test_the_elision_mark_is_kept_when_one_scan_has_it(self):
        self.assertEqual(m.settle("κατ᾽", "κατ", self.lex), ("κατ᾽", "elision-mark"))

    def test_the_choice_does_not_change_from_run_to_run(self):
        """ἔτεχεν᾽ and ἔτεχεν" gave ἔτεκεν on one run and ἔτεκεν᾽ on the next (set order) until 3 Dec 2026."""
        code = ("import sys, json, tempfile; from pathlib import Path; sys.path.insert(0, %r); "
                "import scan_vote_tei as m; p = Path(tempfile.mkdtemp()) / 'l.json'; "
                "p.write_text(json.dumps(%r)); print(m.settle('ἔτεχεν᾽', 'ἔτεχεν', m.Lexicon(p))[0])"
                % (str(Path(__file__).resolve().parent), WORDS))
        seen = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True,
                               env=dict(os.environ, PYTHONHASHSEED=str(s))).stdout.strip() for s in range(1, 7)}
        self.assertEqual(len(seen), 1, seen)


class Vote(unittest.TestCase):
    def test_two_readings_are_lined_up_and_a_one_scan_word_is_not_trusted(self):
        lex = lexicon()
        t1 = [tok(x) for x in "ἐν ἀρχῇ ἦν ὁ λόγος".split()]
        t2 = [tok(x, tag="s2") for x in "ἐν ἀρχῇ ὁ λόγος".split()]
        words, m1, m2 = m.vote(t1, t2, lex)
        self.assertEqual([w["word"] for w in words], ["ἐν", "ἀρχῇ", "ἦν", "ὁ", "λόγος"])
        self.assertEqual(words[2]["kind"], "doubt")            # only scan 1 has it: a reader must look
        self.assertEqual([w["kind"] for w in words if w["word"] != "ἦν"], ["same"] * 4)
        self.assertEqual(m1[4], m2[3])                          # λόγος of both scans is the same word


class OneWorkOutOfSeveral(unittest.TestCase):
    def test_the_work_is_cut_at_its_first_and_last_words_and_chapter_starts_move_with_it(self):
        toks = [tok(x) for x in "ἐκ τέκνον ὁ λόγος ἦν ἐν ἀρχῇ καὶ θεὸς ἦν ὁ λόγος γὰρ οὗτος".split()]
        words, starts = m.cut_to(toks, [1, 5, 13], "ὁ λόγος ἦν", "ἦν ὁ λόγος")
        self.assertEqual(" ".join(w["t"] for w in words), "ὁ λόγος ἦν ἐν ἀρχῇ καὶ θεὸς ἦν ὁ λόγος")
        self.assertEqual(starts, [3])

    def test_one_misread_word_in_the_given_words_is_allowed_and_a_missing_work_stops_the_run(self):
        toks = [tok(x) for x in "ἐκ ὁ λόγοο ἦν ἐν ἀρχῇ".split()]
        self.assertEqual(len(m.cut_to(toks, [], "ὁ λόγος ἦν", "")[0]), 5)
        with self.assertRaises(SystemExit):
            m.cut_to(toks, [], "πέρδιξ ὄνυχες τέκνον", "")


class Marks(unittest.TestCase):
    def test_punctuation_is_kept_only_where_both_scans_agree(self):
        self.assertEqual(m.marks("λόγος,", "λόγος,"), ",")
        self.assertEqual(m.marks("λόγος,", "λόγος·"), "")
        self.assertEqual(m.marks("λόγος.“", "λόγος."), ".")


class Fixes(unittest.TestCase):
    def test_a_fix_names_the_word_it_replaces_and_refuses_when_the_text_moved(self):
        words = [{"word": "χες", "kind": "doubt"}, {"word": "ὁ", "kind": "same"}]
        self.assertEqual(m.apply_fixes(words, [{"at": 0, "old": "χες", "new": "χξς"}]), 1)
        self.assertEqual((words[0]["word"], words[0]["was"]), ("χξς", "χες"))
        self.assertTrue(words[0]["kind"].startswith("read:"))
        with self.assertRaises(SystemExit):
            m.apply_fixes(words, [{"at": 1, "old": "ὃ", "new": "ὁ"}])

    def test_chapters_need_the_stated_number_of_starts_and_skip_removed_words(self):
        words = [{"word": w, "r1": w, "r2": w} for w in ("ἐν", "ἀρχῇ", "", "ἦν", "ὁ", "λόγος")]
        self.assertEqual(m.chapters(words, [0, 3], 2), [(1, "ἐν ἀρχῇ"), (2, "ἦν ὁ λόγος")])
        with self.assertRaises(SystemExit):
            m.chapters(words, [0, 3], 3)


class Layout(unittest.TestCase):
    def line(self, text, top=0, left=100):
        ws, x = [], left
        for t in text.split():
            ws.append({"t": t, "l": x, "top": top, "w": 12 * len(t), "h": 30})
            x += 12 * len(t) + 14
        return {"words": ws, "top": top, "bottom": top + 30}

    def test_a_line_of_references_is_counted_as_notes(self):
        self.assertGreaterEqual(m.note_numbers(self.line("1 Tim. 6, 20. 21. -- 4 II Tim. 2, 1. 2.")), 2)
        self.assertEqual(m.note_numbers(self.line("ἄνθρωπος 1 ἐν κόσμῳ φανερωθείς")), 0)   # a lone bar read as 1

    def test_manuscript_letters_in_the_column_mark_the_editors_notes(self):
        notes = self.line("1 ἄλλο θηρίον Η, θηρίον ἄλλο ΕΝ | καὶ 8 ἐποίει ΒΗ 5, ποιεῖ Η ποιεῖ")
        text = self.line("καὶ εἶδον ἄλλο θηρίον ἀναβαῖνον ἐκ τῆς γῆς, καὶ εἶχε κέρατα δύο")
        self.assertGreaterEqual(m.note_marks(notes, 90, 1200), 4)
        self.assertLess(m.note_marks(text, 90, 1200), 2)

    def test_a_line_of_short_words_is_still_a_text_line(self):
        self.assertTrue(m.is_text_line(self.line("δύναμις, κρόκη δὲ ὡς ἡ ἁγία σὰρξ ἐνυφαινομένη ἐν τῷ πνεύματι")))
        self.assertFalse(m.is_text_line(self.line("’ ς ᾿ ἃ ’ ς ἢ")))


if __name__ == "__main__":
    unittest.main()
