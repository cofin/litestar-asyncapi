"""Unit tests for the documentation build and verification scripts."""

import ast
import importlib
import sys
from pathlib import Path
from types import ModuleType

import click
import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]

if not ((REPO_ROOT / "tools" / "docs").is_dir() and (REPO_ROOT / "docs" / "conf.py").is_file()):
    pytest.skip("documentation tooling is only available in a source checkout", allow_module_level=True)

nodes = pytest.importorskip("docutils.nodes")
docutils_utils = pytest.importorskip("docutils.utils")
pytest.importorskip("sphinx")

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_tool(name: str) -> ModuleType:
    """Import a documentation tooling module from the source checkout."""
    return importlib.import_module(f"tools.docs.{name}")


export_example_documents = _load_tool("export_example_documents")
generate_cli_docs = _load_tool("generate_cli_docs")
llms_txt = _load_tool("llms_txt")
scan_public_docstrings = _load_tool("scan_public_docstrings")
update_inventories = _load_tool("update_inventories")
verify_docs_artifacts = _load_tool("verify_docs_artifacts")


def test_generate_cli_docs_renders_rst_list_table_and_omits_unset_default() -> None:
    """CLI options render as reStructuredText list-table rows and suppress Click's UNSET sentinel."""

    @click.command()
    @click.option("--mode", type=click.Choice(["a|b", "c"]), help="Line one\nLine two | detail")
    def sample(mode: str | None) -> None:
        del mode

    rows = generate_cli_docs.option_rows(sample)
    block = "\n".join(rows)
    assert "``--mode``" in block
    assert "``a|b``, ``c``" in block
    assert "Line one Line two | detail" in block
    assert "UNSET" not in block
    assert "Sentinel" not in block

    section = "\n".join(generate_cli_docs.command_section("litestar sample", sample))
    assert ".. list-table:: Options" in section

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


def test_update_inventories_validates_and_builds_offline_mapping(tmp_path: Path) -> None:
    """InventoryUpdater rejects invalid headers and builds offline-safe intersphinx mappings."""
    with pytest.raises(ValueError, match="Invalid Sphinx inventory v2 header"):
        update_inventories.InventoryUpdater.validate_inventory_bytes("https://example.com/", b"not an inventory")

    docs_dir = tmp_path / "docs"
    inv_dir = docs_dir / "_inv"
    inv_dir.mkdir(parents=True)
    (inv_dir / "python.inv").write_bytes(b"# Sphinx inventory version 2\n")

    offline_mapping = update_inventories.InventoryUpdater.build_intersphinx_mapping(docs_dir, offline=True)
    assert offline_mapping == {"python": ("https://docs.python.org/3", ("_inv/python.inv",))}

    online_mapping = update_inventories.InventoryUpdater.build_intersphinx_mapping(docs_dir, offline=False)
    assert online_mapping["python"] == ("https://docs.python.org/3", ("_inv/python.inv", None))
    assert online_mapping["litestar"] == ("https://docs.litestar.dev/latest/", (None,))


def test_llms_txt_section_grouping_urls_and_redirects(tmp_path: Path) -> None:
    """SphinxLlmsGenerator groups pages, resolves URLs, and writes hash-preserving redirects."""
    generator = llms_txt.SphinxLlmsGenerator()
    assert generator.resolve_doc_url("index") == "https://cofin.github.io/litestar-asyncapi/"
    assert (
        generator.resolve_doc_url("reference/plugin")
        == "https://cofin.github.io/litestar-asyncapi/reference/plugin.html"
    )
    assert generator.resolve_section_group("reference/plugin") == "API Reference"
    assert generator.resolve_section_group("documentation-ui") == "Integrations"
    assert generator.resolve_section_group("getting-started") == "Overview & Getting Started"

    written = llms_txt.write_legacy_redirects(tmp_path, {"reference.html": "reference/index.html"})
    assert written == [tmp_path / "reference.html"]
    stub = written[0].read_text(encoding="utf-8")
    assert "url=reference/index.html" in stub
    assert "window.location.hash" in stub


def test_verify_docs_artifacts_reports_missing_and_oversized_outputs(tmp_path: Path) -> None:
    """Artifact verification passes on valid output and flags missing files, oversized pages, and excess TOC items."""
    missing_errors = verify_docs_artifacts.verify(tmp_path / "missing")
    assert missing_errors == [f"Built documentation directory does not exist: {tmp_path / 'missing'}"]

    site = tmp_path / "html"
    ref_dir = site / "reference"
    ref_dir.mkdir(parents=True)
    (site / "objects.inv").write_bytes(b"# Sphinx inventory version 2\n")
    (site / "llms.txt").write_text("# Litestar AsyncAPI\n", encoding="utf-8")
    (site / "llms-full.txt").write_text("AsyncAPIPlugin AsyncAPIConfig litestar asyncapi export\n", encoding="utf-8")
    for src, target in verify_docs_artifacts.LEGACY_REDIRECTS.items():
        (site / src).write_text(f'<a href="{target}">{target}</a>', encoding="utf-8")
    (ref_dir / "plugin.html").write_text(
        '<div class="localtoc"><ul><li><a href="#a">a</a></li></ul></div><p>Clean</p>', encoding="utf-8"
    )
    assert verify_docs_artifacts.verify(site) == []

    excessive_toc = "<li>x</li>" * (verify_docs_artifacts.MAX_LOCAL_TOC_ITEMS + 1)
    (ref_dir / "plugin.html").write_text(
        f'<div class="localtoc"><ul>{excessive_toc}</ul></div>'
        + ("a" * (verify_docs_artifacts.MAX_REFERENCE_BYTES + 1)),
        encoding="utf-8",
    )
    errors = verify_docs_artifacts.verify(site)
    assert any("bytes (limit" in err for err in errors)
    assert any("local TOC items (limit" in err for err in errors)


def test_llms_txt_unescapes_docutils_null_sentinel() -> None:
    """Inline Docutils Text nodes render via astext() without leaking NUL escape markers."""
    generator = llms_txt.SphinxLlmsGenerator()
    doc = docutils_utils.new_document("test")
    para = nodes.paragraph()
    para += nodes.literal("", "typing.Literal")
    para += nodes.Text("\x00 ['off', 'auto']")
    doc += para

    rendered = generator.render_doctree(doc)
    assert "\x00" not in rendered
    assert "`typing.Literal`['off', 'auto']" in rendered


@pytest.mark.parametrize(
    ("rel_path", "payload"),
    [
        ("llms.txt", b"# Litestar AsyncAPI\n\x00"),
        ("llms-full.txt", b"AsyncAPIPlugin AsyncAPIConfig litestar asyncapi export\x00"),
        ("index.html", b"<html><body>ok\x00</body></html>"),
        ("reference/plugin.html", b'<div class="localtoc"><ul><li><a href="#a">a</a></li></ul></div>\x00'),
    ],
)
def test_verify_docs_artifacts_rejects_nul_bytes_in_text_outputs_only(
    tmp_path: Path, rel_path: str, payload: bytes
) -> None:
    """NUL-byte checks fail on llms and HTML text outputs while ignoring binary .inv files."""
    site = tmp_path / "html"
    ref_dir = site / "reference"
    cache_dir = site / ".doctrees" / "__intersphinx_cache__"
    ref_dir.mkdir(parents=True)
    cache_dir.mkdir(parents=True)
    (site / "objects.inv").write_bytes(b"# Sphinx inventory version 2\n\x00binary")
    (cache_dir / "python.inv").write_bytes(b"# Sphinx inventory version 2\n\x00binary")
    (site / "llms.txt").write_text("# Litestar AsyncAPI\n", encoding="utf-8")
    (site / "llms-full.txt").write_text("AsyncAPIPlugin AsyncAPIConfig litestar asyncapi export\n", encoding="utf-8")
    (site / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")
    for src, target in verify_docs_artifacts.LEGACY_REDIRECTS.items():
        (site / src).write_text(f'<a href="{target}">{target}</a>', encoding="utf-8")
    (ref_dir / "plugin.html").write_text(
        '<div class="localtoc"><ul><li><a href="#a">a</a></li></ul></div><p>Clean</p>', encoding="utf-8"
    )
    assert verify_docs_artifacts.verify(site) == []

    (site / rel_path).write_bytes(payload)
    errors = verify_docs_artifacts.verify(site)
    assert f"{rel_path} contains a NUL byte" in errors
