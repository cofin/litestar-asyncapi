Runnable examples
=================

Every application under ``docs/examples/`` is tested: the suite serves its
document, and ``make validate-asyncapi`` checks it against the official AsyncAPI
schemas. Run an example from the repository root after ``make install`` with
the Litestar CLI, for example:

.. code-block:: console

   $ uv run litestar --app docs.examples.transports:app run

Then open ``http://localhost:8000/asyncapi/``.

Each file starts with a PEP 723 block that lists its dependencies and points at
this checkout. Running a file directly only builds the application; the Litestar
CLI serves it.

Examples that enable the console serve it at ``/asyncapi/playground``. Its
validation is advisory: it can send text that does not match the schema, so
connect it only to servers you control. The applications leave authorization
and message validation to you.

WebSocket listener
------------------

Typed dataclass input and output through a DTO. The application receives the
input and sends the returned value.

.. literalinclude:: examples/websocket_listener/app.py
   :language: python

WebSocket stream
----------------

An asynchronous generator sends a JSON event every second until the client
disconnects.

.. literalinclude:: examples/websocket_stream/app.py
   :language: python

Server-Sent Events
------------------

An HTTP route streams price updates; the decorator declares their payload.

.. literalinclude:: examples/server_sent_events.py
   :language: python

Discovery sources
-----------------

A WebSocket listener, a Server-Sent Event route, and a typed ``ChannelsPlugin``
topic in one application.

.. literalinclude:: examples/transports.py
   :language: python

Raw socket and multiple messages
--------------------------------

A raw socket accepts two named message types and returns a JSON result.
Decorators supply its contract.

.. literalinclude:: examples/decorator_overrides/app.py
   :language: python

Payload schemas
---------------

Fixed-length and variable-length tuples, an optional field, and an explicit
example.

.. literalinclude:: examples/payload_schemas.py
   :language: python

Channels and publish endpoint
-----------------------------

``ChannelsPlugin`` subscriber routes for ``news`` and ``alerts``, a typed
``news`` payload, and a POST route that publishes to either topic.

.. literalinclude:: examples/channels_plugin/app.py
   :language: python

HTMX HTML fragments
-------------------

An HTMX page at ``/`` exchanges HTML fragments over a WebSocket. It loads HTMX
and Pico CSS from public CDNs. The console does not support its ``text/html``
messages, so they are documented only.

.. literalinclude:: examples/htmx_websocket/app.py
   :language: python

Application error responses
---------------------------

The application answers handled validation cases with structured error messages.
Its ``error`` action raises an exception, which stays an uncaught server error;
the plugin installs no exception handling.

.. literalinclude:: examples/error_handling/app.py
   :language: python

Broker request and reply
------------------------

Typed broker channels declared without a route or broker client. The request
operation names its reply channel and message.

.. literalinclude:: examples/contracts.py
   :language: python

JWT-protected WebSocket
-----------------------

``JWTAuth`` protects a WebSocket listener. The document inherits the bearer
scheme and a ``wss`` server from the OpenAPI config, refers to the scheme by
name, shares one operation trait between both operations, and declares a
correlation ID.

.. literalinclude:: examples/secured_orders.py
   :language: python

Native schema plugin
--------------------

A Litestar schema plugin and type encoder describe a custom ``Ticket`` value
with OpenAPI disabled.

.. literalinclude:: examples/native_schema.py
   :language: python

Mounted and guarded docs
------------------------

Router nesting mounts the documentation at ``/service/asyncapi``. Requests need
the header ``Authorization: demo-token``; replace this demonstration guard in a
real application.

.. literalinclude:: examples/mounted_docs.py
   :language: python

Custom renderers
----------------

Scalar at ``/events``, JSON and YAML at custom paths, and the React console as a
separate page.

.. literalinclude:: examples/renderers.py
   :language: python

Headless export
---------------

Any example can be exported without starting a server, for example:

.. code-block:: console

   $ uv run litestar --app docs.examples.contracts:app asyncapi export

See :doc:`export`.
