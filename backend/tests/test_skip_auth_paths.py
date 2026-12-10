"""Every path exempted from the JWT middleware must still have a route behind it.

An exemption with no route looks harmless — nothing answers at that path — but
it is an unauthenticated slot waiting to be filled: whoever later adds an
endpoint at that path gets one the JWT middleware silently skips. 043 deleted
the dead /internal/shopping-list endpoint and its exemption together; this
makes forgetting the second half a CI failure.

Parsed from source rather than by importing api.main, which needs live
Supabase credentials to import.
"""

import ast
import re
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parent.parent
_FASTAPI_BUILTIN = {"/docs", "/redoc", "/openapi.json"}
_ROUTE_DECORATOR = re.compile(
    r"""@(?:router|app)\.(?:get|post|put|patch|delete|api_route)\(\s*["']([^"']+)["']"""
)


def _skip_auth_paths() -> list[str]:
    source = (_BACKEND_ROOT / "api/middleware/auth.py").read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "SKIP_AUTH_PATHS" for t in node.targets
        ):
            return list(ast.literal_eval(node.value))
    raise AssertionError("SKIP_AUTH_PATHS not found in api/middleware/auth.py")


def _declared_routes() -> set[str]:
    routes: set[str] = set()
    for path in (_BACKEND_ROOT / "api").rglob("*.py"):
        routes.update(_ROUTE_DECORATOR.findall(path.read_text(encoding="utf-8")))
    return routes


def test_skip_auth_paths_parses():
    assert "/internal/graph-invoke" in _skip_auth_paths()


def test_every_exempt_path_has_a_route():
    routes = _declared_routes() | _FASTAPI_BUILTIN
    dangling = [p for p in _skip_auth_paths() if p not in routes]
    assert not dangling, (
        "SKIP_AUTH_PATHS exempts paths no route serves — remove them from "
        "api/middleware/auth.py, or a future route there will skip auth:\n"
        + "\n".join(dangling)
    )
