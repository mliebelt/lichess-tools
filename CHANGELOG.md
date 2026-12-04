# Change Log

All notable changes to this project will be documented in this file.
This project adheres to [Semantic Versioning](http://semver.org/).

## [0.2.0](https://github.com/mliebelt/lichess-tools/releases/tag/v0.2.0) 26-12-04

### Changed

* **Python 3.11 or newer is needed** (was 3.10, which is end of life since 2026-10). CI tests 3.11 and always the newest stable Python (today 3.15).
* [#15](https://github.com/mliebelt/lichess-tools/issues/15) `--list` shows the studies instead of saving them: as CSV (default, separator `;`, with byte order mark for Excel), `--list markdown` or `--list json`, with the columns `id`, `name`, `created`, `updated` (UTC), `topics`, `source` (`owned` / `member`) and `url`. The filters apply to the list. The messages go to standard error.
* [#4](https://github.com/mliebelt/lichess-tools/issues/4) The endpoint `GET /api/study/member` is documented upstream ([lichess-org/api#693](https://github.com/lichess-org/api/pull/693), operation ID `studyListMember`), `lichess-apis.md` is updated.
* [#20](https://github.com/mliebelt/lichess-tools/issues/20) CI: newer versions of the GitHub actions (Node 24), Dependabot for the actions, a lint check with ruff, tests for every pull request.
* New folder `reports/` for the lists of `--list` (its content is ignored by git, the lists contain your study titles). The README explains what is saved where.

### Fixed

* [#6](https://github.com/mliebelt/lichess-tools/issues/6) PGN files are written atomically: first to `<name>.pgn.part`, then renamed. A run that stops in the middle (disk full, Ctrl+C) leaves no half-written file that later runs would skip.
* [#8](https://github.com/mliebelt/lichess-tools/issues/8) The study name in the file name is cut at 80 characters and at 200 bytes (UTF-8), so names with emoji or other 4-byte characters no longer fail with "File name too long".
* [#12](https://github.com/mliebelt/lichess-tools/issues/12) Output redirected to a file or a pipe is written in UTF-8, so study names in other scripts are no longer shown as `?` on Windows. The console keeps its encoding.
* [#19](https://github.com/mliebelt/lichess-tools/issues/19) After a timeout (no answer from Lichess in time) a request is tried once more after 5 seconds, instead of failing at once. Other network errors are not retried.

## [0.1.0](https://github.com/mliebelt/lichess-tools/releases/tag/v0.1.0) 26-12-03

First release. It contains one tool, `studydl.py`, and needs only Python (3.10 or newer, no other packages) and a Lichess access token with the scope `study:read` in the environment variable `LICHESS_PAT`.

### Changed

* [#1](https://github.com/mliebelt/lichess-tools/issues/1) `studydl.py` saves your Lichess studies as PGN files, one file per study with all its chapters, into a folder (`--out`, default `./studies`). `--user` lists the studies of another user (only the public ones). Existing files are skipped unless `--overwrite` is given. `--interactive` shows a numbered list to choose from (`1,3,5-7`, `all`, `q`), `--dry-run` only shows what would be saved. Helpful messages for a missing or invalid token, network problems and rate limiting (HTTP 429: wait and try again).
* [#2](https://github.com/mliebelt/lichess-tools/issues/2) Filters: `--created-since` and `--changed-since` (`yyyy-mm-dd`, UTC), `--all-topic`, `--any-topic` and `--no-topic` for the topics of a study.
* [#2](https://github.com/mliebelt/lichess-tools/issues/2) `--member` also saves the studies you are a member of (the "Studies I contribute to" tab). It uses the new Lichess endpoint `GET /api/study/member`, added by [lila#22653](https://github.com/lichess-org/lila/pull/22653).
* `--version` shows the version.
* Unit tests without network access, and live tests that run with `LICHESS_PAT`. CI runs both on Linux, Windows and macOS with Python 3.10 and 3.13.

### Fixed

Found in a code review before the release:

* [#5](https://github.com/mliebelt/lichess-tools/issues/5) A download that broke off (`IncompleteRead`) ended the run with a traceback. The study is now reported as failed, and the remaining studies are still saved.
* [#7](https://github.com/mliebelt/lichess-tools/issues/7) `--dry-run` shows files that already exist as `Would skip (exists)`, not as `Would save`.
* [#9](https://github.com/mliebelt/lichess-tools/issues/9) An unexpected answer in the study list gives a message instead of a traceback.
* [#10](https://github.com/mliebelt/lichess-tools/issues/10) `~` in `--out` is expanded (`--out=~/chess`).
* [#11](https://github.com/mliebelt/lichess-tools/issues/11) A study name with a Unicode line separator (`U+2028`) no longer breaks the study list.
* [#13](https://github.com/mliebelt/lichess-tools/issues/13) After repeated HTTP 429 answers the message is "Lichess is still rate limiting us".
* [#14](https://github.com/mliebelt/lichess-tools/issues/14) No `ResourceWarning` after an HTTP error (the connection is closed).

### Known problems (open)

* [#6](https://github.com/mliebelt/lichess-tools/issues/6) A PGN file is not written atomically: a file that was only partly written is skipped by later runs (use `--overwrite`).
* [#8](https://github.com/mliebelt/lichess-tools/issues/8) Very long study names with 4-byte characters (emoji) can be too long for a file name.
* [#12](https://github.com/mliebelt/lichess-tools/issues/12) On Windows, non-ASCII study names may be shown as `?` in the output (the file names are correct).
