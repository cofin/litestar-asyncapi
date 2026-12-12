:layout: landing
:description: Generate AsyncAPI 3.1 documents from Litestar WebSocket routes, Server-Sent Event routes, and ChannelsPlugin topics, and serve packaged documentation.

.. title:: Litestar AsyncAPI

.. meta::
   :keywords: Litestar, AsyncAPI, WebSocket, Server-Sent Events, SSE, ChannelsPlugin, Python, documentation

.. container::
   :name: home-head

   .. raw:: html

      <div class="la-hero">
          <img src="_static/banner-inline-light.svg" alt="Litestar AsyncAPI" class="la-hero-banner la-hero-banner--light" width="760" height="184" />
          <img src="_static/banner-inline-dark.svg" alt="Litestar AsyncAPI" class="la-hero-banner la-hero-banner--dark" width="760" height="184" />
      </div>

   .. container:: badges
      :name: badges

      .. image:: https://img.shields.io/github/actions/workflow/status/cofin/litestar-asyncapi/ci.yml?labelColor=202235&logo=github&logoColor=edb641&label=CI
         :alt: GitHub Actions CI Workflow Status
         :target: https://github.com/cofin/litestar-asyncapi/actions/workflows/ci.yml

      .. image:: https://img.shields.io/github/actions/workflow/status/cofin/litestar-asyncapi/docs.yml?labelColor=202235&logo=github&logoColor=edb641&label=Docs
         :alt: Documentation Build Workflow Status
         :target: https://github.com/cofin/litestar-asyncapi/actions/workflows/docs.yml

      .. image:: https://img.shields.io/pypi/v/litestar-asyncapi?labelColor=202235&color=edb641&logo=python&logoColor=edb641
         :alt: PyPI Version
         :target: https://pypi.org/project/litestar-asyncapi/

      .. image:: https://img.shields.io/pypi/pyversions/litestar-asyncapi?labelColor=202235&color=edb641&logo=python&logoColor=edb641
         :alt: Supported Python Versions
         :target: https://pypi.org/project/litestar-asyncapi/

      .. image:: https://img.shields.io/pypi/l/litestar-asyncapi?labelColor=202235&color=edb641
         :alt: MIT License
         :target: https://github.com/cofin/litestar-asyncapi/blob/main/LICENSE

.. rst-class:: lead

   Generate AsyncAPI 3.1 documents and packaged documentation for `Litestar <https://litestar.dev/>`_ applications.

Litestar AsyncAPI discovers :doc:`WebSocket and Server-Sent Event routes <websocket-handlers>` and :doc:`ChannelsPlugin topics <channels-plugin>`, reuses Litestar's native schema creator, encoders, routers, and CLI, serves packaged React or Scalar docs with an optional console, and exports canonical documents without mounting routes. AsyncAPI 3.0 remains an explicit configuration option.

.. container:: buttons wrap

   .. raw:: html

      <a href="getting-started.html" class="la-btn la-btn--primary btn-no-wrap">Get Started</a>
      <a href="websocket-handlers.html" class="la-btn la-btn--secondary btn-no-wrap">WebSocket &amp; SSE</a>
      <a href="documentation-ui.html" class="la-btn la-btn--secondary btn-no-wrap">Documentation UI</a>
      <a href="reference.html" class="la-btn la-btn--secondary btn-no-wrap">API Reference</a>

.. grid:: 1 1 2 2
   :padding: 0
   :gutter: 3

   .. grid-item-card:: Getting Started
      :link: getting-started
      :link-type: doc

      Install ``litestar-asyncapi`` with no Node runtime dependency and serve your first AsyncAPI 3.1 document under ``/asyncapi``.

   .. grid-item-card:: WebSockets & Server-Sent Events
      :link: websocket-handlers
      :link-type: doc

      Infer contracts from listeners and streams, annotate raw sockets, and document ``ServerSentEvent`` routes automatically.

   .. grid-item-card:: Decorators & Explicit Contracts
      :link: decorators
      :link-type: doc

      Declare multi-message operations, replies, and broker channels without routes using typed definitions and decorators.

   .. grid-item-card:: Native Schema Generation
      :link: schema-generation
      :link-type: doc

      Reuse Litestar's schema plugins and DTO transfer shapes with lossless Draft07 tuple bounds and explicit examples.

   .. grid-item-card:: ChannelsPlugin, Security & Servers
      :link: channels-plugin
      :link-type: doc

      Document subscriber routes and broker topics, inherit OpenAPI security schemes and servers, and guard mounted documentation routes.

   .. grid-item-card:: Packaged UI & Headless Export
      :link: documentation-ui
      :link-type: doc

      Serve bundled React or Scalar documentation with an opt-in WebSocket console, or export JSON and YAML from the CLI.

.. toctree::
   :hidden:
   :titlesonly:
   :caption: Learn

   Getting Started <getting-started>
   Concepts & Lifecycle <concepts>
   WebSocket & SSE Handlers <websocket-handlers>
   Decorators & Contracts <decorators>
   Schema Generation <schema-generation>
   Exporting Documents <export>
   Runnable Examples <examples>

.. toctree::
   :hidden:
   :titlesonly:
   :caption: Integrations

   ChannelsPlugin <channels-plugin>
   Documentation UI & Console <documentation-ui>
   Security, Servers & Mounting <security-and-servers>

.. toctree::
   :hidden:
   :titlesonly:
   :caption: Reference

   API Reference <reference>
   Specification Models <spec-reference>
   CLI Reference <cli>

.. toctree::
   :hidden:
   :titlesonly:
   :caption: Project

   Migration Guide <migration>
   Changelog <changelog>
   Contributing <contributing>
