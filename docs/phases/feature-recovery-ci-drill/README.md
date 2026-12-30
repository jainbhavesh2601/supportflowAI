# Self-contained recovery CI drill

- Added an opt-in orchestration script that creates a uniquely named disposable Compose stack, applies migrations, runs the worker-crash recovery test with a simulated embedding provider, and removes the stack in a `finally` block. Added the drill to the integration CI job.
- Files changed: `tests/integration/run_crash_drill.py`, CI, README, automatic-recovery report, and changelog.
- Commands: `ruff check tests/integration/run_crash_drill.py`, `ruff format tests/integration/run_crash_drill.py`, and `SUPPORTFLOW_CRASH_DRILL=1 python tests/integration/run_crash_drill.py`.
- Results: the self-contained local drill passed an actual forced test-worker crash, scheduled recovery, ingestion completion, and audit-history verification. The test advanced the synthetic job's timestamp and used a simulated provider; all test services were removed afterward. Hosted CI has not run.
- Concepts: a separate recovery queue can recover work after a normal worker fails; a test-only provider makes crash timing predictable without paid calls. Unique project names and explicit opt-in limit the drill to disposable resources.
- Limitations: this is not a production disaster-recovery test and does not prove recovery under every broker, provider, or deployment failure. Hosted CI and a real deployment remain unverified.
- Next: finalize environment-specific deployment and monitoring after the hosting and customer-delivery choices are made.
