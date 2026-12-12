"""Unit tests for the documentation build, redirect, and verification scripts."""

import ast
import importlib
import json
import sys
from pathlib import Path
from types import ModuleType

import click
import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]

if not ((REPO_ROOT / "tools" / "docs").is_dir() and (REPO_ROOT / "zensical.toml").is_file()):
    pytest.skip("documentation tooling is only available in a source checkout", allow_module_level=True)

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_tool(name: str) -> ModuleType:
    """Import a documentation tooling module from the source checkout."""
    return importlib.import_module(f"tools.docs.{name}")


export_example_documents = _load_tool("export_example_documents")
generate_cli_docs = _load_tool("generate_cli_docs")
postbuild = _load_tool("postbuild")
scan_public_docstrings = _load_tool("scan_public_docstrings")
verify_docs_artifacts = _load_tool("verify_docs_artifacts")


def _create_synthetic_site(site: Path) -> None:
    """Create minimal built site pages matching every redirect target."""
    targets = set(postbuild.REDIRECTS.values())
    for target in targets:
        page_dir = site if target == "./" else site / target
        page_dir.mkdir(parents=True, exist_ok=True)
        body = (
            '<h3 id="litestar_asyncapi.AsyncAPIPlugin">AsyncAPIPlugin</h3>'
            if target == "reference/plugin/"
            else "<h1>Page</h1>"
        )
        (page_dir / "index.html").write_text(f"<!DOCTYPE html><html><body>{body}</body></html>\n", encoding="utf-8")
    favicon = site / "_static" / "favicon.ico"
    favicon.parent.mkdir(parents=True, exist_ok=True)
    favicon.write_bytes(b"\x00\x00\x01\x00" + b"\x00" * 24)


def test_postbuild_shared_fragments_idempotent_and_collision_safe(tmp_path: Path) -> None:
    """Redirect generation writes one shared fragment map, stays idempotent, and protects real pages."""
    site = tmp_path / "site"
    _create_synthetic_site(site)
    site_url = postbuild.load_site_url()

    first = postbuild.write_redirects(site, site_url=site_url)
    assert len(first) == len(postbuild.REDIRECTS)

    fragments_file = site / postbuild.LEGACY_FRAGMENTS_PATH
    assert fragments_file.is_file()
    fragment_map = json.loads(fragments_file.read_text(encoding="utf-8"))
    assert fragment_map["litestar_asyncapi.AsyncAPIPlugin"] == ["reference/plugin/", "litestar_asyncapi.AsyncAPIPlugin"]
    assert fragment_map["litestar_asyncapi.plugins.core.AsyncAPIPlugin"] == [
        "reference/plugin/",
        "litestar_asyncapi.AsyncAPIPlugin",
    ]

    for source, target in postbuild.REDIRECTS.items():
        stub = site / source
        text = stub.read_text(encoding="utf-8")
        assert postbuild.REDIRECT_MARKER in text
        expected_canonical = f"{site_url}{'' if target == './' else target}"
        assert f'<link rel="canonical" href="{expected_canonical}">' in text
        if source.startswith("reference/"):
            assert stub.stat().st_size < verify_docs_artifacts.REDIRECT_STUB_MAX_BYTES
            assert "_legacy-fragments.json" in text

    snapshot = {path: path.read_text(encoding="utf-8") for path in first}
    second = postbuild.write_redirects(site, site_url=site_url)
    assert second == first
    assert {path: path.read_text(encoding="utf-8") for path in second} == snapshot

    collision_site = tmp_path / "collision"
    _create_synthetic_site(collision_site)
    existing = collision_site / "getting-started.html"
    existing.write_text("<html><body>Real page</body></html>", encoding="utf-8")
    with pytest.raises(FileExistsError, match=r"getting-started\.html"):
        postbuild.write_redirects(collision_site, site_url=site_url)


def test_verify_docs_artifacts_redirects_favicon_and_site_prefix(tmp_path: Path) -> None:
    """Artifact verifier validates shared fragments, canonical links, favicon, and dynamic site prefix."""
    site = tmp_path / "site"
    _create_synthetic_site(site)
    custom_config = tmp_path / "zensical.toml"
    custom_config.write_text('[project]\nsite_url = "https://example.org/custom-prefix"\n', encoding="utf-8")

    site_url = postbuild.load_site_url(custom_config)
    assert site_url == "https://example.org/custom-prefix/"
    assert verify_docs_artifacts.load_site_prefix(custom_config) == "/custom-prefix/"

    postbuild.write_redirects(site, site_url=site_url)
    verify_docs_artifacts.parse.cache_clear()
    assert verify_docs_artifacts.check_redirects(site, site_url=site_url) == []
    assert verify_docs_artifacts.check_favicon(site) == []

    fragments_file = site / postbuild.LEGACY_FRAGMENTS_PATH
    fragments_file.write_text('{"stale": ["reference/", "stale"]}', encoding="utf-8")
    errors = verify_docs_artifacts.check_redirects(site, site_url=site_url)
    assert any("out of sync" in error for error in errors)

    fragments_file.write_text("{not-json", encoding="utf-8")
    errors = verify_docs_artifacts.check_redirects(site, site_url=site_url)
    assert any("invalid JSON" in error for error in errors)

    (site / "_static" / "favicon.ico").write_bytes(b"")
    assert verify_docs_artifacts.check_favicon(site)


def test_generate_cli_docs_escapes_cells_and_omits_unset_default() -> None:
    """CLI table rows escape pipes and newlines and suppress Click's UNSET sentinel."""

    @click.command()
    @click.option("--mode", type=click.Choice(["a|b", "c"]), help="Line one\nLine two | detail")
    def sample(mode: str | None) -> None:
        del mode

    rows = generate_cli_docs.option_rows(sample)
    assert len(rows) == 1
    row = rows[0]
    assert "\n" not in row
    assert r"a\|b" in row
    assert r"Line one Line two \| detail" in row
    assert "UNSET" not in row
    assert "Sentinel" not in row

    core_unset = getattr(click.core, "UNSET", None)
    if core_unset is not None:
        assert generate_cli_docs.has_default(core_unset) is False


def test_export_example_documents_is_repeatable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exporting the same example twice without clearing OUTPUT succeeds."""
    output_dir = tmp_path / "_generated"
    monkeypatch.setattr(export_example_documents, "OUTPUT", output_dir)
    monkeypatch.setattr(export_example_documents, "FRAGMENTS", output_dir / "fragments")

    example = export_example_documents.example_files()[0]
    first = export_example_documents.export(example)
    second = export_example_documents.export(example)
    assert first == second
    assert first.is_file()


def test_scan_public_docstrings_nested_dataclasses_and_optimized_help(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scanner flags nested public dataclass fields, skips private nested classes, and survives -OO."""
    source = """
from dataclasses import dataclass

class Outer:
    @dataclass
    class PublicNested:
        documented: str
        '''Field doc.'''
        missing: int

    @dataclass
    class _PrivateNested:
        secret: int
"""
    tree = ast.parse(source)
    missing = list(scan_public_docstrings.missing_field_docstrings(tree))
    assert len(missing) == 1
    assert missing[0][1] == "Outer.PublicNested.missing"

    monkeypatch.setattr(scan_public_docstrings, "__doc__", None)
    with pytest.raises(SystemExit) as exc_info:
        scan_public_docstrings.main(["--help"])
    assert exc_info.value.code == 0


def test_strip_generated_page_actions_removes_broken_cli_github_links(tmp_path: Path) -> None:
    """Generated CLI page strips broken GitHub edit/raw links idempotently while leaving other links intact."""
    cli_dir = tmp_path / "reference" / "cli"
    cli_dir.mkdir(parents=True)
    cli_page = cli_dir / "index.html"
    cli_page.write_text(
        "<article>"
        '<a href="https://github.com/cofin/litestar-asyncapi/edit/main/docs/reference/cli.md" title="Edit"><svg></svg></a>'
        '<a href="https://github.com/cofin/litestar-asyncapi/raw/main/docs/reference/cli.md" title="Raw"><svg></svg></a>'
        '<a href="https://github.com/cofin/litestar-asyncapi">Repo</a>'
        "</article>\n",
        encoding="utf-8",
    )

    assert postbuild.strip_generated_page_actions(tmp_path) == 2
    content = cli_page.read_text(encoding="utf-8")
    assert "docs/reference/cli.md" not in content
    assert '<a href="https://github.com/cofin/litestar-asyncapi">Repo</a>' in content
    assert postbuild.strip_generated_page_actions(tmp_path) == 0
