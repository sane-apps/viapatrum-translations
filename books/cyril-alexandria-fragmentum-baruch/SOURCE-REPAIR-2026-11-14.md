# SOURCE REPAIR — cyril-alexandria-fragmentum-baruch — 2026-11-14

Repaired by: Spark (under the owner's 2026-11-14 ruling that
needs-source works are not to stay parked).

## The block
Section frag-rem-close was flagged "modern reuse footer, not the
father's text": its locked Greek ended with the fetch site's reuse
notice ("Επιτρέπεται η ελεύθερη χρήση του υλικού με αναφορά στην
πηγή προέλευσής του.") and a stray "1".

## Verification before touching anything
The project's own PG text (sources/fragmentum_in_librum_baruch_pg.txt;
manifest.json gives the edition as PG 70) and the working file
(sources/working/frag_rem_greek.txt) carry the identical genuine
ending: "...πάντη τε καὶ πάντως ὑπόκειται τῇ φθορᾷ." The footer was
appended by the fetch source to every file it served; it is not part
of Cyril's text in PG 70.

## The repair
The footer (and the stray trailing "1") was stripped from the locked
source row (translations/cyril-fba_frag_rem_source.json, section
frag-rem-close) and from sources/working/frag_rem_greek.txt. No other
row was changed (verified by diff against the backup). Backups:
cyril-fba_frag_rem_source.json.bak-20261114-sourcefix and
frag_rem_greek.txt.bak-20261114-sourcefix. After the repair the
pipeline's own diagnostic (work_pipeline.source_problems) reports
zero bad sections for this book.
