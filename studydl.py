#!/usr/bin/env python3
"""studydl - save your Lichess studies as PGN files on your computer.

Uses only the Python standard library. See plans/done/1-save-studies.md and
lichess-apis.md for the API endpoints used.
"""

import argparse
import csv
import http.client
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

VERSION = "0.2.0"
BASE_URL = "https://lichess.org"
TOKEN_ENV = "LICHESS_PAT"
TOKEN_DOC_URL = (
    "https://github.com/lichess-org/api-demo/tree/master/example/oauth-personal-token"
)
RATE_LIMIT_WAIT_SECONDS = 60
MAX_RETRIES = 3
NETWORK_RETRIES = 1  # one more try after a timeout
NETWORK_RETRY_WAIT_SECONDS = 5
MAX_NAME_LENGTH = 80
# Linux and Mac allow 255 bytes per file name; "-<id>.pgn.part" needs 18 more, 200 leaves room.
# Windows can also refuse whole paths longer than 260 characters (long paths disabled),
# which depends on the folder of --out, not on this limit.
MAX_NAME_BYTES = 200

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

HELP_EPILOG = """\
examples:
  Show your studies without saving anything:
    studydl.py --dry-run

  Save all your studies into the folder ./studies:
    studydl.py

  Choose interactively which studies to save, into ~/chess/studies:
    studydl.py --interactive --out ~/chess/studies

  Save the studies of another user (private studies are only visible to the owner):
    studydl.py --user SomeUser

  Save your own studies and the studies you are a member of (not owned by you):
    studydl.py --member

  Only the studies with the topic 'Sicilian' (repeat --all-topic to require more topics):
    studydl.py --all-topic Sicilian --dry-run

  Only the studies with the topic 'Sicilian' or 'Najdorf' (OR, repeat --any-topic):
    studydl.py --any-topic Sicilian --any-topic Najdorf --dry-run

  Only the studies without any topic:
    studydl.py --no-topic --dry-run

  Overwrite files that already exist:
    studydl.py --overwrite

  List your studies as CSV (separator ';', opens in Excel), save nothing
  (the folder reports/ of the repository is meant for such lists, git ignores its content):
    studydl.py --list > reports/studies.csv

  The same list as a Markdown table or as JSON, with the studies you are a member of:
    studydl.py --list markdown --member
    studydl.py --list json > reports/studies.json

  Only the studies created since the year 2026 (UTC):
    studydl.py --created-since 2026-01-01

  Only the studies that changed since 2026-11-01, without saving anything:
    studydl.py --changed-since 2026-11-01 --dry-run

interactive mode:
  A numbered list is shown. Answer with numbers and ranges (1,3,5-7),
  'all' for every study, or 'q' to quit without saving.

access token ({env}):
  The tool needs a personal access token with the scope 'study:read' in the
  environment variable {env}. Create one here (see the page for details):
    {doc}
  Then set it before running the tool:
    Linux / Mac (bash, zsh):  export {env}=lip_xxxxxxxx
    Windows (cmd):            set {env}=lip_xxxxxxxx
    Windows (PowerShell):     $env:{env} = "lip_xxxxxxxx"
""".format(env=TOKEN_ENV, doc=TOKEN_DOC_URL)


class StudyDlError(Exception):
    """An error with a message that can be shown to the user as it is."""


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

def api_get(path, token):
    """GET BASE_URL + path with the bearer token and return the body as bytes.

    On HTTP status 429 wait a minute and try again (up to MAX_RETRIES times).
    After a timeout (connect, TLS handshake or read) try once more (NETWORK_RETRIES).
    All other problems are raised as StudyDlError with a helpful message.
    """
    url = BASE_URL + path
    rate_limited = timeouts = 0
    while True:
        request = urllib.request.Request(
            url,
            headers={
                "Authorization": "Bearer " + token,
                "User-Agent": "lichess-tools-studydl",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as err:
            err.close()  # it holds the connection; only the status code is used
            if err.code != 429:
                raise StudyDlError(describe_http_error(err.code, path)) from err
            if rate_limited == MAX_RETRIES:
                raise StudyDlError("Lichess is still rate limiting us. Try again later.") from err
            rate_limited += 1
            print(
                "Lichess asks to slow down (HTTP 429). Waiting {} seconds ...".format(
                    RATE_LIMIT_WAIT_SECONDS
                ),
                file=sys.stderr,
            )
            time.sleep(RATE_LIMIT_WAIT_SECONDS)
        except (OSError, http.client.HTTPException) as err:
            # URLError (no connection), timeouts, broken connections; IncompleteRead is no OSError
            if _is_timeout(err) and timeouts < NETWORK_RETRIES:
                timeouts += 1
                print(
                    "Lichess did not answer in time. Trying again in {} seconds ...".format(
                        NETWORK_RETRY_WAIT_SECONDS
                    ),
                    file=sys.stderr,
                )
                time.sleep(NETWORK_RETRY_WAIT_SECONDS)
                continue
            if isinstance(err, urllib.error.URLError):
                raise StudyDlError(
                    "Cannot reach Lichess ({}). Check your internet connection.".format(
                        err.reason
                    )
                ) from err
            raise StudyDlError("Network problem while calling Lichess: {}".format(err)) from err


def _is_timeout(err):
    """True for a timeout, also when urllib wraps it (handshake: URLError(reason=TimeoutError))."""
    return isinstance(err, TimeoutError) or isinstance(getattr(err, "reason", None), TimeoutError)


def describe_http_error(code, path):
    if code == 401:
        return (
            "Lichess rejected the token (HTTP 401). Check that {env} contains a valid, "
            "not revoked token. See {doc}".format(env=TOKEN_ENV, doc=TOKEN_DOC_URL)
        )
    if code == 403:
        return (
            "Lichess denied access (HTTP 403). The token needs the scope 'study:read'. "
            "See {doc}".format(doc=TOKEN_DOC_URL)
        )
    if code == 404:
        return "Not found (HTTP 404): {}. Check the user name or study id.".format(path)
    if code == 429:
        return "Lichess is still rate limiting us (HTTP 429). Try again later."
    return "Lichess answered with HTTP {} for {}.".format(code, path)


# --------------------------------------------------------------------------
# API calls
# --------------------------------------------------------------------------

def get_account_username(token, get=api_get):
    """GET /api/account -> username of the token owner."""
    try:
        data = json.loads(get("/api/account", token).decode("utf-8"))
        return data["username"]
    except (ValueError, KeyError, TypeError) as err:
        raise StudyDlError("Unexpected answer from /api/account: no user name found.") from err


def parse_ndjson(text):
    """Parse newline delimited JSON into a list of dicts (empty lines are skipped)."""
    result = []
    # Only "\n" ends a record: splitlines() would also split at U+2028 and U+2029,
    # which JSON allows unescaped inside strings (strip() removes a "\r").
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            result.append(json.loads(line))
        except ValueError as err:
            raise StudyDlError("Cannot read line {} of the Lichess answer.".format(number)) from err
    return result


def list_studies(username, token, get=api_get, with_topics=False):
    """GET /api/study/by/{username} -> list of dicts with id, name, createdAt, updatedAt
    (and topics, a list of strings, if with_topics)."""
    path = "/api/study/by/" + urllib.parse.quote(username, safe="")
    return _check_studies(parse_ndjson(get(_with_topics_query(path, with_topics), token).decode("utf-8")))


def list_member_studies(token, get=api_get, with_topics=False):
    """GET /api/study/member -> studies the token's user is a member of (owned ones left out)."""
    path = _with_topics_query("/api/study/member", with_topics)
    return _check_studies(parse_ndjson(get(path, token).decode("utf-8")))


def _with_topics_query(path, with_topics):
    return path + "?topics=true" if with_topics else path


def _check_studies(studies):
    for study in studies:
        if not isinstance(study, dict) or "id" not in study or "name" not in study:
            raise StudyDlError("Unexpected answer from Lichess: a study has no id or name.")
    return studies


def merge_studies(owned, members):
    """Owned studies first (in their order), then the member studies whose id is not
    in the list yet. Each study id appears only once."""
    seen = {study["id"] for study in owned}
    result = list(owned)
    for study in members:
        if study["id"] not in seen:
            seen.add(study["id"])
            result.append(study)
    return result


def download_study(study_id, token, get=api_get):
    """GET /api/study/{studyId}.pgn -> PGN of all chapters as bytes."""
    return get("/api/study/{}.pgn".format(urllib.parse.quote(study_id, safe="")), token)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *("COM{}".format(i) for i in range(1, 10)),
    *("LPT{}".format(i) for i in range(1, 10)),
}


def safe_filename(name, max_length=MAX_NAME_LENGTH, max_bytes=MAX_NAME_BYTES):
    """Make a study name usable as part of a file name on Linux, Mac and Windows.

    At most max_length characters and max_bytes bytes in UTF-8 (whichever is shorter).
    """
    cleaned = _INVALID_CHARS.sub("_", name).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)[:max_length]
    # Cut the UTF-8 bytes; errors="ignore" drops a character that the cut would split.
    cleaned = cleaned.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore").rstrip(" .")
    if not cleaned:
        return "study"
    if cleaned.split(".")[0].upper() in _WINDOWS_RESERVED:
        cleaned = "_" + cleaned
    return cleaned


def study_filename(study):
    return "{}-{}.pgn".format(safe_filename(study["name"]), study["id"])


def format_date(milliseconds):
    if not isinstance(milliseconds, (int, float)):
        return "?"
    moment = datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc)
    return moment.strftime("%Y-%m-%d")


def format_study_line(number, width, study):
    return "{:>{w}}. {}  [{}, updated {}]".format(
        number, study["name"], study["id"], format_date(study.get("updatedAt")), w=width
    )


_SINCE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


LIST_FORMATS = ("csv", "markdown", "json")
LIST_FIELDS = ("id", "name", "created", "updated", "topics", "source", "url")


def format_iso(milliseconds):
    """Epoch milliseconds -> ISO 8601 in UTC (2026-11-28T10:15:00Z), "" if missing."""
    if isinstance(milliseconds, bool) or not isinstance(milliseconds, (int, float)):
        return ""
    moment = datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def list_records(studies, owned_ids):
    """One dict per study with the fields of LIST_FIELDS (topics as a list)."""
    records = []
    for study in studies:
        topics = study.get("topics")
        topics = [t for t in topics if isinstance(t, str)] if isinstance(topics, list) else []
        study_id = str(study["id"])
        records.append({
            "id": study_id,
            "name": str(study["name"]),
            "created": format_iso(study.get("createdAt")),
            "updated": format_iso(study.get("updatedAt")),
            "topics": topics,
            "source": "owned" if study["id"] in owned_ids else "member",
            "url": "{}/study/{}".format(BASE_URL, study_id),
        })
    return records


def _markdown_cell(value):
    return re.sub(r"\s*[\r\n]+\s*", " ", value).replace("|", "\\|")


def format_list(records, fmt):
    """The list of --list as text: csv (';', byte order mark, CRLF), markdown or json."""
    if fmt == "json":
        return json.dumps(records, ensure_ascii=False, indent=2) + "\n"
    rows = [[", ".join(r[f]) if f == "topics" else r[f] for f in LIST_FIELDS] for r in records]
    if fmt == "markdown":
        lines = ["| " + " | ".join(LIST_FIELDS) + " |", "|" + "---|" * len(LIST_FIELDS)]
        lines += ["| " + " | ".join(_markdown_cell(v) for v in row) + " |" for row in rows]
        return "\n".join(lines) + "\n"
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(LIST_FIELDS)
    writer.writerows(rows)
    return "\ufeff" + buffer.getvalue()  # the byte order mark makes Excel read UTF-8


def write_stdout_utf8(text):
    """Write the list as UTF-8 bytes, whatever the encoding of the console is."""
    sys.stdout.flush()
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is None:
        sys.stdout.write(text)
    else:
        buffer.write(text.encode("utf-8"))
        buffer.flush()


def parse_since_date(text):
    """Parse a yyyy-mm-dd filter date, meaning 00:00:00 UTC of that day.

    Returns epoch milliseconds (the type the argparse options use). A wrong
    value raises argparse.ArgumentTypeError, which argparse reports as a
    usage error (exit code 2).
    """
    if _SINCE_DATE.match(text):
        try:
            moment = datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:  # for example 2026-02-30
            pass
        else:
            return int(moment.timestamp() * 1000)
    raise argparse.ArgumentTypeError(
        "expected a date as yyyy-mm-dd (for example 2026-11-24), got {!r}".format(text)
    )


def filter_studies(studies, created_since=None, changed_since=None,
                   all_topics=None, any_topics=None, no_topics=False):
    """Keep the studies created at/after created_since and updated at/after
    changed_since (epoch milliseconds UTC; a None condition is skipped), and
    the topic conditions (case-insensitive; a study without a topics field has none):
      all_topics: the study has every one of these topics,
      any_topics: the study has at least one of these topics,
      no_topics:  the study has no topic at all.

    The original order is kept. A study whose relevant field is missing or not
    a number drops out (defensive; the API documents both fields as required).
    """
    result = []
    for study in studies:
        if created_since is not None and not _at_or_after(study.get("createdAt"), created_since):
            continue
        if changed_since is not None and not _at_or_after(study.get("updatedAt"), changed_since):
            continue
        have = _topics_of(study)
        if all_topics and not all(topic.casefold() in have for topic in all_topics):
            continue
        if any_topics and not any(topic.casefold() in have for topic in any_topics):
            continue
        if no_topics and have:
            continue
        result.append(study)
    return result


def _topics_of(study):
    value = study.get("topics")
    if not isinstance(value, list):
        return set()
    return {t.casefold() for t in value if isinstance(t, str)}


TOPIC_MIN_LENGTH = 2  # the same limits as Lichess uses for study topics
TOPIC_MAX_LENGTH = 50


def parse_topic(text):
    """Parse a --topic value: surrounding spaces are removed, the length must be 2 to 50."""
    topic = text.strip()
    if not TOPIC_MIN_LENGTH <= len(topic) <= TOPIC_MAX_LENGTH:
        raise argparse.ArgumentTypeError(
            "a topic has {} to {} characters, got {!r}".format(
                TOPIC_MIN_LENGTH, TOPIC_MAX_LENGTH, text)
        )
    return topic


def _at_or_after(value, cutoff):
    return isinstance(value, (int, float)) and value >= cutoff


def parse_selection(text, count):
    """Parse the answer in interactive mode.

    Returns a sorted list of 0-based indexes, or None if the user wants to quit.
    Raises ValueError (with a message for the user) if the answer is invalid.
    """
    text = text.strip().lower()
    if text in ("q", "quit"):
        return None
    if text == "all":
        return list(range(count))
    if not text:
        raise ValueError("Please enter numbers (e.g. 1,3,5-7), 'all' or 'q'.")
    selected = set()
    for part in text.split(","):
        part = part.strip()
        match = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", part)
        if not match:
            raise ValueError("Cannot understand '{}'. Use e.g. 1,3,5-7.".format(part))
        first = int(match.group(1))
        last = int(match.group(2)) if match.group(2) else first
        if first > last:
            raise ValueError("The range '{}' is the wrong way around.".format(part))
        if first < 1 or last > count:
            raise ValueError("Numbers must be between 1 and {}.".format(count))
        selected.update(range(first - 1, last))
    return sorted(selected)


def choose_interactively(studies, input_fn=input, output=print):
    """Show the numbered list and ask until the answer is valid. None means quit."""
    width = len(str(len(studies)))
    for number, study in enumerate(studies, start=1):
        output(format_study_line(number, width, study))
    while True:
        try:
            answer = input_fn("Which studies to save? (e.g. 1,3,5-7 / all / q): ")
        except EOFError:
            return None
        try:
            indexes = parse_selection(answer, len(studies))
        except ValueError as err:
            output(str(err))
            continue
        if indexes is None:
            return None
        return [studies[i] for i in indexes]


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(
        prog="studydl.py",
        description=(
            "Save your Lichess studies as PGN files on your computer. "
            "Each study becomes one file (with all its chapters)."
        ),
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--user",
        metavar="NAME",
        help="user whose studies are saved (default: the owner of the access token)",
    )
    parser.add_argument(
        "--type",
        choices=["own"],
        default="own",
        help="which studies to save; only 'own' (studies created by the user) "
        "is available at the moment (default: own)",
    )
    parser.add_argument(
        "--all-topic",
        metavar="TOPIC",
        action="append",
        type=parse_topic,
        help="only studies that have this topic (case-insensitive, 2 to 50 characters); "
        "repeat the option to require several topics, a study must have all of them (AND)",
    )
    parser.add_argument(
        "--any-topic",
        metavar="TOPIC",
        action="append",
        type=parse_topic,
        help="only studies that have at least one of these topics (case-insensitive, "
        "2 to 50 characters); repeat the option to give several topics (OR)",
    )
    parser.add_argument(
        "--no-topic",
        action="store_true",
        help="only studies that have no topic at all",
    )
    parser.add_argument(
        "--member",
        action="store_true",
        help="also save the studies you are a member of, not only your own ones "
        "(only for your own account, cannot be combined with --user)",
    )
    parser.add_argument(
        "--out",
        metavar="DIR",
        default="studies",
        help="folder where the PGN files are written, created if missing "
        "(default: ./studies)",
    )
    parser.add_argument(
        "--created-since",
        metavar="DATE",
        type=parse_since_date,
        help="only studies created on this date or later (yyyy-mm-dd, UTC)",
    )
    parser.add_argument(
        "--changed-since",
        metavar="DATE",
        type=parse_since_date,
        help="only studies updated on this date or later, using the study list "
        "field updatedAt (yyyy-mm-dd, UTC)",
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="show the studies as a numbered list and ask which ones to save",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="only show which studies would be saved, write nothing",
    )
    parser.add_argument(
        "--list",
        nargs="?",
        const="csv",
        choices=LIST_FORMATS,
        metavar="FORMAT",
        help="write the studies as a list to standard output instead of saving them: "
        "csv (the default, separator ';', for Excel), markdown or json. "
        "Columns: id, name, created, updated, topics, source, url",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace files that already exist (default: skip them)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s " + VERSION,
        help="show the version of studydl and exit",
    )
    return parser


def write_atomically(target, data):
    """Write data so that target is either complete or unchanged, never half written.

    The bytes go to "<target>.part" first and are flushed to the disk, then the file is
    renamed (os.replace is atomic on Linux, Mac and Windows). If anything fails, also
    Ctrl+C, the .part file is removed and an existing target keeps its old content.
    A .part file left over from a crash is simply overwritten.
    """
    part = target.with_name(target.name + ".part")
    try:
        with open(part, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(part, target)
    except BaseException:
        try:
            part.unlink()
        except OSError:
            pass
        raise


def run(args, token, get=api_get, input_fn=input, output=print, write_list=write_stdout_utf8):
    """Do the work. Returns the exit code. Raises StudyDlError on fatal problems."""
    username = args.user or get_account_username(token, get)
    topic_filter = bool(args.all_topic or args.any_topic or args.no_topic)
    # the topics are only fetched when they are needed; the list always shows them
    with_topics = topic_filter or bool(args.list)
    owned = list_studies(username, token, get, with_topics)
    studies = owned
    if args.member:
        studies = merge_studies(owned, list_member_studies(token, get, with_topics))
    owned_ids = {study["id"] for study in owned}
    if not studies:
        output("No studies found for {}.".format(username))
        if args.list:
            write_list(format_list([], args.list))
        return EXIT_OK
    if args.created_since is not None or args.changed_since is not None or topic_filter:
        total = len(studies)
        studies = filter_studies(studies, args.created_since, args.changed_since,
                                 args.all_topic, args.any_topic, args.no_topic)
        if not studies:
            output("No studies of {} match the filter.".format(username))
            if args.list:
                write_list(format_list([], args.list))
            return EXIT_OK
        output("Found {} of {} studies of {} matching the filter.".format(
            len(studies), total, username))
    elif args.member:
        output("Found {} studies of {}: {} owned, {} as member.".format(
            len(studies), username, len(owned), len(studies) - len(owned)))
    else:
        output("Found {} studies of {}.".format(len(studies), username))

    if args.list:
        write_list(format_list(list_records(studies, owned_ids), args.list))
        return EXIT_OK

    if args.interactive:
        studies = choose_interactively(studies, input_fn, output)
        if studies is None:
            output("Nothing selected, nothing saved.")
            return EXIT_OK
    elif args.dry_run:
        width = len(str(len(studies)))
        for number, study in enumerate(studies, start=1):
            output(format_study_line(number, width, study))

    out_dir = Path(args.out).expanduser()  # the shell does not expand --out=~/x
    saved = skipped = failed = 0
    for study in studies:
        target = out_dir / study_filename(study)
        if target.exists() and not args.overwrite:
            output("{} (exists): {}".format("Would skip" if args.dry_run else "Skipped", target))
            skipped += 1
            continue
        if args.dry_run:
            output("Would save {}".format(target))
            saved += 1
            continue
        try:
            pgn = download_study(study["id"], token, get)
            out_dir.mkdir(parents=True, exist_ok=True)
            write_atomically(target, pgn)
        except StudyDlError as err:
            print("Failed {} ({}): {}".format(study["id"], study["name"], err), file=sys.stderr)
            failed += 1
            continue
        except OSError as err:
            print("Cannot write {}: {}".format(target, err), file=sys.stderr)
            failed += 1
            continue
        output("Saved: {}".format(target))
        saved += 1

    if args.dry_run:
        output("Dry run: {} would be saved, {} skipped, nothing written.".format(saved, skipped))
        return EXIT_OK
    output("Done: {} saved, {} skipped, {} failed.".format(saved, skipped, failed))
    return EXIT_FAILED if failed else EXIT_OK


def main(argv=None, get=api_get, input_fn=input, environ=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.member and args.user is not None:
        parser.error("--member shows your own memberships, so it cannot be combined with --user")
    if args.no_topic and (args.all_topic or args.any_topic):
        parser.error("--no-topic cannot be combined with --all-topic or --any-topic")
    if args.list and args.interactive:
        parser.error("--list only lists the studies, it cannot be combined with --interactive")
    if args.list and args.overwrite:
        parser.error("--list writes no files, so --overwrite has no meaning")
    environ = os.environ if environ is None else environ
    token = environ.get(TOKEN_ENV, "").strip()
    if not token:
        print(
            "Error: the environment variable {env} is not set.\n"
            "studydl needs a personal access token with the scope 'study:read'.\n"
            "Create one as described here: {doc}\n"
            "Then set it, for example:\n"
            "  Linux / Mac:         export {env}=lip_xxxxxxxx\n"
            "  Windows (cmd):       set {env}=lip_xxxxxxxx\n"
            "  Windows (PowerShell): $env:{env} = \"lip_xxxxxxxx\"\n"
            "Run 'studydl.py --help' for more information.".format(
                env=TOKEN_ENV, doc=TOKEN_DOC_URL
            ),
            file=sys.stderr,
        )
        return EXIT_USAGE
    try:
        # In list mode standard output holds only the list, the messages go to standard error.
        output = (lambda line: print(line, file=sys.stderr)) if args.list else print
        return run(args, token, get, input_fn, output)
    except StudyDlError as err:
        print("Error: {}".format(err), file=sys.stderr)
        return EXIT_FAILED
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return EXIT_FAILED


def configure_output_streams(streams=None):
    """Make the output readable for every study name.

    Output that goes to a file or a pipe (not a console) is written in UTF-8: on Windows it
    would otherwise use the ANSI code page (for example cp1252), and names in other scripts
    would become "?". A console keeps its encoding (Python shows Unicode there), and a
    character it cannot show is replaced instead of ending the program.
    """
    for stream in (sys.stdout, sys.stderr) if streams is None else streams:
        if not hasattr(stream, "reconfigure"):
            continue
        try:
            console = stream.isatty()
        except (OSError, ValueError):
            console = False
        if console:
            stream.reconfigure(errors="replace")
        else:
            stream.reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    configure_output_streams()
    sys.exit(main())
