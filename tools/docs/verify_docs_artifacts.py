"""Verify the built documentation site before it is published.

The check fails when:

1. ``site/objects.inv`` is missing, empty or not a Sphinx version 2 inventory.
2. ``site/_static/favicon.ico`` is missing or empty.
3. A former URL has no redirect stub, a stub points at a missing page or wrong canonical URL,
   or ``site/reference/_legacy-fragments.json`` is missing or out of sync.
4. An internal ``href`` or ``src`` in ``site/**/*.html`` names a missing file, or its fragment
   names no ``id`` or ``name`` on the target page.
5. A Reference page is larger than 120,000 bytes or lists more than 14 items under "On this page".

External URLs are left to the separate ``lychee`` link check.
"""

import json
import sys
from functools import cache
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit

from tools.docs.postbuild import LEGACY_FRAGMENTS_PATH, REDIRECTS, legacy_api_fragments, load_site_url, relative_target

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
LINK_ATTRIBUTES = {"a": "href", "link": "href", "img": "src", "script": "src", "source": "src"}
REFERENCE_MAX_BYTES = 120_000
REFERENCE_MAX_OUTLINE_ITEMS = 14
REDIRECT_STUB_MAX_BYTES = 10_000


def load_site_prefix(config_path: Path = ROOT / "zensical.toml") -> str:
    """Return the normalized site path prefix derived from ``zensical.toml``."""
    path = urlsplit(load_site_url(config_path)).path.strip("/")
    return f"/{path}/" if path else "/"


class PageParser(HTMLParser):
    """Collect anchor targets, canonical URL, and outgoing internal references from one HTML page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: set[str] = set()
        self.references: list[str] = []
        self.canonical: str | None = None
        self.outline_items = 0
        self._outline_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        classes = (values.get("class") or "").split()
        if tag == "div" and (self._outline_depth or "md-sidebar--secondary" in classes):
            self._outline_depth += 1
        if tag == "li" and self._outline_depth and "md-nav__item" in classes:
            self.outline_items += 1
        if tag == "link" and "canonical" in (values.get("rel") or "").split() and values.get("href"):
            self.canonical = str(values["href"])
        for key in ("id", "name"):
            if values.get(key) and (key == "id" or tag == "a"):
                self.anchors.add(str(values[key]))
        attribute = LINK_ATTRIBUTES.get(tag)
        if attribute and values.get(attribute):
            self.references.append(str(values[attribute]))

    def handle_endtag(self, tag: str) -> None:
        if tag == "div" and self._outline_depth:
            self._outline_depth -= 1


@cache
def parse(path: Path) -> PageParser:
    """Parse a built page once."""
    parser = PageParser()
    parser.feed(path.read_text(encoding="utf-8"))
    return parser


def resolve(
    page: Path, reference: str, *, site: Path = SITE, site_prefix: str | None = None
) -> tuple[Path, str] | None:
    """Return the file and fragment an internal reference points at, or ``None`` for external URLs."""
    parts = urlsplit(reference)
    if parts.scheme or parts.netloc or reference.startswith("//"):
        return None
    path = unquote(parts.path)
    if not path:
        return page, unquote(parts.fragment)
    prefix = load_site_prefix() if site_prefix is None else site_prefix
    if prefix != "/" and path.startswith(prefix):
        target = site / path.removeprefix(prefix)
    elif path.startswith("/"):
        target = site / path.lstrip("/")
    else:
        target = page.parent / PurePosixPath(path)
    if path.endswith("/") or target.is_dir():
        target /= "index.html"
    return target.resolve(), unquote(parts.fragment)


def check_inventory(site: Path) -> list[str]:
    """Check that the Sphinx inventory exists and has a version 2 header."""
    inventory = site / "objects.inv"
    if not inventory.is_file() or inventory.stat().st_size == 0:
        return [f"{inventory}: missing or empty"]
    if not inventory.read_bytes().startswith(b"# Sphinx inventory version 2"):
        return [f"{inventory}: not a Sphinx version 2 inventory"]
    return []


def check_favicon(site: Path) -> list[str]:
    """Check that the site favicon exists and is non-empty."""
    favicon = site / "_static" / "favicon.ico"
    if not favicon.is_file() or favicon.stat().st_size == 0:
        return [f"{favicon}: missing or empty"]
    return []


def check_redirects(site: Path, *, site_url: str | None = None) -> list[str]:
    """Check that the shared legacy fragment map and every former URL stub are valid."""
    errors: list[str] = []
    resolved_site_url = load_site_url() if site_url is None else site_url.strip().rstrip("/") + "/"
    fragments = legacy_api_fragments(site)
    expected_map = {old: [page, anchor] for old, (page, anchor) in fragments.items()}
    fragments_file = site / LEGACY_FRAGMENTS_PATH
    if not fragments_file.is_file():
        errors.append(f"{LEGACY_FRAGMENTS_PATH}: shared legacy fragment map is missing")
    else:
        try:
            actual_map = json.loads(fragments_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{LEGACY_FRAGMENTS_PATH}: invalid JSON ({exc})")
        else:
            if actual_map != expected_map:
                errors.append(f"{LEGACY_FRAGMENTS_PATH}: shared legacy fragment map is out of sync")
    for source, target in REDIRECTS.items():
        stub = site / source
        if not stub.is_file():
            errors.append(f"{source}: redirect stub is missing")
            continue
        parsed = parse(stub)
        href = relative_target(source, target)
        if href not in parsed.references:
            errors.append(f"{source}: redirect stub does not link to {href}")
        expected_canonical = urljoin(resolved_site_url, target)
        if parsed.canonical != expected_canonical:
            errors.append(f"{source}: canonical URL {parsed.canonical!r} does not match {expected_canonical!r}")
        destination = site / target / "index.html"
        if not destination.is_file():
            errors.append(f"{source}: redirect target {target} does not exist")
        if source.startswith("reference/"):
            stub_text = stub.read_text(encoding="utf-8")
            if "_legacy-fragments.json" not in stub_text:
                errors.append(f"{source}: reference redirect stub does not reference _legacy-fragments.json")
            size = stub.stat().st_size
            if size >= REDIRECT_STUB_MAX_BYTES:
                errors.append(f"{source}: redirect stub is {size} bytes (must be < {REDIRECT_STUB_MAX_BYTES})")
    return errors


def check_links(site: Path, *, site_prefix: str | None = None) -> list[str]:
    """Check every internal reference and fragment in the built pages."""
    errors = []
    prefix = load_site_prefix() if site_prefix is None else site_prefix
    for page in sorted(site.rglob("*.html")):
        for reference in parse(page).references:
            resolved = resolve(page, reference, site=site, site_prefix=prefix)
            if resolved is None:
                continue
            target, fragment = resolved
            label = f"{page.relative_to(site)}: {reference}"
            if not target.is_file():
                errors.append(f"{label}: target does not exist")
            elif fragment and target.suffix == ".html" and fragment not in parse(target).anchors:
                errors.append(f"{label}: anchor #{fragment} does not exist")
    return errors


def check_reference_budgets(site: Path) -> list[str]:
    """Check that every Reference page stays within the size and outline budgets."""
    errors = []
    for page in sorted((site / "reference").rglob("index.html")):
        label = page.relative_to(site)
        size = page.stat().st_size
        if size > REFERENCE_MAX_BYTES:
            errors.append(f"{label}: {size} bytes exceeds the {REFERENCE_MAX_BYTES} byte budget")
        items = parse(page).outline_items
        if items > REFERENCE_MAX_OUTLINE_ITEMS:
            errors.append(f"{label}: {items} outline items exceed the budget of {REFERENCE_MAX_OUTLINE_ITEMS}")
    return errors


def main() -> int:
    """Run every artifact check and return a process exit code."""
    if not (SITE / "index.html").is_file():
        print(f"{SITE} has no built site; run make docs", file=sys.stderr)
        return 1
    errors = (
        check_inventory(SITE)
        + check_favicon(SITE)
        + check_redirects(SITE)
        + check_links(SITE)
        + check_reference_budgets(SITE)
    )
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        print(f"{len(errors)} documentation artifact errors", file=sys.stderr)
        return 1
    pages = sum(1 for _ in SITE.rglob("*.html"))
    print(
        f"Verified objects.inv, favicon.ico, {len(REDIRECTS)} redirects, internal links across {pages} pages "
        "and Reference page budgets"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
