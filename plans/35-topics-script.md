# #35 `topics.py`: list my topics with their studies

Ticket: https://github.com/mliebelt/lichess-tools/issues/35. Status: **draft, to be agreed with the owner** (2026-12-04).
Background: [lila-study-issues-research.md](lila-study-issues-research.md) (lila#10003, #18083, #20529, #17480).

## Goal

A new script `topics.py` for the topics of the user's studies. `studydl.py` stays the entry point for saving studies.
First version: read only. Refactoring the shared code of both scripts comes later.

## Output (proposal)

* Default: one line per topic with the number of studies, sorted by number (descending), then name.
* `--studies`: below each topic the studies that use it (id, name, link).
* `--single`: only the topics used by exactly one study (clean-up candidates).
* `--format csv|markdown|json`: as `--list` of `studydl.py` (CSV with separator `;` and byte order mark, UTF-8).
* The summary line goes to standard error: number of different topics, studies without a topic, the limit of 200.
* `--member`: include the studies you are a member of, as in `studydl.py`.

## To check first (live, needs `LICHESS_PAT`)

1. `GET /api/study/member?topics=true`: all topics of a study, or only the ones of the token's user (lila#18083)?
2. `GET /api/study/by/{username}?topics=true` for own studies: are the topics that contributors added included?
3. Is the limit really 200 topics per user (lila#20529)? Take the number from the issue, do not hard-code it if unsure.

The answers go into this file and into `lichess-apis.md`.

## Open design points

* Share code with `studydl.py` by `import studydl`, or copy the few functions (`api_get`, listing, token check)?
  The README promises that one file is enough, so importing would break that. Proposal: copy first, refactor later
  (for example one module that both scripts import, with a note in the README).
* Name of the options and the exit codes: the same as in `studydl.py`.

## Tests

* Unit tests offline with a fake `get` (as in `tests/test_studydl.py`): counting, ordering, `--single`, formats,
  studies without topics, topics with different case ("Sicilian" and "sicilian": Lichess keeps them apart?
  check live, then decide whether to merge them).
* One live test with `LICHESS_PAT`, in the one CI job that has the token.

## Not in this ticket

Rename, merge or remove topics: there is no write API (lila#17480).
