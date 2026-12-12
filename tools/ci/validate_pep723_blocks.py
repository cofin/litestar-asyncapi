"""Validate PEP 723 inline script metadata blocks in runnable examples.

Every runnable reference example under ``docs/examples/`` must declare its
dependencies inline via a :pep:`723` ``# /// script`` block so readers can
resolve dependencies from the script metadata. Serving an application still
requires the native Litestar CLI, as shown in the example guide.

The validator discovers example Python files except package initializers, parses each script
metadata block as TOML, and asserts:

1. The block exists and is well-formed (returning ``None`` on malformed comment lines).
2. ``requires-python`` is a valid PEP 440 specifier excluding Python ``<3.11`` and matching at least one ``3.11+`` release.
3. ``dependencies`` is a non-empty list of valid PEP 508 requirements including ``litestar-asyncapi``.

The script exits non-zero on any failure (including when no example files exist) so it can be
wired into CI and the ``validate-pep723`` Makefile target.
"""

import re
import sys
import tomllib
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[2]

EXAMPLES = tuple(path for path in sorted((ROOT / "docs/examples").rglob("*.py")) if path.name != "__init__.py")

_BLOCK_RE = re.compile(r"(?ms)^# /// script\s*\n(?P<body>(?:^#(?: .*|)\n)+?)^# ///\s*$")
_UNSUPPORTED_MINORS = (
    Version("2.7"),
    *(Version(f"3.{minor}") for minor in range(11)),
    *(Version(f"3.{minor}.999") for minor in range(11)),
)
_SUPPORTED_MINORS = tuple(Version(f"3.{minor}") for minor in range(11, 20))


def extract_block(source: str) -> str | None:
    """Return the TOML body of the first ``# /// script`` block, or ``None`` if absent or malformed."""
    match = _BLOCK_RE.search(source)
    if match is None:
        return None
    lines: list[str] = []
    for raw in match.group("body").splitlines():
        if raw == "#":
            lines.append("")
        elif raw.startswith("# "):
            lines.append(raw[2:])
        else:
            return None
    return "\n".join(lines) + "\n"


def _validate_requires_python(path: Path, requires: object) -> list[str]:
    """Validate ``requires-python`` as a PEP 440 specifier enforcing Python ``>=3.11``."""
    if not isinstance(requires, str) or not requires.strip():
        return [f"{path}: missing or empty `requires-python`"]
    try:
        spec = SpecifierSet(requires)
    except InvalidSpecifier as exc:
        return [f"{path}: invalid `requires-python` specifier {requires!r}: {exc}"]
    if any(ver in spec for ver in _UNSUPPORTED_MINORS) or not any(ver in spec for ver in _SUPPORTED_MINORS):
        return [f"{path}: `requires-python` must declare `>=3.11` or stricter (got {requires!r})"]
    return []


def _validate_dependencies(path: Path, deps: object) -> list[str]:
    """Validate ``dependencies`` as PEP 508 requirements containing ``litestar-asyncapi``."""
    if not isinstance(deps, list) or not deps:
        return [f"{path}: `dependencies` must be a non-empty list"]
    errors: list[str] = []
    has_package = False
    for dep in deps:
        if not isinstance(dep, str):
            errors.append(f"{path}: every entry in `dependencies` must be a string")
            continue
        try:
            req = Requirement(dep)
        except InvalidRequirement as exc:
            errors.append(f"{path}: invalid PEP 508 dependency {dep!r}: {exc}")
            continue
        if canonicalize_name(req.name) == "litestar-asyncapi":
            has_package = True
    if not has_package:
        errors.append(f"{path}: `dependencies` must include `litestar-asyncapi`")
    return errors


def validate_file(path: Path) -> list[str]:
    """Return a list of validation errors for ``path`` (empty == ok)."""
    if not path.is_file():
        return [f"{path}: file not found"]
    source = path.read_text(encoding="utf-8")
    body = extract_block(source)
    if body is None:
        return [f"{path}: no `# /// script` PEP 723 block found"]
    try:
        data = tomllib.loads(body)
    except Exception as exc:
        return [f"{path}: PEP 723 block is not valid TOML: {exc}"]

    errors = _validate_requires_python(path, data.get("requires-python"))
    errors.extend(_validate_dependencies(path, data.get("dependencies")))
    return errors


def main() -> int:
    """Validate all runnable example files and return process exit code."""
    if not EXAMPLES:
        sys.stderr.write("No example files found under docs/examples/\n")
        return 1
    all_errors: list[str] = []
    for path in EXAMPLES:
        all_errors.extend(validate_file(path))
    if all_errors:
        for err in all_errors:
            sys.stderr.write(err + "\n")
        sys.stderr.write(f"\n{len(all_errors)} PEP 723 validation error(s).\n")
        return 1
    sys.stdout.write(f"OK: {len(EXAMPLES)} PEP 723 block(s) validated\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
