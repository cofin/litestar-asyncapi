Generator and discovery
=======================

Document assembly, transport extractors, and native schema conversion.

Generator and extractors
------------------------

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
