import json
import subprocess
import sys
from pathlib import Path

import pytest
from litestar.testing import TestClient

from tests.fixtures.apps.cli import http_app

FIXTURE = Path(__file__).parents[1] / "fixtures" / "apps" / "cli.py"


def invoke(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "litestar",
            "--app",
            "tests.fixtures.apps.cli:app",
            "--app-dir",
            str(FIXTURE.parents[3]),
            "asyncapi",
            "export",
            *args,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_headless_export_matches_http() -> None:
    import msgspec.json

    from litestar_asyncapi import AsyncAPIPlugin

    result = invoke()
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
    messages = document["channels"]["/events"]["messages"]
    assert messages["events_receive"]["examples"] == [{"payload": ["amount:2.50", 1]}]
    assert invoke().stdout == result.stdout


def test_output_protection_and_yaml(tmp_path: Path) -> None:
    import yaml

    output = tmp_path / "schema.yaml"
    result = invoke("--format", "yaml", "--output", str(output))
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    expected = json.loads(invoke().stdout)
    assert yaml.safe_load(output.read_text()) == expected
    original = output.read_bytes()
    assert invoke("--format", "yaml").stdout.encode() == original
    output.write_text("keep me")
    refused = invoke("--output", str(output))
    assert refused.returncode != 0
    assert refused.stdout == ""
    assert "--overwrite" in refused.stderr
    assert output.read_text() == "keep me"
    assert invoke("--output", str(output), "--overwrite").returncode == 0
    assert json.loads(output.read_text()) == expected


def test_write_failure_and_invalid_format(tmp_path: Path) -> None:
    failed = invoke("--output", str(tmp_path / "missing" / "schema.json"))
    assert failed.returncode != 0
    assert failed.stdout == ""
    assert "AsyncAPI export failed" in failed.stderr
    invalid = invoke("--format", "xml")
    assert invalid.returncode != 0
    assert invalid.stdout == ""
    assert "Invalid value" in invalid.stderr


@pytest.mark.parametrize("name", ["bindings", "openapi", "realtime"])
@pytest.mark.parametrize("version", ["3.0.0", "3.1.0"])
def test_committed_generated_fixtures_match_export(name: str, version: str) -> None:
    from importlib import import_module

    import msgspec.json

    from litestar_asyncapi import AsyncAPIPlugin

    module = import_module(f"tests.fixtures.apps.{name}")
    app = module.app_3_0 if version == "3.0.0" else module.app_3_1
    plugin = app.plugins.get(AsyncAPIPlugin)
    committed = FIXTURE.parents[1] / "asyncapi" / f"{name}-{version}.json"
    exported = msgspec.json.format(plugin.get_asyncapi_json(app), indent=2).decode("utf-8")
    assert "prefixItems" not in exported
    assert committed.read_text(encoding="utf-8") == exported + "\n"


def test_lazy_pyyaml_raises_missing_dependency_when_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    import click
    from litestar.exceptions import MissingDependencyException

    from litestar_asyncapi import AsyncAPIPlugin
    from litestar_asyncapi.asyncapi import serialization

    monkeypatch.setitem(sys.modules, "yaml", None)
    cli_module = importlib.reload(importlib.import_module("litestar_asyncapi.cli"))

    with pytest.raises(MissingDependencyException, match=r"pyyaml.*yaml"):
        serialization.encode_document_yaml({"asyncapi": "3.1.0"})

    root = click.Group()
    cli_module.register_commands(root, AsyncAPIPlugin())
    export_cmd = root.commands["asyncapi"].commands["export"]
    with pytest.raises(MissingDependencyException, match=r"pyyaml.*yaml"):
        export_cmd.callback(http_app, "yaml", None, False)
