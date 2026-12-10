# 043 — Last `INTERNAL_KEY` fallback removed, dead endpoint deleted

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

### Second step: deleting the endpoint

Fixing the check closed the hole. The endpoint itself was dead, so it's now gone:

- **No callers.** Neither the bot on `main` (`backend/whatsapp/index.js`) nor the
  dashboard (which uses `/insights/shopping-list`) references it. The bot stopped calling
  it in `803d45b` (2026-05-21, "Rebuild WhatsApp integration on Green API"). Ten old
  `claude/*` branches still have a bot that calls it, but every one of them stopped
  updating on or before 2026-05-17, before that rebuild, so none is a plausible deploy.
- **Wrong for multi-tenant.** It picked its household from the `HOMLY_USER_ID` env var,
  not from the request, so it couldn't serve more than one household even if something
  called it.

Removed along with it:

- **The `"/internal/shopping-list"` entry in `SKIP_AUTH_PATHS`** (`api/middleware/auth.py`).
  **This is the part that matters.** A JWT exemption for a path with no route looks
  harmless, but it's an unauthenticated slot: whoever later adds a route at that path gets
  an endpoint the middleware silently skips. A new test,
  `tests/test_skip_auth_paths.py`, fails CI if any exemption has no route behind it. When
  it was added, every other entry already had one.
- **`HOMLY_USER_ID`** from `backend/.env.example`. This endpoint was its only reader.
- **`import os`** from `insights.py`, which this endpoint was the only user of.

Kept: `generate_suggestions()`. `GET /insights/shopping-list` still uses it.

## Verification

- With the fix: `tests/test_internal_auth.py` passes, 10 tests.
- After the deletion: `tests/test_internal_auth.py` and `tests/test_skip_auth_paths.py`
  pass, 12 tests. With the old `auth.py` restored, the exemption test fails and names
  `/internal/shopping-list`.
- With `insights.py` reverted to the old code: the new test fails, naming
  `api/routers/insights.py:382`.
- `ruff check .` (CI's pinned ruff 0.15.8) passes on the whole backend, and both touched
  files compile.
- Not done: no request against a running server. Importing the app needs live Supabase
  credentials, so neither the fix nor the deletion was exercised end to end. The route
  scan in `test_skip_auth_paths.py` reads the source for the same reason.
