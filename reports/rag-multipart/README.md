# Multi-part question evidence: before and after

Same 56-case benchmark (`benchmark_sha256` 97b3e6aa14c0…), same thresholds and scorer.
`before.json` was produced from unchanged `main` (9b90100); `after.json` from the
latest commit on this branch. Both ran offline with `python -m raglab evaluate --gate`;
no model or API calls were made. Historical reports elsewhere in `reports/` are unchanged.

| Measurement | Before | After |
|---|---:|---:|
| Answerable questions answered | 41/41 | 41/41 |
| Unanswerable questions correctly declined | 15/15 | 15/15 |
| Required-phrase coverage | 89.02% | 93.50% |
| Citation correctness | 100% | 100% |
| Exact-source faithfulness | 100% | 100% |
| Quality gate | Pass | Pass |

## What changed

The extractor still returns at most `max_sentences` (default 2) verbatim sentences.
Multi-part handling applies only to clearly independent clauses: an explicit
"and/or" followed by a wh-word must join them ("How long is X, and how long can Y…"),
every part must open as its own question followed by at least two words, including a
content word, after the opening ("how long", "which", "for whom", …; a word count, not
a grammar check), and no part may point back with a pronoun (it, they, that, ones, …). Subordinate ("…, when a plan is cancelled?"), relative
("What role, who most admins hold, …"), leading-condition ("When X happens, what…")
back-referencing ("…, and what does it cost?") and elliptical ("…, and why?",
"…, and how long?") clauses are not recognized, so those questions keep the original
single-part selection unchanged.

For recognized parts, each part reserves its best word-overlapping sentence that
passes the existing requested-detail check for that part alone, while slots remain;
remaining slots keep the original ranking. Every part is validated, including parts
past the sentence cap: if any part has no related sentence that supports it,
including a part nothing in the context mentions, the extractor abstains, so one
duration cannot answer two duration questions. The existing whole-question detail
check still runs afterwards and may replace the lowest-ranked selected sentence,
including one reserved for a part.

Word matching beyond the existing stemmer is limited to plurals and verb/-ment noun
pairs (log/logs, acknowledge/acknowledgment); it does not use prefix matching, which
would conflate product/production or depart/department.
Only four benchmark answers changed, all multi-part, with no lost phrases
(`compare.txt`): `export-and-recovery`, `api-owner-sso-rate` and `multi-billing-logs`
now cover both parts; `multi-admin-sso-export` gains the SSO prerequisite sentence.

## Remaining incomplete answers and known limits

- `enterprise-sev1-support`: "What acknowledgment time and support coverage…" joins
  noun phrases, not wh-clauses, so it is one part and keeps the original top two
  sentences (15-minute acknowledgment still missing).
- `backup-export-retention`, `multi-admin-sso-export`: three parts, but the
  two-sentence cap is preserved.
- `multi-severity-support-targets`: a higher-ranked sentence also mentions
  "Severity 1 incidents" and is chosen over the definition sentence.
- `sso-export-owner`, `export-page-correction`: single-clause questions; unchanged.
- A clause whose answer shares no words with it ("billing frequencies" answered by
  "monthly or annually") can still get a distractor that only shares a word. This is
  recorded as the expected failure
  `test_known_gap_frequency_paraphrase_needs_semantics`.
- Scope is bounded on purpose. Questions whose parts are joined without "and/or
  <wh-word>", or whose parts use pronouns, fall back to the single-part selection and
  can still omit a part. A recognized part that is only paraphrased in the source (no
  shared words) makes the extractor abstain rather than answer partially.
- The clause-body rule is a word count, not a grammar check. A verbless follow-up of
  two or more words ("…, and which admin roles?", "…, and how many users exactly?") or
  a back-reference without a listed pronoun ("…, and how often can the same user
  export?") is still treated as a part; if no source shares its words, the extractor
  abstains where the single-part selection would answer.
- A recognized part passes its check with one shared word plus the right kind of
  detail, so a related but wrong fact (e.g. "Archived reports are retained for 30
  days." for an "archived invoices" part) can still be cited.

These are lexical heuristics, not semantic completeness checks.

## Files

`before.json`, `after.json`, `before-gate.txt`, `after-gate.txt`, `compare.txt`
(`raglab compare --max-drop 0`), `pytest.txt`, `ruff.txt`, `new-tests-on-main.txt`. The code diff is in Git
history.
