"""Enforce runtime import boundaries that static linters cannot observe.

Run by ``make import-boundaries``, which ``make lint`` depends on. ``--self-test``
proves deliberate violations are caught.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

FORBIDDEN_EAGER_MODULES: tuple[str, ...] = (
    "attrs",
    "click",
    "faker",
    "polyfactory",
    "pydantic",
    "pytest",
    "rich",
    "rich_click",
    "uvicorn",
)
FORBIDDEN_CLI_EAGER_MODULES: tuple[str, ...] = ("attrs", "faker", "polyfactory", "pydantic", "pytest")

BOUNDARY_SCRIPT = (
    "import sys; "
    "import litestar_asyncapi; "
    "import litestar_asyncapi._compat as compat; "
    "import litestar_asyncapi.asyncapi.generator; "
    "import litestar_asyncapi.asyncapi.utils.examples; "
    f"forbidden = {FORBIDDEN_EAGER_MODULES!r} + (() if compat.IS_LITESTAR_V2 else ('yaml',)); "
    "loaded = [name for name in forbidden if name in sys.modules]; "
    "assert not loaded, f'Optional dependencies eagerly imported: {loaded}'; "
    "assert compat.IS_LITESTAR_V2 or 'litestar_asyncapi._v2' not in sys.modules, "
    "'litestar_asyncapi._v2 must not load on Litestar 3'"
)

CLI_BOUNDARY_SCRIPT = (
    "import sys; "
    "import litestar_asyncapi._compat as compat; "
    "import litestar_asyncapi.cli; "
    f"forbidden = {FORBIDDEN_CLI_EAGER_MODULES!r} + (() if compat.IS_LITESTAR_V2 else ('yaml',)); "
    "loaded = [name for name in forbidden if name in sys.modules]; "
    "assert not loaded, f'Optional dependencies eagerly imported: {loaded}'; "
    "assert compat.IS_LITESTAR_V2 or 'litestar_asyncapi._v2' not in sys.modules, "
    "'litestar_asyncapi._v2 must not load on Litestar 3'"
)


def _run_boundary_script(script: str, prelude: str = "") -> str:
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-I", "-c", prelude + script],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        return "Import boundary check timed out after 30s"
    return "" if result.returncode == 0 else (result.stderr or result.stdout or "Import boundary check failed")


def check_eager_imports(prelude: str = "") -> str:
    """Run core and CLI import-boundary checks inside isolated Python interpreters.

    Args:
        prelude: Optional statements executed before each boundary check.

    Returns:
        Error output if either check fails, otherwise an empty string.
    """
    for script in (BOUNDARY_SCRIPT, CLI_BOUNDARY_SCRIPT):
        failure = _run_boundary_script(script, prelude=prelude)
        if failure:
            return failure
    return ""


def self_test() -> int:
    """Verify clean baselines pass and deliberate optional-dependency and v2-fallback leaks fail.

    Returns:
        ``0`` when baseline and deliberate violation checks succeed, ``1`` otherwise.
    """
    with tempfile.TemporaryDirectory(prefix="litestar-asyncapi-boundaries-") as temp_dir:
        stub = Path(temp_dir)
        pkg = stub / "litestar_asyncapi"
        (pkg / "asyncapi" / "utils").mkdir(parents=True, exist_ok=True)
        (stub / "faker.py").write_text("VALUE = 1\n", encoding="utf-8")
        (stub / "yaml.py").write_text("VALUE = 1\n", encoding="utf-8")
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "_compat.py").write_text("IS_LITESTAR_V2 = False\n", encoding="utf-8")
        (pkg / "_v2.py").write_text("VALUE = 1\n", encoding="utf-8")
        (pkg / "cli.py").write_text("", encoding="utf-8")
        (pkg / "asyncapi" / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "asyncapi" / "generator.py").write_text("", encoding="utf-8")
        (pkg / "asyncapi" / "utils" / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "asyncapi" / "utils" / "examples.py").write_text("", encoding="utf-8")

        prelude = f"import sys; sys.path.insert(0, {str(stub)!r}); "
        baseline = check_eager_imports(prelude)
        if baseline:
            sys.stderr.write(f"Self-test FAILED: clean stub baseline failed:\n{baseline}\n")
            return 1

        (pkg / "__init__.py").write_text("import faker\n", encoding="utf-8")
        faker_error = check_eager_imports(prelude)
        if "Optional dependencies eagerly imported" not in faker_error or "faker" not in faker_error:
            sys.stderr.write(f"Self-test FAILED: eager faker import was not caught cleanly: {faker_error!r}\n")
            return 1

        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "cli.py").write_text("import yaml\n", encoding="utf-8")
        yaml_error = check_eager_imports(prelude)
        if "Optional dependencies eagerly imported" not in yaml_error or "yaml" not in yaml_error:
            sys.stderr.write(f"Self-test FAILED: eager yaml import on v3 CLI was not caught cleanly: {yaml_error!r}\n")
            return 1

        (pkg / "cli.py").write_text("", encoding="utf-8")
        (pkg / "__init__.py").write_text("import litestar_asyncapi._v2\n", encoding="utf-8")
        v2_error = check_eager_imports(prelude)
        if "litestar_asyncapi._v2 must not load on Litestar 3" not in v2_error:
            sys.stderr.write(f"Self-test FAILED: eager _v2 import on v3 was not caught cleanly: {v2_error!r}\n")
            return 1

    sys.stdout.write("Self-test passed: baseline, eager optional, and _v2 import violations verified.\n")
    return 0


def main(argv: list[str]) -> int:
    """Run import-boundary verification or ``--self-test``.

    Args:
        argv: CLI arguments.

    Returns:
        Exit status code.
    """
    args = argv[1:]
    if args == ["--self-test"]:
        return self_test()
    if args:
        sys.stderr.write(f"Usage: {Path(argv[0]).name} [--self-test]\n")
        return 2
    failure = check_eager_imports()
    if failure:
        sys.stderr.write(f"Import boundary violation:\n{failure}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
