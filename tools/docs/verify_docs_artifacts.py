"""Verify built Sphinx documentation artifacts, page budgets, and legacy redirects."""

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from tools.docs.scan_public_docstrings import PLANNING_LABEL

__all__ = ("EXPECTED_LLMS_MARKERS", "LEGACY_REDIRECTS", "MAX_LOCAL_TOC_ITEMS", "MAX_REFERENCE_BYTES", "main", "verify")

MAX_REFERENCE_BYTES = 120_000
MAX_LOCAL_TOC_ITEMS = 14
EXPECTED_LLMS_MARKERS = ("AsyncAPIPlugin", "AsyncAPIConfig", "litestar asyncapi export")
LEGACY_REDIRECTS: dict[str, str] = {
    "reference.html": "reference/index.html",
    "spec-reference.html": "reference/spec-core.html",
    "cli.html": "reference/cli.html",
}
_LOCAL_TOC_RE = re.compile(r'<div class="localtoc">(.*?)</div>', re.DOTALL)
_LI_TAG_RE = re.compile(r"<li\b")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.DOTALL | re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html_text(content: str) -> str:
    cleaned = _SCRIPT_STYLE_RE.sub(" ", content)
    return _TAG_RE.sub(" ", cleaned)


def verify(site_dir: Path) -> list[str]:
    """Return one error message for each failed documentation artifact check."""
    errors: list[str] = []
    if not site_dir.is_dir():
        return [f"Built documentation directory does not exist: {site_dir}"]

    inventory = site_dir / "objects.inv"
    if not inventory.is_file():
        errors.append("Missing objects.inv in built documentation")
    else:
        payload = inventory.read_bytes()
        if not payload or not payload.startswith(b"# Sphinx inventory version 2"):
            errors.append("objects.inv is empty or does not start with a Sphinx v2 header")

    for filename in ("llms.txt", "llms-full.txt"):
        path = site_dir / filename
        if not path.is_file():
            errors.append(f"Missing {filename} in built documentation")
            continue
        raw = path.read_bytes()
        if b"\x00" in raw:
            errors.append(f"{filename} contains a NUL byte")
        text = raw.decode("utf-8")
        if not text.strip():
            errors.append(f"{filename} is empty")
            continue
        if filename == "llms-full.txt":
            errors.extend(
                f"{filename} is missing expected symbol/section {marker!r}"
                for marker in EXPECTED_LLMS_MARKERS
                if marker not in text
            )
        match = PLANNING_LABEL.search(text)
        if match:
            errors.append(f"{filename} contains planning label {match.group(0)!r}")

    for source_name, target_href in sorted(LEGACY_REDIRECTS.items()):
        redirect_file = site_dir / source_name
        if not redirect_file.is_file():
            errors.append(f"Missing legacy redirect stub {source_name}")
            continue
        body = redirect_file.read_text(encoding="utf-8")
        if target_href not in body:
            errors.append(f"Legacy redirect stub {source_name} does not reference {target_href}")

    errors.extend(
        f"{html_file.relative_to(site_dir).as_posix()} contains a NUL byte"
        for html_file in sorted(site_dir.rglob("*.html"))
        if b"\x00" in html_file.read_bytes()
    )

    reference_dir = site_dir / "reference"
    reference_pages = sorted(reference_dir.glob("*.html")) if reference_dir.is_dir() else []
    if not reference_pages:
        errors.append("No HTML pages found under reference/")
    for page in reference_pages:
        size = page.stat().st_size
        if size > MAX_REFERENCE_BYTES:
            errors.append(f"{page.relative_to(site_dir)} is {size:,} bytes (limit {MAX_REFERENCE_BYTES:,})")
        content = page.read_text(encoding="utf-8")
        toc_match = _LOCAL_TOC_RE.search(content)
        toc_items = len(_LI_TAG_RE.findall(toc_match.group(1))) if toc_match else 0
        if toc_items > MAX_LOCAL_TOC_ITEMS:
            errors.append(f"{page.relative_to(site_dir)} has {toc_items} local TOC items (limit {MAX_LOCAL_TOC_ITEMS})")
        match = PLANNING_LABEL.search(_strip_html_text(content))
        if match:
            errors.append(f"{page.relative_to(site_dir)} contains planning label {match.group(0)!r}")

    return errors


def main(argv: Sequence[str] | None = None) -> int:
    """Validate built documentation artifacts and return a process exit code."""
    parser = argparse.ArgumentParser(description="Verify built Sphinx documentation artifacts.")
    parser.add_argument(
        "site_dir",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "docs" / "_build" / "html",
        help="Path to the built Sphinx HTML directory.",
    )
    args = parser.parse_args(argv)
    errors = verify(args.site_dir)
    for error in errors:
        sys.stderr.write(f"{error}\n")
    if errors:
        sys.stderr.write(f"{len(errors)} documentation artifact error(s)\n")
        return 1
    sys.stdout.write(f"Documentation artifacts verified in {args.site_dir}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
