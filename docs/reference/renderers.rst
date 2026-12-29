.. _renderers:

Renderers
=========

Documentation UI and serialized document render plugins.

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
