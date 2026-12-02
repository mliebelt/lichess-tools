# studydl: `--list` instead of saving

Status: decided by the owner (2026-11-28), not implemented yet. There is no GitHub ticket for this yet. The name
follows the owner's request, not the `<NR>-<title>.md` rule, because no issue number exists.

## Goal

Add a mode that only shows the studies and does not download any PGN. Saving stays the default:

* `studydl.py` (no mode option): saves the PGN files, as today.
* `studydl.py --list`: writes the studies as CSV to standard output. Nothing goes into the PGN folder.
* `studydl.py --list markdown` and `--list json`: the same list in other formats.

The filters (`--member`, `--created-since`, `--changed-since`, `--all-topic`, `--any-topic`, `--no-topic`) apply to
the list exactly as they apply to saving.

## Output formats

| Form | Meaning |
|---|---|
| `--list` or `--list csv` | semicolon-separated values (`;`), UTF-8 with a byte order mark, first line is the header |
| `--list markdown` | a Markdown table |
| `--list json` | one JSON array, one object per study |

The bare `--list` is CSV, as the owner asked: the output should look like the `list` output of
`experiments/lila-api.sh`, but as CSV, so it can be saved and opened in Excel.

Columns (the same fields in all three formats):

| Field | Source | Notes |
|---|---|---|
| `id` | study list `id` | 8 characters, unique |
| `name` | study list `name` | free text, may contain `;`, commas, quotes and `|`, so values are quoted where needed |
| `created` | `createdAt` | ISO 8601 in UTC, for example `2026-11-28T10:15:00Z` |
| `updated` | `updatedAt` | same format |
| `topics` | `topics` | joined with `, ` in CSV and Markdown, a list in JSON, empty if none |
| `source` | owned or member | `owned` or `member`, needed for `--member` |
| `url` | built from `id` | `https://lichess.org/study/<id>` |

## Decisions (answered by the owner)

1. **Bare `--list` is CSV.** The text list of `--dry-run` is not part of `--list`.
2. **Output goes to standard output.** No `--list-file` option in the first version. Output can be redirected to a
   file, for example `studydl.py --list > studies.csv`.
3. **Messages go to standard error** in list mode, so that standard output holds only the list. Encoding is UTF-8.
4. **Topics are always fetched in list mode** (`?topics=true`). The owner needs them, and the list takes 30 to 50
   seconds for this account, which is accepted.
5. **Separator `;`** for CSV, with quoting when a value contains `;`, a quote or a line break. TSV was the other
   option; `;` was chosen. Markdown and JSON have no separator question.
6. **Byte order mark** in the CSV output, so Excel shows umlauts correctly.

## Combinations with other options

* `--list` with `--interactive`: usage error (exit code 2), the two modes do not fit together.
* `--list` with `--overwrite`: usage error, nothing is written, so the option has no meaning.
* `--list` with `--dry-run`: allowed; both write nothing, the result is the same list.
* `--list` with the member and filter options: allowed, the filters apply to the list.

## Empty results

The CSV output has only the header line, the Markdown output has only the table header, and the JSON output is `[]`.
The message "No studies of ... match the filter." goes to standard error, so the data stays clean.

## Implementation steps

1. `lichess-apis.md`: nothing new from the API (the same study list), the `topics` entry already exists.
2. `studydl.py`:
   * `--list` with an optional format (`argparse` with `nargs="?"`, `const="csv"`, `choices=["csv", "markdown",
     "json"]`).
   * A function per format that returns text (`format_list(studies, fmt)`), so it can be unit tested without network.
   * Messages go to standard error in list mode.
   * Usage errors for the combinations above.
3. Unit tests (`tests/test_studydl.py`, no network):
   * CSV: header line, separator `;`, quoting of `;`, quotes and commas in names, byte order mark, UTF-8 umlauts.
   * Markdown: `|` in a name is escaped, one row per study.
   * JSON: parses, one object per study, `topics` is a list.
   * Timestamps in UTC, ISO format.
   * `--list` writes no file and makes no PGN request.
   * Usage errors for `--list` with `--interactive` and `--overwrite`.
4. Live test (`tests/test_studydl_live.py`): `--list json` gives as many objects as the study list has studies; no
   names are printed (CI logs are public).
5. `README.md` and `--help`: the new options and one example per format.
6. Run `python -m unittest discover -s tests -v`, then the dry-run calls from the earlier list, once for each format.

## Open points

* Public repository: the list output contains your study titles. Keep example outputs out of the repository (only
  made-up data in the docs and tests).
* The 30 to 50 seconds of the topic list call are a point to measure once the feature is in place, not a blocker.
