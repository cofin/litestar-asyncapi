"""Integration tests for AsyncAPIPlugin caching, ownership, slots, and hot paths."""

import copy
import json

import pytest
from litestar import Litestar, websocket_listener
from litestar.channels import ChannelsPlugin
from litestar.channels.backends.memory import MemoryChannelsBackend
from litestar.exceptions import ImproperlyConfiguredException
from litestar.plugins import CLIPlugin, InitPlugin, ReceiveRoutePlugin
from litestar.routes.websocket import WebSocketRoute
from litestar.testing import TestClient

from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin, DocsConfig
from litestar_asyncapi._compat import IS_LITESTAR_V2
from litestar_asyncapi.asyncapi.extractors.channels import _configured_topics
from litestar_asyncapi.asyncapi.generator import AsyncAPIGenerator
from litestar_asyncapi.plugins import JsonRenderPlugin
from litestar_asyncapi.plugins import core as core_module
from litestar_asyncapi.spec import AsyncAPI, Components, Schema, Server


def test_plugin_caches_document_and_schema() -> None:
    @websocket_listener("/listen")
    async def listener(socket: object, data: str) -> str:
        raise RuntimeError

    plugin = AsyncAPIPlugin(config=AsyncAPIConfig(use_cache=True))
    app = Litestar(route_handlers=[listener], plugins=[plugin])

    doc1 = plugin.get_asyncapi(app)
    doc2 = plugin.get_asyncapi(app)
    assert doc1 is not doc2
    assert doc1 == doc2

    schema1 = plugin.get_asyncapi_document(app)
    schema2 = plugin.get_asyncapi_document(app)
    assert schema1 is not schema2
    assert schema1 == schema2

    plugin.clear_cache()
    doc3 = plugin.get_asyncapi(app)
    assert doc3 is not doc1


def test_public_schema_mutation_cannot_poison_cache() -> None:
    plugin = AsyncAPIPlugin()
    app = Litestar([], plugins=[plugin])
    schema = plugin.get_asyncapi_document(app)
    schema["info"]["title"] = "poisoned"
    assert plugin.get_asyncapi_document(app)["info"]["title"] == "Litestar API"


@pytest.mark.parametrize("use_cache", [False, True])
def test_plugin_rejects_second_application(use_cache: bool) -> None:
    plugin = AsyncAPIPlugin(AsyncAPIConfig(use_cache=use_cache))
    first, second = Litestar([]), Litestar([])
    plugin.get_asyncapi(first)
    with pytest.raises(ImproperlyConfiguredException, match="application"):
        plugin.get_asyncapi_document(second)


def test_plugin_rejects_second_application_after_weakref_collection(monkeypatch: pytest.MonkeyPatch) -> None:
    alive = True

    def expiring_ref(app: Litestar):
        return lambda: app if alive else None

    monkeypatch.setattr(core_module, "make_app_ref", expiring_ref)
    plugin = AsyncAPIPlugin()
    first = Litestar([])
    plugin.get_asyncapi(first)
    alive = False
    with pytest.raises(ImproperlyConfiguredException, match="one application"):
        plugin.get_asyncapi_document(Litestar([]))


@pytest.mark.parametrize("use_cache", [False, True])
def test_all_document_accessors_are_defensive_and_clear_preserves_binding(use_cache: bool) -> None:
    plugin = AsyncAPIPlugin(
        AsyncAPIConfig(use_cache=use_cache, servers={"main": Server(host="original", protocol="ws")})
    )
    app = Litestar([])
    document = plugin.get_asyncapi(app)
    document.info.title = "poisoned"
    document.servers["main"].host = "poisoned"
    document.components.schemas["poisoned"] = False
    schema = plugin.get_asyncapi_document(app)
    schema["servers"]["main"]["host"] = "poisoned"
    schema["info"]["title"] = "poisoned"
    assert plugin.get_asyncapi(app).servers["main"].host == "original"
    assert plugin.get_asyncapi_document(app)["info"]["title"] == "Litestar API"
    assert json.loads(plugin.get_asyncapi_json(app))["servers"]["main"]["host"] == "original"
    plugin.clear_cache()
    with pytest.raises(ImproperlyConfiguredException, match="one application"):
        plugin.get_asyncapi(Litestar([]))
    assert plugin.get_asyncapi(app).info.title == "Litestar API"


@pytest.mark.parametrize("use_cache", [False, True])
def test_generation_is_lazy_and_cache_invalidation_is_explicit(
    monkeypatch: pytest.MonkeyPatch, use_cache: bool
) -> None:
    original = AsyncAPIGenerator.build_asyncapi
    calls: list[Litestar] = []

    def build(generator: AsyncAPIGenerator) -> AsyncAPI:
        calls.append(generator.app)
        return original(generator)

    monkeypatch.setattr(AsyncAPIGenerator, "build_asyncapi", build)
    plugin = AsyncAPIPlugin(AsyncAPIConfig(use_cache=use_cache))
    app = Litestar([], plugins=[plugin], openapi_config=None)
    assert calls == []
    plugin.get_asyncapi(app)
    plugin.get_asyncapi_document(app)
    plugin.get_asyncapi_json(app)
    assert len(calls) == (1 if use_cache else 3)
    plugin.config.title = "updated"
    assert plugin.get_asyncapi_document(app)["info"]["title"] == ("AsyncAPI" if use_cache else "updated")
    plugin.clear_cache()
    assert plugin.get_asyncapi_document(app)["info"]["title"] == "updated"


def test_request_host_and_nested_document_mutations_do_not_change_cached_json() -> None:
    config = AsyncAPIConfig(components=Components(schemas={"Example": Schema(default={"nested": [None]})}))
    plugin = AsyncAPIPlugin(config)
    app = Litestar([], plugins=[plugin])
    document = plugin.get_asyncapi(app)
    document.components.schemas["Example"].default["nested"].append("poisoned")
    with TestClient(app) as client:
        first = client.get("/asyncapi/asyncapi.json", headers={"host": "first.invalid"})
        second = client.get("/asyncapi/asyncapi.json", headers={"host": "second.invalid"})
    assert first.content == second.content == plugin.get_asyncapi_json(app)
    assert first.json()["components"]["schemas"]["Example"]["default"] == {"nested": [None]}


def test_plugin_hierarchy_slots_and_dynamic_route_invalidation() -> None:
    """Verify plugin inheritance, slots, and cache invalidation on dynamic ``app.register``.

    Upstream Litestar 3.0.0b0 resets ``app.routes`` when ``Litestar.register()`` runs
    after startup, so asserting exact equality with ``app.routes`` verifies cache
    invalidation across both versions while Litestar 2 also preserves ``/initial``.
    """

    @websocket_listener("/initial")
    async def initial(data: str) -> str:
        return data

    @websocket_listener("/dynamic")
    async def dynamic(data: str) -> str:
        return data

    plugin = AsyncAPIPlugin()
    assert isinstance(plugin, (InitPlugin, CLIPlugin, ReceiveRoutePlugin))
    assert "__slots__" in AsyncAPIPlugin.__dict__
    if all("__slots__" in base.__dict__ for base in AsyncAPIPlugin.__mro__ if base is not object):
        assert not hasattr(plugin, "__dict__")

    app = Litestar([initial], plugins=[plugin])
    assert app.plugins.get(AsyncAPIPlugin) is plugin

    first_schema = plugin.get_asyncapi_document(app)
    assert set(first_schema["channels"]) == {"/initial"}

    app.register(dynamic)
    updated_schema = plugin.get_asyncapi_document(app)
    registered_ws_paths = {route.path_format for route in app.routes if isinstance(route, WebSocketRoute)}
    assert "/dynamic" in updated_schema["channels"]
    assert set(updated_schema["channels"]) == registered_ws_paths
    if IS_LITESTAR_V2:
        assert set(updated_schema["channels"]) == {"/initial", "/dynamic"}
    assert plugin._app_ref is not None
    assert plugin._app_ref() is app


def test_configured_topics_lookup_handles_subclasses_and_pluginless_apps() -> None:
    class CustomAsyncAPIPlugin(AsyncAPIPlugin):
        __slots__ = ()

    channels_plugin = ChannelsPlugin(MemoryChannelsBackend(), channels=["orders"], arbitrary_channels_allowed=True)
    subclass_plugin = CustomAsyncAPIPlugin()
    app_with_subclass = Litestar([], plugins=[subclass_plugin, channels_plugin])
    topics = _configured_topics(app_with_subclass)
    assert len(topics) == 1
    assert topics[0][0] is channels_plugin
    assert topics[0][1].topics == ("orders",)

    plain_app = Litestar([], plugins=[ChannelsPlugin(MemoryChannelsBackend(), channels=["plain"])])
    plain_topics = _configured_topics(plain_app)
    assert len(plain_topics) == 1
    assert plain_topics[0][1].topics == ("plain",)


def test_single_to_schema_call_and_zero_deepcopy_hot_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    to_schema_calls = 0
    original_to_schema = AsyncAPI.to_schema

    def tracked_to_schema(self: AsyncAPI) -> dict[str, object]:
        nonlocal to_schema_calls
        to_schema_calls += 1
        return original_to_schema(self)

    monkeypatch.setattr(AsyncAPI, "to_schema", tracked_to_schema)

    gen_schema = AsyncAPIGenerator(app=Litestar([]), config=AsyncAPIConfig()).build_document()
    assert gen_schema["asyncapi"] == "3.1.0"
    assert to_schema_calls == 1

    to_schema_calls = 0
    uncached = AsyncAPIPlugin(AsyncAPIConfig(use_cache=False))
    uncached_app = Litestar([], plugins=[uncached])
    deepcopy_calls = 0
    original_deepcopy = copy.deepcopy

    def tracked_deepcopy(value: object, memo: object = None) -> object:
        nonlocal deepcopy_calls
        deepcopy_calls += 1
        return original_deepcopy(value, memo) if memo is not None else original_deepcopy(value)

    monkeypatch.setattr(core_module, "deepcopy", tracked_deepcopy)
    uncached_schema = uncached.get_asyncapi_document(uncached_app)
    assert uncached_schema["asyncapi"] == "3.1.0"
    assert to_schema_calls == 1
    assert deepcopy_calls == 0

    cached = AsyncAPIPlugin(AsyncAPIConfig(use_cache=True))
    app = Litestar([], plugins=[cached])
    cached.get_asyncapi_json(app)
    deepcopy_calls = 0
    with TestClient(app) as client:
        json_response = client.get("/asyncapi/asyncapi.json")
        ui_response = client.get("/asyncapi/")
    assert json_response.status_code == 200
    assert json_response.content == cached.get_asyncapi_json(app)
    assert ui_response.status_code == 200
    assert deepcopy_calls == 0

    class CustomJsonRenderer(JsonRenderPlugin):
        def render(self, request: object, openapi_schema: dict[str, object]) -> bytes:
            del request
            return f"custom:{openapi_schema['info']['title']}".encode()

    subclass_app = Litestar(
        [],
        plugins=[
            AsyncAPIPlugin(
                AsyncAPIConfig(
                    title="Subclass", docs=DocsConfig(render_plugins=[CustomJsonRenderer(path="/custom.json")])
                )
            )
        ],
    )
    with TestClient(subclass_app) as client:
        assert client.get("/asyncapi/custom.json").text == "custom:Subclass"


@pytest.mark.parametrize("use_cache", [False, True])
def test_deprecated_get_asyncapi_schema_warns_and_preserves_copy_semantics(
    monkeypatch: pytest.MonkeyPatch, use_cache: bool
) -> None:
    plugin = AsyncAPIPlugin(AsyncAPIConfig(use_cache=use_cache))
    app = Litestar([], plugins=[plugin])
    deepcopy_calls = 0
    original_deepcopy = copy.deepcopy

    def tracked_deepcopy(value: object, memo: object = None) -> object:
        nonlocal deepcopy_calls
        deepcopy_calls += 1
        return original_deepcopy(value, memo) if memo is not None else original_deepcopy(value)

    monkeypatch.setattr(core_module, "deepcopy", tracked_deepcopy)
    with pytest.warns(DeprecationWarning, match=r"get_asyncapi_schema\(\) is deprecated.*get_asyncapi_document\(\)"):
        deprecated = plugin.get_asyncapi_schema(app)
    if not use_cache:
        assert deepcopy_calls == 0
    deprecated["info"]["title"] = "mutated"
    assert plugin.get_asyncapi_document(app)["info"]["title"] == "Litestar API"
