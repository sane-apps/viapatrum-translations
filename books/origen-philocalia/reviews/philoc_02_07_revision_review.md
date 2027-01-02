# Philocalia 2 and 4–7: corrected PR #40

Reviewed 1 January 2027. This revision resolves the substantive findings against
UnitSeven7's 27 December retranslation at `6a99d388bf45c5fe660f578f35173b707e8cceb1`.
It is suitable for repository merge on the checks described below. Original
contribution and credit: UnitSeven7 / [Unit 7 Online](https://unit7.online).

## Source and scope

The copy-text is J. Armitage Robinson, *The Philocalia of Origen* (Cambridge,
1893), printed pp. 36–51: [scan](https://archive.org/details/philocalia00origuoft)
and [PDF](https://archive.org/download/philocalia00origuoft/philocalia00origuoft_bw.pdf).
The PDF SHA-256 is
`5ee9e845827369acc33db42a1e55d398a35b792077db56a439ba68d48687a46e`.

All numbered Greek paragraphs were read, not just the former 905-character
source excerpts. The review covers **18 paragraphs**: 2.1–5, 4.1–2, 5.1–7,
6.1–2, and 7.1–2. All relevant printed pages were inspected during the initial
review; critical constructions and transcription corrections were checked
again during revision. Both English passes were checked against the complete
Greek, with attention to clauses, subjects, negation, qualification, theological
terms, and the author's actual biblical wording. No existing English Philocalia
translation supplied the revised wording.

The full repository TEI remains unchanged at
`books/ante-nicene-topics/sources/greek/origen_tlg019.xml`, SHA-256
`449753df2a7363a4b63cd08e9dab0a06efecfc6e5abc800e9dfb4ee6d8773348`.
An independently retrieved First1KGreek transcription agrees in the extracted
chapters; it represents the same edition, not an independent textual witness.
The derived source now contains every numbered paragraph. Exact corrections
from TEI to print, their loci, and their printed pages are recorded in
`philoc_02_07_source_edits.json`. Robinson's brackets at 2.4 are retained.
Compiler rubrics and connective notices are documented in notes. Intervening
material omitted by the ancient anthology is not reconstructed.

`philoc_02_07_revision_binding.json` binds this review to the exact revised source,
English, metadata, correction ledger, and five justifications. It also freezes
the unchanged chapter 3 rows. Its hashes must not be refreshed without reviewing
subsequent edits. Chapter 3 and the rest of the work are outside this revision.

## Clause-level recheck

Every row below was checked in both the literal sense gloss and reading English.
“Retained” includes the full argument and quotations, not just the cited key phrase.

| Locus; printed pages | Evidence and resulting treatment |
| --- | --- |
| 2.1; 36–37 | `τάχα δὲ καὶ σφραγῖδι`: “perhaps also with the seal” retains the hedge. God's power, David's key, the open door, all three locations where none can open, John's weeping, and the Lion/Root are present. The quotation is not expanded from a modern Bible. |
| 2.2; 37–38 | `παρὰ τοῖς κἄν μετρίως ... δυναμένοις`: people with moderate understanding **acknowledge** Scripture's obscurity. Both literate and illiterate readers, extension to all Scripture, and the legal experts' failure to enter/admit others remain. |
| 2.3; 38 | `πολλοῖς οἴκοις ἐν οἰκίᾳ μιᾷ`: many rooms in one house, with wrongly placed keys. Scripture supplies its own interpretive clues. The Hebrew teacher and “I think” are retained. |
| 2.4; 39 | `μήποτε ... διαφεύγῃ` becomes “perhaps an ordering escapes even our notice”; `[καθʼ ἣν]` is disclosed. `τοῦ τεχνικοῦ` is artistry, not a personally indwelling artist. `σωτήριον` preserves an animal's life. Heavenly bodies, animals' bodies and souls, plant details, and wisdom down to the incidental letter remain. |
| 2.5; 39–40 | `ἀποστῆναι τοῦ κτίσαντος ... καὶ ᾦ ... προστρέχειν`: opponents abandon the Creator and turn **to** their invented god. `ἀναπεπαῦσθαι` is finding rest consistently with their hypotheses. `εὐσεβῶς ἐπεστήσαμεν` is reverent hesitation. Human limits, venomous creatures, “if we are judged worthy,” and the final defense of the Creator remain. |
| 4.1; 41 | `φωνὴν καὶ σημαινόμενα καὶ πράγματα`: expression, meaning, and realities. Grammatical faults are distinguished from sound subject matter; Spirit and power remain the basis of preaching. |
| 4.2; 41–42 | `ἰδιῶται ... τῷ λόγῳ, ἀλλʼ οὐ τῇ γνώσει`: untrained speech, not deficient knowledge. The treasure/vessels interpretation remains Origen's. “Not ... no one ... but ... not many” preserves the contrast. Paul's obligations and the final hypothetical suspicion of eloquent deception remain. |
| 5.1; 42–43 | `ἀξιοῖς, ἐγὼ`: the addressee has undertaken the taskmaster's role; Origen then explains his reluctance. Labor, danger before God, Ecclesiastes, and the hidden-sense condition remain. |
| 5.2; 43–44 | `κεκτῆσθαι` versus `συντάξαι`: possessing versus composing books. Both logical alternatives, the agreement to dictate, conscientious interpretation, the defense usable against Origen, historical evidence, and Moses' five books remain. The awkward Greek defense-against-me relation is not reversed to make it easier. |
| 5.3; 44 | Love for the addressee does not erase fear of disobedience to God. `πεντακισχιλίας` remains “five thousand”; `ἔωθεν` remains “from dawn.” Solomon's output, trees and creatures, Wisdom's words, and Eutychus remain. Biblical discrepancies are disclosed below. |
| 5.4; 44–45 | `λόγος ... εἷς ... ἐκ πλειόνων θεωρημάτων`: one Word comprising many objects of contemplation. The paradox of each alien discourse itself being “many words,” disunity, possible limitless numbers, truth without omission, and doctrinal rather than quantitative unity remain. This is not reduced to advice to speak briefly. |
| 5.5; 45–46 | `κεφαλίδα ... ἀνακεφαλαιοῦσθαι`: scroll and summing-up wordplay. Christ's witness across the Scriptures, the challenge to selecting one book, the Psalms counterargument, and front/back interpretations remain. “Heading” is removed. |
| 5.6; 46–47 | One book for the living versus judgment's books; Moses, Isaiah, Ezekiel, John, and Marcion's followers remain. `ἴδιον` is “peculiar”; `κλείσαντος` is “closed.” John eats a scroll. Saved/perishing/intermediate groups are retained without inventing a final destiny. `διὰ τεσσάρων` remains “through four.” |
| 5.7; 48 | False doctrine, not sheer volume, constitutes many books. `λίχνων` is “greedy,” not merely hungry. Defense of Church teaching, false knowledge, harmony of covenants, the correspondent's past error, and Origen's separate hesitation about his own fitness all remain. |
| 6.1; 49 | The initial two modes and third mode are retained. All five scriptural pairings, goads/nails, no superfluity, the Word shepherding rational beings, and apparent versus actual harmony remain. `συνθεμάτων` is “collections” in both passes; the dangling sayings clause now has a clear English subject. |
| 6.2; 49–50 | The printed `εὔλογον`, not OCR `αὐλογον`, gives “when fitting.” Strings, notes, alternating scriptural collections, David's interpreted name, one saving sound, and Saul's relief remain. `τρίτως` means “in a third way,” not a third separate person. |
| 7.1; 50–51 | `ἑτέρου ... διαδεξαμένου ... μένοντος τοῦ λέγοντος`: another **hearer** receives the words while the speaker remains. All combinations of changing or continuing speakers/hearers, their lack of explicit identification, and rapid subject changes remain. |
| 7.2; 51 | `μήποτε ... προσωποποιεῖ`: “Perhaps” the Spirit speaks in others' characters. God, Christ, prophet, and peoples remain represented voices; the Spirit remains the speaking agent. God is not replaced with Father. Repeated “the Spirit” avoids misleading impersonal pronouns. Acts 1:16 stops at David as in the numbered Greek. |

## Scripture verification

The Greek controls the quotations. Actual verse text was checked using the
repository's `data/en_kjv.json` to establish modern English targets. There are
43 chapter-level reference entries, counting a reference again when used in a
different chapter. The executable check verifies bounds and agreement between
inline citations and both metadata lists; those checks do not judge meaning.

| Chapter | Verified inline targets |
| --- | --- |
| 2 | Exodus 28:36; Revelation 3:7–8; 5:1–5; Isaiah 29:11–12; Luke 11:52; 1 Corinthians 2:13; Psalm 12:6; Matthew 5:18. |
| 4 | 1 Corinthians 2:4; 2 Corinthians 11:6; 4:7; Colossians 2:3; 1 Corinthians 1:26; Romans 1:14; 2 Corinthians 3:6; 1 Corinthians 2:4–5. |
| 5 | Ecclesiastes 12:12; Proverbs 10:19; 1 Kings 4:32–33; Proverbs 1:24; Acts 20:7–9; John 1:1–2; 5:39; Psalm 40:7; Revelation 5:1–5; 3:7; Psalm 69:28; Daniel 7:10; Exodus 32:32; Isaiah 29:11–12; Ezekiel 2:10; Revelation 10:9–10; 5:1; cf. Romans 2:16; 1 Timothy 6:20; 2 Corinthians 3:6. |
| 6 | Proverbs 8:8–9; Ecclesiastes 12:11; 1 Samuel 16:23. |
| 7 | Psalm 109:1–2; 109:8; Acts 1:20; 1:16. |

Specific qualifications are present in the translation notes and justifications:

- Psalm 12:6's unusual Greek wording is retained; LXX 11:7 maps to English 12:6.
  LXX 39:8, 68:29, and Psalm 108 map to English 40:7, 69:28, and Psalm 109.
- Robinson's five thousand songs differs from 1 Kings 4:32's 1,005. Acts 20:7–9
  identifies the Eutychus episode, but does not establish Origen's “from dawn.”
- Proverbs 1:24 has extended **words** in the Greek, versus a **hand** in
  Hebrew-based English. Ezekiel 2:10 has **song**, crucial to Origen's exposition,
  versus English **mourning**. Neither is silently harmonized.
- “According to my gospel in Christ Jesus” is adapted Pauline wording.
  Robinson's Romans 2:16 target is marked **cf.**; Romans 16:25 and 2 Timothy 2:8
  are identified as parallels, not exact quotation sources.
- Revelation 10:9–10 identifies eating/sweetness/bitterness; 5:1 identifies
  writing on both sides. Neither alone is asserted to supply the whole composite.
- 1 Timothy 6:20 is an allusion. David's etymology and Saul's choking are Origen's
  own characterizations, not wording attributed to 1 Samuel 16:23.
- Possible echoes of Luke 1:2, Romans 1:20, Psalm 72:7, Psalm 119:165, and the
  multi-source “ears to hear” formula remain qualified notes, not forced exact citations.

## Validation and limits

Run from the repository root:

```bash
python3 books/origen-philocalia/reviews/check_philoc_retranslation.py
python3 pipeline/check_pass_ab.py books/origen-philocalia/reviews/justifications/philoc_{02,04,05,06,07}.json
python3 scripts/assert_tip_ready.py books/origen-philocalia/translations/philoc_02_07_english.json books/origen-philocalia/translations/philoc_02_07_source.json
git diff --check
```

The integrity check passes all 18 paragraphs and 43 reference entries. It
reconstructs the derived Greek from the unmodified TEI plus the explicit ledger,
checks paragraph counts, exact justification snapshots, chapter-local lemma and
choice evidence, verse bounds, and unchanged chapter 3. It also regenerates a
shared `pipeline.verify_translation_qa` packet selecting all five revised chapters;
chapter 3 is explicitly excluded. Structural errors: none. Pass A/B: five pass,
zero fail. Tip-ready: pass. Whitespace check: pass.

Negative controls in temporary copies confirmed that truncated Greek, a
chapter-7 lemma copied from chapter 5, and stale Pass B each fail even when their
file hashes are recomputed. Hashes alone are not the source-completeness check.

This is a single-agent correction and source recheck following the independent
review of the submission. It is **not** a claim of a second independent reviewer,
two model families, model-backed `ref_gate.py` certification, full-work approval,
Logos build, website release, or audio regeneration. Existing publication receipts
have not been renewed or treated as evidence for these edits. Downstream release
must review the current files through its normal publication gates.

## Advice for subsequent submissions

1. Include the entire numbered source in the structured source file, with a
   paragraph coverage list. A long justification does not repair a truncated
   downstream source record by itself.
2. Before polishing, identify each governing verb, subject, case-dependent object,
   negation, and hedge. Here the high-impact errors were `ἀποστῆναι` versus
   `προστρέχειν`, and the subject before `ἐγώ`.
3. Check suspicious OCR against the printed page, record the exact correction,
   and preserve raw files. Never invent a lemma to explain a corrupt token.
4. Make B readable aloud while keeping A complete. Resolve dangling referents
   and genitive calques; do not substitute an etymological guess for contextual meaning.
5. Keep lemmas and choices local to their chapter, and ensure B in the
   justification exactly matches the reading text after every edit.
6. Verify the actual verse, convert Psalm numbers, and distinguish quotations,
   composite/adapted wording, narrative allusions, and uncertain echoes. Translate
   the Greek author without silently completing or correcting his quotations.
7. Report automated checks accurately. A green structural gate cannot settle
   agency, doctrine, completeness, or English quality; those need source review.
