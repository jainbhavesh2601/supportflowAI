# Architecture and interview documentation

- Added a compact architecture diagram and an explanation of tenant isolation, retrieval, background processing, validation, and tradeoffs. Corrected outdated invitation rate-limit and automatic-analysis descriptions.
- Files changed: `README.md` and `CHANGELOG.md`.
- Commands and tests: reviewed current API, worker, and deployment documentation; `git diff --check`. No runtime code changed.
- Concepts: application-level tenant filters need comprehensive tests; citations and schema validation do not guarantee a correct or safe answer.
- Limitations: the project is not yet production-ready and the README does not claim a public deployment or complete audit coverage.
- Next: choose the customer-delivery channel and deployment environment, then validate their specific requirements.
