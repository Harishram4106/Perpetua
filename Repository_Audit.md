# Repository Audit

## Artifacts Cleaned
- Removed local python virtual environments (`.venv`, `venv`).
- Removed `node_modules/` and `.next/` directories.
- Purged all `__pycache__`, `.pytest_cache`, and `perpetua.egg-info` directories.
- Removed IDE and OS configuration artifacts (`.vscode`, `.idea`, `.DS_Store`).
- Deleted test artifacts, dummy databases, and temporary logs (`test_failures_short.log`, `test_results.log`, `test_db.py`).

## Secrets Audit
- **Result**: No critical API keys or secrets were found exposed.
- **Action Taken**: Replaced dummy testing tokens in `scripts/chaos_test.py` and `tests/conftest.py` with generic `<PLACEHOLDER>` strings.

## Documentation Structure
- Restructured loose markdown files from the project root into a clean `docs/` hierarchy.
- Re-styled capitalization (e.g. `quickstart.md` -> `Quickstart.md`).
- Added missing documentation stubs for `FAQ.md` and `Observability.md`.

## Project Structure
- Code is well separated into `api/`, `common/`, `worker/`, `frontend/`, `tests/`.
- Included examples in the `examples/` directory for Python SDK, TypeScript SDK, REST usage, Workflow authoring, and Signals.
- Placed GitHub issue templates and CI configurations in `.github/`.
