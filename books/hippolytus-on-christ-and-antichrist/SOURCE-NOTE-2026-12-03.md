# SOURCE NOTE — hippolytus-on-christ-and-antichrist — 2026-12-03

Landed by: Claude, on the owner's word of 2 Dec 2026 ("If we have missing books in the library that we have quoted for add them obviously"). The library quotes Hippolytus's On Christ and Antichrist in seven topic passages but had no book for it.

Work: Hippolytus of Rome, De Christo et Antichristo (about AD 200 to 235). Language: Greek. 67 chapters, 10,280 words.

Copy-text: Hans Achelis (ed.), Hippolytus Werke, vol. 1, part 2, Kleinere exegetische und homiletische Schriften (Die griechischen christlichen Schriftsteller 1), Leipzig: J. C. Hinrichs, 1897, pp. 3-47. Public domain. Pages read: every one of pp. 3-47, in two Internet Archive scans of that print: item hippolytuswerke01hipp, leaves 431-475, and item hippolytuswerk01hipp, leaves 429-473. The 90 page images are listed with web address and sha256 in sources/hippolytus-de-antichristo.gcs1-2.page-images.json.

Why this route: no typed Greek text of this work is openly available (First1KGreek, Khazarzar and Greek Wikisource were checked on 3 Dec 2026). The libraries' own machine text of these scans is too poor to use as it stands. So the Greek was made here from the page images.

How the text was made (scripts/scan_vote_tei.py; tests in scripts/test_scan_vote_tei.py): each page image was read by machine (tesseract 5.5.4, ancient Greek model, layout mode 4), once per scan. The two readings were lined up word by word. Of the 10,280 words in the text:

- 8,626 were read alike in both scans and are known to the library's Greek word list.
- 1,102 were settled by that word list where the scans differed or the typeface misleads (this print's kappa and chi look alike; a bar marks each manuscript page turn).
- 39 were settled by two further machine readings (the libraries' own) agreeing with one scan.
- 353 were checked in close-up crops of the page images: 259 changed, 94 confirmed as the tool had chosen.
- 40 were corrected by a stated spelling rule (a raised stop read as an elision mark, 25; a breathing printed before a capital, 11; "οὐν" for "οὖν", 3; "ἑβδομ-", 1).
- 120 were read alike in both scans but are not in the word list (rare words and names); kept as read.

A further 50 marks that were not words (specks, bars, stray margin numbers) were removed after a look at the page. All 443 changes and confirmations are in sources/hippolytus-de-antichristo.gcs1-2.fixes.json, each with the word the machine had. The 67 chapter starts: both scans read the printed chapter number in 58; the other 9 (XII, XX, XXXI, XXXIX, LIII, LV, LVIII, LXII, LXIII) were read in the page image.

Who checked: the crops were read by Claude, an AI model. No person has proofread the text against the print.

Known limits:
- A slip that both scans share can remain, most likely a breathing or an accent. One such class was found and fully checked: the machine read ὁ as ὃ in 30 of 33 places.
- Where a word is broken over a line end, its first half was read in the crop and its second half taken from the machine readings of the next line.
- The edition's own spellings are kept as printed: προςδοκία and προςδεχόμεθα (final sigma inside the word), ἤτω, ἀγγαλλιώμενος.

Left out of the Greek the translators see: the editor's notes at the foot of each page, the margin line numbers, the manuscript folio marks, and quotation marks. Sentence punctuation is kept only where both scans read the same mark.

Not used: Migne, Patrologia Graeca vol. 10 (an older text; scans only); the Ante-Nicene Fathers English (an English translation is not a source lock); archive.org item hippolytuswerke03hipp (a different volume).

Rebuild: the command and working files are in outputs/greek-ocr-probe-20261203/ (run.sh; not kept in git). The result is the same on every run.

| File | Bytes | sha256 |
|---|---|---|
| hippolytus-de-antichristo.gcs1-2.fixes.json | 47378 | c7202f08dc5701d967adff013ea1f1932f6de023e1cbcab78face93b06139fd8 |
| hippolytus-de-antichristo.gcs1-2.page-images.json | 25614 | 6683c2d220aeb08a145da5f13c92a70b5b0fae7c0b4687f5c36df5298a306f67 |
| hippolytus-de-antichristo.gcs1-2.report.json | 9545 | c5f48189c4ab8e88e090a1bde8a3c29e90cb785bd500f651bf6d6e7712bcf76f |
| hippolytus-de-antichristo.gcs1-2.words.json | 2022703 | 5d5c7f75a9359678f6bf8068900667bf7796c280d0d8e3b9eda754c0d9bc3378 |
| hippolytus-de-antichristo.grc.xml | 129437 | 03c9dc6e12bccb2847c1b96bd074b4fed375288e5317a0ee2d23ff5c59451b7d |
