# #6 studydl: write PGN files atomically

Decided with the owner on 2026-12-03 (together with #8 and #12, one pull request per ticket).

## Problem

`run` wrote with `target.write_bytes(pgn)`. If writing stopped in the middle (disk full, Ctrl+C, power cut), a partial
`.pgn` file stayed behind, and later runs skipped it as "exists" unless `--overwrite` was given.

## Solution

* New function `write_atomically(target, data)`: write to `<name>.pgn.part`, flush to the disk (`fsync`), then
  `os.replace(part, target)`. The rename is atomic on Linux, Mac and Windows.
* On any error, also `KeyboardInterrupt`, the `.part` file is removed; an existing target keeps its old content.
* A `.part` file left over from a crash does not count as existing and is overwritten by the next run.

## Tests

* A normal save leaves no `.part` file.
* A failing write (`os.replace` raises): no `.pgn`, no `.part`, the error is reported, the next run saves everything.
* A failing `--overwrite` keeps the old content.
* Ctrl+C during the write removes the `.part` file.
* A `.part` file from a crash is overwritten.
* Mutation check: plain `write_bytes` again / `.part` not removed: tests fail.
