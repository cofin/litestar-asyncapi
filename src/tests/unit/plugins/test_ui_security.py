"""Escaping, manifest validation, and bootstrap safety tests for documentation UI."""

import json
import logging
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from litestar import Litestar, Router
from litestar.testing import TestClient

from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin, DocsConfig
from litestar_asyncapi import docs as docs_module
from litestar_asyncapi.plugins import AsyncAPIUIRenderPlugin
from litestar_asyncapi.plugins import renderers as renderers_module


@pytest.mark.parametrize("path", ["/asyncapi/", "/asyncapi/playground"])
def test_hostile_titles_urls_and_bootstrap_options_remain_data(path: str) -> None:
    hostile = '"><script>alert(1)</script>'
    renderer = AsyncAPIUIRenderPlugin(config={"value": "</script><script>alert(2)</script>"})
    app = Litestar(
        [],
        plugins=[
            AsyncAPIPlugin(AsyncAPIConfig(title=hostile, docs=DocsConfig(render_plugins=[renderer], interactive=True)))
        ],
    )
    with TestClient(app) as client:
        text = client.get(path).text
    assert "<script>alert" not in text
    assert "&quot;&gt;&lt;script&gt;" in text

    tags: list[tuple[str, dict[str, str | None]]] = []

    class Parser(HTMLParser):
        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            tags.append((tag, dict(attrs)))

    Parser().feed(text)
    assert all(not any(key.startswith("on") for key in attrs) for _, attrs in tags)
    if path == "/asyncapi/":
        match = re.search(r'<script id="asyncapi-config" type="application/json">(.*?)</script>', text)
        assert match is not None
        assert json.loads(match[1])["options"]["value"] == "</script><script>alert(2)</script>"


def test_external_bootstrap_and_playground_report_errors_without_autoconnect() -> None:
    app = Litestar([], plugins=[AsyncAPIPlugin(AsyncAPIConfig(docs=DocsConfig(interactive=True)))])
    with TestClient(app) as client:
        page = client.get("/asyncapi/playground").text
        assert "new WebSocket" not in page
        assert 'type="application/json"' in page
        bootstrap = client.get("/asyncapi/assets/bootstrap.js").text
        assert "Configure an explicit ws/wss server" in page
        assert "location.host" not in bootstrap
        assert 'status.setAttribute("role", "alert")' in bootstrap
        assert "if (!config.entryUrl)" in bootstrap
        assert 'console.error("AsyncAPI documentation failed to load", error)' in bootstrap


def test_bootstrap_manifest_rejects_legacy_frontend_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reset_manifest_cache: None, caplog: pytest.LogCaptureFixture
) -> None:
    ui_dir = tmp_path / "ui"
    ui_dir.mkdir(parents=True)
    (ui_dir / "manifest.json").write_text(json.dumps({"frontend/react.ts": {"file": "react.js"}}), encoding="utf-8")
    monkeypatch.setattr(docs_module, "asset_directory", lambda: tmp_path)
    app = Litestar([], plugins=[AsyncAPIPlugin()])
    with caplog.at_level(logging.WARNING, logger="litestar_asyncapi.docs"), TestClient(app) as client:
        html = client.get("/asyncapi/").text
    assert 'role="alert">Packaged documentation assets are missing.' in html
    assert "Failed to read AsyncAPI documentation manifest" in caplog.text
    match = re.search(r'<script id="asyncapi-config" type="application/json">(.*?)</script>', html)
    assert match is not None
    assert "entryUrl" not in json.loads(match[1])


def test_bootstrap_config_uses_router_type_encoders_without_decode_roundtrip() -> None:
    class CustomOption:
        def __init__(self, text: str) -> None:
            self.text = text

    assert not hasattr(renderers_module, "decode_json")
    renderer = AsyncAPIUIRenderPlugin(config={"custom": CustomOption("</script><script>alert(1)</script>")})
    plugin = AsyncAPIPlugin(AsyncAPIConfig(docs=DocsConfig(enabled=False, render_plugins=[renderer])))
    router = Router(
        "/mounted",
        route_handlers=[plugin.create_docs_router()],
        type_encoders={CustomOption: lambda item: {"encoded": item.text}},
    )
    app = Litestar([router], plugins=[plugin])
    with TestClient(app) as client:
        html = client.get("/mounted/asyncapi/").text

    assert "</script><script>alert(1)</script>" not in html
    assert r"\u003c/script>" in html
    match = re.search(r'<script id="asyncapi-config" type="application/json">(.*?)</script>', html)
    assert match is not None
    assert json.loads(match[1])["options"]["custom"] == {"encoded": "</script><script>alert(1)</script>"}
