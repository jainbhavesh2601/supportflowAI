# Synthetic PostgreSQL backup and restore drill

- Added an opt-in test script that starts a disposable PostgreSQL/pgvector container, applies clean migrations, creates synthetic tenant records and an embedding, creates a custom-format backup, restores it to a second database, and verifies the restored data and migration revision. Added the drill to the integration CI job.
- Files changed: `tests/integration/check_backup_restore.py`, CI, README, deployment guide, changelog, and plan.
- Commands: `ruff check tests/integration/check_backup_restore.py`, `ruff format tests/integration/check_backup_restore.py`, and `SUPPORTFLOW_BACKUP_TEST=1 python tests/integration/check_backup_restore.py` with Docker.
- Results: the disposable drill passed migration, `pg_dump`, `pg_restore`, ticket, document, vector, and revision checks. The generated credentials and backup existed only for the test container. Hosted CI has not run.
- Concepts: a successful backup command alone does not establish recoverability; a restore to an isolated database and content verification provide stronger evidence. The test uses a separate target and never connects to the user's configured database.
- Limitations: this is a synthetic single-container drill, not a scheduled, encrypted production backup or a verification of any real deployment's recovery point or recovery time. It does not validate external object storage, point-in-time recovery, permissions, or disaster recovery. The test container is removed after the drill.
- Next: configure and test deployment-specific backups, monitoring, image scanning, and customer delivery after the relevant environment and channel are selected.
