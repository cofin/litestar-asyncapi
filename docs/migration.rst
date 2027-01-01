Clean-break migration
=====================

This redesign makes intentional API breaks without a deprecation layer. Upgrade
Litestar to ``>=2.25.0`` and test the generated document and your actual wire
messages. Python 3.11–3.15 is supported.

Configuration and imports
-------------------------

- Import ``AsyncAPIPlugin`` from ``litestar_asyncapi`` or
  ``litestar_asyncapi.plugins`` (``AsyncAPIRouteConfig`` is also available from
  ``litestar_asyncapi.config`` via lazy re-export). The singular
  ``litestar_asyncapi.plugin`` module is removed; the consolidated ``plugins``
  package exports application and render plugins. ``AsyncAPIPlugin`` subclasses
  Litestar's concrete ``InitPlugin``, ``CLIPlugin``, and ``ReceiveRoutePlugin``
  classes and invalidates cached documents automatically when
  ``app.register(...)`` dynamically adds routes.
- Move flat documentation settings into ``AsyncAPIConfig(docs=DocsConfig(...))``.
  Select ``renderer="asyncapi"`` (default) or ``"scalar"`` inside
  ``DocsConfig``.
- YAML routes and CLI ``--format yaml`` require ``DocsConfig(yaml=True)`` or
  ``encode_document_yaml`` with ``pyyaml`` installed
  (``litestar-asyncapi[yaml]`` / ``litestar[standard]``); importing
  ``litestar_asyncapi.cli`` loads ``pyyaml`` lazily and raises
  ``MissingDependencyException`` when unavailable.
- ``JsonRenderPlugin`` and ``YamlRenderPlugin`` are native Litestar classes.
  ``JSONRenderPlugin``, ``YAMLRenderPlugin``, and ``PlaygroundRenderPlugin``
  were incorrect documentation names; use the actual mixed-case native names.
  Native defaults are OpenAPI paths and media types. Use ``DocsConfig`` defaults
  or configure AsyncAPI paths and vendor MIME types explicitly.
- ``AsyncAPIPlaygroundRenderPlugin`` and its bespoke JavaScript are removed.
  Enable ``DocsConfig(interactive=True)`` for the shared upstream React console.
  The redundant ``console`` flag is removed. Validation is advisory and invalid
  input may be deliberately sent; runtime validation belongs in your
  application.
- Old CDN script and style renderer options are removed. Browser assets are
  packaged and versioned with the wheel. Scalar is opt-in because it displays
  positional tuples as indexed item variants rather than fixed-order arrays.
- Remove ``random_seed`` and custom ``create_examples`` factory objects or
  mappings. ``create_examples`` is a boolean; explicit examples provide
  reproducibility.
- Remove imports from ``litestar_asyncapi.typing`` and ``._typing``. Deleted
  exports are ``ATTRS_INSTALLED``, ``MSGSPEC_INSTALLED``, ``PYDANTIC_INSTALLED``,
  ``BaseModel``, ``Struct``, ``attrs_fields``, ``attrs_has``, and
  ``attrs_nothing``. Import real model types from their libraries and use native
  Litestar plugins.
- The empty ``litestar_asyncapi.extensions`` namespace and
  ``spec.base.UnsetType`` are removed. ``spec.base.UNSET`` remains and is now
  native ``litestar.types.Empty``. Explicit null and omitted fields remain
  distinct.
- Custom AsyncAPI schema plugins, the duplicate registry, and helper modules are
  removed. Register a native Litestar ``OpenAPISchemaPlugin`` on the
  application; see :doc:`schema-generation`. No fallback duplicate type engine
  remains.

The direct configuration moves are:

.. list-table:: Direct configuration migration
   :header-rows: 1
   :widths: 45 55

   * - Previous configuration
     - New configuration
   * - ``AsyncAPIConfig(path="/events")``
     - ``AsyncAPIConfig(docs=DocsConfig(path="/events"))``
   * - ``AsyncAPIConfig(enable_routes=False)``
     - ``AsyncAPIConfig(docs=DocsConfig(enabled=False))``
   * - ``AsyncAPIConfig(render_plugins=[...])``
     - ``AsyncAPIConfig(docs=DocsConfig(render_plugins=[...]))``

Documentation guards and dependencies are configured on ``DocsConfig``. The old
column describes removed APIs and is not executable with the new release.
Top-level ``message_traits`` and ``operation_traits`` mappings remain supported
on ``AsyncAPIConfig``. ``Components`` is an optional unified declaration for
traits and other reusable components.

Document and discovery changes
------------------------------

- The document title, version, and description now come from the application's
  ``OpenAPIConfig`` when ``AsyncAPIConfig`` leaves them unset, so an application
  without its own title shows ``Litestar API`` instead of ``AsyncAPI``. Set
  the fields explicitly, or pass ``inherit_openapi=False``, to keep the old
  values.
- AsyncAPI **3.1.0 is the default**; select ``spec_version="3.0.0"`` explicitly
  when needed. The root no longer assumes ``defaultContentType:
  application/json`` for uncertain wire formats. Known inferred messages carry
  their own content type.
- Operation direction is application-relative: input is ``receive``, output is
  ``send``. Earlier client-relative documentation was incorrect. Generated
  ``ChannelsPlugin`` sockets are send-only; their receive loop does not process
  incoming payloads.
- ``operation_id`` remains decorator and definition metadata but becomes an
  ``operations`` map key. There is no ``operationId`` wire field or spec-model
  constructor argument. IDs remain case-insensitively unique.
- Use ``MessageDefinition``, ``OperationDefinition``, and ``ChannelDefinition``
  for explicit contracts. Multiple named messages per operation are supported.
  Channel key and destination address are separate; operations reference their
  selected channel's messages. Conflicts now fail with deterministic
  provenance diagnostics.
- Fixed tuples export Draft07 ``items: [schema, ...]`` and length bounds,
  replacing the incorrect ``prefixItems`` wire representation. Variadic tuples
  remain unbounded. Unsupported modern semantics fail explicitly; explicit
  ``MultiFormatSchema`` remains available.
- Message examples are wire ``MessageExample`` objects (``{"payload": ...}``),
  not arbitrary bare entries. Decorator example values are wrapped for you. An
  explicit empty list suppresses fallback generation, and explicit null is
  preserved.
- Operation and server security entries are scheme names, schemes, or
  references, not OpenAPI requirement-name maps. Name a scheme from
  ``Components.security_schemes`` or one inherited from the OpenAPI config, for
  example ``security=["BearerToken"]``. Security requirements are not
  inherited.
- Only finalized native routes are inferred. Internal ``ChannelsPlugin``
  subscriptions no longer create phantom endpoints. Declare external broker
  channels explicitly. Raw sockets require explicit metadata, or opt into
  uncertain discovery with ``include_raw_websocket_routes=True``. HTTP routes
  that return ``ServerSentEvent`` are documented as send-only channels; see
  :ref:`server-sent-events`.
- A plugin instance belongs to one app, including with caching disabled. Public
  mutable accessors return defensive copies. ``clear_cache()`` preserves
  ownership.

Litestar 3 compatibility
------------------------

``litestar-asyncapi`` supports both Litestar 2.25+ and Litestar 3.0:

- **Layered WebSocket visibility**: Litestar 3 scopes ``include_in_schema`` on
  ``Litestar``, ``Router``, and ``Controller`` to HTTP OpenAPI routes. Use
  ``plugin_configs=[AsyncAPIRouteConfig(include_in_schema=...)]`` (with
  ``AsyncAPIPlugin`` registered) or ``opt={"include_in_schema": ...}`` on any
  layer or WebSocket handler.
- **Explicit path parameters**: On Litestar 3, declare WebSocket path
  parameters with ``FromPath[T]`` or ``Annotated[T, PathParameter(...)]`` (or
  layer ``parameters=[PathParameter(...)]``). Path parameter metadata is read
  directly from Litestar 3's resolved request parameter definitions.
- **Document accessor names**: Use ``AsyncAPIPlugin.get_asyncapi_document(app)``,
  ``AsyncAPIGenerator.build_document()``, and ``AsyncAPIGenerator.last_raw_document``
  for the generated AsyncAPI document dictionary. ``get_asyncapi_schema``,
  ``build_schema``, and ``last_raw_schema`` remain available as deprecated aliases
  emitting ``DeprecationWarning``.
- **Optional extras**: Install ``litestar-asyncapi[cli]`` (installs ``click``;
  uses ``rich-click`` automatically when present), ``litestar-asyncapi[yaml]``,
  ``litestar-asyncapi[examples]``, or ``litestar-asyncapi[all]`` for optional
  CLI, YAML, and example generation dependencies on both Litestar 2 and Litestar 3.

Before deploying, inspect JSON output and test real application encoders, DTOs,
security, and message validation. Documentation guards and security
declarations are separate from socket authorization. See :doc:`documentation-ui`
for the precise interactive capability boundary and :doc:`examples` for
executable examples.
