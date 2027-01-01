"""Integration tests for the headless AsyncAPI export CLI command."""

import importlib
import json
import subprocess
import sys
from pathlib import Path

import click
import msgspec.json
import pytest
import yaml
from click.testing import CliRunner, Result
from litestar.cli.main import litestar_group
from litestar.exceptions import MissingDependencyException
from litestar.testing import TestClient

from litestar_asyncapi import AsyncAPIPlugin
from litestar_asyncapi._compat import IS_LITESTAR_V2
from litestar_asyncapi.asyncapi import serialization
from tests.fixtures.apps.cli import http_app

FIXTURE = Path(__file__).parents[1] / "fixtures" / "apps" / "cli.py"
APP_DIR = str(FIXTURE.parents[3])


def invoke_cli(*args: str) -> Result:
    return CliRunner().invoke(
        litestar_group, ["--app", "tests.fixtures.apps.cli:app", "--app-dir", APP_DIR, "asyncapi", "export", *args]
    )


def test_headless_export_matches_http() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "litestar",
            "--app",
            "tests.fixtures.apps.cli:app",
            "--app-dir",
            APP_DIR,
            "asyncapi",
            "export",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    with TestClient(http_app) as client:
        assert json.loads(result.stdout) == client.get("/asyncapi/asyncapi.json").json()
    expected_formatted = (
        msgspec.json.format(http_app.plugins.get(AsyncAPIPlugin).get_asyncapi_json(http_app), indent=2).decode("utf-8")
        + "\n"
    )
    assert result.stdout == expected_formatted
    document = json.loads(result.stdout)
    assert document["servers"]["local"] == {"host": "localhost:8000", "protocol": "ws"}
    assert document["channels"]["/events"]["messages"]["events_receive"]["examples"] == [
        {"payload": ["amount:2.50", 1]}
    ]
    assert invoke_cli().stdout == result.stdout


def test_output_protection_and_yaml(tmp_path: Path) -> None:
    output = tmp_path / "schema.yaml"
    result = invoke_cli("--format", "yaml", "--output", str(output))
    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    expected = json.loads(invoke_cli().stdout)
    assert yaml.safe_load(output.read_text(encoding="utf-8")) == expected
    original = output.read_bytes()
    assert invoke_cli("--format", "yaml").stdout.encode("utf-8") == original

    output.write_text("keep me", encoding="utf-8")
    refused = invoke_cli("--output", str(output))
    assert refused.exit_code != 0
    assert "--overwrite" in refused.output
    assert output.read_text(encoding="utf-8") == "keep me"

    overwritten = invoke_cli("--output", str(output), "--overwrite")
    assert overwritten.exit_code == 0, overwritten.output
    assert json.loads(output.read_text(encoding="utf-8")) == expected


def test_write_failure_and_invalid_format(tmp_path: Path) -> None:
    failed = invoke_cli("--output", str(tmp_path / "missing" / "schema.json"))
    assert failed.exit_code != 0
    assert "AsyncAPI export failed" in failed.output

    invalid = invoke_cli("--format", "xml")
    assert invalid.exit_code != 0
    assert "Invalid value" in invalid.output


@pytest.mark.parametrize("name", ["bindings", "openapi", "realtime"])
@pytest.mark.parametrize("version", ["3.0.0", "3.1.0"])
def test_committed_generated_fixtures_match_export(name: str, version: str) -> None:
    module = importlib.import_module(f"tests.fixtures.apps.{name}")
    app = module.app_3_0 if version == "3.0.0" else module.app_3_1
    plugin = app.plugins.get(AsyncAPIPlugin)
    committed = FIXTURE.parents[1] / "asyncapi" / f"{name}-{version}.json"
    exported = msgspec.json.format(plugin.get_asyncapi_json(app), indent=2).decode("utf-8")
    assert "prefixItems" not in exported
    assert committed.read_text(encoding="utf-8") == exported + "\n"


def test_lazy_pyyaml_raises_missing_dependency_when_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "yaml", None)
    cli_module = importlib.reload(importlib.import_module("litestar_asyncapi.cli"))

    with pytest.raises(MissingDependencyException, match=r"pyyaml.*litestar-asyncapi\[yaml\]"):
        serialization.encode_document_yaml({"asyncapi": "3.1.0"})

    root = click.Group()
    cli_module.register_commands(root, AsyncAPIPlugin())
    export_cmd = root.commands["asyncapi"].commands["export"]
    with pytest.raises(MissingDependencyException, match=r"pyyaml.*litestar-asyncapi\[yaml\]"):
        export_cmd.callback(http_app, "yaml", None, False)


def test_cli_falls_back_to_plain_click_without_rich_click(monkeypatch: pytest.MonkeyPatch) -> None:
    cli_module = importlib.import_module("litestar_asyncapi.cli")
    monkeypatch.setitem(sys.modules, "rich_click", None)
    try:
        cli_module = importlib.reload(cli_module)
        assert cli_module.click is click
        root = click.Group()
        cli_module.register_commands(root, AsyncAPIPlugin())
        export_cmd = root.commands["asyncapi"].commands["export"]
        assert export_cmd.name == "export"
    finally:
        monkeypatch.undo()
        importlib.reload(cli_module)


def test_cli_missing_click_raises_missing_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    cli_module = importlib.import_module("litestar_asyncapi.cli")
    monkeypatch.setitem(sys.modules, "rich_click", None)
    monkeypatch.setitem(sys.modules, "click", None)
    try:
        with pytest.raises(MissingDependencyException, match=r"click.*litestar-asyncapi\[cli\]"):
            importlib.reload(cli_module)
    finally:
        monkeypatch.undo()
        importlib.reload(cli_module)


def test_core_runtime_works_without_optional_dependencies() -> None:
    blocked = ("click", "rich_click", "rich", "uvicorn", "polyfactory", "faker") + (() if IS_LITESTAR_V2 else ("yaml",))
    script = (
        "import sys\n"
        f"for name in {blocked!r}:\n"
        "    sys.modules[name] = None\n"
        "from litestar import Litestar, websocket_listener\n"
        "from litestar_asyncapi import AsyncAPIPlugin\n"
        "@websocket_listener('/ping')\n"
        "async def ping(data: str) -> str:\n"
        "    return data\n"
        "plugin = AsyncAPIPlugin()\n"
        "app = Litestar([ping], plugins=[plugin])\n"
        "doc = plugin.get_asyncapi_document(app)\n"
        "assert '/ping' in doc['channels']\n"
    )
    result = subprocess.run(
        [sys.executable, "-B", "-I", "-c", script], capture_output=True, text=True, check=False, timeout=30
    )
    assert result.returncode == 0, result.stderr
