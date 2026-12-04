# #4 Document `GET /api/study/member` in lichess-org/api

## State (2026-12-04)

* **Done:** PR #693 was merged on 2026-12-03 (merge commit `6bd46f4`). `lichess-apis.md` updated, #4 closed. The published
  `openapi.yaml` did not list the endpoint yet on 2026-12-04 (the release bot publishes later).

## State (2026-12-03)

* Pull request https://github.com/lichess-org/api/pull/693 opened 2026-12-03 (PR only, no issue), branch
  `study-member` (commit `544c28c`) pushed to the fork `mliebelt/api`. Clone: `~/priv/dev/api`.
* Change: new `doc/specs/tags/studies/api-study-member.yaml` (copy of `api-study-by-username.yaml` without the
  path parameter, `operationId: studyListMember`) and its route in `doc/specs/lichess-api.yaml`, right after
  `/api/study/by/{username}`.
* Checks from the README: `pnpm spectral`, `pnpm lint`, `pnpm scalar-lint` all pass; scalar warnings 727 before and
  after (no new ones); `pnpm format` changes nothing.
* `types/lichess-api.d.ts` is not touched: the release bot regenerates it.
* Visibility sentence ("public, unlisted, and private") checked against `plans/done/3-lila-member-endpoint.md`: the member
  query does not add `selectPublic`.

## Issue or not?

Pull requests in `lichess-org/api` usually come without an issue; #692 (a documentation follow-up to a lila pull
request, like ours) only links the lila PR. Proposal: open only the pull request. If the owner wants the issue
anyway, use the draft below.

## Draft: pull request

Title: `Document GET /api/study/member`

> Documents the new endpoint from lichess-org/lila#22653 (request: lichess-org/lila#22625): the studies the logged in
> user is a member of but does not own, the same list as the "Studies I contribute to" tab. It answers like
> `GET /api/study/by/{username}` (`StudyMetadata` as ndjson, scope `study:read`, `?topics=true`), so the new file is a
> copy of that one without the `username` path parameter.
>
> `pnpm spectral`, `pnpm lint` and `pnpm scalar-lint` pass, with no new warnings.
>
> AI assistance: written with Claude Code; I reviewed the change and ran the checks.

## Draft: issue (only if wanted)

Title: `Document GET /api/study/member`

> lichess-org/lila#22653 (merged 2026-11-27, request lichess-org/lila#22625) added `GET /api/study/member`: the
> studies the logged in user is a member of but does not own, streamed as `StudyMetadata` ndjson like
> `GET /api/study/by/{username}`, scope `study:read`, with the same `?topics=true` parameter. It is not in
> `lichess-api.yaml` yet. I will send a pull request.

## Commands once approved

```shell
cd ~/priv/dev/api
gh repo fork --remote --remote-name fork   # creates mliebelt/api, keeps origin = lichess-org/api
git push -u fork study-member
gh pr create --repo lichess-org/api --base master --head mliebelt:study-member --title "..." --body "..."
```

After the merge: replace "not in the official spec yet" in `lichess-apis.md` with `studyListMember`, close #4.
