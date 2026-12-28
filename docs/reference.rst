API reference
=============

Every name on these pages is importable from ``litestar_asyncapi``,
``litestar_asyncapi.spec``, or the module shown in its heading. See
:doc:`spec-reference` for the AsyncAPI 3.0 and 3.1 wire dataclasses and
:doc:`cli` for CLI export options.

Plugin and configuration
------------------------

.. autoclass:: litestar_asyncapi.AsyncAPIPlugin
   :members: config, get_asyncapi, get_asyncapi_schema, get_asyncapi_json, clear_cache, create_docs_router
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.AsyncAPIConfig
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.AsyncAPIRouteConfig
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.DocsConfig
   :members:
   :no-inherited-members:

Decorators and contracts
------------------------

.. autofunction:: litestar_asyncapi.asyncapi_operation

.. autofunction:: litestar_asyncapi.asyncapi_message

.. autoclass:: litestar_asyncapi.ChannelDefinition
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.OperationDefinition
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.MessageDefinition
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.ReplyDefinition
   :members:
   :no-inherited-members:

.. autodata:: litestar_asyncapi.asyncapi.datastructures.SOURCE_EXTENSION

.. autodata:: litestar_asyncapi.asyncapi.datastructures.SOURCE_MARKERS
   :no-value:

.. autoclass:: litestar_asyncapi.asyncapi.datastructures.DiscoverySource
   :members:
   :no-inherited-members:

Generator and discovery
-----------------------

.. autoclass:: litestar_asyncapi.asyncapi.generator.AsyncAPIGenerator
   :members:
   :no-inherited-members:

.. autofunction:: litestar_asyncapi.asyncapi.extractors.extract_websocket_channels

.. autofunction:: litestar_asyncapi.asyncapi.extractors.extract_sse_channels

.. autofunction:: litestar_asyncapi.asyncapi.extractors.extract_channels_plugin_channels

.. autoclass:: litestar_asyncapi.asyncapi.datastructures.DiscoveredChannel
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.asyncapi.datastructures.DiscoveredOperation
   :members:
   :no-inherited-members:

Schema generation
-----------------

.. autoclass:: litestar_asyncapi.asyncapi.schema_generation.AsyncAPISchemaGenerator
   :members:
   :no-inherited-members:

.. autofunction:: litestar_asyncapi.asyncapi.schema_generation.dialect.to_asyncapi_schema

.. _renderers:

Renderers
---------

.. autoclass:: litestar_asyncapi.AsyncAPIUIRenderPlugin
   :no-members:
   :show-inheritance:

``JsonRenderPlugin`` and ``YamlRenderPlugin`` are Litestar's native render
plugins, re-exported unchanged from ``litestar_asyncapi``. They serve the
canonical document as ``application/vnd.asyncapi+json`` and
``application/vnd.asyncapi+yaml`` in the default configuration.

``AsyncAPIRenderPlugin`` is an alias of Litestar's ``OpenAPIRenderPlugin``.
Subclass it and implement ``render`` to serve the document in another form; the
``openapi_schema`` argument receives the AsyncAPI document.
