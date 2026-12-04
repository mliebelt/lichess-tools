# Overview

I got yesterday the idea (in a workhop I held about Lichess) to provide some tools to allow something on Lichess that is not easily doable without some techncial background. It therefore bridges the gap between the knowledable API nerd and the normal chess player that uses a computer, but does not know all the options available.

This repository tries the following:

* Provide small, self-contained tools that work out of the box with minimal installation.
* The tools shall fullfil a purpose, so solve a problem to a user.
* The documentation to each tool is "exhaustive" (good enough) to be used. I want to try to have at least the following established:
  * All tools have one command (from the command line to be used) that have a command line interface.
  * That interface displays a help information, if asked for (option `--help`).
  * All possibilities are available through command line options then.

## How to do it

* I want to do all development with the help of LLMs.
* The tools will mainly consist in python scripts and bash/shell scripts as wrapper (if helpful).
* All ideas will be first developed as Github tickets, and given as they are to the LLM then.

## Tools

All tools need Python 3.11 or newer and nothing else. CI tests 3.11 and always the newest stable Python. They work the same on Linux, Mac and Windows.

### studydl.py – save your studies

Saves your Lichess studies as PGN files, one file per study (with all its chapters).

#### How to use it?

The file `studydl.py` is all you need. There is nothing to install and no additional library: it uses only the Python
standard library (Python 3.11 or newer). Put the file anywhere, set the token (see [Access token](#access-token)) and
run it with `python studydl.py`. The documentation is this page and the built-in help (`python studydl.py --help`), so
you can read it online and need not keep it next to the script.

##### Installation

Either of the following is enough:

* **Download a release** from the [releases page](https://github.com/mliebelt/lichess-tools/releases) (the source code
  as `.zip` or `.tar.gz`). It contains the script together with the complete documentation, the tests and the plans.
* **Download only the file** `studydl.py`, the newest version from the `main` branch (a release has a fixed version;
  replace `main` by a tag such as `v0.2.0` to get exactly that one):

```
curl -O https://raw.githubusercontent.com/mliebelt/lichess-tools/main/studydl.py                  # Linux / Mac
Invoke-WebRequest https://raw.githubusercontent.com/mliebelt/lichess-tools/main/studydl.py -OutFile studydl.py   # Windows PowerShell
```

In the browser: open [studydl.py](https://github.com/mliebelt/lichess-tools/blob/main/studydl.py) on GitHub and use
"Download raw file". `python studydl.py --version` shows which version you have.

Then run the commands below.


```
python studydl.py --dry-run                         # show what would be saved
python studydl.py                                   # save all own studies into ./studies
python studydl.py --interactive --out ~/chess       # choose from a numbered list (1,3,5-7 / all / q)
python studydl.py --user SomeUser                   # studies of another user (public ones only)
python studydl.py --created-since 2026-01-01        # only studies created on that day (UTC) or later
python studydl.py --changed-since 2026-11-01 -n     # only studies changed since then (UTC), show only
python studydl.py --member                          # your own studies plus those you are a member of
python studydl.py --all-topic Sicilian -n           # only studies with that topic (repeat --all-topic for more, all must match)
python studydl.py --any-topic Sicilian --any-topic Najdorf -n   # studies with at least one of the topics
python studydl.py --no-topic -n                  # only studies without any topic
python studydl.py --list > reports/studies.csv      # list as CSV (separator ;, for Excel), save nothing
python studydl.py --list markdown --member          # the list as a Markdown table, with member studies
python studydl.py --list json > reports/studies.json   # the list as JSON
python studydl.py --help                            # all options with examples
python studydl.py --version                         # show the version
```

`--list` writes one line per study with the columns `id`, `name`, `created`, `updated` (UTC), `topics`, `source`
(`owned` or `member`) and `url` to standard output; the messages go to standard error. The filters work the same way
as for saving.

Existing files are skipped, use `--overwrite` to replace them. All options of [ticket #2](https://github.com/mliebelt/lichess-tools/issues/2) are available now.

#### What is saved where

| What | Where | In git? |
|---|---|---|
| PGN files of the studies | `studies/` (default of `--out`), or the folder given with `--out` | no, `studies/` is ignored |
| Lists of `--list` | standard output; save them with `>` into `reports/` | no, the folder is in the repository, its content is ignored (`reports/.gitignore`) |

The lists and the PGN files contain your study titles. In these places git ignores them, so they cannot be committed
by accident; this is also true for lists saved directly in the repository folder as `studies.csv`, `studies.md` or
`studies.json`. A different `--out` folder inside the repository is not protected. Example:

```
python studydl.py --list > reports/studies.csv                 # all your studies, open it in Excel or LibreOffice
python studydl.py --list markdown --member > reports/studies.md   # with the studies you are a member of
```

On Windows (cmd) write the path with a backslash: `python studydl.py --list > reports\studies.csv`.

## Access token

The tools that talk to Lichess read a personal access token from the environment variable `LICHESS_PAT`.
`studydl.py` needs the scope `study:read`. How to create a token:
https://github.com/lichess-org/api-demo/tree/master/example/oauth-personal-token

```
export LICHESS_PAT=lip_xxxxxxxx            # Linux / Mac
set LICHESS_PAT=lip_xxxxxxxx               # Windows cmd
$env:LICHESS_PAT = "lip_xxxxxxxx"          # Windows PowerShell
```

Never commit the token.

## Tests

```
python -m unittest discover -s tests       # unit tests; live tests are skipped without LICHESS_PAT
LICHESS_PAT=lip_xxxxxxxx python -m unittest discover -s tests   # including tests against Lichess
uvx ruff check .                           # lint check as in CI (rules in ruff.toml), or: pip install ruff
```

The Lichess API facts used by the tools are collected in [lichess-apis.md](lichess-apis.md), the plan per ticket is in
[plans/](plans/).
