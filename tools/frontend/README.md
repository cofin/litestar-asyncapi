# Packaged documentation UI

The default renderer uses AsyncAPI React 3.3.5 with React 19.3.1. Scalar 1.89.0 is selectable through `DocsConfig(renderer="scalar")`; its API Client button, Agent, and default remote fonts are disabled, and `showExtensions` defaults to `['x-litestar-source', 'x-websocket-mode']`. Both options can be overridden through `AsyncAPIUIRenderPlugin(config=...)`, and supplying `sources` lets Scalar render multiple OpenAPI and AsyncAPI documents together. Scalar receives a disposable `scalarView` copy that converts Draft-07 positional tuples into indexed item variants while rendering boolean payload schemas and zero-length bounds natively. Its page links to the complete canonical JSON document and notes this tuple display difference.

React receives a disposable rendering view: recognized Draft07 MultiFormat payload/header/component schemas are unwrapped, boolean schemas become equivalent object schemas, and references into unwrapped schemas follow their new positions. Schema examples, defaults and other literal data remain unchanged. Before parsing, reference-like literal keys and schema property names are reversibly protected from the upstream generic resolver. They are restored through the public parsed document API before React renders, including recursive graphs. Downloads retain the original document. `DocsConfig(interactive=True)` enables the shared React console at `/playground` and on the primary React page; Scalar links to it. The separately loaded `asyncapi-ws-plugin` 0.1.0 owns connection handling, URL resolution, authentication, composition, diagnostics, logs and teardown. Interaction defaults to off.

Validation is advisory: Send transmits entered text even when malformed or schema-invalid. Only verified JSON text object/array contracts expose interaction; binary, plain-text, JSON-string and ambiguous contracts remain readable with an unsupported-format notice. Mixed unsupported operation/reply messages decline the whole operation. Use explicit tuple examples because the upstream sampler does not reliably seed positional tuples. The server remains responsible for enforcement.

Configure explicit ws/wss servers and concrete channel parameter defaults, examples or enum values. Missing or unresolved endpoints do not connect. Query authentication is supported by the upstream plugin; browsers cannot set arbitrary WebSocket authentication headers. CSP is never relaxed automatically. Failed connections preserve download links and show an accessible error. Leaving the page disposes the React root and upstream sockets; receive/send panels for the same URL share their connection.

Build tooling requires the Node.js version pinned in `.nvmrc` (matching `package.json` `engines.node`):

```sh
npm ci
npx playwright install chromium
make js-typecheck
make js-build
make js-test
make browser-test
make build
```

Python consumers do not need Node. Release builds package `assets/ui/manifest.json`, all hashed chunks and styles, and Vite's `THIRD-PARTY-LICENSES.md`. `make build` verifies their inclusion in the wheel and sdist. Static assets are served by the native Litestar static router.

Browser tests block external requests and exercise generated 3.0.0/3.1.0 documents, mounted/custom routes, hostile metadata and readable failure states. Set `ASYNCAPI_BROWSER_SERVER` to a command serving an installed wheel on port 8917 to run the same tests against a distribution outside the source checkout.
