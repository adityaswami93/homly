# 043 — Last `INTERNAL_KEY` fallback removed

## Problem

`040` removed the `os.getenv("INTERNAL_KEY", "homly-internal")` check that had been
copy-pasted into six routers, and moved it into `services/internal_auth.py` with no
default. A seventh copy survived, in a router the cleanup didn't list:

```python
# backend/api/routers/insights.py — GET /internal/shopping-list
key = request.headers.get("X-Internal-Key")
if key != os.getenv("INTERNAL_KEY", "homly-internal"):
    raise HTTPException(status_code=403, detail="Forbidden")
```

`/internal/*` is exempt from the JWT middleware, so this line was the endpoint's only
guard. In a deploy where `INTERNAL_KEY` is unset, every other internal endpoint now fails
closed with 503, but this one accepted the string `homly-internal`, which is published in
this repository. It also used `!=` instead of a constant-time compare.

**Actual exposure was narrow.** The endpoint resolves its household from the
`HOMLY_USER_ID` env var (a single-tenant leftover), not from the request. So it could only
ever return one fixed household's shopping list and price-based suggestions, and only where
both `INTERNAL_KEY` was unset and `HOMLY_USER_ID` was set. It was still a published
credential opening a production endpoint, and it contradicted what `CLAUDE.md` and the
README say about internal auth.

Found during a repo audit by grepping for `homly-internal`.

## Solution

- `insights.py`: the inline check is replaced with `require_internal_key(request)`, the
  same call every other internal endpoint uses.
- `tests/test_internal_auth.py`: a new test,
  `test_only_internal_auth_reads_internal_key_from_env`, scans every backend `.py` file
  (excluding `tests/`, `scratch/` and virtualenvs) and fails if anything other than
  `services/internal_auth.py` reads `INTERNAL_KEY` from the environment.

## Technical notes

**Why a source scan rather than another unit test.** `040`'s tests all exercise
`internal_auth.py` itself, and they were all green while this copy existed: a correct
shared helper proves nothing about callers that don't use it. The failure mode is a
*second implementation*, so the test checks for a second implementation. It does flag
legitimate future reads, but that's intended: any new reader of this secret should go
through `internal_auth.py`.

**What the scan does not catch.** It looks for `getenv(` / `environ[` / `environ.get(` with
the literal name `INTERNAL_KEY`. Indirection (a variable holding the name, a settings
object) would slip past it. That's acceptable for a guard against copy-paste, which is how
this bug was actually introduced.

**Deliberately not done: deleting the endpoint.** Nothing calls `/internal/shopping-list`.
The bot (`backend/whatsapp/index.js`) never requests it, and the dashboard uses
`/insights/shopping-list`. Its `HOMLY_USER_ID` lookup is also wrong for a multi-tenant
deployment. It is very likely dead and should probably be removed, but removing an
endpoint is a separate decision from closing an auth hole, and I couldn't confirm that no
deployed or external caller depends on it. Left for a follow-up.

## Verification

- With the fix: `tests/test_internal_auth.py` passes, 10 tests.
- With `insights.py` reverted to the old code: the new test fails, naming
  `api/routers/insights.py:382`.
- `ruff check .` (CI's pinned ruff 0.15.8) passes on the whole backend, and both touched
  files compile.
- Not done: no request against a running server. The endpoint wasn't exercised end to
  end, because importing the router needs live Supabase credentials. The change is a
  one-line swap to the helper that the other internal endpoints already use.
