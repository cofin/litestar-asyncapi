Contributing
============

We welcome contributions of all kinds. This guide walks through local setup,
quality checks, documentation builds, and packaged UI verification.

Setting up your development environment
---------------------------------------

We use ``uv`` for dependency, virtual environment, and tool execution management.

1. Clone the repository:

   .. code-block:: console

      $ git clone https://github.com/cofin/litestar-asyncapi.git
      $ cd litestar-asyncapi

2. Install dependencies:

   .. code-block:: console

      $ make install

3. Install git hooks (powered by ``prek``):

   .. code-block:: console

      $ uv run --locked prek install

Development workflow
--------------------

1. Create a branch:

   .. code-block:: console

      $ git checkout -b your-feature-branch

2. Implement changes following Python 3.11+ PEP 585/604 typing conventions and
   Google-style docstrings with no inline comments.

3. Run quality checks:

   .. code-block:: console

      $ make lint
      $ make test
      $ make coverage
      $ make docs
      $ make docs-linkcheck

4. Run the complete validation suite:

   .. code-block:: console

      $ make check-all

5. Commit your changes using Conventional Commits formatting and open a pull
   request against ``main``.

Quality checks
--------------

Every pull request must pass the CI suite before merge:

- **quality job**: Single consolidated CI job running ``prek`` hooks (``ruff``,
  ``codespell``, ``ensure-dunder-all``, AST/TOML/YAML checks), ``mypy --strict``,
  ``pyright``, ``slotscheck``, ``import-boundaries``,
  ``validate-pep723``, ``scan-docstrings``, and
  ``zizmor --strict-collection .github/workflows``.
- **pytest**: Passing tests against minimum (``litestar==2.25.0``) and latest
  2.x boundaries across Python 3.11–3.14 (required), plus advisory runs on
  Python 3.15 and Litestar 3 (``LITESTAR_BOUNDARY=v3`` on Python 3.14),
  including every runnable docs example.
- **docs**: Strict Sphinx + Shibuya build (``sphinx-build -W --keep-going``)
  with CLI table and example-fragment generation plus ``sphinx-build -b linkcheck``.

Documentation
-------------

The site is built with `Sphinx <https://www.sphinx-doc.org/>`_ and the
`Shibuya <https://shibuya.lepture.com/>`_ theme from reStructuredText sources
under ``docs/``.

.. code-block:: console

   $ make docs
   $ make docs-serve
   $ make docs-linkcheck

Packaged frontend and distribution
----------------------------------

Node is needed only to build and test the packaged UI, not to install or use the
Python package. Use the version pinned in ``.nvmrc`` and run the locked npm and
distribution verification targets:

.. code-block:: console

   $ nvm use
   $ npm ci
   $ make js-typecheck js-test validate-asyncapi browser-test
   $ make build
   $ make installed-test PYTHON_VERSION=3.14
   $ make installed-test PYTHON_VERSION=3.14 LITESTAR_BOUNDARY=v3
   $ make browser-test-installed PYTHON_VERSION=3.14

The release workflow publishes the same wheel and source distribution verified by
the installed Python and Playwright browser checks.
