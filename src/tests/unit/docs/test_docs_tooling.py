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

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_tool(name: str) -> ModuleType:
    """Import a documentation tooling module from the source checkout."""
    return importlib.import_module(f"tools.docs.{name}")


export_example_documents = _load_tool("export_example_documents")
generate_cli_docs = _load_tool("generate_cli_docs")
scan_public_docstrings = _load_tool("scan_public_docstrings")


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
