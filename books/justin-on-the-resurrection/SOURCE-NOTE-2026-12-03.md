# SOURCE NOTE — justin-on-the-resurrection — 2026-12-03

Landed by: Claude, on the owner's word of 2 Dec 2026 ("If we have missing books in the library that we have quoted for add them obviously"). The library quotes On the Resurrection under Justin's name in eight topic passages but had no book for it.

Work: On the Resurrection (De resurrectione), handed down under the name of Justin Martyr (died about AD 165). Language: Greek. 10 chapters, 3,393 words. The work as a whole is lost. What survives is a run of long extracts kept in the Sacra Parallela, a collection of excerpts attributed to John of Damascus. The manuscripts head them "of the holy Justin, philosopher and martyr, from On the Resurrection". The editor of the copy-text prints them under "Justin: quotations that cannot be traced, and doubtful ones", so the library should not state as settled that Justin wrote it.

Copy-text: Karl Holl, Fragmente vornicänischer Kirchenväter aus den Sacra Parallela (Texte und Untersuchungen zur Geschichte der altchristlichen Literatur 20.2 = Neue Folge 5.2), Leipzig: J. C. Hinrichs, 1899, fragments 107, 108 and 109, pp. 36-49. Public domain. Pages read: every one of pp. 36-49, in two Internet Archive scans of that print: item texteunduntersuc20akad, leaves 286-299, and item bub_gb_FAlZAAAAYAAJ, leaves 76-89. The 28 page images are listed with web address and sha256 in sources/justin-de-resurrectione.holl.page-images.json.

Why this route: no typed Greek text of this work is openly available (the same search as for Hippolytus, On Christ and Antichrist, 3 Dec 2026). The Greek was made here from the page images, by the method used for that book (scripts/scan_vote_tei.py; tests in scripts/test_scan_vote_tei.py).

How the text was made: each page image was read by machine (tesseract 5.5.4, ancient Greek model, layout mode 4), once per scan, and the two readings were lined up word by word. On these pages the Greek stands in stretches, with the editor's German remarks between them; the tool keeps the Greek stretches and cuts the work out by its first and last words. Of the 3,393 words in the text:

- 2,898 were read alike in both scans and are known to the library's Greek word list.
- 335 were settled by that word list where the scans differed or the typeface misleads (this print's kappa and chi look alike).
- 115 were checked in close-up crops of the page images: 87 changed or supplied, 28 confirmed as the tool had chosen.
- 6 were corrected by a stated rule (a raised stop read as an elision mark).
- 39 were read alike in both scans but are not in the word list (rare words); each was looked at in a crop and kept.

A further 26 marks that were not words were removed after a look at the page; most were manuscript folio marks printed inside the line ("C 72v", "R 85r"). Two words the machine had lost beside such marks were supplied from the page ("ὁλόκληρον" in chapter 4, "ἢ" in chapter 6). All 147 changes and confirmations are in sources/justin-de-resurrectione.holl.fixes.json, each with the word the machine had.

After the first build the whole Greek text was read through once (the built text, not side by side with the print). That found misreadings both scans shared, which the first pass could not see: kappa read as chi ("οὐχ" for "οὐκ" ten times, "εἰχότως", "σαρχὸς", "οὐχέτε"), "ὃ" for "ὁ" four times, "ἣν" for "ἦν" twice, and folio marks read as short words. Each was then checked in a crop and corrected.

Second pass (3 Dec 2026, before any translation began), the same two checks as for Hippolytus:

- An independent read-through of all ten chapters by a second AI reader (a separate Claude run that saw only the text), which listed 29 suspect places. Each was looked up in the page image. Seven were misreadings and are corrected: "ὅτι" for "ὅτε" (chapter 1), "οὔ" for "οὐ" three times (chapters 2 and 8), "οἳ" for "οἱ" twice (chapters 2 and 5), and "ἀνακαινοποιῆσαι" for "ποιῆσαι" (chapter 6: the first half of the word, at a line end, had been lost). In chapter 4 a dash the machine had read as a full stop is put right ("ἀναστήσεται— τετυφλωμένοι ὡς ἀληθῶς"). The other 21 stand in the print as the text has them and were left alone.
- A word-by-word comparison with one library's own machine text (the opening words of the work could not be found in the other library's machine text, so it was not used), to find words both readings had dropped. It found none.

Chapters: Holl prints no chapter numbers. Chapters 2 to 8 begin where J. C. Th. Otto's edition begins them (S. Justini philosophi et martyris opera, vol. 2, Jena 1843; archive.org item bib_fict_4102644_2), found in Holl's text by their opening words. Chapters 9 and 10 are Holl's fragments 108 and 109, which he heads "de resurr. c. 9" and "c. 10". Otto's edition was used for the chapter starts only; no word of the text was taken from it.

Who checked: the crops were read by Claude, an AI model; the second read-through was done by a second run of the same model. No person has proofread the text against the print.

Known limits:
- A slip that both scans share can remain, most likely a breathing or an accent.
- Where a word is broken over a line end, both halves were looked at only for the words listed in the fixes file.
- Sentence punctuation is kept only where both scans read the same mark, so some stops are missing and a speck may stand as a stop.
- Holl's own readings are kept as printed where they differ from Otto's text: "ἑορτὴν ἐξαίρετον καὶ ἀληθῆ πίστιν" (chapter 5; Otto has "ὀρθὴν"), "κασσιτήρου" (chapter 6; Otto "κασσιτέρου"), "ναί, φησίν" (chapters 4 and 8; Otto "φασιν"), "πρινὴ" (chapter 1), "ταυτόματόν" (chapter 6), "ἡ μὲν ψυχή ἐστιν ἄφθαρτον" (chapter 8). A translator should weigh these against Otto.
- Further readings kept as Holl prints them, which the second reader queried on grounds of grammar or sense: "εἰ γὰρ οὗ φησιν ὁ λόγος" (chapter 7; Otto's text has a question here), "πρὸς δὲ τὸ ἀδύνατον" (chapter 2), "κατ᾽ ἀνάγκης" and "μόνον οὐκ εἰργάσατο" (chapter 3), "ἐπαγγελίαν ἔχειν" (chapter 5), "ζεῦγος", "σωθήσεται" and "περιορῶν" (chapter 8), "εἰ εἰς μηδὲν", "ἀναστάντα" and "τῆς ψυχῆς τὴν ἐπαγγελίαν" (chapter 9), "εἰ μιμοίμεθα" (chapter 10).
- Between Holl's fragments the excerpt collection has its own heading "καὶ μετ᾽ ὀλίγα" ("and a little further on"), which shows that the extracts skip some of the lost work. The heading is not part of the text here.

Left out of the Greek the translators see: Holl's German headings and remarks, his notes at the foot of each page, the margin line numbers, the manuscript folio marks, and quotation marks. Holl's fragments 110 to 123 (short sayings under Justin's name, most from other works) are not part of this book.

Not used: Migne, Patrologia Graeca vol. 6 (scans only); Otto's text as wording; the Ante-Nicene Fathers English (an English translation is not a source lock).

Rebuild: the command and working files are in outputs/greek-ocr-justin-20261203/ (run.sh; not kept in git). The result is the same on every run.

| File | Bytes | sha256 |
|---|---|---|
| justin-de-resurrectione.grc.xml | 43663 | 78c157fbacaf3d160c4178cf6f2390861b2ebed8a26f8692be62c01014ce9211 |
| justin-de-resurrectione.holl.fixes.json | 15700 | 3a1edab895ad14ad7eb7c66f9f231da219e52c7d8bf34778848ad54515f01bea |
| justin-de-resurrectione.holl.page-images.json | 8129 | 5acf65717442040f5f851a20f2ad6014fa731f3191c4eb8c83e1228ad5c9e874 |
| justin-de-resurrectione.holl.report.json | 5046 | ef4c87203ddb4f0aba8c45f61a14ea88a0aaab2d36df237a4c69875d68c5b4f8 |
| justin-de-resurrectione.holl.words.json | 667785 | c9c51c0a9abb8b6a7f4b15ecaed71378c69088b01ebb467b43ae8744db41f6dd |
