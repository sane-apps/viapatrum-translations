# SOURCE NOTE — hippolytus-on-christ-and-antichrist — 2026-12-03

Landed by: Claude, on the owner's word of 2 Dec 2026 ("If we have missing books in the library that we have quoted for add them obviously"). The library quotes Hippolytus's On Christ and Antichrist in seven topic passages but had no book for it.

Work: Hippolytus of Rome, De Christo et Antichristo (about AD 200 to 235). Language: Greek. 67 chapters, 10,281 words.

Copy-text: Hans Achelis (ed.), Hippolytus Werke, vol. 1, part 2, Kleinere exegetische und homiletische Schriften (Die griechischen christlichen Schriftsteller 1), Leipzig: J. C. Hinrichs, 1897, pp. 3-47. Public domain. Pages read: every one of pp. 3-47, in two Internet Archive scans of that print: item hippolytuswerke01hipp, leaves 431-475, and item hippolytuswerk01hipp, leaves 429-473. The 90 page images are listed with web address and sha256 in sources/hippolytus-de-antichristo.gcs1-2.page-images.json.

Why this route: no typed Greek text of this work is openly available (First1KGreek, Khazarzar and Greek Wikisource were checked on 3 Dec 2026). The libraries' own machine text of these scans is too poor to use as it stands. So the Greek was made here from the page images.

How the text was made (scripts/scan_vote_tei.py; tests in scripts/test_scan_vote_tei.py): each page image was read by machine (tesseract 5.5.4, ancient Greek model, layout mode 4), once per scan. The two readings were lined up word by word. Of the 10,281 words in the text:

- 8,570 were read alike in both scans and are known to the library's Greek word list.
- 1,074 were settled by that word list where the scans differed or the typeface misleads (this print's kappa and chi look alike; a bar marks each manuscript page turn).
- 34 were settled by two further machine readings (the libraries' own) agreeing with one scan.
- 445 were checked in close-up crops of the page images: 345 changed, 7 supplied where both scans had lost them, 93 confirmed as the tool had chosen.
- 40 were corrected by a stated spelling rule (a raised stop read as an elision mark, 25; a breathing printed before a capital, 11; "οὐν" for "οὖν", 3; "ἑβδομ-", 1).
- 118 were read alike in both scans but are not in the word list (rare words and names); kept as read.

A further 55 marks that were not words (specks, bars, stray margin numbers) were removed after a look at the page. All 535 changes and confirmations are in sources/hippolytus-de-antichristo.gcs1-2.fixes.json, each with the word the machine had. The 67 chapter starts: both scans read the printed chapter number in 58; the other 9 (XII, XX, XXXI, XXXIX, LIII, LV, LVIII, LXII, LXIII) were read in the page image.

Second pass (3 Dec 2026, after the first landing and before any translation began). Building a sister text showed that both scans can share a misreading that passes the word list. Three checks were then run on this text:

- Sweeps for the shared classes: "οὐχ" before a smooth breathing where the print has "οὐκ" (15 places), "ἄρχου" for "ἄρκου", "εὐρ-" for "εὑρ-", "ἢν" and "ἣν" for "ἦν", "εἶμι" and "εἶσιν" for "εἰμι" and "εἰσιν", "ἅδην" for "ᾅδην", and the like. 44 corrections.
- A full read-through of all 67 chapters by a second AI reader (a separate Claude run that saw only the text), which listed about 120 suspect places. Each was then looked up in the page image. 49 further corrections came of it, among them "νοῦν" for "γοῦν", "νοὸς" for "γνοὺς", "ῥιφήσῃ" for "διφήσῃ", "προϊδόντες" for "προδόντες", "ὢν" for "ὧν" in nine places and "οὗ" for "οὐ" in five. The other suspects stand in the print as the text has them and were left alone (for example φυτὸν, λεπτομερές, περιειστήκεισαν, διήγηθι, ἐπλάγχθη, ἐξέτρεψα, πᾶσαι λαοὶ, μήτις).
- A word-by-word comparison with both libraries' own machine text, to find words that both of our readings had dropped. It found three places, the same three the read-through had flagged, all at a line end after the bar that marks a manuscript page turn: "καὶ ἄνθος" (chapter 8), the first half of "γεγένηται" (chapter 30) and "ὅτι αὐτὸς ὁ κύριος" (chapter 66). All are supplied from the page image. No other dropped words were found.

Who checked: the crops were read by Claude, an AI model; the read-through was done by a second run of the same model. No person has proofread the text against the print.

Known limits:
- A slip that both scans share can remain, most likely a breathing, an accent or an iota subscript. The classes found so far were each checked through the whole text (see the second pass above; in the first pass, ὁ read as ὃ in 30 of 33 places).
- The number 666 (chapters 48 and 50) is printed with the numeral sign stigma; it is typed here as χξς with a final sigma.
- In chapter 46 the text has ἐπιφανῇ; the print may have ἐπιφανῆ (the small mark under the letter could not be told apart at this size).
- In chapter 49 the print shows no accent on ἐστεφανωμένοι; the regular accent is given.
- Where a word is broken over a line end, its first half was read in the crop and its second half taken from the machine readings of the next line.
- The edition's own spellings are kept as printed: προςδοκία and προςδεχόμεθα (final sigma inside the word), ἤτω, ἀγγαλλιώμενος.

Left out of the Greek the translators see: the editor's notes at the foot of each page, the margin line numbers, the manuscript folio marks, and quotation marks. Sentence punctuation is kept only where both scans read the same mark.

Not used: Migne, Patrologia Graeca vol. 10 (an older text; scans only); the Ante-Nicene Fathers English (an English translation is not a source lock); archive.org item hippolytuswerke03hipp (a different volume).

Rebuild: the command and working files are in outputs/greek-ocr-probe-20261203/ (run.sh; not kept in git). The result is the same on every run.

| File | Bytes | sha256 |
|---|---|---|
| hippolytus-de-antichristo.gcs1-2.fixes.json | 58385 | 1b2ca1a5315e8c1df514e85d9b3d70b283385cb0d375d384103db85b7fcfd4a3 |
| hippolytus-de-antichristo.gcs1-2.page-images.json | 25614 | 6683c2d220aeb08a145da5f13c92a70b5b0fae7c0b4687f5c36df5298a306f67 |
| hippolytus-de-antichristo.gcs1-2.report.json | 9998 | 5d6abe1387ae8aa3c7bbc44b0da488c055da4db3febb3bd9cd186cf594f5bfb7 |
| hippolytus-de-antichristo.gcs1-2.words.json | 2027971 | 0daa2c2a815ba65787f2ed91a538410aae6bf45f4da294393b9314f4c9b3a55a |
| hippolytus-de-antichristo.grc.xml | 129481 | 11407d1a9201213fb4dbb18c8a90aa2d70eb2610aae7b1f2717531fc00718424 |
