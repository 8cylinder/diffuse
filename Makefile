.PHONY: sync install install-completions fmt lint type test check

sync:
	uv sync

fmt:
	uv run ruff format .

lint:
	uv run ruff check --fix .

type:
	uv run ty check

test:
	uv run pytest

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
