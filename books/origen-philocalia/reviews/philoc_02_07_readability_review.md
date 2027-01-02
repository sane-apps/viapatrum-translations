# Philocalia 2 and 4–7: Pass B readability revision

Revised 2 January 2027 by UnitSeven7 / [Unit 7 Online](https://unit7.online), on top
of the maintainer's correction in commit `42adf3a9` (1 January 2027). This is a
single-agent readability edit of the reading English (Pass B), not an
independent review, cross-model certification, or publication approval.

## Scope

- Changed: the `english[]` reading text (Pass B) of Philocalia 2 and 4–7 and the
  matching `pass_b_english` snapshots in the five justification files.
- Unchanged: Pass A (`pass_a_gloss`), the Greek source, chapter 3, all
  paragraph counts, all quoted Scripture wording, all numbers, all names, and
  the   translation's theological qualifications and hedges. The initial
  readability revision changed no translated wording; the second check below
  added or corrected six references and notes, and the final round refined
  five Pass B sentences for reading aloud.
- The review binding was refreshed only after the revised Pass B was rechecked
  against Robinson's Greek paragraph by paragraph. It binds the 2 January 2027
  text; the maintainer's earlier review remains a separate record.

## Checks 1–4: findings

1. **2.5, direction of movement.** Correct. Greek:
   `μετὰ τὸ ἀποστῆναι τοῦ κτίσαντος τὸν κόσμον καὶ ᾦ ἀνέπλασαν ὡς θεῷ προστρέχειν`.
   The English keeps both directions: the opponents leave the Creator
   (`ἀποστῆναι`) and turn to the god they invented (`προστρέχειν ... ὡς θεῷ`).
   The paragraph now reads "abandoned the Creator of the world and to turn to
   their invented god as to God," with the same two-step movement as Robinson
   and the maintainer's review.
2. **5.1, taskmaster role.** Correct and explicit. Greek:
   `Ἐπεὶ μὴ ἀρκούμενος τὸ παρὸν ἀνειληφέναι πρὸς ἡμᾶς ἔργον τῶν τοῦ θεοῦ ἐργοδιωκτῶν ... ἀξιοῖς, ἐγὼ ...`.
   The addressee governs `ἀρκούμενος` and `ἀξιοῖς`; Origen's own response
   begins at `ἐγώ`. Pass B now says "You are not content with having taken on
   the role of taskmaster for God toward us," and then "I, however, shrink from
   the labor."
3. **5.5–6, scroll, not heading.** Correct. Greek `κεφαλίς` (5.5 `κεφαλίδα`,
   5.6 `μίαν κεφαλίδα`) is a scroll/roll, including the scroll John eats
   (`ὁ ἐσθίων Ἰωάννης μίαν κεφαλίδα`, 5.6). Pass B uses "scroll" for both
   passages and keeps the wordplay with `ἀνακεφαλαιοῦσθαι` ("summed up into
   one") without calling it a heading.
4. **Scripture citations.** All 43 chapter-level references were checked against
   `data/en_kjv.json` and Robinson's Greek (English Psalm numbering, LXX
   mappings noted). Literal quotations, adapted or composite wording, narrative
   allusions, and the qualified echoes are kept distinct:
   - LXX/English Psalm mappings: Psalm 12:6 = LXX 11:7; Psalm 40:7 = LXX 39:8;
     Psalm 69:28 = LXX 68:29; Psalm 109:1–2, 8 = LXX Psalm 108.
   - Origen's variants remain visible: five thousand songs (1 Kings 4:32 has
     1,005 in English); "I extended my words" (Proverbs 1:24; English "hand");
     Ezekiel's "song" (`μέλος`, Ezekiel 2:10; English "mourning"); Psalm 12:6's
     `δοκίμιον τῇ γῇ`; and "According to my gospel in Christ Jesus," marked
     `cf. Romans 2:16` as adapted wording, with Romans 16:25 and 2 Timothy 2:8 as
     parallels.
   - Composite and allusive references, such as Revelation 10:9–10 with 5:1,
     Acts 20:7–9, 1 Samuel 16:23, 1 Timothy 6:20, and Colossians 2:3, are retained
     as allusion rather than exact quotation. Acts 20:7–9 identifies the Eutychus
     episode; Origen's "from dawn" is disclosed in the notes.
   - One wording note: at 6.1 Origen quotes `πάντα ἐνώπια τοῖς νοοῦσι`
     (Proverbs 8:8–9), literally "all things plain/evident to those who
     understand." Pass B keeps "Everything is straight for those who
     understand," matching Origen's contrast with `σκολιόν`/`στραγγαλῶδες`
     ("crooked or tangled"). No citation text was changed in this revision.

## Check 5: sources and changes

Guidance studied before editing:

- Federal Plain Language Guidelines, "Write short sentences",
  <https://plainlanguage.gov/guidelines/concise/write-short-sentences>, and
  "Use active voice",
  <https://www.plainlanguage.gov/guidelines/conversational/use-active-voice>.
- Federal Plain Language Guidelines, "Keep the subject, verb, and object close
  together",
  <https://www.plainlanguage.gov/guidelines/concise/keep-the-subject-verb-and-object-close-together>,
  and "Use simple words and phrases",
  <https://www.plainlanguage.gov/guidelines/words/use-simple-words-phrases>.
- Digital.gov, "Style" (avoid double negatives),
  <https://digital.gov/guides/plain-language/writing/style>.
- NICE, "Rules of clear writing" (15–20 words ideal, 30 maximum; one idea per
  sentence; read aloud),
  <https://www.nice.org.uk/corporate/ecd2/chapter/rules-of-clear-writing>.
- GOV.UK, "Writing for GOV.UK" / style guide (sentences over 25 words; active
  voice),
  <https://www.gov.uk/guidance/content-design/writing-for-gov-uk>.
- CDC, "Podcast Script Writing Guide" (write for the ear, one breath per
  sentence, read aloud),
  <https://tools.cdc.gov/medialibrary/docs/AudioScriptWritingGuide.pdf>.
- Canada.ca Content Style Guide (read aloud; short sentences),
  <https://design.canada.ca/style-guide>.
- Project rule "Readability means the ear" in `docs/SOP.md`.

Applied to Pass B of sections 2 and 4–7:

- Split long periodic sentences at natural boundaries (for example 2.4, 2.5,
  4.2, 5.4, 5.6, 6.2, 7.1), keeping connectives so the argument's order is not
  changed.
- Put the main clause, subject, and verb earlier where an aside or Greek
  word order delayed them (for example 2.3, 5.4, 5.5, 5.7, 6.2).
- Replaced heavy nominalizations and calques with direct verbs (for example
  "by failing to refrain from" → "we did not take care to avoid"; "I therefore
  cannot refrain from presenting" → "I must therefore present"; "turn as to God
  to the one they have invented" → "turn to their invented god as to God").
- Used active voice where the agent was already clear and the passive was
  English padding (for example 4.2 "The humble style did not hinder them";
  5.2 "even the saints did not spend their time composing many books").
- Removed avoidable double negatives while preserving every source negation
  and hedge. The deliberate contrast at 4.2 ("not that no one is wise ... but
  that not many are", from 1 Corinthians 1:26) is retained because Origen makes
  that contrast the point.
- Kept the author's questions, rhetorical repetitions, scriptural quotations,
  and exploratory words such as "perhaps" and "if".
- One fidelity clarification: at 5.1, `τὸν παρὰ θεοῦ ... κίνδυνον` is "the
  danger from God" (as Pass A already has it), not "the danger before God";
  Pass B now reads "the danger from God that hangs over those who give
  themselves to writing about divine things."

## Second check (2 January 2027): six reference and note additions

A second check compared the references against Robinson's Greek, the
Septuagint (Rahlfs), the SBLGNT, and Masoretic Psalm numbering. Psalm numbering
and English rendering of Origen's variants were confirmed. Six reference or
note gaps were corrected; no translation wording was changed:

1. **6.2, 1 Samuel 16:14.** The choking of Saul (`πνῖγον`) echoes LXX
   1 Kingdoms 16:14 (`ἔπνιγεν αὐτόν`); 1 Samuel 16:23 covers the music and
   relief, not the choking. The inline reference and metadata now give
   1 Samuel 16:14–23, and the notes state the distinction.
2. **4.2, 1 Corinthians 1:27.** “The foolish of this world” is the wording of
   `τὰ μωρὰ τοῦ κόσμου` in 1 Corinthians 1:27. The inline reference and
   metadata now include 1 Corinthians 1:27 alongside 1 Corinthians 1:26.
3. **5.5, Luke 24:27.** “In all the Scriptures” uses `ἐν πάσαις ταῖς γραφαῖς`,
   unique in the New Testament to Luke 24:27. The Pentateuch–prophets–Psalms
   sequence also recalls Luke 24:44. The inline reference and metadata now
   give Luke 24:27 and a qualified `cf. Luke 24:44`; the notes explain both.
4. **2.5, Wisdom 13:5.** Contemplating the Creator through his creatures is a
   clear echo of Wisdom 13:5 (`κτισμάτων … ὁ γενεσιουργὸς αὐτῶν θεωρεῖται`),
   stronger than Romans 1:20. The note now names Wisdom 13:5 first; no inline
   citation was added because this deuterocanonical book is outside the
   66-book reference dataset and the translation is unchanged.
5. **5.3, LXX 3 Kingdoms 5:12–13.** The five thousand songs come from the
   Septuagint (3 Kingdoms 5:12–13), while the Masoretic text and English
   1 Kings 4:32 have 1,005. The notes and reference metadata now name the LXX
   location.
6. **2.4, 2 Timothy 3:16.** “Inspired Scripture” translates `γραφὴν
   θεόπνευστον`, a possible echo of `πᾶσα γραφὴ θεόπνευστος` in
   2 Timothy 3:16. The note now records this, as section 3 already does for
   the same word. It stays a qualified note rather than a forced inline
   citation.

## Second readability round (2 January 2027): five sentence refinements

A follow-up readability check compared the branch with a separate proposal.
The branch remained more readable overall; the translation and Scripture text
matched `main`, and the six added references remained correct. Five Pass B
sentences were refined without changing citations, numbers, or references:

1. **5.5:** "Consider whether I can make this point most forcefully by
   showing that." becomes "Let me try to show this as forcefully as I can."
   The new sentence removes the dangling "that" and states the point directly.
2. **6.2:** the 26-word sentence about the person trained in God's music is
   split into two sentences: "But let someone trained in God's music come
   forward. He is wise in deed and speech, and therefore deserves the name
   David, which is interpreted as 'skilled with the hand.'"
3. **6.2:** "the evil spirit in Saul that was choking him" becomes "the evil
   spirit that was choking Saul." This keeps "that" and "Saul" close to their
   antecedents.
4. **7.1:** "Or both remain for some time without any clear indication that
   they have remained." becomes "Or both remain for some time, and nothing
   clearly indicates it." This removes the repeated "remain."
5. **7.2:** the two parallel clauses become "God is not the speaker; the Holy
   Spirit speaks in God's character." and "Christ is not the speaker; the Holy
   Spirit speaks in Christ's character." Both are short and parallel.

No citations, numbers, names, or references changed in this round. The
matching `pass_b_english` snapshots and the review binding were refreshed.

## Validation

Run from the repository root after the final edit:

```bash
python3 books/origen-philocalia/reviews/check_philoc_retranslation.py
python3 pipeline/check_pass_ab.py books/origen-philocalia/reviews/justifications/philoc_{02,04,05,06,07}.json
python3 scripts/assert_tip_ready.py books/origen-philocalia/translations/philoc_02_07_english.json books/origen-philocalia/translations/philoc_02_07_source.json
git diff --check
```

Results: checker PASS (18 complete Greek/A/B paragraphs; 46 chapter-level
references after the final readability round; source/receipt bindings, local
lemmas, and unchanged chapter 3 verified); `check_pass_ab.py` ok=5 fail=0;
`assert_tip_ready.py` tip-ready: ok; `git diff --check` clean.

Limits: this revision is not a new independent review or a second model family
check. The maintainer's publication workflow still owns full-work approval,
reference-gate certification, site build, and audio regeneration. No site build,
audio rebuild, paid call, or email was run.
