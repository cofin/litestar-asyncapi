API reference
=============

Every name on these pages is importable from ``litestar_asyncapi``,
``litestar_asyncapi.spec``, or the module shown in its heading.

.. grid:: 1 1 2 2
   :padding: 0
   :gutter: 3

   .. grid-item-card:: Plugin & configuration
      :link: plugin
      :link-type: doc

      ``AsyncAPIPlugin``, ``AsyncAPIConfig``, ``AsyncAPIRouteConfig``, and ``DocsConfig``.

   .. grid-item-card:: Decorators & contracts
      :link: contracts
      :link-type: doc

      Decorators, typed channel/operation/message definitions, and discovery metadata.

   .. grid-item-card:: Generator & schema generation
      :link: generator
      :link-type: doc

      ``AsyncAPIGenerator``, transport extractors, and ``AsyncAPISchemaGenerator``.

   .. grid-item-card:: Renderers
      :link: renderers
      :link-type: doc

      Packaged UI, JSON, YAML, and custom AsyncAPI render plugins.

   .. grid-item-card:: Specification models
      :link: spec-core
      :link-type: doc

      AsyncAPI 3.0 and 3.1 dataclasses for documents, servers, channels, messages, and bindings.

   .. grid-item-card:: CLI reference
      :link: cli
      :link-type: doc

      Commands and options registered on the Litestar CLI.

.. toctree::
   :hidden:
   :titlesonly:

   Plugin & Configuration <plugin>
   Decorators & Contracts <contracts>
   Generator & Discovery <generator>
   Renderers <renderers>
   Spec: Core Document <spec-core>
   Spec: Info & Servers <spec-servers>
   Spec: Channels & Operations <spec-channels>
   Spec: Messages <spec-messages>
   Spec: Schemas <spec-schemas>
   Spec: Security & Bindings <spec-bindings>
   CLI Reference <cli>
