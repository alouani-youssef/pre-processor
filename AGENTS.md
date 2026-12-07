# Repository instructions

## Project

Pre-Processor is a Python 3.12 FastAPI service that trains and serves an extractive NLU pipeline. It detects language, extracts entities, classifies intents, fills slots, and serves a read-only Studio UI. The system does not generate text or manage conversations. See `README.md` for setup and `ARCHITECTURE.md` for design details.

## Repository layout

- `src/app/`: application code, organized by pipeline layer and service boundary.
- `tests/unit/`: unit tests, grouped by the same major areas as the application.
- `tests/integration/`: tests requiring external services where present.
- `use_cases/`: YAML ontologies and annotated datasets used for training.
- `migrations/`: Alembic database migrations; do not edit already-applied migrations to change schema history.
- `ui/`: Vite/React Studio frontend.
- `scripts/`: maintenance and validation utilities.

## Working conventions

- Keep the pipeline extractive: values returned by inference must come from the input text or an explicitly configured fixed list. Do not add LLM calls or conversation behavior.
- Preserve the public API contracts in `src/app/core/contracts/` and the route schemas. Update relevant docs and tests when a contract changes.
- Keep language and time handling explicit. Relative dates must use the request's reference time and timezone; never rely on the host clock. Text offsets are zero-based Unicode code-point offsets with an exclusive end.
- Keep use-case content data-driven in its ontology and datasets instead of hard-coding use-case-specific rules in shared pipeline code.
- Python requires `>=3.12,<3.13`. Use `uv` for Python dependencies and commands. Ruff is configured for linting/import sorting; mypy strict mode is enabled.
- Frontend dependencies and commands are managed under `ui/` with npm.
- Follow nearby code style and keep changes scoped. Do not commit generated artifacts, model files, caches, or local environment files.

## Useful commands

- Install Python dependencies: `uv sync`
- Run the API locally: `uv run start`
- Run unit tests: `uv run pytest`
- Run lint: `uv run ruff check .`
- Run type checks: `uv run mypy src`
- Build the Studio UI: `cd ui && npm run build`
- Start local dependencies: `docker compose up -d postgres duckling`

Integration tests may need Docker services (Postgres and Duckling); check test markers and configuration before running them. Do not run destructive database or deployment operations unless explicitly requested.

## Postman CLI

Postman CLI is installed on this device and is available for API engineering work.
