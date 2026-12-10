#!/usr/bin/env python3
"""Regression: assemble_book1.py must never drop or overwrite newer meta fields."""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assemble_book1 import merge_meta  # noqa: E402

DEFAULTS = {"slug": "cyril-adoration-1", "title": "T", "blurb": "old script blurb", "topics": ["a"]}


class MergeMetaTest(unittest.TestCase):
    def test_keeps_newer_and_unknown_fields(self) -> None:
        on_disk = {
            "slug": "cyril-adoration-1",
            "title": "T",
            "blurb": "edited blurb",
            "first_english": True,
            "first_english_note": "No previous English translation.",
            "text_history": {"method": "m", "witnesses": [{"name": "PG 68"}], "joins": []},
            "some_future_key": [1, 2],
        }
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "adoration1_meta.json"
            path.write_text(json.dumps(on_disk), encoding="utf-8")
            merged = merge_meta(path, DEFAULTS)
        self.assertEqual(merged["blurb"], "edited blurb")
        for key, value in on_disk.items():
            self.assertEqual(merged[key], value, key)
        self.assertEqual(merged["topics"], ["a"])  # missing key filled from defaults

    def test_missing_file_uses_defaults(self) -> None:
        with TemporaryDirectory() as tmp:
            self.assertEqual(merge_meta(Path(tmp) / "nope.json", DEFAULTS), DEFAULTS)

    def test_real_meta_survives_rerun(self) -> None:
        real = Path(__file__).resolve().parent.parent / "translations" / "adoration1_meta.json"
        before = json.loads(real.read_text(encoding="utf-8"))
        self.assertEqual(merge_meta(real, DEFAULTS), {**DEFAULTS, **before})
        self.assertEqual(list(merge_meta(real, DEFAULTS))[: len(before)], list(before))


if __name__ == "__main__":
    unittest.main()
