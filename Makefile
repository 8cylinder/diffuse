.PHONY: sync hooks install install-completions fmt lint type test secrets check

sync:
	uv sync

hooks:  ## Install the git hook that blocks secrets
	git config core.hooksPath .githooks

fmt:
	uv run ruff format .

lint:
	uv run ruff check --fix .

type:
	uv run ty check

test:
	uv run pytest

secrets:  ## Scan the repository history for secrets
	gitleaks git --redact --no-banner

check:
	uv run ruff format --check .
	uv run ruff check .
	uv run ty check
	uv run pytest

install:
	uv tool install --editable --force .
	$(MAKE) install-completions

install-completions:
	uv run diffuse --completions
