"""Enforce runtime import boundaries that static linters cannot observe.

Run by ``make import-boundaries``, which ``make lint`` depends on. ``--self-test``
proves deliberate violations are caught.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

FORBIDDEN_EAGER_MODULES: tuple[str, ...] = ("click", "faker", "polyfactory", "pytest", "rich_click")

BOUNDARY_SCRIPT = (
    "import sys; "
    "import litestar_asyncapi; "
    "import litestar_asyncapi._compat as compat; "
    f"forbidden = {FORBIDDEN_EAGER_MODULES!r}; "
    "loaded = [name for name in forbidden if name in sys.modules]; "
    "assert not loaded, f'Optional dependencies eagerly imported: {loaded}'; "
    "assert compat.IS_LITESTAR_V2 or 'litestar_asyncapi._v2' not in sys.modules, "
    "'litestar_asyncapi._v2 must not load on Litestar 3'"
)


def check_eager_imports(prelude: str = "") -> str:
    """Run the import-boundary check inside an isolated Python interpreter.

    Args:
        prelude: Optional statements executed before the boundary check.

    Returns:
        Error output if the check fails, otherwise an empty string.
    """
    result = subprocess.run(
        [sys.executable, "-I", "-c", prelude + BOUNDARY_SCRIPT], check=False, capture_output=True, text=True
    )
    return "" if result.returncode == 0 else (result.stderr or result.stdout or "Import boundary check failed")


def self_test() -> int:
    """Verify deliberate optional-dependency and v2-fallback leaks fail the check.

    Returns:
        ``0`` when deliberate violations fail as expected, ``1`` otherwise.
    """
    with tempfile.TemporaryDirectory(prefix="litestar-asyncapi-boundaries-") as temp_dir:
        stub = Path(temp_dir)
        pkg = stub / "litestar_asyncapi"
        pkg.mkdir(parents=True, exist_ok=True)
        (pkg / "_compat.py").write_text("IS_LITESTAR_V2 = False\n", encoding="utf-8")
        (pkg / "_v2.py").write_text("VALUE = 1\n", encoding="utf-8")
        (pkg / "__init__.py").write_text("import faker\n", encoding="utf-8")
        prelude = f"import sys; sys.path.insert(0, {str(stub)!r}); "
        if not check_eager_imports(prelude):
            sys.stderr.write("Self-test FAILED: eager faker import was not caught.\n")
            return 1

        (pkg / "__init__.py").write_text("import litestar_asyncapi._v2\n", encoding="utf-8")
        if not check_eager_imports(prelude):
            sys.stderr.write("Self-test FAILED: eager _v2 import on v3 was not caught.\n")
            return 1

    sys.stdout.write("Self-test passed: eager optional and _v2 import violations caught.\n")
    return 0


def main(argv: list[str]) -> int:
    """Run import-boundary verification or ``--self-test``.

    Args:
        argv: CLI arguments.

    Returns:
        Exit status code.
    """
    if "--self-test" in argv[1:]:
        return self_test()
    failure = check_eager_imports()
    if failure:
        sys.stderr.write(f"Import boundary violation:\n{failure}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
