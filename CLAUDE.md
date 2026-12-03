# Claude Code instructions

Follow the repository guidance in [`AGENTS.md`](AGENTS.md). It describes the architecture, code conventions, supported toolchain, and common commands for this project.

In particular, preserve the extractive NLU behavior and public API contracts, keep use-case rules in ontologies and datasets, and resolve relative dates using the request's reference time and timezone. The backend requires Python 3.12 (`>=3.12,<3.13`); use `uv` for Python dependencies and commands. The Studio frontend is managed in `ui/` with npm.

Before changing behavior, inspect the related implementation, tests, and architecture documentation. Update relevant tests and documentation with behavior or API changes. Avoid committing generated models, artifacts, caches, or local environment files.
