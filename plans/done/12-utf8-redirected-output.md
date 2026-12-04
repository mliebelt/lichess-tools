# #12 studydl: redirected output in UTF-8 (no "?" for names on Windows)

Decided with the owner on 2026-12-03 (together with #6 and #8, one pull request per ticket): switch to UTF-8.

## Problem

At start `studydl.py` set `errors="replace"` on standard output and standard error. That avoided a crash, but where
the output encoding cannot show a character, it was printed as `?`. On Windows, output redirected to a file or a pipe
uses the ANSI code page (for example cp1252), so study names in other scripts (Russian, Chinese, ...) became
unreadable in the list of `--dry-run`, the interactive selection and the messages. The PGN files and the output of
`--list` (written as UTF-8 bytes since #15) were not affected. CI never showed it: the workflow sets `PYTHONUTF8=1`.

## Solution

* New function `configure_output_streams()`, called at start:
  * a stream that is **not** a console (file or pipe): `reconfigure(encoding="utf-8", errors="replace")`;
  * a console: `reconfigure(errors="replace")` as before. Python shows Unicode in the Windows console; a character
    the font cannot show is replaced instead of ending the program.
* Rejected: only documenting `PYTHONUTF8=1` (users would have to know it), "won't fix".

## Tests

* A subprocess with `PYTHONIOENCODING=ascii` (stands in for a non-UTF-8 pipe) and `PYTHONUTF8=0` (CI sets it to 1)
  prints `Ä中` to both streams: the bytes are UTF-8. The test is meaningful on every operating system.
* Console: only `errors="replace"`; redirected stream: UTF-8.
* Mutation check: old behaviour again: `'??' != 'Ä中'`, 2 tests fail.
