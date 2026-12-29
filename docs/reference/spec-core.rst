Specification: core document
============================

``AsyncAPIPlugin.get_asyncapi`` returns an ``AsyncAPI`` instance. Every wire
model subclasses ``BaseSchemaObject``, which provides ``to_schema()`` and is
documented once below.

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
