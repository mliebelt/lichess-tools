# #8 studydl: limit the file name in bytes, not only in characters

Decided with the owner on 2026-12-03 (together with #6 and #12, one pull request per ticket).

## Problem

`safe_filename` cut the study name at 80 characters, and `study_filename` adds `-<id>.pgn`. Linux and Mac allow 255
**bytes** per file name. With 4-byte UTF-8 characters (emoji) a long name gave 338 bytes including `.part` (#6), and
saving failed with "File name too long" (checked on Linux).

## Solution

* The name is cut at 80 characters **and** at 200 bytes of UTF-8 (`MAX_NAME_BYTES`), whichever is shorter.
* The byte cut never splits a character (`decode("utf-8", errors="ignore")` drops an incomplete one at the end).
* With `-<id>.pgn.part` (18 bytes) the longest file name is 218 bytes, below 255.
* Examples: 50 emoji, 66 Chinese characters, 80 umlauts (unchanged).

## Known limit (not changed)

Windows can refuse whole **paths** longer than 260 characters when long path support is disabled. That depends on the
folder given with `--out`, not on the file name. A deep `--out` folder on Windows can still lead to "Cannot write ...".

## Tests

* Emoji name: at most 200 bytes, 50 whole emoji.
* Chinese name: cut between characters (66 of 80).
* Names below the limit stay unchanged.
* The whole file name with `.part` fits 255 bytes; a real file with that name could be created on Linux.
* Mutation check: without the byte cut 3 tests fail; the old name is rejected by the file system (338 bytes).
