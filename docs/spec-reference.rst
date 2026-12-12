Specification models
====================

``AsyncAPIPlugin.get_asyncapi`` returns an ``AsyncAPI`` instance. Every wire
model subclasses ``BaseSchemaObject``, which provides ``to_schema()`` and is
documented once below.

Root document
-------------

.. autoclass:: litestar_asyncapi.spec.AsyncAPI
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.Components
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.Reference
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.base.BaseSchemaObject
   :members: to_schema
   :no-inherited-members:

Info and servers
----------------

.. autoclass:: litestar_asyncapi.spec.Info
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.Contact
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.License
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.Tag
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.ExternalDocumentation
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.Server
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.ServerVariable
   :members:
   :no-inherited-members:

Channels, operations, and replies
---------------------------------

.. autoclass:: litestar_asyncapi.spec.Channel
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.Parameter
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.Operation
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.OperationTrait
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.OperationAction
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.Reply
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.ReplyAddress
   :members:
   :no-inherited-members:

Messages and schemas
--------------------

.. autoclass:: litestar_asyncapi.spec.Message
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.MessageTrait
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.MessageExample
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.CorrelationId
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.Schema
   :members: to_schema
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.MultiFormatSchema
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.SchemaType
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.SchemaFormat
   :members:
   :no-inherited-members:

Security and bindings
---------------------

.. autoclass:: litestar_asyncapi.spec.SecurityScheme
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.SecuritySchemeType
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.bindings.Binding
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.bindings.WebSocketServerBinding
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.bindings.WebSocketChannelBinding
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.bindings.WebSocketMessageBinding
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.bindings.KafkaServerBinding
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.bindings.KafkaChannelBinding
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.bindings.KafkaMessageBinding
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.bindings.AMQPServerBinding
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.bindings.AMQPChannelBinding
   :members:
   :no-inherited-members:

.. autoclass:: litestar_asyncapi.spec.bindings.AMQPMessageBinding
   :members:
   :no-inherited-members:
