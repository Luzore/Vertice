"""The server installs only the production dependencies (``uv sync --no-dev`` in the
Docker image): every module the system imports must come from them, never only from
the test tools. A missing one stops the API on the server while every test passes here.
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from importlib import metadata
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
SKIP = {"tests", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def production_distributions() -> set[str]:
    """Everything ``uv sync --no-dev`` installs, read from the lockfile."""
    lock = tomllib.loads((BACKEND / "uv.lock").read_text(encoding="utf-8"))
    packages = {_normal(p["name"]): p for p in lock["package"]}
    project = packages["vertice-backend"]
    wanted = list(project.get("dependencies", []))
    found: set[str] = set()
    while wanted:
        dependency = wanted.pop()
        name = _normal(dependency["name"])
        package = packages.get(name, {})
        for extra in dependency.get("extra", []):
            wanted += package.get("optional-dependencies", {}).get(extra, [])
        if name in found:
            continue
        found.add(name)
        wanted += package.get("dependencies", [])
    return found


def imported_modules() -> dict[str, set[str]]:
    """Top-level modules imported by the production code, with the files that import them."""
    local = {
        path.stem if path.suffix == ".py" else path.name
        for path in BACKEND.iterdir()
        if path.suffix == ".py" or (path / "__init__.py").exists()
    }
    found: dict[str, set[str]] = {}
    for path in BACKEND.rglob("*.py"):
        if SKIP & set(path.relative_to(BACKEND).parts):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                if top in sys.stdlib_module_names or top in local or top == "__future__":
                    continue
                found.setdefault(top, set()).add(str(path.relative_to(BACKEND)))
    return found


def test_every_module_the_system_imports_is_a_production_dependency():
    production = production_distributions()
    providers = metadata.packages_distributions()

    missing = {
        module: sorted(files)
        for module, files in imported_modules().items()
        if not {_normal(d) for d in providers.get(module, [module])} & production
    }

    assert missing == {}, f"solo en dependencias de desarrollo (o en ninguna): {missing}"


def test_the_test_tools_stay_out_of_the_server():
    production = production_distributions()

    assert {"pytest", "pytest-timeout", "ruff"}.isdisjoint(production)
    assert {"httpx2", "fastapi", "sqlalchemy", "apscheduler"} <= production
