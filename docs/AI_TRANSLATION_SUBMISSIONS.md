# Instructions for AI-assisted translation submissions

Use this with [START_HERE.md](START_HERE.md), [SOP.md](SOP.md), and the book's
instructions. It applies to translations and fidelity repairs. A `held-section`
issue may authorize only an English edit: obey that narrower scope and report
source or metadata problems without changing unauthorized files.

## Give your AI this prompt

Copy the following and replace the bracketed fields before starting:

```text
Help me complete [issue URL / maintainer-assigned PR] in
https://github.com/sane-apps/viapatrum-translations.

Read AGENTS.md, docs/START_HERE.md, docs/AI_TRANSLATION_SUBMISSIONS.md,
docs/SOP.md, docs/SCHEMAS.md, and the named book's instructions and handoff.
Use the public issue-claim process for a new contribution. If a maintainer has
assigned this existing PR to me, work on that assignment without claiming a
second task. Do not also start an unrelated internal claims.py slice.

Work only on [book and exact section/paragraph range]. Identify the author,
work, edition, original-language file, and printed pages before translating.
Verify the entire assigned text against the raw edition. Do not mistake a
truncated JSON source field or OCR for the complete printed source. Preserve
raw files and record each transcription correction with its locus and page.

Write fresh English from the original language. Do not copy an existing
English translation. Produce a complete clause-by-clause sense gloss (Pass A),
then natural reading English (Pass B) with the same claims and qualifications.
Preserve the author’s theology and uncertainty rather than harmonizing them
with my beliefs. Check subjects, objects, negation, modality, and referents.

Maintain chapter-local lemmas and translation choices. Keep the complete
structured source, Pass A, Pass B, and justification snapshots consistent.
Account for every numbered paragraph and explain compiler notices separately.

Verify Scripture targets against actual verse text. Use modern English Psalm
numbering. Preserve the author's quoted wording; disclose differences,
adaptations, composites, and uncertain allusions rather than silently repairing
the quotation from a modern Bible.

Recheck the final English against every source clause after polishing. Run the
applicable repository checks and report their exact results and limits.
Structural passes are not semantic approval. Do not refresh old review hashes
or stamps to certify changed text. If a reading remains uncertain, record the
exact problem and hold that passage for review.

Prepare one focused PR with source pages, paragraph coverage, important
original-language constructions, citation notes, checks, and contributor credit.
Do not deploy the site, rebuild audio, run paid model calls, or claim publication
certification merely to finish a contribution. Report any such required checks
as not run and leave them to the authorized maintainer workflow.
```

## Read the complete source

1. Record the edition and the exact numbered scope, including first and last
   paragraphs. Check the table of contents and page boundaries when needed.
   Distinguish the ancient author's text, compiler headings/connectives,
   apparatus, lacunae, and quotations from opponents.
2. Compare the structured source with the complete raw source and printed pages.
   If a field stops mid-argument or at a suspicious fixed character count,
   recover the assigned text from the edition before translating. Do not
   reconstruct genuinely lost material.
3. Keep raw source files unchanged. In a derived transcription, record each
   corrected token, original token, locus, printed page, and reason. Preserve
   editorial brackets and explain whether the English follows an omission.
4. Build a paragraph coverage table: source locus/page, corresponding Pass A
   and B paragraph, and any textual or interpretive issue. Matching counts are
   necessary but do not prove that every clause was translated.

The Philocalia repair provides a worked example:
[source correction ledger](../books/origen-philocalia/reviews/philoc_02_07_source_edits.json)
and [paragraph-level review](../books/origen-philocalia/reviews/philoc_02_07_revision_review.md).
That review covers only its named chapters; it is not a reusable approval stamp.

## Translate, then recheck

- **Pass A:** render every clause's sense. Identify the governing verb, subject,
  case-dependent objects, pronoun referents, negatives, conditions, and hedges.
  Include theologically significant vocabulary in the lemma/sense record.
- **Pass B:** write clear English that can be read aloud. Resolve dangling
  referents and awkward calques without adding an explanation to the author's
  speech. Preserve repeated arguments when the source repeats them.
- **Justification:** quote phrases that actually occur in this chapter. Give
  contextual reasons for difficult choices. Remove copied entries from other
  sections. The justification's B must equal the current reading text; A must
  remain a complete, distinct sense gloss.
- **Final source pass:** compare every clause again after editing B. Pay special
  attention to who acts on whom, the direction of a comparison or movement,
  what a negative governs, and whether “perhaps” has become a confident assertion.
  Do not call your own second pass an independent reviewer or a second model.

Examples from Philocalia #40: 2.5 distinguishes leaving the Creator from turning
to an invented god; 5.1 assigns the taskmaster role to the addressee before
Origen's `ἐγώ`; 5.6's `κεφαλίς` is the scroll John eats, not a heading.
At 6.2 the printed `εὔλογον` corrects OCR `αὐλογον`; inventing a definition for
the corrupt token would conceal the source error.

## Check Scripture without rewriting the author

Read the actual cited verse, not just a search result or remembered reference.
Put a confirmed parenthetical reference beside the relevant clause and keep
reference metadata synchronized. Convert LXX/Vulgate Psalm numbers to English
numbering. Distinguish exact quotations, adapted/composite wording, narrative
allusions, and possible echoes; put uncertain candidates in notes instead of
claiming a unique source.

An author's quotation may differ from a familiar Bible. In Philocalia, five
thousand songs, the extended “words” in Proverbs, and Ezekiel's “song” must not
be silently changed to 1,005, a “hand,” or “mourning.” Explain the difference.
Do not expand a quotation beyond where the author's actual text stops.

## Before opening the pull request

Read [TRANSLATION_QA.md](../books/ante-nicene-topics/docs/TRANSLATION_QA.md) and
[STYLE.md](../books/ante-nicene-topics/docs/STYLE.md). Replace the placeholders
below with actual paths and run from the repository root:

```bash
python3 pipeline/check_pass_ab.py path/to/justification.json
python3 scripts/assert_tip_ready.py path/to/english.json path/to/source.json
git diff --check
```

Run the first check after each justification and again for all changed
justifications at the end. Run any applicable book-specific integrity checker.
For the Philocalia 2 and 4–7 example, this is:

```bash
python3 books/origen-philocalia/reviews/check_philoc_retranslation.py
```

That checker requires the repository's full raw Greek and `data/en_kjv.json`.
It reconstructs the derived source, detects stale snapshots and misplaced
lemmas, checks references and bindings, and generates a shared audit packet.
It is specific to that revision, not a general-purpose translator or proof of
semantic fidelity. Future edits invalidate its review bindings: review the
changed passages before recording new hashes.

For other books, use `pipeline.verify_translation_qa` with the actual raw
sources, declared scope, and identity as described in SOP §3. Report checks
that were not run. Do not invent model-call provenance, reuse stale publication
receipts, or equate a pending status with no CI jobs to completed CI.

The PR should include:

- Issue and exact changed scope; untouched or unreviewed sections.
- Edition, original-language file, printed pages, and paragraph coverage.
- Material grammatical/theological choices with original-language evidence.
- OCR corrections, compiler material, Scripture numbering and wording differences.
- Changed source/English/justification files and exact validation results.
- Remaining uncertainties and checks not run; original contributor credit.

One focused PR is easier to review. Repository merge is distinct from the
maintainer's current-source publication review, full-book checks, and deployment.
