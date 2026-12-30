# Document library

- Added `GET /api/v1/documents` with organization scoping, status filtering, and pagination. The workspace lists prior uploads and ingestion status, including after signing in again. The list query retrieves metadata only, not the stored file bytes.
- Files changed: `app/api/documents.py`, `app/schemas.py`, `app/static/`, `tests/test_document_library.py`, `tests/browser/live-check.cjs`, README, changelog, and plan.
- Commands: `ruff check .`, `ruff format --check .`, `pytest -q`, JavaScript syntax checks, and the isolated Compose/browser test using `SUPPORTFLOW_LIBRARY_ONLY=1`.
- Tests: 56 tests passed and four opt-in service tests were skipped, with one third-party TestClient warning. The new API test covers authentication, viewer access, tenant isolation, filters, pagination, and input validation. A real browser, PostgreSQL, Redis, worker, and local Ollama embeddings verified upload, ingestion, library status filtering, persistence after sign-out/sign-in, and logout against disposable services.
- Concepts: tenant filters must apply to both counts and returned records; list responses should not retrieve or expose uploaded file contents. The UI refreshes ingestion status manually.
- Limitations: document deletion, download, and automatic polling are not implemented. During an attempted full workflow test, Ollama returned an invalid citation; validation rejected the answer and marked the workflow failed. The focused library test then passed without an answer-generation call. Local model output remains nondeterministic and needs human review.
- Next: improve AI failure handling, automatic job recovery, broader audit coverage, and production deployment readiness.
