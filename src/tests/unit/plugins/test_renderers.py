"""Unit tests for JSON, YAML, UI, and playground render plugins."""

import json
import re
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
import yaml
from litestar import Litestar
from litestar.openapi.plugins import JsonRenderPlugin as NativeJsonRenderPlugin
from litestar.openapi.plugins import YamlRenderPlugin as NativeYamlRenderPlugin
from litestar.testing import TestClient

from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin, DocsConfig
from litestar_asyncapi import docs as docs_module
from litestar_asyncapi.plugins import AsyncAPIRenderPlugin, AsyncAPIUIRenderPlugin, JsonRenderPlugin, YamlRenderPlugin
from litestar_asyncapi.spec import Components, Schema


class DummyRenderPlugin(AsyncAPIRenderPlugin):
    __slots__ = ()

    def render(self, request: object, asyncapi_schema: dict[str, object]) -> bytes:
        return b"ok"


def test_render_plugin_paths_and_has_path() -> None:
    single = DummyRenderPlugin(path="/", media_type="text/plain")
    assert single.paths == ["/"]
    assert single.has_path("/") is True
    assert single.has_path("/missing") is False

    multi = DummyRenderPlugin(path=("/a", "/b"), media_type="text/plain")
    assert multi.paths == ["/a", "/b"]
    assert multi.has_path("/b") is True


def test_json_and_yaml_plugin_defaults() -> None:
    assert JsonRenderPlugin is NativeJsonRenderPlugin
    assert YamlRenderPlugin is NativeYamlRenderPlugin

    json_plugin = next(plugin for plugin in DocsConfig().render_plugins if isinstance(plugin, JsonRenderPlugin))
    assert json_plugin.paths == ["/asyncapi.json"]
    assert json_plugin.media_type == "application/vnd.asyncapi+json"

    yaml_plugin = next(
        plugin for plugin in DocsConfig(yaml=True).render_plugins if isinstance(plugin, YamlRenderPlugin)
    )
    assert yaml_plugin.paths == ["/asyncapi.yaml", "/asyncapi.yml"]
    assert yaml_plugin.media_type == "application/vnd.asyncapi+yaml"


def test_yaml_route_is_opt_in() -> None:
    with TestClient(Litestar([], plugins=[AsyncAPIPlugin()])) as client:
        assert client.get("/asyncapi/asyncapi.json").status_code == 200
        assert client.get("/asyncapi/").status_code == 200
        assert client.get("/asyncapi/asyncapi.yaml").status_code == 404


def test_json_yaml_and_ui_share_app_encoder_normalization() -> None:
    class Token:
        def __init__(self, value: str) -> None:
            self.value = value

    literal = {"token": Token("custom"), "decimal": Decimal("1.25"), "uuid": UUID(int=1), "null": None}
    config = AsyncAPIConfig(
        components=Components(schemas={"Literal": Schema(example=literal)}), docs=DocsConfig(yaml=True)
    )
    plugin = AsyncAPIPlugin(config)
    app = Litestar(
        [], plugins=[plugin], openapi_config=None, type_encoders={Token: lambda value: {"encoded": value.value}}
    )
    with TestClient(app) as client:
        json_value = client.get("/asyncapi/asyncapi.json").json()
        yaml_value = yaml.safe_load(client.get("/asyncapi/asyncapi.yaml").text)
        html_value = client.get("/asyncapi/").text
    match = re.search(r'<script id="asyncapi-config" type="application/json">(.*?)</script>', html_value)
    assert match is not None
    assert json.loads(match[1])["schemaUrl"].endswith("/asyncapi/asyncapi.json")
    assert yaml_value == json_value == plugin.get_asyncapi_document(app)
    assert json_value["components"]["schemas"]["Literal"]["example"] == {
        "token": {"encoded": "custom"},
        "decimal": "1.25",
        "uuid": "00000000-0000-0000-0000-000000000001",
        "null": None,
    }


def test_ui_plugin_renders_packaged_assets_without_remote_defaults() -> None:
    with TestClient(Litestar([], plugins=[AsyncAPIPlugin(AsyncAPIConfig(title="Test API"))])) as client:
        response = client.get("/asyncapi/")
        assert response.status_code == 200
        assert "Test API" in response.text
        assert 'type="application/json"' in response.text
        assert "assets/bootstrap.js" in response.text
        assert "unpkg.com" not in response.text
        assert "cdn.jsdelivr" not in response.text
        assert "fonts.googleapis" not in response.text
        assert "react" in response.text


def test_missing_manifest_preserves_download_and_readable_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, reset_manifest_cache: None
) -> None:
    monkeypatch.setattr(docs_module, "asset_directory", lambda: tmp_path)
    with TestClient(Litestar([], plugins=[AsyncAPIPlugin()])) as client:
        response = client.get("/asyncapi/")
        assert response.status_code == 200
        assert 'role="alert"' in response.text
        assert "assets are missing" in response.text
        assert client.get("/asyncapi/asyncapi.json").status_code == 200


def test_manifest_is_parsed_once_across_pages(monkeypatch: pytest.MonkeyPatch, reset_manifest_cache: None) -> None:
    reads: list[Path] = []
    read_bytes = Path.read_bytes

    def counting_read_bytes(self: Path) -> bytes:
        if self.name == "manifest.json":
            reads.append(self)
        return read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", counting_read_bytes)
    with TestClient(Litestar([], plugins=[AsyncAPIPlugin()])) as client:
        first = client.get("/asyncapi/").text
        second = client.get("/asyncapi/").text
    assert first == second
    assert "assets/ui/" in first
    assert len(reads) == 1


def test_ui_plugin_rejects_unsupported_renderer() -> None:
    with pytest.raises(ValueError, match=r"Unsupported renderer 'redoc'\. Expected 'asyncapi' or 'scalar'\."):
        AsyncAPIUIRenderPlugin(renderer="redoc")  # type: ignore[arg-type]


@pytest.mark.parametrize("renderer", ["asyncapi", "scalar"])
def test_shared_opt_in_console(renderer: str) -> None:
    app = Litestar(plugins=[AsyncAPIPlugin(AsyncAPIConfig(docs=DocsConfig(renderer=renderer, interactive=True)))])
    with TestClient(app) as client:
        page = client.get("/asyncapi/")
        console = client.get("/asyncapi/playground")
        assert page.status_code == console.status_code == 200
        assert "/asyncapi/playground" in page.text
        assert "Validation is advisory" in console.text
        assert "Send transmits the entered text even when invalid" in console.text
        match = re.search(r'<script id="asyncapi-config" type="application/json">(.*?)</script>', console.text)
        assert match is not None
        bootstrap = json.loads(match[1])
        assert bootstrap["entry"] == "react"
        assert bootstrap["options"]["interactive"] is True
        assert bootstrap["schemaUrl"].endswith("/asyncapi/asyncapi.json")
        assert "new WebSocket" not in console.text


def test_interaction_disabled_by_default() -> None:
    with TestClient(Litestar(plugins=[AsyncAPIPlugin()])) as client:
        assert client.get("/asyncapi/playground").status_code == 404
        assert '"interactive":false' in client.get("/asyncapi/").text


def test_shared_renderer_configuration_is_not_mutated() -> None:
    renderer = AsyncAPIUIRenderPlugin()
    enabled = DocsConfig(render_plugins=[renderer], interactive=True)
    disabled = DocsConfig(render_plugins=[renderer])
    assert renderer.interactive is False
    assert len(enabled.render_plugins) == len(disabled.render_plugins) + 1
    with TestClient(Litestar(plugins=[AsyncAPIPlugin(AsyncAPIConfig(docs=disabled))])) as client:
        assert '"interactive":false' in client.get("/asyncapi/").text
        assert client.get("/asyncapi/playground").status_code == 404


def test_scalar_cannot_claim_interactive_support() -> None:
    with pytest.raises(ValueError, match="Scalar does not support interactive WebSockets"):
        AsyncAPIUIRenderPlugin(renderer="scalar", interactive=True)


def test_scalar_notice_and_custom_config_forwarding() -> None:
    custom_config = {
        "showExtensions": ["x-litestar-source", "x-custom"],
        "sources": [
            {"title": "HTTP API", "url": "/schema/openapi.json"},
            {"title": "AsyncAPI", "url": "/asyncapi/asyncapi.json"},
        ],
    }
    plugin = AsyncAPIPlugin(
        AsyncAPIConfig(
            docs=DocsConfig(render_plugins=[AsyncAPIUIRenderPlugin(renderer="scalar", config=custom_config)])
        )
    )
    with TestClient(Litestar(plugins=[plugin])) as client:
        response = client.get("/asyncapi/")
    assert response.status_code == 200
    assert "Scalar displays positional tuples as indexed item variants" in response.text
    assert "zero-length bounds" not in response.text
    assert "boolean payload schemas" not in response.text
    match = re.search(r'<script id="asyncapi-config" type="application/json">(.*?)</script>', response.text)
    assert match is not None
    options = json.loads(match[1])["options"]
    assert options["showExtensions"] == custom_config["showExtensions"]
    assert options["sources"] == custom_config["sources"]
