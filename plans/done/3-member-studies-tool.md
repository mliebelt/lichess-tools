# Ticket 3 (tool side): `studydl.py --member`

Companion of [3-lila-member-endpoint.md](3-lila-member-endpoint.md) (the lila pull request). Steps 9 and 10 of that plan.

## Status of the endpoint (checked 2026-11-28)

* lila PR https://github.com/lichess-org/lila/pull/22653 is **merged** (2026-11-27).
* `GET https://lichess.org/api/study/member` is live: without a token it answers `401 Missing authorization header`,
  so the route exists.
* The official spec (`https://lichess.org/api/openapi.yaml`) does not list it yet. The fact sheet in `lichess-apis.md`
  therefore says where it comes from.

## Goal

The user asks for one more parameter, `member = true`, that shows **not only the owned studies but also the studies the
user is a member of**. On the command line: `--member`.

## Decisions

1. **Union, not replacement.** `--member` adds the member studies to the owned list. The endpoint returns only studies
   that are *not* owned by the token's user (lila excludes owned ones), but the union is also de-duplicated by study id
   to be safe.
2. **Order:** owned studies first (their order from `/api/study/by/{user}`), then the member studies in the order the
   endpoint returns them.
3. **Filters apply after the union:** `--created-since`, `--changed-since`, `--interactive`, `--dry-run` and the saving
   work on the combined list, unchanged.
4. **Only for the token's own account.** The endpoint always answers for the token's user. So `--member` cannot be
   combined with `--user` (usage error, exit code 2). A user who wants another person's studies keeps using `--user`.
5. `--type` (only `own`) stays as it is. `--member` is a separate flag, so the existing behaviour is not changed.
6. No change to the default run: without `--member` the code path and the output stay exactly as before.

## Implementation steps

1. `lichess-apis.md`: new section for `GET /api/study/member` (fact sheet, source and status noted).
2. `studydl.py`:
   * `list_member_studies(token, get)` → `GET /api/study/member`, validated like `list_studies`.
   * `merge_studies(owned, members)` → owned first, then members whose id is not yet in the list.
   * `--member` option; `main()` rejects `--member` together with `--user`.
   * `run()` builds the combined list; the "Found N studies" line tells how many are owned and how many are member studies.
   * Help text and examples updated.
3. Unit tests (`tests/test_studydl.py`, no network): endpoint call and error path, merge order and de-duplication,
   `--member` with filters, `--member` with `--user` is a usage error, default run makes no member call, help lists `--member`.
4. Live test (`tests/test_studydl_live.py`): `--member` reaches the endpoint and the answer parses; the member study ids
   do not overlap with the owned ids. Does not need a second account; passes with an empty member list too.
5. `README.md` and `TODO.md` updated (feature no longer "not yet available").
6. Run `python -m unittest discover -s tests -v`. The live tests need `LICHESS_PAT`; run them if the token is set.

## Open points for the owner

* The live test only checks the shape and the no-overlap rule. Testing a real membership needs a second account
  (the plan of ticket #3 says the same).
* Pull requests to the API docs (`lichess-org/api`) are still open (step 8 of the lila plan).
