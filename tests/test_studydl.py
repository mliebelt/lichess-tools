"""Unit tests for studydl.py. They need no network access."""

import argparse
import contextlib
import csv
import http.client
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import studydl  # noqa: E402

# The dates sit on different UTC days (2023-01-10 ... 2023-10-10, midnight), so
# one yyyy-mm-dd cutoff on the command line can match only some of the studies.
STUDIES = [
    {"id": "aaaaaaaa", "name": "Openings: Sicilian", "createdAt": 1673308800000, "updatedAt": 1686355200000},
    {"id": "bbbbbbbb", "name": "Endgames", "createdAt": 1678406400000, "updatedAt": 1691625600000},
    {"id": "cccccccc", "name": "Tactics", "createdAt": 1683676800000, "updatedAt": 1696896000000},
]
NDJSON = "\n".join(json.dumps(s) for s in STUDIES) + "\n"


class FakeApi:
    """Replaces studydl.api_get and records the calls."""

    def __init__(self, fail_ids=(), members=(), studies=STUDIES):
        self.calls = []
        self.fail_ids = set(fail_ids)
        self.members = list(members)
        self.body = "".join(json.dumps(s) + "\n" for s in studies).encode("utf-8")

    def __call__(self, path, token):
        self.calls.append(path)
        if path == "/api/account":
            return b'{"id": "me", "username": "Me"}'
        if path.startswith("/api/study/by/"):
            return self.body
        if path.split("?")[0] == "/api/study/member":
            return "".join(json.dumps(s) + "\n" for s in self.members).encode("utf-8")
        if path.endswith(".pgn"):
            study_id = path.rsplit("/", 1)[1][:-4]
            if study_id in self.fail_ids:
                raise studydl.StudyDlError("boom")
            return ("[Event \"x\"]\n\n1. e4 *\n").encode("utf-8")
        raise AssertionError("unexpected path " + path)


def parse(argv):
    return studydl.build_parser().parse_args(argv)


class ParseSelectionTest(unittest.TestCase):
    def test_numbers_and_ranges(self):
        self.assertEqual(studydl.parse_selection("1,3,5-7", 8), [0, 2, 4, 5, 6])

    def test_spaces_and_duplicates(self):
        self.assertEqual(studydl.parse_selection(" 2 , 2, 1 - 2 ", 3), [0, 1])

    def test_all(self):
        self.assertEqual(studydl.parse_selection("ALL", 3), [0, 1, 2])

    def test_quit(self):
        self.assertIsNone(studydl.parse_selection("q", 3))
        self.assertIsNone(studydl.parse_selection("Quit", 3))

    def test_invalid(self):
        for text in ["", "abc", "0", "4", "3-1", "1,,2", "1-9", "-1"]:
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    studydl.parse_selection(text, 3)


class SafeFilenameTest(unittest.TestCase):
    def test_invalid_characters_replaced(self):
        self.assertEqual(studydl.safe_filename('a<b>c:d"e/f\\g|h?i*j'), "a_b_c_d_e_f_g_h_i_j")

    def test_trailing_dots_and_spaces(self):
        self.assertEqual(studydl.safe_filename("name. . "), "name")

    def test_empty_becomes_study(self):
        self.assertEqual(studydl.safe_filename("  "), "study")
        self.assertEqual(studydl.safe_filename("..."), "study")

    def test_windows_reserved(self):
        self.assertEqual(studydl.safe_filename("con"), "_con")
        self.assertEqual(studydl.safe_filename("LPT1"), "_LPT1")

    def test_length_limit(self):
        self.assertLessEqual(len(studydl.safe_filename("x" * 500)), studydl.MAX_NAME_LENGTH)

    def test_byte_limit_with_emoji(self):
        name = studydl.safe_filename("\U0001F600" * 100)  # 4 bytes each
        self.assertLessEqual(len(name.encode("utf-8")), studydl.MAX_NAME_BYTES)
        self.assertEqual(name, "\U0001F600" * 50)  # no character is split

    def test_byte_limit_cuts_between_characters(self):
        name = studydl.safe_filename("\u4e2d" * 80)  # 3 bytes each: 240 bytes
        self.assertEqual(name, "\u4e2d" * 66)  # 198 bytes, a 67th would need 201

    def test_names_below_the_byte_limit_are_unchanged(self):
        name = "\u00e4" * 80  # 160 bytes
        self.assertEqual(studydl.safe_filename(name), name)

    def test_whole_file_name_fits_255_bytes(self):
        study = {"id": "abcdefgh", "name": "\U0001F600" * 100}
        part = studydl.study_filename(study) + ".part"
        self.assertLessEqual(len(part.encode("utf-8")), 255)

    def test_keeps_unicode(self):
        self.assertEqual(studydl.safe_filename("Endspiel Türme"), "Endspiel Türme")

    def test_study_filename_contains_id(self):
        self.assertEqual(studydl.study_filename(STUDIES[0]), "Openings_ Sicilian-aaaaaaaa.pgn")


class NdjsonTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(studydl.parse_ndjson(NDJSON), STUDIES)

    def test_empty_lines_skipped(self):
        self.assertEqual(studydl.parse_ndjson('\n{"a": 1}\n\n'), [{"a": 1}])

    def test_unicode_line_separators_inside_strings(self):
        text = '{"name": "a\u2028b\u2029c\x85d"}\r\n{"a": 1}\n'
        self.assertEqual(studydl.parse_ndjson(text), [{"name": "a\u2028b\u2029c\x85d"}, {"a": 1}])

    def test_bad_line(self):
        with self.assertRaises(studydl.StudyDlError) as ctx:
            studydl.parse_ndjson('{"a": 1}\nnot json\n')
        self.assertIn("line 2", str(ctx.exception))

    def test_list_studies_encodes_user_name(self):
        api = FakeApi()
        self.assertEqual(studydl.list_studies("Some User", "tok", api), STUDIES)
        self.assertEqual(api.calls, ["/api/study/by/Some%20User"])

    def test_list_studies_requires_id_and_name(self):
        def get(path, token):
            return b'{"id": "x"}\n'
        with self.assertRaises(studydl.StudyDlError):
            studydl.list_studies("me", "tok", get)

    def test_list_studies_rejects_records_that_are_no_objects(self):
        for line in (b'42\n', b'"id name"\n', b'["id", "name"]\n', b'null\n'):
            with self.subTest(line=line):
                with self.assertRaises(studydl.StudyDlError):
                    studydl.list_studies("me", "tok", lambda path, token, line=line: line)


class HttpErrorTest(unittest.TestCase):
    def test_messages(self):
        self.assertIn("401", studydl.describe_http_error(401, "/p"))
        self.assertIn("study:read", studydl.describe_http_error(403, "/p"))
        self.assertIn("/p", studydl.describe_http_error(404, "/p"))
        self.assertIn("500", studydl.describe_http_error(500, "/p"))

    def _http_error(self, code):
        # An empty body (not None) so that close() works on all Python versions.
        err = urllib.error.HTTPError("https://lichess.org/p", code, "msg", {}, io.BytesIO())
        self.addCleanup(err.close)
        return err

    def test_api_get_maps_http_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=self._http_error(403)):
            with self.assertRaises(studydl.StudyDlError) as ctx:
                studydl.api_get("/p", "tok")
        self.assertIn("study:read", str(ctx.exception))

    def test_api_get_closes_http_error(self):
        body = io.BytesIO(b"Unauthorized")
        err = urllib.error.HTTPError("https://lichess.org/p", 401, "msg", {}, body)
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(studydl.StudyDlError):
                studydl.api_get("/p", "tok")
        self.assertTrue(body.closed)

    def _ok_response(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"ok"
        return response

    def test_api_get_retries_once_after_read_timeout(self):
        effects = [TimeoutError("The read operation timed out"), self._ok_response()]
        with mock.patch("urllib.request.urlopen", side_effect=effects) as urlopen, \
                mock.patch("time.sleep") as sleep, contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(studydl.api_get("/p", "tok"), b"ok")
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(studydl.NETWORK_RETRY_WAIT_SECONDS)
        self.assertIn("did not answer in time", err.getvalue())

    def test_api_get_retries_handshake_timeout_inside_url_error(self):
        handshake = urllib.error.URLError(TimeoutError("_ssl.c:1015: The handshake operation timed out"))
        with mock.patch("urllib.request.urlopen", side_effect=[handshake, self._ok_response()]), \
                mock.patch("time.sleep"), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(studydl.api_get("/p", "tok"), b"ok")

    def test_api_get_gives_up_after_second_timeout(self):
        effects = [TimeoutError("timed out"), urllib.error.URLError(TimeoutError("timed out"))]
        with mock.patch("urllib.request.urlopen", side_effect=effects) as urlopen, \
                mock.patch("time.sleep"), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(studydl.StudyDlError) as ctx:
                studydl.api_get("/p", "tok")
        self.assertEqual(urlopen.call_count, 2)
        self.assertIn("internet", str(ctx.exception))

    def test_api_get_no_retry_for_other_network_errors(self):
        for error in (urllib.error.URLError("no route"), ConnectionResetError("reset"),
                      http.client.IncompleteRead(b"x", 5)):
            with self.subTest(error=error):
                with mock.patch("urllib.request.urlopen", side_effect=error) as urlopen, \
                        mock.patch("time.sleep") as sleep:
                    with self.assertRaises(studydl.StudyDlError):
                        studydl.api_get("/p", "tok")
                self.assertEqual(urlopen.call_count, 1)
                sleep.assert_not_called()

    def test_api_get_network_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("no route")):
            with self.assertRaises(studydl.StudyDlError) as ctx:
                studydl.api_get("/p", "tok")
        self.assertIn("internet", str(ctx.exception))

    def test_api_get_sends_bearer_token(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"ok"
        with mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            self.assertEqual(studydl.api_get("/p", "secret"), b"ok")
        request = urlopen.call_args[0][0]
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        self.assertEqual(request.full_url, "https://lichess.org/p")

    def test_api_get_retries_on_429(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"ok"
        effects = [self._http_error(429), response]
        with mock.patch("urllib.request.urlopen", side_effect=effects), \
                mock.patch("time.sleep") as sleep, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(studydl.api_get("/p", "tok"), b"ok")
        sleep.assert_called_once_with(studydl.RATE_LIMIT_WAIT_SECONDS)

    def test_api_get_gives_up_after_retries(self):
        effects = [self._http_error(429)] * (studydl.MAX_RETRIES + 1)
        with mock.patch("urllib.request.urlopen", side_effect=effects), \
                mock.patch("time.sleep"), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(studydl.StudyDlError) as ctx:
                studydl.api_get("/p", "tok")
        self.assertIn("still rate limiting", str(ctx.exception))

    def test_api_get_incomplete_read(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.side_effect = http.client.IncompleteRead(b"[Ev", 100)
        with mock.patch("urllib.request.urlopen", return_value=response):
            with self.assertRaises(studydl.StudyDlError) as ctx:
                studydl.api_get("/p", "tok")
        self.assertIn("Network problem", str(ctx.exception))


class SinceDateTest(unittest.TestCase):
    def test_exact_epoch_milliseconds(self):
        self.assertEqual(studydl.parse_since_date("2026-11-24"), 1795478400000)

    def test_wrong_values_rejected(self):
        for text in ["", "2026-11", "2026-1-5", "2026-11-24-09-15", "2026-11-24T09:00",
                     "24-11-2026", "2026-13-01", "2026-02-30", "today"]:
            with self.subTest(text=text):
                with self.assertRaises(argparse.ArgumentTypeError) as ctx:
                    studydl.parse_since_date(text)
                self.assertIn("yyyy-mm-dd", str(ctx.exception))


class FilterStudiesTest(unittest.TestCase):
    FIXTURE = [
        {"id": "a", "createdAt": 1000, "updatedAt": 4000},
        {"id": "b", "createdAt": 2000, "updatedAt": 3000},
        {"id": "c", "createdAt": 3000, "updatedAt": 2000},
        {"id": "d", "createdAt": 3000},
    ]

    def ids(self, studies):
        return [study["id"] for study in studies]

    def test_created_since_keeps_boundary_and_later(self):
        kept = studydl.filter_studies(self.FIXTURE, created_since=2000)
        self.assertEqual(self.ids(kept), ["b", "c", "d"])

    def test_changed_since_keeps_boundary_and_later(self):
        kept = studydl.filter_studies(self.FIXTURE, changed_since=3000)
        self.assertEqual(self.ids(kept), ["a", "b"])

    def test_both_options_are_and(self):
        kept = studydl.filter_studies(self.FIXTURE, created_since=2000, changed_since=3000)
        self.assertEqual(self.ids(kept), ["b"])

    def test_no_option_returns_list_unchanged(self):
        self.assertEqual(studydl.filter_studies(self.FIXTURE), self.FIXTURE)

    def test_missing_updated_at_drops_out_of_changed_filter(self):
        kept = studydl.filter_studies(self.FIXTURE, changed_since=0)
        self.assertEqual(self.ids(kept), ["a", "b", "c"])

    def test_non_numeric_field_drops_out(self):
        kept = studydl.filter_studies([{"id": "x", "createdAt": "later"}], created_since=0)
        self.assertEqual(self.ids(kept), [])


class SinceDateParserTest(unittest.TestCase):
    def test_option_stores_epoch_milliseconds(self):
        args = parse(["--created-since", "2026-01-01"])
        self.assertEqual(args.created_since, 1767225600000)
        self.assertIsNone(args.changed_since)

    def test_wrong_value_is_usage_error_naming_the_option(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            parse(["--created-since", "2026-13-99"])
        self.assertEqual(ctx.exception.code, 2)
        text = err.getvalue()
        self.assertIn("yyyy-mm-dd", text)
        self.assertIn("--created-since", text)
        self.assertIn("2026-13-99", text)


class RunTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name) / "out"
        self.lines = []

    def run_tool(self, argv, api=None, inputs=()):
        api = api or FakeApi()
        answers = iter(inputs)
        args = parse(list(argv) + ["--out", str(self.out)])
        with contextlib.redirect_stderr(io.StringIO()):
            code = studydl.run(args, "tok", api, lambda prompt: next(answers), self.lines.append)
        return code, api

    def files(self):
        return sorted(p.name for p in self.out.glob("*.pgn")) if self.out.exists() else []

    def test_saves_all_using_account_user(self):
        code, api = self.run_tool([])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertEqual(len(self.files()), 3)
        self.assertEqual(api.calls[0], "/api/account")
        self.assertIn("/api/study/by/Me", api.calls)

    def test_user_option_skips_account_call(self):
        _, api = self.run_tool(["--user", "Other"])
        self.assertNotIn("/api/account", api.calls)
        self.assertIn("/api/study/by/Other", api.calls)

    def test_existing_files_skipped_unless_overwrite(self):
        self.run_tool([])
        target = self.out / studydl.study_filename(STUDIES[1])
        target.write_text("old")
        _, api = self.run_tool([])
        self.assertEqual(target.read_text(), "old")
        self.assertFalse([c for c in api.calls if c.endswith(".pgn")])
        self.run_tool(["--overwrite"])
        self.assertIn("1. e4", target.read_text())

    def test_dry_run_writes_nothing_and_downloads_nothing(self):
        code, api = self.run_tool(["--dry-run"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertFalse(self.out.exists())
        self.assertFalse([c for c in api.calls if c.endswith(".pgn")])
        self.assertTrue(any("Would save" in line for line in self.lines))

    def test_dry_run_shows_existing_files_as_skipped(self):
        self.out.mkdir()
        existing = self.out / studydl.study_filename(STUDIES[1])
        existing.write_text("old")
        self.run_tool(["--dry-run"])
        self.assertIn("Would skip (exists): {}".format(existing), self.lines)
        self.assertEqual(sum(line.startswith("Would save") for line in self.lines), 2)
        self.assertIn("Dry run: 2 would be saved, 1 skipped, nothing written.", self.lines)
        self.lines.clear()
        self.run_tool(["--dry-run", "--overwrite"])
        self.assertEqual(sum(line.startswith("Would save") for line in self.lines), 3)
        self.assertEqual(existing.read_text(), "old")

    def test_tilde_in_out_is_expanded(self):
        home = Path(self._tmp.name) / "home"
        args = parse(["--out=~/studies"])
        with mock.patch.dict("os.environ", {"HOME": str(home), "USERPROFILE": str(home)}), \
                contextlib.redirect_stderr(io.StringIO()):
            code = studydl.run(args, "tok", FakeApi(), input, self.lines.append)
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertEqual(len(list((home / "studies").glob("*.pgn"))), 3)

    def test_interactive_selection(self):
        code, _ = self.run_tool(["-i"], inputs=["1,3"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertEqual(
            self.files(),
            sorted([studydl.study_filename(STUDIES[0]), studydl.study_filename(STUDIES[2])]),
        )

    def test_interactive_reprompts_on_invalid_answer(self):
        self.run_tool(["-i"], inputs=["nonsense", "2"])
        self.assertEqual(self.files(), [studydl.study_filename(STUDIES[1])])

    def test_interactive_quit(self):
        code, _ = self.run_tool(["-i"], inputs=["q"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertEqual(self.files(), [])

    def test_failed_download_gives_error_code_but_continues(self):
        code, _ = self.run_tool([], api=FakeApi(fail_ids=["bbbbbbbb"]))
        self.assertEqual(code, studydl.EXIT_FAILED)
        self.assertEqual(len(self.files()), 2)

    def test_created_since_saves_only_the_matches(self):
        code, api = self.run_tool(["--created-since", "2023-05-10"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertEqual(self.files(), [studydl.study_filename(STUDIES[2])])
        self.assertEqual([c for c in api.calls if c.endswith(".pgn")], ["/api/study/cccccccc.pgn"])
        self.assertTrue(any("Found 1 of 3 studies of Me" in line for line in self.lines))

    def test_changed_since_saves_only_the_newer(self):
        code, _ = self.run_tool(["--changed-since", "2023-08-10"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertEqual(
            self.files(),
            sorted([studydl.study_filename(STUDIES[1]), studydl.study_filename(STUDIES[2])]),
        )

    def test_future_date_exits_ok_and_downloads_nothing(self):
        code, api = self.run_tool(["--created-since", "2099-01-01"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertEqual(self.files(), [])
        self.assertFalse([c for c in api.calls if c.endswith(".pgn")])
        self.assertTrue(any("match the filter" in line for line in self.lines))

    def test_dry_run_with_filter_lists_only_the_matches(self):
        code, api = self.run_tool(["--dry-run", "--created-since", "2023-03-10"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertFalse(self.out.exists())
        self.assertFalse([c for c in api.calls if c.endswith(".pgn")])
        would = [line for line in self.lines if "Would save" in line]
        self.assertEqual(len(would), 2)
        self.assertTrue(any("bbbbbbbb" in line for line in would))
        self.assertTrue(any("cccccccc" in line for line in would))

    def test_no_studies(self):
        def get(path, token):
            return b""
        args = parse(["--user", "x", "--out", str(self.out)])
        self.assertEqual(studydl.run(args, "tok", get, input, self.lines.append), studydl.EXIT_OK)
        self.assertTrue(any("No studies" in line for line in self.lines))


# Studies the token's user is a member of (not owned). "dddddddd" is new; the
# "aaaaaaaa" entry is a duplicate of an owned study and must not show up twice.
MEMBERS = [
    {"id": "dddddddd", "name": "Club study", "createdAt": 1675209600000, "updatedAt": 1697846400000},
    {"id": "aaaaaaaa", "name": "Openings: Sicilian", "createdAt": 1673308800000, "updatedAt": 1686355200000},
]


class AtomicWriteTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name) / "out"
        self.lines = []

    def run_tool(self, argv):
        args = parse(list(argv) + ["--out", str(self.out)])
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = studydl.run(args, "tok", FakeApi(), None, self.lines.append)
        return code, err.getvalue()

    def part_files(self):
        return list(self.out.glob("*.part"))

    def test_normal_save_leaves_no_part_file(self):
        self.run_tool([])
        self.assertEqual(len(list(self.out.glob("*.pgn"))), 3)
        self.assertEqual(self.part_files(), [])

    def test_failed_write_leaves_nothing_and_is_reported(self):
        with mock.patch("os.replace", side_effect=OSError("disk full")):
            code, err = self.run_tool([])
        self.assertEqual(code, studydl.EXIT_FAILED)
        self.assertEqual(list(self.out.glob("*.pgn")), [])
        self.assertEqual(self.part_files(), [])
        self.assertIn("disk full", err)
        # The next run saves the studies: nothing half written is skipped as "exists".
        self.lines.clear()
        self.run_tool([])
        self.assertEqual(len(list(self.out.glob("*.pgn"))), 3)

    def test_failed_overwrite_keeps_old_content(self):
        self.run_tool([])
        target = self.out / studydl.study_filename(STUDIES[0])
        target.write_text("old")
        with mock.patch("os.replace", side_effect=OSError("disk full")):
            self.run_tool(["--overwrite"])
        self.assertEqual(target.read_text(), "old")
        self.assertEqual(self.part_files(), [])

    def test_interrupt_removes_part_file(self):
        target = Path(self._tmp.name) / "a.pgn"
        with mock.patch("os.replace", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                studydl.write_atomically(target, b"data")
        self.assertEqual(list(Path(self._tmp.name).iterdir()), [])

    def test_part_file_from_a_crash_is_overwritten(self):
        self.out.mkdir()
        target = self.out / studydl.study_filename(STUDIES[0])
        target.with_name(target.name + ".part").write_text("half")
        self.run_tool([])
        self.assertIn("1. e4", target.read_text())
        self.assertEqual(self.part_files(), [])


class MergeStudiesTest(unittest.TestCase):
    def test_owned_first_then_new_members(self):
        merged = studydl.merge_studies(STUDIES, MEMBERS)
        self.assertEqual([s["id"] for s in merged], ["aaaaaaaa", "bbbbbbbb", "cccccccc", "dddddddd"])

    def test_each_id_once_even_if_members_repeat(self):
        members = [MEMBERS[0], MEMBERS[0]]
        merged = studydl.merge_studies(STUDIES, members)
        self.assertEqual([s["id"] for s in merged].count("dddddddd"), 1)

    def test_no_members_returns_owned(self):
        self.assertEqual(studydl.merge_studies(STUDIES, []), STUDIES)


class ListMemberStudiesTest(unittest.TestCase):
    def test_calls_member_endpoint_with_token(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = NDJSON.encode("utf-8")
        with mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            studies = studydl.list_member_studies("secret")
        self.assertEqual(studies, STUDIES)
        request = urlopen.call_args[0][0]
        self.assertEqual(request.full_url, "https://lichess.org/api/study/member")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")

    def test_empty_answer_is_no_members(self):
        self.assertEqual(studydl.list_member_studies("tok", lambda path, token: b""), [])

    def test_study_without_id_is_an_error(self):
        with self.assertRaises(studydl.StudyDlError):
            studydl.list_member_studies("tok", lambda path, token: b'{"name": "x"}\n')


class MemberRunTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name) / "out"
        self.lines = []

    def run_tool(self, argv, members=MEMBERS):
        api = FakeApi(members=members)
        args = parse(list(argv) + ["--out", str(self.out)])
        with contextlib.redirect_stderr(io.StringIO()):
            code = studydl.run(args, "tok", api, input, self.lines.append)
        return code, api

    def would_save_ids(self):
        return [line.rsplit("-", 1)[1].split(".pgn")[0] for line in self.lines if line.startswith("Would save")]

    def test_without_member_no_member_call(self):
        _, api = self.run_tool(["--dry-run"])
        self.assertNotIn("/api/study/member", api.calls)
        self.assertEqual(len(self.would_save_ids()), 3)

    def test_member_adds_member_studies_without_duplicates(self):
        code, api = self.run_tool(["--dry-run", "--member"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertIn("/api/study/member", api.calls)
        self.assertEqual(self.would_save_ids(), ["aaaaaaaa", "bbbbbbbb", "cccccccc", "dddddddd"])
        self.assertTrue(any("4 studies of Me: 3 owned, 1 as member" in line for line in self.lines))

    def test_member_saves_all_owned_and_member_studies(self):
        code, _ = self.run_tool(["--member"])
        self.assertEqual(code, studydl.EXIT_OK)
        files = sorted(p.name for p in self.out.glob("*.pgn"))
        self.assertEqual(len(files), 4)
        self.assertIn(studydl.study_filename(MEMBERS[0]), files)

    def test_member_with_since_filter_applies_to_both_lists(self):
        code, _ = self.run_tool(["--dry-run", "--member", "--created-since", "2023-02-01"])
        self.assertEqual(code, studydl.EXIT_OK)
        # created on/after 2023-02-01: bbbbbbbb (03-10), cccccccc (05-10), dddddddd (02-01)
        self.assertEqual(self.would_save_ids(), ["bbbbbbbb", "cccccccc", "dddddddd"])

    def test_member_with_no_member_studies_keeps_owned(self):
        code, _ = self.run_tool(["--dry-run", "--member"], members=[])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertEqual(len(self.would_save_ids()), 3)
        self.assertTrue(any("3 studies of Me: 3 owned, 0 as member" in line for line in self.lines))

    def test_member_only_account_with_no_studies_at_all(self):
        def get(path, token):
            if path == "/api/account":
                return b'{"id": "me", "username": "Me"}'
            return b""
        args = parse(["--member", "--out", str(self.out)])
        code = studydl.run(args, "tok", get, input, self.lines.append)
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertTrue(any("No studies found for Me" in line for line in self.lines))


TAGGED = [
    {"id": "aaaaaaaa", "name": "Sicilian", "createdAt": 1, "updatedAt": 1, "topics": ["Sicilian", "Najdorf"]},
    {"id": "bbbbbbbb", "name": "Endings", "createdAt": 1, "updatedAt": 1, "topics": ["Endgame"]},
    {"id": "cccccccc", "name": "Untagged", "createdAt": 1, "updatedAt": 1, "topics": []},
    {"id": "dddddddd", "name": "No field", "createdAt": 1, "updatedAt": 1},
]


class TopicFilterTest(unittest.TestCase):
    def ids(self, all_topics=None, any_topics=None, no_topics=False):
        studies = studydl.filter_studies(TAGGED, all_topics=all_topics,
                                         any_topics=any_topics, no_topics=no_topics)
        return [s["id"] for s in studies]

    def test_one_topic_case_insensitive(self):
        self.assertEqual(self.ids(all_topics=["sicilian"]), ["aaaaaaaa"])

    def test_all_topics_must_all_be_present(self):
        self.assertEqual(self.ids(all_topics=["Sicilian", "Najdorf"]), ["aaaaaaaa"])
        self.assertEqual(self.ids(all_topics=["Sicilian", "Endgame"]), [])

    def test_any_topic_needs_only_one(self):
        self.assertEqual(self.ids(any_topics=["Sicilian", "Endgame"]), ["aaaaaaaa", "bbbbbbbb"])
        self.assertEqual(self.ids(any_topics=["Nothing", "Najdorf"]), ["aaaaaaaa"])
        self.assertEqual(self.ids(any_topics=["Nothing"]), [])

    def test_no_filter_keeps_everything(self):
        self.assertEqual(len(studydl.filter_studies(TAGGED)), 4)

    def test_no_topic_keeps_only_studies_without_topics(self):
        self.assertEqual(self.ids(no_topics=True), ["cccccccc", "dddddddd"])

    def test_study_without_topics_field_drops_out_of_topic_filters(self):
        self.assertNotIn("dddddddd", self.ids(all_topics=["Endgame"]))
        self.assertNotIn("dddddddd", self.ids(any_topics=["Endgame"]))

    def test_parse_topic_trims_and_checks_length(self):
        self.assertEqual(studydl.parse_topic("  Najdorf "), "Najdorf")
        for text in ["", " ", "x", "y" * 51]:
            with self.subTest(text=text):
                with self.assertRaises(argparse.ArgumentTypeError):
                    studydl.parse_topic(text)

    def test_options_are_repeatable(self):
        args = parse(["--all-topic", "Sicilian", "--all-topic", "Najdorf",
                      "--any-topic", "Endgame", "--any-topic", "Opening"])
        self.assertEqual(args.all_topic, ["Sicilian", "Najdorf"])
        self.assertEqual(args.any_topic, ["Endgame", "Opening"])
        self.assertIsNone(parse([]).all_topic)
        self.assertIsNone(parse([]).any_topic)
        self.assertFalse(parse([]).no_topic)

    def test_comma_separated_value_is_one_topic(self):
        self.assertEqual(parse(["--all-topic", "A,B"]).all_topic, ["A,B"])


class TopicRunTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name) / "out"
        self.lines = []

    def run_tool(self, argv):
        api = FakeApi(studies=TAGGED)
        args = parse(list(argv) + ["--out", str(self.out)])
        with contextlib.redirect_stderr(io.StringIO()):
            code = studydl.run(args, "tok", api, input, self.lines.append)
        return code, api

    def test_all_topic_fetches_topics_and_saves_only_matches(self):
        code, api = self.run_tool(["--all-topic", "Endgame"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertIn("/api/study/by/Me?topics=true", api.calls)
        self.assertEqual(sorted(p.name for p in self.out.glob("*.pgn")),
                         [studydl.study_filename(TAGGED[1])])

    def test_without_topic_no_topics_query(self):
        _, api = self.run_tool(["--dry-run"])
        self.assertIn("/api/study/by/Me", api.calls)

    def test_topic_with_member_queries_both_lists_with_topics(self):
        code, api = self.run_tool(["--all-topic", "Endgame", "--member", "--dry-run"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertIn("/api/study/member?topics=true", api.calls)

    def test_any_topic_saves_the_union(self):
        code, api = self.run_tool(["--any-topic", "Sicilian", "--any-topic", "Endgame"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertEqual(sorted(p.name for p in self.out.glob("*.pgn")),
                         sorted(studydl.study_filename(s) for s in TAGGED[:2]))

    def test_no_topic_run_saves_untagged_studies(self):
        code, api = self.run_tool(["--no-topic"])
        self.assertIn("/api/study/by/Me?topics=true", api.calls)
        self.assertEqual(sorted(p.name for p in self.out.glob("*.pgn")),
                         sorted(studydl.study_filename(s) for s in TAGGED[2:]))

    def test_no_match_says_so(self):
        code, _ = self.run_tool(["--all-topic", "Nothing"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertTrue(any("match the filter" in line for line in self.lines))


LIST_STUDIES = [
    {"id": "aaaaaaaa", "name": 'Sicilian; "Najdorf", Ä|ö', "createdAt": 1673308800000,
     "updatedAt": 1686355200000, "topics": ["Sicilian", "Najdorf"]},
    {"id": "bbbbbbbb", "name": "Endgames", "createdAt": 1678406400000, "updatedAt": 1691625600000},
]


class ListFormatTest(unittest.TestCase):
    def setUp(self):
        self.records = studydl.list_records(LIST_STUDIES, owned_ids={"aaaaaaaa"})

    def test_records(self):
        first, second = self.records
        self.assertEqual(first["created"], "2023-01-10T00:00:00Z")
        self.assertEqual(first["updated"], "2023-06-10T00:00:00Z")
        self.assertEqual(first["topics"], ["Sicilian", "Najdorf"])
        self.assertEqual(first["source"], "owned")
        self.assertEqual(first["url"], "https://lichess.org/study/aaaaaaaa")
        self.assertEqual(second["topics"], [])
        self.assertEqual(second["source"], "member")

    def test_iso_date_missing(self):
        self.assertEqual(studydl.format_iso(None), "")
        self.assertEqual(studydl.format_iso(True), "")

    def test_csv(self):
        text = studydl.format_list(self.records, "csv")
        self.assertTrue(text.startswith("\ufeffid;name;created;updated;topics;source;url\r\n"))
        rows = list(csv.reader(io.StringIO(text[1:], newline=""), delimiter=";"))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1], ["aaaaaaaa", 'Sicilian; "Najdorf", Ä|ö', "2023-01-10T00:00:00Z",
                                   "2023-06-10T00:00:00Z", "Sicilian, Najdorf", "owned",
                                   "https://lichess.org/study/aaaaaaaa"])
        self.assertIn('"Sicilian; ""Najdorf"", Ä|ö"', text)  # quoted, quotes doubled

    def test_markdown(self):
        lines = studydl.format_list(self.records, "markdown").splitlines()
        self.assertEqual(lines[0], "| id | name | created | updated | topics | source | url |")
        self.assertEqual(lines[1], "|---|---|---|---|---|---|---|")
        self.assertEqual(len(lines), 4)
        self.assertIn('| Sicilian; "Najdorf", Ä\\|ö |', lines[2])

    def test_markdown_line_break_in_name(self):
        records = studydl.list_records([{"id": "x", "name": "a\r\nb"}], owned_ids=set())
        self.assertIn("| a b |", studydl.format_list(records, "markdown"))

    def test_json(self):
        data = json.loads(studydl.format_list(self.records, "json"))
        self.assertEqual(data, self.records)
        self.assertEqual(data[0]["name"], 'Sicilian; "Najdorf", Ä|ö')

    def test_empty(self):
        self.assertEqual(studydl.format_list([], "csv"),
                         "\ufeffid;name;created;updated;topics;source;url\r\n")
        self.assertEqual(len(studydl.format_list([], "markdown").splitlines()), 2)
        self.assertEqual(studydl.format_list([], "json"), "[]\n")


class ListRunTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.out = Path(self._tmp.name) / "out"
        self.lines = []
        self.written = []

    def run_tool(self, argv, api=None):
        api = api or FakeApi(studies=LIST_STUDIES[:1], members=LIST_STUDIES[1:])
        args = parse(list(argv) + ["--out", str(self.out)])
        code = studydl.run(args, "tok", api, None, self.lines.append, self.written.append)
        return code, api

    def test_list_saves_nothing_and_fetches_topics(self):
        code, api = self.run_tool(["--list"])
        self.assertEqual(code, studydl.EXIT_OK)
        self.assertFalse(self.out.exists())
        self.assertFalse([c for c in api.calls if c.endswith(".pgn")])
        self.assertIn("/api/study/by/Me?topics=true", api.calls)
        self.assertEqual(len(self.written), 1)
        self.assertTrue(self.written[0].startswith("\ufeffid;name;"))

    def test_list_json_with_member(self):
        self.run_tool(["--list", "json", "--member"])
        data = json.loads(self.written[0])
        self.assertEqual([(d["id"], d["source"]) for d in data],
                         [("aaaaaaaa", "owned"), ("bbbbbbbb", "member")])

    def test_list_with_filter_and_dry_run(self):
        self.run_tool(["--list", "markdown", "--all-topic", "najdorf", "--dry-run"])
        lines = self.written[0].splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("aaaaaaaa", lines[2])

    def test_list_empty_result_writes_header(self):
        self.run_tool(["--list", "json", "--no-topic", "--created-since", "2030-01-01"])
        self.assertEqual(self.written, ["[]\n"])
        self.assertTrue(any("match the filter" in line for line in self.lines))

    def test_list_no_studies_writes_header(self):
        self.run_tool(["--list"], api=FakeApi(studies=[]))
        self.assertEqual(self.written, ["\ufeffid;name;created;updated;topics;source;url\r\n"])

    def test_list_rejects_interactive_and_overwrite(self):
        for option in ("--interactive", "--overwrite"):
            with self.subTest(option=option):
                with contextlib.redirect_stderr(io.StringIO()) as err, \
                        self.assertRaises(SystemExit) as ctx:
                    studydl.main(["--list", option], get=FakeApi(), environ={"LICHESS_PAT": "tok"})
                self.assertEqual(ctx.exception.code, studydl.EXIT_USAGE)
                self.assertIn("--list", err.getvalue())

    def test_main_list_messages_go_to_stderr(self):
        # The list is written as UTF-8 bytes to sys.stdout.buffer, here a console that only knows ASCII.
        stderr = io.StringIO()
        buffer = io.BytesIO()
        fake_stdout = io.TextIOWrapper(buffer, encoding="ascii")
        with mock.patch("sys.stdout", fake_stdout), contextlib.redirect_stderr(stderr):
            code = studydl.main(["--list", "json"], get=FakeApi(studies=LIST_STUDIES),
                                environ={"LICHESS_PAT": "tok"})
        self.assertEqual(code, studydl.EXIT_OK)
        data = json.loads(buffer.getvalue().decode("utf-8"))
        self.assertEqual(data[0]["name"], 'Sicilian; "Najdorf", Ä|ö')  # UTF-8 even on an ASCII console
        self.assertIn("Found 2 studies", stderr.getvalue())


class OutputEncodingTest(unittest.TestCase):
    """#12: redirected output is UTF-8, also where the system encoding cannot show the names."""

    SCRIPT = (
        "import sys; sys.path.insert(0, sys.argv[1]); import studydl; "
        "studydl.configure_output_streams(); "
        "print('\\u00c4\\u4e2d'); print('\\u00c4\\u4e2d', file=sys.stderr)"
    )

    def test_redirected_output_is_utf8(self):
        # PYTHONIOENCODING=ascii stands in for a pipe on Windows (cp1252): it cannot show
        # these characters. PYTHONUTF8=0, because CI sets PYTHONUTF8=1 for all jobs.
        env = dict(os.environ, PYTHONIOENCODING="ascii", PYTHONUTF8="0")
        folder = str(Path(studydl.__file__).resolve().parent)
        result = subprocess.run([sys.executable, "-c", self.SCRIPT, folder],
                                capture_output=True, env=env, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.decode("utf-8").strip(), "\u00c4\u4e2d")
        self.assertEqual(result.stderr.decode("utf-8").strip(), "\u00c4\u4e2d")

    def test_console_keeps_its_encoding(self):
        console = mock.Mock()
        console.isatty.return_value = True
        studydl.configure_output_streams([console])
        console.reconfigure.assert_called_once_with(errors="replace")

    def test_redirected_stream_gets_utf8(self):
        stream = mock.Mock()
        stream.isatty.return_value = False
        studydl.configure_output_streams([stream])
        stream.reconfigure.assert_called_once_with(encoding="utf-8", errors="replace")


class MainTest(unittest.TestCase):
    def test_version_needs_no_token(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            studydl.main(["--version"], environ={})
        self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(out.getvalue().strip(), "studydl.py " + studydl.VERSION)

    def test_member_with_user_is_a_usage_error(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            studydl.main(["--member", "--user", "Other"], environ={"LICHESS_PAT": "t"})
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("--member", err.getvalue())
        self.assertIn("--user", err.getvalue())

    def test_missing_token_explains_how_to_set_it(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = studydl.main([], environ={})
        self.assertEqual(code, studydl.EXIT_USAGE)
        text = err.getvalue()
        self.assertIn("LICHESS_PAT", text)
        self.assertIn("export", text)
        self.assertIn("oauth-personal-token", text)

    def test_blank_token_counts_as_missing(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(studydl.main([], environ={"LICHESS_PAT": "  "}), studydl.EXIT_USAGE)

    def test_api_error_gives_message_and_error_code(self):
        def get(path, token):
            raise studydl.StudyDlError("nope")
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = studydl.main(["--user", "x"], get=get, environ={"LICHESS_PAT": "t"})
        self.assertEqual(code, studydl.EXIT_FAILED)
        self.assertIn("nope", err.getvalue())

    def test_help(self):
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
                    studydl.main([flag], environ={})
                self.assertEqual(ctx.exception.code, 0)
                text = out.getvalue()
                for expected in ("--user", "--member", "--all-topic", "--any-topic", "--no-topic", "--out", "--interactive", "--dry-run",
                                 "--overwrite", "--created-since", "--changed-since",
                                 "examples:", "LICHESS_PAT", "study:read"):
                    self.assertIn(expected, text)

    def test_unknown_option_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            studydl.main(["--bogus"], environ={})
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
