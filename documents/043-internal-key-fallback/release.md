# 043 — Last `INTERNAL_KEY` fallback removed, dead endpoint deleted — Release

## What was built

`GET /internal/shopping-list` is deleted. It had no callers: the bot stopped using it on
2026-05-21, and the dashboard uses `/insights/shopping-list`. It also fell back to the
publicly known `homly-internal` key when `INTERNAL_KEY` was unset. Its JWT-middleware
exemption is removed with it, and a new test fails CI if any exempt path has no route
behind it.

## Files changed

- `backend/api/routers/insights.py` — endpoint deleted, along with the now-unused `os` import
- `backend/api/middleware/auth.py` — `/internal/shopping-list` removed from `SKIP_AUTH_PATHS`
- `backend/.env.example` — `HOMLY_USER_ID` removed (its only reader was this endpoint)
- `backend/tests/test_internal_auth.py` — new source-scan test: only
  `services/internal_auth.py` may read `INTERNAL_KEY`
- `backend/tests/test_skip_auth_paths.py` — new: every `SKIP_AUTH_PATHS` entry must have a route
- `documents/043-internal-key-fallback/` — this entry
- `documents/README.md` — index row

## Database migrations

None.

## Environment variables

None new. `HOMLY_USER_ID` is no longer read by anything; you can delete it from the
backend's Railway variables (leaving it set does no harm).

## Deployment steps

Deploy the backend as usual. No bot change, and no ordering constraint, because nothing
calls this endpoint.

## How to verify

```bash
curl -i -H "X-Internal-Key: homly-internal" https://<backend>/internal/shopping-list
```

Expect `401` from the JWT middleware: the path is no longer exempt and no longer exists.
Before 043 it returned `200` when `INTERNAL_KEY` was unset, and `403` otherwise.

## Known issues

None.
