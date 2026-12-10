# 043 — Last `INTERNAL_KEY` fallback removed — Release

## What was built

`GET /internal/shopping-list` no longer accepts the publicly known `homly-internal` key
when `INTERNAL_KEY` is unset. It now uses the shared `require_internal_key()`, like every
other internal endpoint: 503 if the key isn't configured, 403 if it doesn't match.

## Files changed

- `backend/api/routers/insights.py` — inline key check replaced with `require_internal_key()`
- `backend/tests/test_internal_auth.py` — new source-scan test: only
  `services/internal_auth.py` may read `INTERNAL_KEY`
- `documents/043-internal-key-fallback/` — this entry
- `documents/README.md` — index row

## Database migrations

None.

## Environment variables

None new. `INTERNAL_KEY` must already be set in production; `040` made it required for
every other internal endpoint.

## Deployment steps

Deploy the backend as usual. No bot change, and no ordering constraint, because nothing
calls this endpoint.

## How to verify

```bash
curl -i -H "X-Internal-Key: homly-internal" https://<backend>/internal/shopping-list
```

Expect `403` (key set, wrong value) or `503` (key unset). The old code returned `200` when
`INTERNAL_KEY` was unset.

## Known issues

- `/internal/shopping-list` appears to have no callers and resolves its household from
  `HOMLY_USER_ID` rather than the request, which is a single-tenant leftover. It's a
  candidate for deletion; see `implementation.md`.
