#!/usr/bin/env python3
"""Regression tests for topic_bulk.py free-route defaults and vendor-gate wiring.
No network, no spend."""
from __future__ import annotations

import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "scripts"))

import plan_calls  # noqa: E402
import work_pipeline  # noqa: E402


class TopicBulkFreeRouteTest(unittest.TestCase):
    def setUp(self):
        self._env_backup = {
            k: os.environ.pop(k, None)
            for k in (
                "TOPIC_BULK_DRAFTER",
                "TOPIC_BULK_WRITER",
                "TOPIC_BULK_WRITERS",
                "TOPIC_BULK_CHECK_A",
                "TOPIC_BULK_CHECK_B",
            )
        }
        import topic_bulk
        self.tb = importlib.reload(topic_bulk)

    def tearDown(self):
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_defaults_use_free_routes_with_no_workers_ai_or_grok(self):
        models = [self.tb.DRAFTER, self.tb.WRITER, *self.tb.WRITERS, self.tb.CHECK_A, self.tb.CHECK_B]
        for m in models:
            self.assertFalse(m.startswith("@cf/"), f"Workers AI model still wired: {m}")
            self.assertNotIn("grok", m.lower(), f"Grok banned in topic_bulk: {m}")
            self.assertTrue(plan_calls.is_plan_model(m), f"Not a free plan/local model: {m}")

    def test_checker_families_differ_from_drafters_and_each_other(self):
        drafter_fams = {work_pipeline._drafter_family(m) for m in (self.tb.DRAFTER, self.tb.WRITER, *self.tb.WRITERS)}
        fam_a = work_pipeline._drafter_family(self.tb.CHECK_A)
        fam_b = work_pipeline._drafter_family(self.tb.CHECK_B)
        self.assertNotEqual(fam_a, fam_b)
        self.assertNotIn(fam_a, drafter_fams)
        self.assertNotIn(fam_b, drafter_fams)

    def test_setup_vendor_access_skips_receipts_and_secrets_for_free_defaults(self):
        with mock.patch.object(self.tb, "require_llm_receipt") as req, \
             mock.patch.object(self.tb, "secret") as sec:
            self.tb.setup_vendor_access()
        req.assert_not_called()
        sec.assert_not_called()
        self.assertEqual(self.tb.CF, "")
        self.assertEqual(self.tb.NV, "")

    def test_setup_vendor_access_enforces_receipt_on_vendor_override(self):
        self.tb.CHECK_B = "@cf/qwen/qwen3.8-27b"
        with mock.patch.object(self.tb, "require_llm_receipt") as req, \
             mock.patch.object(self.tb, "secret", return_value="tok") as sec:
            self.tb.setup_vendor_access()
        req.assert_called_once()
        self.assertEqual(req.call_args.args[0], ["@cf/qwen/qwen3.8-27b"])
        sec.assert_called_once_with("CLOUDFLARE_API_TOKEN", "CF_TOKEN")
        self.assertEqual(self.tb.CF, "tok")
        self.assertEqual(self.tb.NV, "")

    def test_process_end_to_end_offline(self):
        calls = []
        pass_a = json.dumps({
            "thought_title": "God grants grace to those who repent",
            "pass_a_gloss": "Therefore let us turn back to God, because He receives every person who repents.",
            "lemmas": [{"form": "ἐπιστρέψωμεν", "lemma": "ἐπιστρέφω", "gloss": "turn back"}],
            "choices": [{"term": "ἐπιστρέψωμεν", "english": "turn back", "why": "hortatory subjunctive", "rejected": ["return"]}],
            "bible_refs": [],
            "notes": [],
        })
        pass_b = json.dumps({
            "pass_b_english": ["Let us return to God, for He welcomes everyone who turns away from sin."]
        })
        ok_review = json.dumps({
            "verdict": "pass",
            "covered_source_paragraphs": [1],
            "checks": {
                "meaning_faithful": True,
                "voice_and_register": True,
                "no_anf_imitation": True,
                "complete_coverage": True,
            },
            "reasons": [],
        })

        def fake_vendor_call(model, messages, **kwargs):
            calls.append(model)
            sys_txt = messages[0]["content"]
            if "literal English sense gloss" in sys_txt:
                return {"content": pass_a, "ms": 1}
            if "modern literary English" in sys_txt:
                return {"content": pass_b, "ms": 1}
            return {"content": ok_review, "ms": 1}

        excerpt = {
            "id": "unit_test_excerpt",
            "author": "Justin Martyr",
            "work": "First Apology",
            "locus": "1",
            "english": ["Let us turn back to God."],
        }
        fake_loc = {"path": "greek/justin_1apology.xml", "lang": "grc", "book": None, "chapter": "1",
                    "text": "Διὸ ἐπιστρέψωμεν πρὸς τὸν Θεόν, ὅτι δέχεται πάντα τὸν μετανοοῦντα."}

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(self.tb, "JUST", Path(td)), \
                 mock.patch.object(self.tb, "locate", return_value=(fake_loc, None)), \
                 mock.patch.object(self.tb, "vendor_call", side_effect=fake_vendor_call), \
                 mock.patch.object(self.tb, "gate", return_value=(True, "ok=1 fail=0")), \
                 mock.patch.object(self.tb, "validate_semantic_review", return_value=[]):
                res = self.tb.process(excerpt, rounds=1)
                saved = json.loads((Path(td) / "unit_test_excerpt.json").read_text())

        self.assertEqual(res, "verified (attempt 1)")
        self.assertEqual(saved["confidence"], "source_verified")
        self.assertEqual(saved["reviewer"], "ai-crosscheck:claude-sonnet-5-5+codex")
        self.assertEqual(calls, [self.tb.DRAFTER, self.tb.WRITER, self.tb.CHECK_A, self.tb.CHECK_B])

    def test_locate_accepts_greek_units_and_strips_embedded_german_paragraph(self):
        # Real Methodius Part 3: 88k Greek chars + 2 stray OCR tokens ('Und', 'ü')
        loc_m, why_m = self.tb.locate({"id": "dionysius_methodius__fragments_part_3_scripture-in"})
        self.assertIsNone(why_m)
        self.assertIsNotNone(loc_m)
        self.assertEqual(loc_m["lang"], "grc")
        self.assertIn("δεσμὸν καὶ πέδας", loc_m["text"])

        # Real Hippolytus On Daniel: 47k Greek chars + 1 embedded German Bonwetsch I.1 paragraph
        loc_h, why_h = self.tb.locate({"id": "cyprian_of_carthage_epistles_on_daniel_hermeneutics"})
        self.assertIsNone(why_h)
        self.assertIsNotNone(loc_h)
        self.assertEqual(loc_h["lang"], "grc")
        self.assertNotIn("Die wahren Zeiten", loc_h["text"])
        self.assertIn("Λέαιναν εἰπὼν", loc_h["text"])

        # Real Arabic unit still requires specialist pass
        loc_a, why_a = self.tb.locate({"id": "cyprian_of_carthage_epistles_doubtful_fragments_lxx-and-form"})
        self.assertIsNone(loc_a)
        self.assertIn("language ara", why_a)

        # Pure modern German unit is still rejected
        self.assertTrue(self.tb._is_german_text(
            "Die wahren Zeiten der geschehenen Gefangenschaft der Söhne Israels und das ist nicht ein Buch."
        ))

    def test_write_pass_b_includes_rejected_choices(self):
        seen_prompts = []

        def fake_call(model, messages, **kwargs):
            seen_prompts.append(messages[1]["content"])
            return {"content": json.dumps({"pass_b_english": ["That good soldier waits for what is to be enjoyed."]}), "ms": 1}

        obj = {
            "pass_a_gloss": "That good soldier, always wait for the things to be enjoyed.",
            "bible_refs": [],
            "choices": [
                {"term": "Ille bonus miles", "english": "That good soldier", "rejected": ["As that good soldier"]},
            ],
        }
        with mock.patch.object(self.tb, "vendor_call", side_effect=fake_call):
            out = self.tb.write_pass_b({"author": "Commodian"}, "Ille bonus miles.", "lat", obj)
        self.assertEqual(out, ["That good soldier waits for what is to be enjoyed."])
        self.assertIn("As that good soldier", seen_prompts[0])
        self.assertIn("Disallowed renderings", seen_prompts[0])

    def test_pass_b_prompt_preserves_lacuna_markers_and_scales_max_tokens(self):
        seen = []

        def fake_call(model, messages, **kwargs):
            seen.append((messages[0]["content"], kwargs.get("max_tokens")))
            if "literal English sense gloss" in messages[0]["content"]:
                return {"content": json.dumps({
                    "thought_title": "Test",
                    "pass_a_gloss": "The Lord [missing verb] him.",
                    "lemmas": [],
                    "choices": [],
                    "bible_refs": [],
                    "notes": [],
                }), "ms": 1}
            return {"content": json.dumps({"pass_b_english": ["The Lord [missing verb] him."]}), "ms": 1}

        long_latin = "Quare oportet " * 850  # ~11,900 chars (like Lactantius 1.21)
        with mock.patch.object(self.tb, "vendor_call", side_effect=fake_call):
            self.tb.draft({"author": "Lactantius", "work": "Divine Institutes", "locus": "1.21"}, long_latin, "lat")
        self.assertEqual(len(seen), 2)
        self.assertGreater(seen[0][1], 4096)
        self.assertGreater(seen[1][1], 2500)
        self.assertIn("lacuna", seen[1][0].lower())

    def test_adjacent_chapter_fallback_handles_lactantius_2_8_offset(self):
        # ANF Lactantius 2.8 corresponds to CSEL 2.7; align fails on 2.8, succeeds on 2.7 via force_model.
        align_calls = []

        def fake_align(loc, anf, force_model=False):
            align_calls.append((loc["chapter"], force_model))
            if loc["chapter"] == "8":
                return None, 'alignment failed: {"first": 0, "last": 0}'
            if loc["chapter"] == "7" and force_model:
                return loc["text"][:300], "sentences 1-2 of 40"
            return None, "alignment failed"

        excerpt = {
            "id": "lactantius_divine_institutes_2_8_apologetic-met",
            "author": "Lactantius",
            "work": "Divine Institutes",
            "locus": "2.8",
            "source": "https://www.newadvent.org/fathers/07012.htm",
            "english": ["It is therefore right, especially in a matter on which the whole plan of life turns."],
        }
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(self.tb, "JUST", Path(td)), \
                 mock.patch.object(self.tb, "align", side_effect=fake_align), \
                 mock.patch.object(self.tb, "draft", side_effect=RuntimeError("stop-after-align")):
                res = self.tb.process(excerpt, rounds=0)
        self.assertEqual(res, "failed after repairs")
        self.assertEqual(align_calls, [("8", False), ("7", True)])


if __name__ == "__main__":
    unittest.main()
