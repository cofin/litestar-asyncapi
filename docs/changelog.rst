Changelog
=========

All notable changes to this project will be documented in this file.

0.6.0
-----

Changed
~~~~~~~

- Moved ``AsyncAPIRouteConfig`` into ``litestar_asyncapi.plugins.core`` next
  to ``AsyncAPIPlugin`` so ``plugin_class`` is bound in the class body, keeping
  a lazy re-export in ``litestar_asyncapi.config`` alongside
  ``litestar_asyncapi`` and ``litestar_asyncapi.plugins``
  (`#41 <https://github.com/cofin/litestar-asyncapi/pull/41>`__).
- Stored ``AsyncAPIPlugin``'s bound application through a weak reference on
  Litestar 3 (with a strong-reference fallback on Litestar 2) plus a bound flag
  so collected applications do not allow rebinding, and removed the module-level
  ``@lru_cache`` on ``default_app()``
  (`#41 <https://github.com/cofin/litestar-asyncapi/pull/41>`__).
- Replaced the private ``litestar.openapi.spec.base._normalize_key`` import
  with a local helper, moved Litestar 2 ``PydanticSchemaPlugin`` alias and
  schema-creator fallbacks into ``litestar_asyncapi._v2``, and replaced stdlib
  ``json`` in ``asyncapi.generator`` with ``encode_canonical_json`` backed by
  ``msgspec`` (`#41 <https://github.com/cofin/litestar-asyncapi/pull/41>`__).
- Passed ``include_in_schema=False`` and, on Litestar 3,
  ``allow_symlinks_outside_directory=False`` when creating the UI static assets
  router (`#41 <https://github.com/cofin/litestar-asyncapi/pull/41>`__).
- Narrowed the ``examples`` and ``all`` optional extras by removing ``faker``
  (already required by ``polyfactory``) while keeping ``pyyaml`` optional for
  Litestar 3 compatibility, switched secondary static type checking from
  ``pyright`` to ``zuban``, aligned Ruff lint rules, moved ``pytest-xdist``
  flags out of default ``addopts``, raised the branch coverage floor to 90%,
  and refreshed locked dependencies
  (`#41 <https://github.com/cofin/litestar-asyncapi/pull/41>`__).

Fixed
~~~~~

- Rejected calling ``asyncapi_operation`` or ``asyncapi_message`` on an
  already-registered route handler and rejected overwriting a
  non-``AsyncAPIMetadata`` value under ``route_handler.opt["asyncapi"]`` with
  ``ImproperlyConfiguredException``
  (`#41 <https://github.com/cofin/litestar-asyncapi/pull/41>`__).
- Logged a warning in ``litestar_asyncapi.docs`` when reading
  ``ui/manifest.json`` fails and logged debug details when schema-reference
  resolution misses during example lookup
  (`#41 <https://github.com/cofin/litestar-asyncapi/pull/41>`__).
- Made CLI optional-dependency import tests independent of ``pytest-xdist``
  worker execution order
  (`#41 <https://github.com/cofin/litestar-asyncapi/pull/41>`__).

0.5.0
-----

Added
~~~~~

- Added dual Litestar 2.25+ and Litestar 3.0 support, isolating Litestar 2
  compatibility helpers in ``litestar_asyncapi._v2`` so they stay unimported on
  Litestar 3 (`#30 <https://github.com/cofin/litestar-asyncapi/pull/30>`__).
- Added ``AsyncAPIRouteConfig`` and ``ConfigurablePlugin`` inheritance on
  ``AsyncAPIPlugin`` for Litestar 3 per-route ``plugin_configs`` visibility
  (`#30 <https://github.com/cofin/litestar-asyncapi/pull/30>`__).
- Added ``AsyncAPIPlugin.get_asyncapi_document``,
  ``AsyncAPIGenerator.build_document``, and
  ``AsyncAPIGenerator.last_raw_document`` as canonical document dictionary
  accessors, keeping ``get_asyncapi_schema``, ``build_schema``, and
  ``last_raw_schema`` as deprecated aliases emitting ``DeprecationWarning``
  (`#38 <https://github.com/cofin/litestar-asyncapi/pull/38>`__).
- Read ``get_openapi_components()`` from ``app.plugins.openapi_document`` in
  ``inherited_security_schemes`` so OpenAPI security schemes remain inherited
  on Litestar 3 (`#38 <https://github.com/cofin/litestar-asyncapi/pull/38>`__).
- Added ``scalarView`` in the packaged Scalar 1.89.0 UI to display Draft07
  positional tuple arrays as indexed item variants, hide the HTTP client button
  by default, and display ``x-litestar-source`` and ``x-websocket-mode``
  extensions by default
  (`#31 <https://github.com/cofin/litestar-asyncapi/pull/31>`__).

Changed
~~~~~~~

- Narrowed the ``cli`` and ``all`` optional extras from ``litestar[cli]`` to
  ``click`` so installing CLI support does not pull in ``uvicorn[standard]``;
  ``litestar_asyncapi.cli`` uses ``rich-click`` automatically when installed
  and falls back to ``click``
  (`#38 <https://github.com/cofin/litestar-asyncapi/pull/38>`__).
- Pointed missing optional dependency errors for ``click``, ``faker``,
  ``polyfactory``, and ``pyyaml`` at the matching ``litestar-asyncapi[...]``
  extras (`#38 <https://github.com/cofin/litestar-asyncapi/pull/38>`__).
- Upgraded packaged UI dependencies to ``@asyncapi/react-component`` 3.3.5,
  ``@scalar/api-reference`` 1.89.0, TypeScript 7.1.2, and Vite 8.4.5
  (`#30 <https://github.com/cofin/litestar-asyncapi/pull/30>`__,
  `#34 <https://github.com/cofin/litestar-asyncapi/pull/34>`__).
- Migrated documentation to Sphinx and Shibuya with split API reference pages,
  ``llms.txt`` / ``llms-full.txt`` exports, offline intersphinx inventories,
  CSS ``light-dark()`` theme consolidation, and branding assets from
  ``litestar-org/branding``
  (`#23 <https://github.com/cofin/litestar-asyncapi/pull/23>`__,
  `#30 <https://github.com/cofin/litestar-asyncapi/pull/30>`__,
  `#32 <https://github.com/cofin/litestar-asyncapi/pull/32>`__,
  `#38 <https://github.com/cofin/litestar-asyncapi/pull/38>`__).
- Bumped ``codecov/codecov-action`` from 7.1.1 to 7.2.0 and refreshed CI action
  pins (`#30 <https://github.com/cofin/litestar-asyncapi/pull/30>`__,
  `#35 <https://github.com/cofin/litestar-asyncapi/pull/35>`__).

Fixed
~~~~~

- Unwrapped ``AsyncCallable`` for synchronous ``@websocket_listener`` handlers,
  mapped ``str | None`` and ``bytes | None`` listener payloads to
  ``text/plain`` and ``application/octet-stream``, and threaded handler-scoped
  ``plugin_configs``, ``type_encoders``, and ``signature_namespace`` through
  schema and example generation
  (`#30 <https://github.com/cofin/litestar-asyncapi/pull/30>`__).
- Unescaped Docutils ``nodes.Text`` sentinels via ``node.astext()`` in
  ``tools/docs/llms_txt.py`` so generated ``llms-full.txt`` outputs contain no
  NUL bytes, and guarded optional ``docutils`` and ``sphinx`` imports in docs
  tooling tests (`#36 <https://github.com/cofin/litestar-asyncapi/pull/36>`__).

0.4.0
-----

Changed
~~~~~~~

- Bumped packaged UI dependencies to ``@asyncapi/react-component`` 3.2.3
  (React 19.3.1), ``@scalar/api-reference`` 1.87.1, ``@asyncapi/parser``
  3.6.6, Vite 8.4.2, and TypeScript 7.0.2, and regenerated the bundled UI
  assets under ``src/litestar_asyncapi/assets/ui/``.
- Updated the minimum Litestar requirement to ``litestar>=2.25.0``, adopted
  native Litestar serialization/routing/plugin hooks including
  ``ReceiveRoutePlugin`` cache invalidation, and modernized Python/CI tooling
  (``prek``, ``zizmor --strict-collection``, SHA-pinned GitHub Actions, single
  tested-distribution artifact workflow).

Fixed
~~~~~

- Added CSS module declaration in ``tools/frontend/shims.d.ts`` for
  TypeScript 7 compatibility and removed stale npm resolution overrides so
  Scalar 1.87.1 bundles cleanly under Vite 8.
- Hardened static quality checks across ``mypy``, ``pyright``, ``ruff``,
  ``slotscheck``, PEP 723 validation, and public docstring checks.

0.3.0
-----

This release fixes generated contracts and the published import, inherits
document metadata and security schemes from Litestar's OpenAPI config, and
documents Server-Sent Event routes and ``ChannelsPlugin`` topics. It requires
Python 3.11 and includes breaking changes to operation keys, Kafka binding
keys, and the default document title. See :doc:`migration`.

Changed
~~~~~~~

- Python 3.10 is no longer supported. The package requires Python 3.11 or newer
  and is tested on Python 3.11 to 3.15.
- The AsyncAPI enums (``OperationAction``, ``SchemaType``, ``SchemaFormat``,
  ``SecuritySchemeType``) are ``StrEnum`` classes, so ``str()`` returns the
  wire value.
- The document title now defaults to the application's OpenAPI title, which is
  ``Litestar API`` unless you set one, instead of ``AsyncAPI``. This is a
  breaking change; set ``AsyncAPIConfig(title=...)`` to keep a fixed title.

Added
~~~~~

- Document metadata is inherited from the application's ``OpenAPIConfig``. Unset
  ``title``, ``version``, ``description``, ``contact``, ``license``,
  ``terms_of_service``, and ``external_docs`` on ``AsyncAPIConfig`` are filled
  from it, and explicit values win. Tags are not inherited. Turn this off with
  ``AsyncAPIConfig(inherit_openapi=False)``.
- Security schemes defined in the application's OpenAPI config, including the
  ones Litestar auth backends such as ``JWTAuth`` register, are added to
  ``components.securitySchemes``. Bearer, other HTTP, API key, OAuth2, OpenID
  Connect, and mutual TLS schemes are converted to their AsyncAPI form. Schemes
  and OAuth flows that AsyncAPI cannot express, such as flows with relative
  URLs, are skipped with a warning. Security requirements are not inherited, and
  a configured scheme with the same name but a different definition raises.
- ``AsyncAPIConfig(inherit_openapi_servers=True)`` turns absolute OpenAPI server
  URLs into ``ws`` and ``wss`` servers, with their path, description, and
  variables. Only channels discovered from WebSocket routes are bound to them.
  Relative URLs are skipped. Other channels require explicit nonempty server
  lists when derived servers exist; an omitted or empty list would select every
  document server. It is off by default.
- Contracts can refer to things by name instead of JSON pointer.
  ``OperationDefinition.security`` takes scheme names such as
  ``["BearerToken"]``, ``ChannelDefinition.servers`` takes server names, and the
  new ``ReplyDefinition(channel, messages, address)`` names the reply channel
  and its messages. Unknown names raise with the valid names listed, and a reply
  message must belong to the reply channel. A bare string in place of a list
  raises ``TypeError``. Objects and ``Reference`` objects keep working.
- Every discovered channel now says which transport it uses. A channel carries
  ``x-litestar-source`` set to ``websocket`` or ``channels``, and an explicit
  ``bindings`` object: native WebSocket channels get a ``ws`` binding and
  ``ChannelsPlugin`` channels get an empty one. Client generators can pick the
  right client from the document alone.
- HTTP routes that return ``ServerSentEvent`` are discovered as send-only
  channels with ``contentType: text/event-stream``, an ``http`` binding, and
  ``x-litestar-source: sse``. Type their payload with ``asyncapi_message``, and
  turn discovery off with ``AsyncAPIConfig(include_sse_routes=False)``.
- Topics configured on a ``ChannelsPlugin`` are documented even without
  generated WebSocket routes, which is Litestar's default. Each topic without a
  route becomes a channel keyed by its name with one ``send`` operation. Topics
  are read when the application starts, so runtime subscriptions never appear.
  Turn this off with ``AsyncAPIConfig(include_channels_plugin_topics=False)``.
- ``AsyncAPIConfig.channel_payloads`` maps a ``ChannelsPlugin`` topic name to a
  payload type. The topic's generated route and topic channel then document the
  generated schema as ``application/json``. Unknown topic names raise unless a
  plugin allows arbitrary channels, in which case the name declares a topic.
- ``ChannelDefinition`` accepts ``description`` and ``extensions``. Explicit
  channels get no automatic transport marker.

Fixed
~~~~~

- The package imports again with only ``litestar`` installed. Pydantic is needed
  only when ``create_examples=True``.
- Kafka binding keys now use their official names: ``schemaRegistryUrl`` and
  ``schemaRegistryVendor`` on servers, and ``schemaIdLocation``,
  ``schemaIdPayloadEncoding``, and ``schemaLookupStrategy`` on messages.
  Documents using these bindings now pass official validation. This is a
  breaking change for anyone matching the old ``registry_*``, ``id_*``, or
  ``lookup_strategy`` keys.
- An explicit ``Schema(prefix_items=...)`` now exports Draft07 tuple items: the
  positional schemas become an ``items`` array and ``items`` becomes
  ``additionalItems``. Previously the Draft07 document carried ``prefixItems``,
  which validators ignore. Setting ``items``, ``additional_items``, and
  ``prefix_items`` together now raises ``ValueError``.
- A variable-length tuple with length limits, such as
  ``Annotated[tuple[int, ...], Parameter(max_items=3)]``, now keeps its item
  type. Previously its items were exported as ``oneOf`` an integer or anything.
- Length limits of zero (``min_items``, ``max_items``, ``min_length``,
  ``max_length``) are no longer dropped from payload schemas.
- An optional payload such as ``Payload | None`` now uses the examples declared
  on ``Payload`` instead of a randomly generated one.
- A payload given as a type name resolved through the application's
  ``signature_namespace`` now gets a generated example. Previously the example
  was omitted with an "Unsupported type" warning.
- A ``None`` default on an optional field such as ``int | None = None`` is now
  exported only on the field itself. Its non-null members, including shared
  enum components, no longer carry a contradictory ``default: null``.
- Payload schema errors are easier to read: they carry a single ``500:``
  prefix, show the payload type by name instead of its full field definition,
  and a failing component names only the payloads that use it.
- ``websocket_listener`` operations and their inferred messages are now named
  after the handler function, for example ``chat_receive`` and ``chat_send``.
  Previously every listener was named ``ListenerHandler_receive`` or
  ``ListenerHandler_send``, numbered ``_2``, ``_3`` in route order, so
  ``strict_uniqueness=True`` failed on any app with two listeners. This is a
  breaking change for anyone matching the old operation or message keys.
- Operations added by ``asyncapi_operation`` or ``asyncapi_message`` now get the
  handler's ``summary``, ``description``, ``operation_id``, and docstring when
  the decorator sets none. Decorator values still win.
- ``asyncapi_operation(messages=...)`` and ``asyncapi_message`` now merge their
  messages in either stacking order. Previously ``messages=`` silently dropped
  messages added by ``asyncapi_message`` placed below it. Declaring the same
  message name twice now raises ``ValueError`` instead of keeping only the last
  declaration.
- ``OperationDefinition`` now accepts an action in any case or with surrounding
  spaces, such as ``" Send "``, as the decorators already did. Previously it
  raised ``ValueError``.
- ``AsyncAPIConfig`` now rejects an unsupported ``spec_version`` such as
  ``"3.0"`` with ``ValueError``. Previously the value was written into the
  document unchecked.
- Registering a second ``AsyncAPIPlugin`` on one application now raises
  ``ImproperlyConfiguredException`` at startup, naming both docs paths.
  Previously both docs sites shared fixed route names, so one docs page could
  link to the other's document and assets, including a guarded one. Use one
  plugin per application.
- ``DocsConfig`` now rejects a ``path`` at the application root, such as
  ``"/"`` or ``""``, with ``ValueError``. Previously the docs fallback route
  became the application's 404 page and the docs guards applied to every
  unmatched request.
- The interactive console now opens for payloads typed ``[object, null]`` and
  for ``oneOf`` or ``anyOf`` unions whose members are all objects or arrays.
  Previously these operations showed "Interactive sending is unavailable".

0.2.0
-----

This release redesigns the plugin around native Litestar components and
packaged upstream rendering. See :doc:`migration` for imports, configuration
mappings, and wire changes.

- Default to AsyncAPI 3.1, retain explicit 3.0, and correct Draft07 tuple
  output, examples, security references, null preservation, and operation map
  keys.
- Reuse native Litestar schema generation, DTOs, encoders, routing, CLI, and
  JSON/YAML render plugins. Remove the duplicate schema engine and unused shims.
- Discover finalized routes, preserve application-relative directions, and add
  typed explicit contracts with multiple messages, traits, replies, and
  provenance.
- Bind cached documents to one application and return defensive public copies.
- Package AsyncAPI React component 3.2.1 with React 18.3.1 and optional Scalar
  1.69.2. Scalar remains opt-in due to demonstrated schema-display gaps.
- Replace the bespoke playground with optional upstream ``asyncapi-ws-plugin``
  0.1.0 interaction. Validation is advisory; intentionally invalid input can
  be sent.
- Relocate UI sources and frontend tests to ``tools/frontend/``, keeping the
  repository root clean.
- Isolate Playwright output artifacts into ``.tmp/test-results``.
- Uncap the Litestar version constraint to ``litestar>=2.24.0`` without a
  major-version ceiling.
- Add headless JSON/YAML export and installed-wheel validation across Python
  3.10–3.14 with Litestar 2.24 as the supported minimum.

0.1.0
-----

- Initial release with AsyncAPI support for Litestar applications.
