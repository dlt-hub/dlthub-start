.DEFAULT_GOAL := help

.PHONY: help dev lint lint-fix format format-check fl lint-ci test test-integration build clean-dist version-upgrade version-upgrade-patch version-upgrade-minor version-upgrade-major prepare-release require-posthog-key publish ci lock-upgrade lock-check workspace workspace-env workspace-local workspace-stage workspace-dev workspace-here

PYTHON_SOURCES := src tests tests_integration

-include .make.env
export DLTHUB_START_POSTHOG_KEY

help: ## Show this help message
	@echo "Available targets:"
	@grep -E '^[a-zA-Z0-9_.-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

dev: ## Install dev dependencies
	uv sync --extra dev

lint: ## Lint with ruff and type-check with mypy
	uv run ruff check $(PYTHON_SOURCES)
	uv run mypy $(PYTHON_SOURCES)

lint-fix: ## Lint and autofix with ruff, type-check with mypy
	uv run ruff check --fix $(PYTHON_SOURCES)
	uv run mypy $(PYTHON_SOURCES)

format: ## Format with ruff
	uv run ruff format $(PYTHON_SOURCES)

format-check: ## Check formatting with ruff (no writes)
	uv run ruff format --check $(PYTHON_SOURCES)

fl: format lint-fix ## Format and lint-fix in one shot

lint-ci: format-check lint ## CI lint workflow (format-check then lint)

test: ## Run unit tests (fast)
	uv run pytest tests

test-integration: ## Run e2e integration tests (slow; runs dlthub init, the AI harness and uv sync)
	uv run pytest tests_integration

WORKSPACE_DIR ?= examples/my-workspace
# A dltHub AI harness checkout (or git URL) to install the toolkits from; empty = the released harness.
HARNESS_LOCATION ?=
HARNESS_BRANCH ?=
HARNESS_ARGS = $(if $(strip $(HARNESS_LOCATION)),--harness-location "$(HARNESS_LOCATION)") $(if $(strip $(HARNESS_BRANCH)),--harness-branch "$(HARNESS_BRANCH)")

workspace: dev ## Run dlthub-start at ./$(WORKSPACE_DIR) for a clean test workspace (pre-deletes existing; pass ARGS="--agent claude", HARNESS_LOCATION=../dlthub-ai-workbench)
	@case "$(WORKSPACE_DIR)" in *..*|"") echo "invalid WORKSPACE_DIR: $(WORKSPACE_DIR)"; exit 1;; esac
	rm -rf -- "$(WORKSPACE_DIR)"
	uv run dlthub-start "$(WORKSPACE_DIR)" $(HARNESS_ARGS) $(ARGS)

API_BASE_URL ?= https://api.dlthub.test
AUTH_BASE_URL ?=
# Editable dlthub-client checkout for dev/local; empty = released PyPI client.
DLTHUB_CLIENT_SOURCE ?=

workspace-env: dev ## Like workspace, but pins api_base_url (+ auth_base_url / dlthub-client source if set) into the workspace (validated; stays pinned even if the guided run fails)
	@case "$(WORKSPACE_DIR)" in *..*|"") echo "invalid WORKSPACE_DIR: $(WORKSPACE_DIR)"; exit 1;; esac
	rm -rf -- "$(WORKSPACE_DIR)"
	-DLT_RUNTIME_INSECURE=$(DLT_RUNTIME_INSECURE) uv run dlthub-start "$(WORKSPACE_DIR)" --api-base-url "$(API_BASE_URL)" $(if $(AUTH_BASE_URL),--auth-base-url "$(AUTH_BASE_URL)") $(if $(strip $(DLTHUB_CLIENT_SOURCE)),--dlthub-client-source "$(DLTHUB_CLIENT_SOURCE)") $(HARNESS_ARGS) $(ARGS)
	@cfg="$(WORKSPACE_DIR)/.dlt/config.toml"; \
	if ! grep -qF 'api_base_url = "$(API_BASE_URL)"' "$$cfg" 2>/dev/null; then \
		echo "workspace-env: FAILED — api_base_url not pinned in $$cfg"; exit 1; \
	fi; \
	if [ -n "$(AUTH_BASE_URL)" ] && ! grep -qF 'auth_base_url = "$(AUTH_BASE_URL)"' "$$cfg" 2>/dev/null; then \
		echo "workspace-env: FAILED — auth_base_url not pinned in $$cfg"; exit 1; \
	fi; \
	echo "workspace-env: pinned + validated api_base_url = $(API_BASE_URL)$(if $(AUTH_BASE_URL), (auth_base_url = $(AUTH_BASE_URL))) in $$cfg"

workspace-local: ## Create a workspace pointed at the local stack (api + auth on *.dlthub.test) with the released dlthub-client; skips TLS verify (mkcert CA is not in Python's bundle)
	$(MAKE) workspace-env API_BASE_URL=https://api.dlthub.test AUTH_BASE_URL=https://auth.dlthub.test DLT_RUNTIME_INSECURE=true

workspace-stage: ## Create a workspace pointed at the staging stack (api.dlthub.net)
	$(MAKE) workspace-env API_BASE_URL=https://api.dlthub.net

workspace-dev: ## Create a workspace pointed at the dev stack (api.dlthub.dev) with the released dlthub-client
	$(MAKE) workspace-env API_BASE_URL=https://api.dlthub.dev

WORKSPACE_HERE_DIR ?= examples/here-workspace

workspace-here: dev ## Init in place: make empty ./$(WORKSPACE_HERE_DIR), cd in, run the local CLI with no positional (pass ARGS="--agent claude --setup-only")
	@case "$(WORKSPACE_HERE_DIR)" in *..*|"") echo "invalid WORKSPACE_HERE_DIR: $(WORKSPACE_HERE_DIR)"; exit 1;; esac
	rm -rf -- "$(WORKSPACE_HERE_DIR)"
	mkdir -p -- "$(WORKSPACE_HERE_DIR)"
	cd "$(WORKSPACE_HERE_DIR)" && "$(CURDIR)/.venv/bin/dlthub-start" $(HARNESS_ARGS) $(ARGS)

build: dev ## Build the package wheel
	uv build

clean-dist: ## Remove dist/ directory
	-@rm -r dist/

version-upgrade: ## Bump version in pyproject.toml + uv.lock. Prompts when interactive, else pass LEVEL=major|minor|patch (or use version-upgrade-{patch,minor,major})
	@level="$(LEVEL)"; \
	if [ -z "$$level" ]; then \
		if [ -t 0 ]; then \
			echo "Current version: $$(uv version --short)"; \
			printf "Bump which part? [major/minor/patch] "; \
			read level; \
		else \
			echo "error: no TTY for the prompt — pass LEVEL=major|minor|patch or run 'make version-upgrade-patch'"; exit 1; \
		fi; \
	fi; \
	case "$$level" in \
		major|minor|patch) ;; \
		*) echo "error: expected major, minor, or patch (got '$$level')"; exit 1;; \
	esac; \
	uv version --bump "$$level" --no-sync; \
	echo "version-upgrade: updated pyproject.toml and uv.lock — review 'git diff pyproject.toml uv.lock' and commit."

version-upgrade-patch: ## Bump the patch version non-interactively (AI/CI-friendly)
	@$(MAKE) version-upgrade LEVEL=patch

version-upgrade-minor: ## Bump the minor version non-interactively (AI/CI-friendly)
	@$(MAKE) version-upgrade LEVEL=minor

version-upgrade-major: ## Bump the major version non-interactively (AI/CI-friendly)
	@$(MAKE) version-upgrade LEVEL=major

prepare-release: LEVEL ?= patch
prepare-release: ## Open the release pull request for origin/devel after a confirmation (LEVEL=patch|minor|major, default patch)
	@set -e; \
	case "$(LEVEL)" in major|minor|patch) ;; *) echo "prepare-release: LEVEL must be major, minor or patch, got '$(LEVEL)'"; exit 1;; esac; \
	if [ "$$(git branch --show-current)" != "devel" ]; then echo "prepare-release: switch to devel first"; exit 1; fi; \
	if [ -n "$$(git status --porcelain)" ]; then echo "prepare-release: the working tree has changes, commit or stash them first"; exit 1; fi; \
	gh auth status >/dev/null 2>&1 || { echo "prepare-release: log in with 'gh auth login' first"; exit 1; }; \
	git fetch --quiet --tags origin; \
	if [ "$$(git rev-parse HEAD)" != "$$(git rev-parse origin/devel)" ]; then echo "prepare-release: devel is not at origin/devel, pull or push first"; exit 1; fi; \
	open=$$(gh pr list --label release --state open --json number --jq 'map("#\(.number)") | join(", ")'); \
	if [ -n "$$open" ]; then echo "prepare-release: release pull request $$open is open, merge or close it first"; exit 1; fi; \
	current=$$(uv version --short); \
	version=$$(uv version --bump "$(LEVEL)" --dry-run --short); \
	previous=$$(git describe --tags --abbrev=0 --match 'v*'); \
	branch="chore/release-v$$version"; \
	if git rev-parse -q --verify "refs/tags/v$$version" >/dev/null; then echo "prepare-release: tag v$$version exists locally"; exit 1; fi; \
	if [ -n "$$(git ls-remote --tags origin "refs/tags/v$$version")" ]; then echo "prepare-release: tag v$$version exists on origin"; exit 1; fi; \
	if [ -n "$$(git ls-remote --heads origin "$$branch")" ]; then echo "prepare-release: branch $$branch exists on origin"; exit 1; fi; \
	if [ "$$(git rev-list --count "$$previous..HEAD")" = "0" ]; then echo "prepare-release: nothing to release, devel has no commits since $$previous"; exit 1; fi; \
	echo "Release $$current -> $$version from origin/devel at $$(git log -1 --format='%h %s')"; \
	echo "Commits since $$previous:"; \
	git log --no-merges --format='  %h %s' "$$previous..HEAD"; \
	echo "This will:"; \
	echo "  - run uv version --bump $(LEVEL) and commit 'chore: bump version to $$version' on a new branch $$branch"; \
	echo "  - push $$branch and open a pull request labelled 'release' into devel, which starts CI"; \
	echo "You stay on $$branch."; \
	echo "Merging the pull request tags its merge commit v$$version and creates the GitHub release."; \
	printf "Proceed? [y/N] "; \
	read -r answer || true; \
	case "$$answer" in y|Y|yes) ;; *) echo "prepare-release: cancelled"; exit 1;; esac; \
	body=$$(mktemp); \
	{ \
		echo "Merging this pull request tags its merge commit \`v$$version\` and creates the GitHub release with notes generated from the pull requests merged since \`$$previous\`."; \
		echo; \
		echo "### Commits since $$previous"; \
		echo; \
		git log --no-merges --format='- %s (%h)' "$$previous..HEAD"; \
	} > "$$body"; \
	trap 'rm -f "$$body"' EXIT; \
	git switch -q -c "$$branch"; \
	uv version --bump "$(LEVEL)" --no-sync; \
	git commit -q -am "chore: bump version to $$version"; \
	git push -q origin "$$branch"; \
	gh label create release --color 0E8A16 --description "Merging creates the GitHub release" --force >/dev/null; \
	gh pr create --base devel --head "$$branch" --label release --title "chore: bump version to $$version" --body-file "$$body"

require-posthog-key:
	@case "$(DLTHUB_START_POSTHOG_KEY)" in \
		phc_*) ;; \
		*) echo "publish: DLTHUB_START_POSTHOG_KEY not set (or not a phc_ key) — add it to .make.env"; exit 1;; \
	esac

publish: require-posthog-key clean-dist build ## Build and publish dlthub-start to PyPI
	ls -l dist/
	@bash -c 'read -s -p "Enter PyPI API token: " PYPI_API_TOKEN; echo; \
	uv publish --token "$$PYPI_API_TOKEN"'

lock-upgrade: ## Upgrade the root uv.lock to the latest deps pyproject.toml allows (PKG=<name> to bump one); review the diff and commit
	uv lock $(if $(PKG),--upgrade-package $(PKG),--upgrade)

lock-check: ## CI guard: fail if the root uv.lock is out of sync with pyproject.toml
	@echo "lock-check: checking uv.lock against pyproject.toml…"; \
	log="$$(mktemp)"; \
	if uv lock --check >"$$log" 2>&1; then \
		rm -f "$$log"; \
		echo "lock-check: OK — uv.lock is in sync with pyproject.toml."; \
	else \
		echo "lock-check: FAILED — run 'make lock-upgrade' and commit. uv output:"; \
		cat "$$log"; rm -f "$$log"; \
		exit 1; \
	fi

ci: lint-ci test test-integration lock-check build ## Run all CI checks locally
