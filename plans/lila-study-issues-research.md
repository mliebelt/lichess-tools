# Research: open study issues in lichess-org/lila (2026-12-04)

Local note, **no GitHub ticket** (so no `<NR>-` prefix). Purpose: ideas for the next functions of the tools.

## How this was made

* Search in `lichess-org/lila`: open issues with "study" or "studies" in the title or with the label `study` (120 issues).
  The descriptions of about 20 of them were read; the others were judged by the title only.
  Issues that only mention studies in the body (about 100 more) were **not** reviewed.
* "Candidate" means what the tools could do with the API as it is today: `GET /api/study/by/{username}`,
  `GET /api/study/member`, `GET /api/study/{id}.pgn`, and `?topics=true` (see [../lichess-apis.md](../lichess-apis.md)).
* Suggested start: the topic summary (#10003, #18083, #20529). Check first what `?topics=true` returns on
  `/api/study/member` (all topics of a study, or only the topics of the token's user).

## Topics

* [#10003](https://github.com/lichess-org/lila/issues/10003): studies: no longer used topics dont disappear
  Candidate: `--list` with a topic summary: each topic and the number of studies that use it, so topics used by only
  one study are visible. Limit: the API shows topics only through studies, so topics with zero studies cannot be found.
  The summary shows which topics are really in use, to compare with the list in the UI.
  * Remark: This could be a good candidate for an extension. So the issue (API: a study topic API)[https://github.com/lichess-org/lila/issues/17480] would be really helpful here. And the read-half already implemented will be sufficient for us here.
* [#18083](https://github.com/lichess-org/lila/issues/18083): Studies "Topic List" only shows topics your account added
  Candidate: the same summary over owned and member studies together. To check first: does `?topics=true` on
  `/api/study/member` return all topics of a study or only your own?
* [#20529](https://github.com/lichess-org/lila/issues/20529): Increase number of possible study topics
  Candidate: the summary also shows the number of distinct topics against the limit (200 today).
* [#17480](https://github.com/lichess-org/lila/issues/17480): API: a study topic API
  Candidate: the read half is done (`--all-topic`, `--any-topic`, `--no-topic`). The write half is open; it is only
  needed for tools that rename, merge or remove topics. See [2-study-topic-api.md](2-study-topic-api.md).
* [#14514](https://github.com/lichess-org/lila/issues/14514): Matrix size in [tag] menu of Study>Topic feature
  Not a candidate (UI bug).

## Listing and finding studies

* [#10343](https://github.com/lichess-org/lila/issues/10343): Studies API: Add support for finding studies by name
  Candidate: `--name <text>`, a client-side filter on the name of own and member studies. Public studies of other users
  cannot be searched, the API has no search.
* [#18082](https://github.com/lichess-org/lila/issues/18082): Improve study search UI
  Candidate: `--member` plus an owner filter (`--owner`) and an `owner` column in `--list` (`source` is there already).
* [#10517](https://github.com/lichess-org/lila/issues/10517): Last sort of my studies should be remembered
  Candidate: `--list --sort updated|created|name`. The data is already there.
* [#14563](https://github.com/lichess-org/lila/issues/14563): API Improvement: more study metadata, more ways of getting it
  Candidate: extra `--list` columns (number of chapters, moves, size) taken from the PGN of each study. Expensive and
  rate-limited, so opt-in only, for example `--list --details`.
* [#12434](https://github.com/lichess-org/lila/issues/12434): Suggestion for organization of "My favorite studies"
  Candidate: `--out` with sub-folders per topic or per owner (see the idea in `TODO.md` about keeping the topics when
  exporting). Favorites themselves have no API.
* [#18435](https://github.com/lichess-org/lila/issues/18435): Studies not showing up in my study
  Candidate: `--member` shows invited studies; mention it in the README as a workaround.
* [#11558](https://github.com/lichess-org/lila/issues/11558): Favoriting Studies of closed accounts doesn't make them appear in "Favorite Studies"
  Candidate: a later `--id` option to save studies by id (the PGN download works for them). Favorites have no API.
* [#19249](https://github.com/lichess-org/lila/issues/19249): Filter studies by language
  Not a candidate for now: the API has no language field.

## Export and backup

* [#13387](https://github.com/lichess-org/lila/issues/13387): Cannot export study pgns without comments and engine eval
  Candidate: pass-through options for the query parameters of the PGN endpoint (`clocks`, `comments`, ...; see
  `lichess-apis.md`), for example `--no-comments` and `--no-clocks`.
* [#10671](https://github.com/lichess-org/lila/issues/10671): idempotency of PGN import/export for studies
  Candidate: a README note that a saved PGN is not a complete backup (interactive-lesson hints, pinned comments and chat
  are missing). Later maybe `--verify` (download again and compare).
* [#17914](https://github.com/lichess-org/lila/issues/17914): Idea: study import
  Candidate: the reverse of `studydl` (restore a study from the saved PGN). Needs write endpoints: a bigger idea.
* [#14284](https://github.com/lichess-org/lila/issues/14284): API improvement: study PGN edit
  Not for now (write access); related to a restore tool.
* [#20597](https://github.com/lichess-org/lila/issues/20597): wrong eval returned in /api/study/***.pgn
  Not a candidate, but good to know: evals in the PGN export of broadcast studies can be wrong.

## Other API requests

* [#22625](https://github.com/lichess-org/lila/issues/22625): API: list the studies I contribute to
  Done: `--member` (lila#22653).
* [#12579](https://github.com/lichess-org/lila/issues/12579): API endpoint for adding users to a study
  Not a candidate (write access); would fit a "set up a club study" tool if the endpoint ever exists.
* [#11655](https://github.com/lichess-org/lila/issues/11655): Team Studies
  Related to #12579. Wait for upstream.

## Observation

Almost all list-related candidates have one pattern: more columns, filters or sorting on the studies we fetch anyway.
That makes them small and testable offline. The bigger ones are the PGN pass-through options and the restore idea.
