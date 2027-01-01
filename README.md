<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/_static/banner-inline-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/_static/banner-inline-light.svg">
  <img alt="Litestar AsyncAPI" src="docs/_static/banner-inline-light.svg" width="620">
</picture>

<p><strong>Generate AsyncAPI 3.1 documents and packaged documentation from <a href="https://litestar.dev/">Litestar</a> WebSocket routes, Server-Sent Event routes, and <code>ChannelsPlugin</code> topics.</strong></p>

<p>
  <a href="https://pypi.org/project/litestar-asyncapi/">PyPI</a>
  &middot;
  <a href="https://github.com/cofin/litestar-asyncapi/actions/workflows/ci.yml">CI</a>
  &middot;
  <a href="https://cofin.github.io/litestar-asyncapi/">Documentation</a>
  &middot;
  <a href="https://github.com/cofin/litestar-asyncapi/blob/main/LICENSE">MIT License</a>
  &middot;
  <a href="https://discord.gg/litestar">Discord</a>
</p>

<p>
  <a href="https://cofin.github.io/litestar-asyncapi/getting-started.html">Getting Started</a>
  &middot;
  <a href="https://cofin.github.io/litestar-asyncapi/websocket-handlers.html">WebSockets &amp; SSE</a>
  &middot;
  <a href="https://cofin.github.io/litestar-asyncapi/channels-plugin.html">ChannelsPlugin</a>
  &middot;
  <a href="https://cofin.github.io/litestar-asyncapi/schema-generation.html">Schema Generation</a>
  &middot;
  <a href="https://cofin.github.io/litestar-asyncapi/documentation-ui.html">Documentation UI</a>
  &middot;
  <a href="https://cofin.github.io/litestar-asyncapi/reference/cli.html">CLI Reference</a>
  &middot;
  <a href="https://cofin.github.io/litestar-asyncapi/reference/index.html">API Reference</a>
</p>

</div>

---

`litestar-asyncapi` inspects Litestar WebSocket routes, Server-Sent Event routes, and `ChannelsPlugin` topics to produce AsyncAPI 3.1 documents (or AsyncAPI 3.0 with `spec_version="3.0.0"`). It reuses Litestar's schema generator, DTO transfer shapes, encoders, routers, and CLI. Packaged React and Scalar documentation ship inside the wheel, so Python consumers do not need Node or a CDN.

## Capability Matrix

| Capability | Primary Symbols | Documentation |
| :--- | :--- | :--- |
| **Plugin & Route Config** | `AsyncAPIPlugin`, `AsyncAPIConfig`, `AsyncAPIRouteConfig`, `DocsConfig` | [Getting Started](https://cofin.github.io/litestar-asyncapi/getting-started.html) |
| **WebSocket & SSE Discovery** | `@websocket`, `@websocket_listener`, `@websocket_stream`, `ServerSentEvent` | [WebSocket & SSE Handlers](https://cofin.github.io/litestar-asyncapi/websocket-handlers.html) |
| **Decorators & Explicit Contracts** | `asyncapi_operation`, `asyncapi_message`, `MessageDefinition`, `OperationDefinition`, `ChannelDefinition`, `ReplyDefinition` | [Decorators & Contracts](https://cofin.github.io/litestar-asyncapi/decorators.html) |
| **Native Schema Generation** | Litestar `SchemaCreator`, `DataclassDTO`, `MsgspecDTO`, `PydanticDTO`, Draft07 tuple bounds | [Schema Generation](https://cofin.github.io/litestar-asyncapi/schema-generation.html) |
| **ChannelsPlugin & Security** | `ChannelsPlugin`, `Server`, `SecurityScheme`, OpenAPI server and security inheritance | [ChannelsPlugin](https://cofin.github.io/litestar-asyncapi/channels-plugin.html), [Security & Servers](https://cofin.github.io/litestar-asyncapi/security-and-servers.html) |
| **Packaged UI & Console** | `AsyncAPIUIRenderPlugin`, `AsyncAPIRenderPlugin`, `DocsConfig(renderer=..., interactive=...)` | [Documentation UI & Console](https://cofin.github.io/litestar-asyncapi/documentation-ui.html) |
| **Headless CLI Export** | `litestar asyncapi export`, `AsyncAPIPlugin` | [CLI Reference](https://cofin.github.io/litestar-asyncapi/reference/cli.html) |

## Installation

```bash
uv add litestar-asyncapi
```

Requires Python 3.11 through 3.15 and Litestar `>=2.25.0` (including Litestar 3.0).

### Optional Extras

Core document generation and JSON documentation routes require only `litestar` and `msgspec`. Install optional extras when you use the CLI, YAML output, or generated payload examples:

| Extra | Install Command | Purpose |
| :--- | :--- | :--- |
| `cli` | `uv add "litestar-asyncapi[cli]"` | Enables the `litestar asyncapi` CLI group (`click`; uses `rich-click` automatically when installed) |
| `yaml` | `uv add "litestar-asyncapi[yaml]"` | Enables YAML docs endpoints and `--format yaml` export (`pyyaml`) |
| `examples` | `uv add "litestar-asyncapi[examples]"` | Enables Polyfactory-backed payload example generation (`polyfactory`, `faker`) |
| `all` | `uv add "litestar-asyncapi[all]"` | Installs `cli`, `yaml`, and `examples` together |

## Quickstart

Register `AsyncAPIPlugin` on your Litestar application. Incoming messages are documented as `receive` operations, and outgoing messages are documented as `send` operations.

```python
from dataclasses import dataclass

from litestar import Litestar, websocket_listener
from litestar.dto import DataclassDTO

from litestar_asyncapi import AsyncAPIConfig, AsyncAPIPlugin, DocsConfig
from litestar_asyncapi.spec import Server


@dataclass
class Message:
    text: str


@websocket_listener("/chat", dto=DataclassDTO[Message])
async def chat(data: Message) -> Message:
    return data


app = Litestar(
    [chat],
    plugins=[
        AsyncAPIPlugin(
            AsyncAPIConfig(
                title="Chat",
                version="1.0.0",
                docs=DocsConfig(interactive=True),
                servers={"local": Server(host="localhost:8000", protocol="ws")},
            )
        )
    ],
)
```

Save as `app.py` and run `uv run litestar --app app:app run`. Open `/asyncapi/` for the React documentation UI and `/asyncapi/asyncapi.json` for JSON. YAML endpoints are opt-in with `DocsConfig(yaml=True)`.

Export the document without starting a server (including when `DocsConfig(enabled=False)`):

```bash
uv run litestar --app app:app asyncapi export
uv run litestar --app app:app asyncapi export --format yaml --output asyncapi.yaml --overwrite
```

### Packaged Renderers and Console

AsyncAPI React component 3.3.5 (React 19.3.1) is the default renderer. Set `DocsConfig(renderer="scalar")` to use Scalar 1.89.0, which renders boolean payload schemas, zero-length bounds, and `x-litestar-source` / `x-websocket-mode` extensions natively while displaying positional tuples as indexed item variants. With `interactive=True`, Scalar links to the shared React console at `/asyncapi/playground`.

Interaction defaults to off. When enabled, the upstream WebSocket console performs advisory checks only: **Send transmits entered text even when it is invalid**. Supported JSON object and array contracts can connect to explicit `ws` or `wss` servers; binary, plain-text, JSON-string, and ambiguous contracts stay documentation-only. The application must enforce its own validation and authorization.

## Documentation

Full guides and API reference are published at **[https://cofin.github.io/litestar-asyncapi/](https://cofin.github.io/litestar-asyncapi/)**:

- [Getting Started](https://cofin.github.io/litestar-asyncapi/getting-started.html): Installation, optional extras, and a first application.
- [WebSocket & SSE Handlers](https://cofin.github.io/litestar-asyncapi/websocket-handlers.html): Discovery rules for listeners, streams, raw sockets, Server-Sent Events, and per-route `AsyncAPIRouteConfig`.
- [Decorators & Contracts](https://cofin.github.io/litestar-asyncapi/decorators.html): Explicit channels, operations, messages, and replies.
- [Schema Generation](https://cofin.github.io/litestar-asyncapi/schema-generation.html): Native Litestar schemas, DTOs, Draft07 tuples, and example generation.
- [ChannelsPlugin](https://cofin.github.io/litestar-asyncapi/channels-plugin.html) & [Security & Servers](https://cofin.github.io/litestar-asyncapi/security-and-servers.html): Subscriber routes, broker topics, servers, and OpenAPI server and security inheritance.
- [Documentation UI & Console](https://cofin.github.io/litestar-asyncapi/documentation-ui.html): React and Scalar renderers, custom render plugins, and interactive console rules.
- [Exporting Documents](https://cofin.github.io/litestar-asyncapi/export.html) & [CLI Reference](https://cofin.github.io/litestar-asyncapi/reference/cli.html): Headless JSON and YAML export workflows.
- [Migration Guide](https://cofin.github.io/litestar-asyncapi/migration.html), [Runnable Examples](https://cofin.github.io/litestar-asyncapi/examples.html), and [API Reference](https://cofin.github.io/litestar-asyncapi/reference/index.html).

## Contributing & License

Contributions are welcome. See the [Contributing Guide](https://cofin.github.io/litestar-asyncapi/contributing.html) for local setup, `make lint`, `make test`, `make validate-asyncapi`, and wheel verification. `litestar-asyncapi` supports Python 3.11 through 3.15 and is released under the [MIT License](https://github.com/cofin/litestar-asyncapi/blob/main/LICENSE).
