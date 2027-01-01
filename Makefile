SHELL := /bin/bash
.SHELLFLAGS := -euo pipefail -c

# =============================================================================
# Configuration and Environment Variables
# =============================================================================

.DEFAULT_GOAL:=help
.ONESHELL:
.EXPORT_ALL_VARIABLES:
MAKEFLAGS += --no-print-directory
PYTHON_VERSION ?= 3.11
UV_SYNC_ARGS ?= --all-groups --all-extras

-include Makefile.local

# -----------------------------------------------------------------------------
# Display Formatting and Colors
# -----------------------------------------------------------------------------
BLUE := $(shell printf "\033[1;34m")
GREEN := $(shell printf "\033[1;32m")
RED := $(shell printf "\033[1;31m")
YELLOW := $(shell printf "\033[1;33m")
NC := $(shell printf "\033[0m")
INFO := $(shell printf "$(BLUE)ℹ$(NC)")
OK := $(shell printf "$(GREEN)✓$(NC)")
WARN := $(shell printf "$(YELLOW)⚠$(NC)")
ERROR := $(shell printf "$(RED)✖$(NC)")

# =============================================================================
# Help and Documentation
# =============================================================================

.PHONY: help
help:                                               ## Display this help text for Makefile
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n"} /^[a-zA-Z0-9_-]+:.*?##/ { printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2 } /^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } ' $(MAKEFILE_LIST)

# =============================================================================
# Installation and Environment Setup
# =============================================================================

.PHONY: install-uv
install-uv:                                         ## Install latest version of uv
	@echo "${INFO} Installing uv... ⚡"
	@curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1
	@echo "${OK} UV installed successfully 🎉"

.PHONY: install
install: destroy clean                              ## Install all locked development dependencies
	@echo "${INFO} Starting fresh installation... ⚡"
	@uv python pin $(PYTHON_VERSION) >/dev/null 2>&1
	@uv venv >/dev/null 2>&1
	@uv sync $(UV_SYNC_ARGS)
	@echo "${OK} Installation complete! 🎉"

.PHONY: destroy
destroy:                                            ## Destroy virtual environment and clean caches
	@echo "${INFO} Destroying virtual environment... 🗑️"
	@if [ -x .venv/bin/prek ]; then .venv/bin/prek clean >/dev/null 2>&1 || true; fi
	@rm -rf .venv
	@echo "${OK} Virtual environment destroyed 🗑️"

# =============================================================================
# Dependency Management
# =============================================================================

.PHONY: upgrade
upgrade:                                            ## Upgrade all dependencies to latest stable versions
	@echo "${INFO} Updating all dependencies... 🔄"
	@uv lock --upgrade
	@echo "${OK} Dependencies updated 🔄"
	@uv run --locked prek autoupdate --cooldown-days 7
	@echo "${OK} Updated prek hooks (7-day cooldown) 🔄"
	@uv lock >/dev/null 2>&1

.PHONY: lock
lock:                                               ## Rebuild lockfiles from scratch
	@echo "${INFO} Rebuilding lockfiles... 🔄"
	@uv lock --upgrade >/dev/null 2>&1
	@echo "${OK} Lockfiles updated 🔄"

# =============================================================================
# Build and Release
# =============================================================================

.PHONY: build
build: js-build                                    ## Build the project
	@echo "${INFO} Building package... 📦"
	@rm -rf dist
	@uv build
	@uv run python tools/frontend/tests/distribution.py
	@echo "${OK} Package build complete 📦"

.PHONY: release
release:                                           ## Bump version and create release tag (bump=major|minor|patch)
	@if [ -z "$(bump)" ]; then \
		echo "${ERROR} Usage: make release bump=major|minor|patch"; \
		exit 1; \
	fi
	@echo "${INFO} Preparing for release... 📦"
	@uv run bump-my-version bump $(bump)
	@uv lock --upgrade-package litestar-asyncapi >/dev/null 2>&1
	@make clean
	@make docs
	@make build
	@echo "${OK} Release complete 🎉"

.PHONY: pre-release
pre-release:                                       ## Start a pre-release: make pre-release version=0.2.0-alpha.1
	@if [ -z "$(version)" ]; then \
		echo "${ERROR} Usage: make pre-release version=X.Y.Z-alpha.N"; \
		echo ""; \
		echo "Pre-release workflow:"; \
		echo "  1. Start alpha:     make pre-release version=0.2.0-alpha.1"; \
		echo "  2. Next alpha:      make pre-release version=0.2.0-alpha.2"; \
		echo "  3. Move to beta:    make pre-release version=0.2.0-beta.1"; \
		echo "  4. Move to rc:      make pre-release version=0.2.0-rc.1"; \
		echo "  5. Final release:   make release bump=pre (from rc) OR bump=patch/minor (from stable)"; \
		exit 1; \
	fi
	@echo "${INFO} Preparing pre-release $(version)... 🧪"
	@uv run bump-my-version bump --new-version $(version) pre
	@uv lock --upgrade-package litestar-asyncapi >/dev/null 2>&1
	@make clean
	@make build
	@echo "${OK} Pre-release $(version) complete 🧪"
	@echo ""
	@echo "${INFO} Next steps:"
	@echo "  1. Push: git push origin HEAD"
	@echo "  2. Create a GitHub pre-release: gh release create v$(version) --prerelease --title 'v$(version)'"
	@echo "  3. This will publish to PyPI with pre-release tags"

# =============================================================================
# Documentation
# =============================================================================

DOCS_RUN ?= uv run --frozen

.PHONY: docs
docs:                                             ## Build the HTML documentation with warnings as errors
	@echo "${INFO} Building docs... 📚"
	@$(DOCS_RUN) python -m tools.docs.export_example_documents
	@$(DOCS_RUN) python -m tools.docs.generate_cli_docs
	@$(DOCS_RUN) sphinx-build -W --keep-going -b html docs docs/_build/html
	@$(DOCS_RUN) python -m tools.docs.verify_docs_artifacts
	@echo "${OK} Docs build complete 📚"

.PHONY: docs-update-inventories
docs-update-inventories:                            ## Refresh cached upstream Sphinx objects.inv inventories
	@echo "${INFO} Updating intersphinx inventories... 📚"
	@$(DOCS_RUN) python -m tools.docs.update_inventories
	@echo "${OK} Inventories updated 📚"

.PHONY: docs-serve
docs-serve: docs                                  ## Build and serve the documentation locally
	@echo "${INFO} Serving docs at http://127.0.0.1:8000 ... 📚"
	@$(DOCS_RUN) python -m http.server --directory docs/_build/html 8000

.PHONY: docs-linkcheck
docs-linkcheck:                                   ## Validate documentation links with Sphinx linkcheck
	@echo "${INFO} Checking docs links... 📚"
	@$(DOCS_RUN) python -m tools.docs.export_example_documents
	@$(DOCS_RUN) python -m tools.docs.generate_cli_docs
	@$(DOCS_RUN) sphinx-build -W --keep-going -b linkcheck docs docs/_build/linkcheck
	@echo "${OK} Docs linkcheck complete 📚"

.PHONY: docs-clean
docs-clean:                                       ## Clean documentation artifacts
	@echo "${INFO} Cleaning docs artifacts... 📚"
	@rm -rf docs/_build docs/_generated >/dev/null 2>&1
	@echo "${OK} Docs artifacts cleaned 📚"

# =============================================================================
# Validation Targets
# =============================================================================

.PHONY: scan-docstrings
scan-docstrings:                                    ## Check inline docstrings on public dataclass fields
	@echo "${INFO} Scanning public docstrings... 🔍"
	@uv run python -m tools.docs.scan_public_docstrings
	@echo "${OK} Public docstrings complete ✨"

.PHONY: validate-pep723
validate-pep723:                                    ## Validate PEP 723 blocks in runnable examples
	@echo "${INFO} Validating PEP 723 script blocks... 🔍"
	@uv run python tools/ci/validate_pep723_blocks.py
	@echo "${OK} PEP 723 blocks valid ✨"

# =============================================================================
# Cleaning and Maintenance
# =============================================================================

.PHONY: clean
clean:                                              ## Cleanup temporary build artifacts
	@echo "${INFO} Cleaning working directory... 🧹"
	@rm -rf .pytest_cache .ruff_cache .hypothesis build/ dist/ .eggs/ .coverage coverage.xml coverage.json htmlcov/ .pytest_cache src/tests/.pytest_cache src/tests/**/.pytest_cache .mypy_cache test-results playwright-report .tmp >/dev/null 2>&1
	@find . -name '*.egg-info' -exec rm -rf {} + >/dev/null 2>&1
	@find . -type f -name '*.egg' -exec rm -f {} + >/dev/null 2>&1
	@find . -name '*.pyc' -exec rm -f {} + >/dev/null 2>&1
	@find . -name '*.pyo' -exec rm -f {} + >/dev/null 2>&1
	@find . -name '*~' -exec rm -f {} + >/dev/null 2>&1
	@find . -name '__pycache__' -exec rm -rf {} + >/dev/null 2>&1
	@find . -name '.ipynb_checkpoints' -exec rm -rf {} + >/dev/null 2>&1
	@echo "${OK} Working directory cleaned ✨"

# =============================================================================
# Testing and Quality Checks
# =============================================================================

.PHONY: test
test:                                              ## Run the tests
	@echo "${INFO} Running test cases... 🧪"
	@uv run pytest -n auto --maxprocesses=8 src/tests
	@echo "${OK} Tests complete 🧪"

.PHONY: coverage
coverage:                                          ## Run tests with branch coverage report
	@echo "${INFO} Running tests with coverage... 🧪"
	@uv run pytest -n auto --maxprocesses=8 src/tests --cov=litestar_asyncapi --cov-branch --cov-report=term-missing --cov-fail-under=90
	@uv run coverage html >/dev/null 2>&1
	@uv run coverage xml >/dev/null 2>&1
	@echo "${OK} Coverage report generated 🧪"

# -----------------------------------------------------------------------------
# Type Checking
# -----------------------------------------------------------------------------

.PHONY: mypy
mypy:                                              ## Run mypy
	@echo "${INFO} Running mypy... 🔍"
	@uv run mypy
	@echo "${OK} Mypy checks passed ✨"

.PHONY: zuban
zuban:                                             ## Run zuban
	@echo "${INFO} Running zuban... 🔍"
	@uv run zuban check
	@echo "${OK} Zuban checks passed ✨"

.PHONY: type-check
type-check: mypy zuban                             ## Run all type checking

# -----------------------------------------------------------------------------
# Linting and Formatting
# -----------------------------------------------------------------------------

.PHONY: prek
prek:                                               ## Run prek hooks
	@echo "${INFO} Running prek checks... 🔍"
	@mapfile -d '' files < <(git ls-files -z --cached --others --exclude-standard 2>/dev/null); \
	if [ "$${#files[@]}" -gt 0 ]; then \
		uv run --locked prek run --show-diff-on-failure --color=always --files "$${files[@]}"; \
	else \
		uv run --locked prek run --show-diff-on-failure --color=always --all-files; \
	fi
	@echo "${OK} prek checks passed ✨"

.PHONY: zizmor
zizmor:                                             ## Run zizmor workflow security scanner
	@echo "${INFO} Running zizmor workflow security checks... 🛡️"
	@if [ -d ".github/workflows" ]; then \
		uv run --locked zizmor --strict-collection .github/workflows; \
	else \
		echo "${WARN} No .github/workflows directory found"; \
	fi
	@echo "${OK} zizmor workflow checks passed ✨"

.PHONY: slotscheck
slotscheck:                                        ## Run slotscheck
	@echo "${INFO} Running slots check... 🔍"
	@uv run slotscheck src/litestar_asyncapi/
	@echo "${OK} Slots check passed ✨"

.PHONY: import-boundaries
import-boundaries:                                 ## Verify runtime import boundaries
	@echo "${INFO} Checking import boundaries... 🔍"
	@uv run python tools/check_import_boundaries.py
	@echo "${OK} Import boundaries passed 🔍"

.PHONY: fix
fix:                                               ## Fix linting issues
	@echo "${INFO} Fixing linting issues... 🔍"
	@uv run ruff check --fix --unsafe-fixes .
	@uv run ruff format .
	@echo "${OK} Linting issues fixed ✨"

.PHONY: lint
lint: prek type-check slotscheck import-boundaries zizmor validate-pep723 scan-docstrings ## Run all linting checks

.PHONY: check-all
check-all: lint test                               ## Run all lint checks and the test suite

.PHONY: validate-asyncapi
validate-asyncapi: export-asyncapi-fixture export-example-documents ## Validate offline AsyncAPI contracts, docs examples and Draft07 payloads
	@npm run validate:asyncapi
	@node tools/validate_asyncapi.mjs .tmp/asyncapi-fixture.json docs/_generated

.PHONY: export-example-documents
export-example-documents:                          ## Export every docs example document to docs/_generated
	@uv run python -m tools.docs.export_example_documents

.PHONY: export-asyncapi-fixture
export-asyncapi-fixture:                           ## Export application contracts for the official gate
	@mkdir -p .tmp
	@uv run litestar --app-dir src --app tests.fixtures.apps.cli:app asyncapi export --output .tmp/asyncapi-fixture.json --overwrite
	@uv run litestar --app-dir src --app tests.fixtures.apps.bindings:app_3_0 asyncapi export --output src/tests/fixtures/asyncapi/bindings-3.0.0.json --overwrite
	@uv run litestar --app-dir src --app tests.fixtures.apps.bindings:app_3_1 asyncapi export --output src/tests/fixtures/asyncapi/bindings-3.1.0.json --overwrite
	@uv run litestar --app-dir src --app tests.fixtures.apps.realtime:app_3_0 asyncapi export --output src/tests/fixtures/asyncapi/realtime-3.0.0.json --overwrite
	@uv run litestar --app-dir src --app tests.fixtures.apps.realtime:app_3_1 asyncapi export --output src/tests/fixtures/asyncapi/realtime-3.1.0.json --overwrite
	@uv run litestar --app-dir src --app tests.fixtures.apps.openapi:app_3_0 asyncapi export --output src/tests/fixtures/asyncapi/openapi-3.0.0.json --overwrite
	@uv run litestar --app-dir src --app tests.fixtures.apps.openapi:app_3_1 asyncapi export --output src/tests/fixtures/asyncapi/openapi-3.1.0.json --overwrite

.PHONY: js-typecheck js-build js-test browser-test
js-typecheck:                                      ## Type-check frontend TypeScript sources
	@npm run typecheck

js-build:                                          ## Build packaged browser assets
	@npm run build

js-test:                                           ## Test rendering-view transformations
	@npm test

browser-test:                                      ## Test packaged documentation in Chromium
	@npm run test:browser

WHEEL ?= $(wildcard dist/*.whl)
LITESTAR_BOUNDARY ?= minimum
LITESTAR_V3_SOURCE ?= git+https://github.com/litestar-org/litestar.git@main

.PHONY: js-install installed-test browser-test-installed
js-install:                                        ## Install the exact frontend lockfile
	@npm ci

installed-test:                                    ## Test a built wheel outside the checkout on PYTHON_VERSION
	@set -eu; \
	case "$(LITESTAR_BOUNDARY)" in \
		minimum|latest|v3) ;; \
		*) echo "${ERROR} Unknown LITESTAR_BOUNDARY: $(LITESTAR_BOUNDARY) (expected minimum, latest, or v3)" >&2; exit 1 ;; \
	esac; \
	set -- $(WHEEL); \
	if [ "$$#" -ne 1 ] || [ ! -f "$$1" ]; then \
		echo "${ERROR} Expected exactly one wheel file, got: $(WHEEL)" >&2; \
		exit 1; \
	fi; \
	wheel="$$(realpath "$$1")"; \
	workdir="$$(mktemp -d)"; \
	trap 'rm -rf "$$workdir"' EXIT; \
	cp -R src/tests "$$workdir/tests"; \
	cp pyproject.toml "$$workdir/pyproject.toml"; \
	uv export --frozen --only-group tests --no-emit-project --no-hashes --output-file "$$workdir/requirements.txt" >/dev/null; \
	uv venv --python "$(PYTHON_VERSION)" "$$workdir/.venv"; \
	framework='litestar==2.25.0'; \
	if [ "$(LITESTAR_BOUNDARY)" = latest ]; then framework='litestar>=2.25.0,<3'; fi; \
	if [ "$(LITESTAR_BOUNDARY)" = v3 ]; then framework='litestar @ $(LITESTAR_V3_SOURCE)'; fi; \
	uv pip install --python "$$workdir/.venv/bin/python" "$$wheel" "$$framework"; \
	(cd "$$workdir" && uv run --no-project --no-sync --python .venv/bin/python python -c 'import sys; from pathlib import Path; from importlib.metadata import version; import litestar_asyncapi; import litestar_asyncapi._compat as compat; from litestar import Litestar; from litestar_asyncapi import AsyncAPIPlugin; assert Path(litestar_asyncapi.__file__).is_relative_to(sys.prefix); assert compat.IS_LITESTAR_V2 or "litestar_asyncapi._v2" not in sys.modules; assert not ({"click", "rich", "uvicorn"} & set(sys.modules)); plugin = AsyncAPIPlugin(); assert plugin.get_asyncapi_document(Litestar(plugins=[plugin]))["asyncapi"] == "3.1.0"; print("Minimal installed wheel:", sys.version, "Litestar", version("litestar"), litestar_asyncapi.__file__)'); \
	uv pip install --python "$$workdir/.venv/bin/python" -r "$$workdir/requirements.txt" "$$wheel"; \
	if [ "$(LITESTAR_BOUNDARY)" = latest ]; then \
		uv pip install --python "$$workdir/.venv/bin/python" --upgrade 'litestar[standard,cli,attrs,pydantic,jwt]>=2.25.0,<3'; \
	elif [ "$(LITESTAR_BOUNDARY)" = v3 ]; then \
		uv pip install --python "$$workdir/.venv/bin/python" --reinstall-package litestar 'litestar[standard,cli,attrs,pydantic,jwt,polyfactory,yaml,testing] @ $(LITESTAR_V3_SOURCE)'; \
	else \
		uv pip install --python "$$workdir/.venv/bin/python" 'litestar[standard,cli,attrs,pydantic,jwt]==2.25.0'; \
	fi; \
	"$$workdir/.venv/bin/python" -c 'import sys; from importlib.metadata import version; resolved = version("litestar"); assert sys.argv[1] != "minimum" or resolved == "2.25.0"; assert sys.argv[1] != "v3" or resolved.startswith("3."); print("Full test dependency boundary:", sys.argv[1], resolved)' "$(LITESTAR_BOUNDARY)"; \
	if [ "$(LITESTAR_BOUNDARY)" = v3 ]; then \
		(cd "$$workdir" && uv run --no-project --no-sync --python .venv/bin/python python -m pytest -n auto --maxprocesses=8 tests -o norecursedirs=tests/fixtures -W error::litestar.exceptions.LitestarDeprecationWarning -q); \
	else \
		(cd "$$workdir" && uv run --no-project --no-sync --python .venv/bin/python python -m pytest -n auto --maxprocesses=8 tests -o norecursedirs=tests/fixtures -q); \
	fi

browser-test-installed:                            ## Open the built wheel in a real browser outside the checkout
	@set -eu; \
	wheel="$$(realpath "$(WHEEL)")"; \
	workdir="$$(mktemp -d)"; \
	trap 'rm -rf "$$workdir"' EXIT; \
	cp tools/frontend/tests/server.py "$$workdir/server.py"; \
	uv venv --python "$(PYTHON_VERSION)" "$$workdir/.venv"; \
	uv pip install --python "$$workdir/.venv/bin/python" "$$wheel" uvicorn websockets; \
	manifest="$$(realpath src/litestar_asyncapi/assets/ui/manifest.json)"; \
	(cd "$$workdir" && .venv/bin/python -c 'import sys; from pathlib import Path; from hashlib import sha256; import litestar_asyncapi; package = Path(litestar_asyncapi.__file__).parent; assert package.is_relative_to(sys.prefix); assert sha256((package / "assets/ui/manifest.json").read_bytes()).digest() == sha256(Path(sys.argv[1]).read_bytes()).digest(); print("Installed browser package and exact manifest:", package)' "$$manifest"); \
	ASYNCAPI_BROWSER_SERVER="$$workdir/.venv/bin/python $$workdir/server.py" npm run test:browser
