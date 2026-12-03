# SOURCE NOTE — tertullian-apology — 2026-12-03

Landed by: Claude, on the owner's word of 2 Dec 2026 ("If we have missing books in the library that we have quoted for add them obviously"). The site carries 14 topic passages from Tertullian's Apology, and the library had no book for it.

Work: Tertullian, Apologeticum (about AD 197). Language: Latin. 50 chapters, 20,028 words.

Copy-text: J.-P. Migne, Patrologia Latina, vol. 1 (Paris, 1844), cols. 257-536, in the typing made for the University of Zurich's Corpus Corporum, as carried on Latin Wikisource: the 140 proofreading pages 145-284 of the scan "Patrologia Latina 001.djvu" (work page: https://la.wikisource.org/wiki/Apologeticus_(ed._Migne)). Migne's printed text is in the public domain; the Wikisource pages are CC BY-SA 4.0. Each page's revision number is in sources/tertullian-apologeticus.pl1.pages.json.

Why this edition: the only TEI of the Apology (Perseus, stoa0275.stoa009) is the Loeb text of 1931, which the intake rule refuses (printed after 1929); the CSEL volume with the Apology is 1939. See docs/latin-intake-plan.json.

What was checked (3 Dec 2026):
1. Chapters. The pages carry 50 chapter headings, I to L, with no gap. Each chapter's length is within 6 per cent of the same chapter in a second edition (Latin Wikisource "Apologeticus (Tertullianus)", edition not stated, used only for checking and not kept in the book).
2. Words. No second copy of Migne's own print could be found to compare word by word (the Open Greek and Latin collection has no volume 1; two Internet Archive scans tried were other volumes). Instead, every word never seen in the library's other Latin (172,000 word forms from 27,000 sections) and not in the second edition was listed, 147 in all, and read. The doubtful ones were then read in the scan of the 1844 print (Wikimedia Commons, pages 169, 177, 245, 248, 260, 264 and 268).
3. Result: 19 recorded corrections (sources/tertullian-apologeticus.pl1.fixes.json, each with its reason). Four are misprints in Migne's own print, seen in the scan ("fonctiones" for "factiones"). Two are typing slips confirmed by the scan. Nine are non-words corrected to the second edition's reading without a look at the scan. Two are footnote numbers left in the text, one a Latin S for a Greek sigma, and one an editor's remark removed from chapter 19.
4. Kept as printed although the second edition differs: "pateretis" (chapter 37). Migne's own note 6 gives "pateret" as a variant, so "pateretis" is his reading.

Limit: this is a screen, not a full word-by-word comparison. A typing slip that happens to be a real Latin word could remain.

Left out of the Latin the translators see: Migne's summary of the whole work, his chapter summaries (kept in the TEI as headings) and his footnotes. Kept: the words Migne prints in square brackets, including the long passage in chapter 19 from the Fulda manuscript.

A better text is possible later: the Loeb Latin of 1931 (T. R. Glover) is a more careful edition. Whether and when it may be used is a rights question for a person to decide; nothing was taken from it.

| File | Bytes | sha256 |
|---|---|---|
| tertullian-apologeticus.pl1.fixes.json | 3984 | 46a06a680630fb211ebc4510ab2b947703e83e4edfb7bd12e695317349baafff |
| tertullian-apologeticus.pl1.pages.json | 204883 | e9225e68a4508c42d92c0b520f09b4c4e482aa595f91a6eec3025920514ae0ce |
| tertullian-apologeticus.pl1.report.json | 14603 | 58d2892e3efb42424ee12aece69fba90558e537af385c712da8bbb911148ed8f |
| tertullian-apologeticus.pl1.xml | 172440 | ad14c3b134fc2ecc8e1a228f4663fe7a4c1fe84a31cea971a81436bd71e3f179 |
