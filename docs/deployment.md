# Deployment and operations

SupportFlow AI is still under development. The Compose stack is suitable for local development or a controlled staging environment. It is **not production-ready**: complete audit coverage, customer delivery, additional application security safeguards, and deployment-specific validation remain outstanding. Automatic recovery is opt-in and needs operational monitoring. Python dependencies are hash-locked and supplied container images are pinned by digest, but images still need vulnerability scanning and updates. AI decisions and drafts require human review. Do not use real customer data until the deployment and application are reviewed for your requirements.

## Architecture and prerequisites

Run the API and Celery worker from the same release image. PostgreSQL with pgvector stores tenant data and Redis supplies the task queue and shared rate limits. The worker and API must reach the same PostgreSQL, Redis, and AI provider. The default Compose API binds to `127.0.0.1`; place a TLS-terminating reverse proxy on the host in front of it for remote access.

For a production deployment, provision supported PostgreSQL and pgvector, an authenticated private Redis service with persistence and an appropriate no-eviction policy, persistent database storage and tested backups, and an appropriately isolated AI provider. Restrict network access, terminate TLS, configure secret management, and monitor the services. The bundled PostgreSQL and Redis containers are development defaults; their default configuration is not a production security or durability configuration.

## Configuration

Provide the following as environment variables through your deployment's secret manager. Do not commit an `.env` file or put secrets in an image, command history, logs, or the repository:

- `DATABASE_URL`: SQLAlchemy PostgreSQL URL for an application account; URL-encode reserved characters in its password. Use a separate migration account if your database policy requires elevated migration privileges. The database must have pgvector available.
- `REDIS_URL`: private authenticated Redis URL; use TLS where traffic crosses an untrusted network.
- `JWT_SECRET`: a unique, unpredictable secret of at least 32 characters. Back it up securely and plan rotation. Account logout revokes all sessions for that account; per-device revocation is not implemented.
- `AI_BASE_URL`, `AI_API_KEY`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS`, and `ANSWER_MODEL`: select an approved provider and models. The embedding dimension must be 768 or 1536. For local Ollama, the API key value is an ignored placeholder; cloud providers may charge per request.
- `AUTO_ANALYZE_NEW_TICKETS`: disabled by default. Enabling it sends each new ticket to the configured analysis provider; approve data handling and any costs first, and monitor queue failures.
- `ESCALATE_HIGH_PRIORITY` and `ESCALATE_NEGATIVE_SENTIMENT`: risk-policy flags, both true by default. Missing documentation always escalates.
- `RATE_LIMIT_*` and `RATE_LIMIT_KEY_PREFIX`: set quotas for expected traffic. `RATE_LIMIT_DEFAULT` covers versioned API routes without a specialized quota; the default is 300 per client address per minute. Use the same Redis prefix across API instances in one deployment and distinct prefixes for separate deployments. Versioned API requests fail closed when Redis is unavailable, including logout.
- `JOB_RECOVERY_STALE_SECONDS`: set longer than the longest legitimate job. The default is one hour. Recovery can repeat AI calls.
- `AUTO_RECOVERY_ENABLED` and `AUTO_RECOVERY_MAX_ATTEMPTS`: opt in and bound automatic recovery. This can repeat hosted-provider calls and incur charges; obtain approval before enabling. Run one scheduler and a dedicated recovery worker, and monitor both processes. With Compose, enable the `recovery` profile after setting the flag. The default is disabled and three automatic attempts per job.

For the supplied Compose stack, `POSTGRES_PASSWORD` must match the password in `DATABASE_URL`, and `DOCKER_AI_BASE_URL` can override the host-side AI address for containers. `API_PORT` changes the local host port, which remains bound to localhost by default. See `.env.example` for variable names; its values are placeholders.

## Release procedure

1. Build and test the exact revision to be released. Run lint, formatting, unit tests, the isolated PostgreSQL/Redis integration suite, and the dependency audit described in the README. Confirm hosted CI results independently; local success does not prove hosted CI passed.
2. Verify backups and a restore procedure. Let active jobs finish and stop old workers before upgrading to the job-fencing schema. Do not run old and new worker versions against the same queue during that migration. For migration `0008`, stop all old API instances before upgrading and keep them stopped: old versions do not enforce token revocation. All existing access tokens become invalid; users must sign in again. Migration `0009` also requires updated API instances to read automatic recovery records. Old API versions do not create the application audit events added in `0010`; stop them before the upgrade if a gap in those records is unacceptable.
3. Run `alembic upgrade head` once as a release step using the new image, the deployment's database connection, and an account permitted to apply the migrations. Do not run migrations concurrently from every API or worker replica.
4. Start the new API and worker instances. Check `/health`, `/ready`, worker logs, queue processing, an authorized tenant-scoped ticket request, and a synthetic document-to-draft workflow using an approved provider. `/ready` checks PostgreSQL, migration heads, and Redis; it does not prove the worker or AI provider is healthy.
5. Route traffic through the TLS proxy only after readiness and smoke checks pass. Run multiple API processes only with the same Redis rate-limit prefix. Configure the ASGI server to trust forwarded client addresses only from known proxy IPs, and configure the proxy to replace untrusted forwarded headers. Do not trust all forwarded addresses.

For the supplied single-host staging stack, after configuring a private `.env`, the release commands are:

```bash
docker compose config --quiet
docker compose up -d db redis
docker compose run --rm --build api alembic upgrade head
docker compose up -d --build
docker compose ps
curl --fail http://127.0.0.1:8000/ready
```

On Windows, use `Invoke-RestMethod http://127.0.0.1:8000/ready` in place of the final `curl` command. This procedure changes the configured database; take a backup and check the target before applying it.

## Monitoring, recovery, and rollback

- Run encrypted, access-controlled PostgreSQL backups on a schedule appropriate to your recovery objectives. Regularly restore them to a separate isolated database and verify the migration revision, tenant records, and vector data. The repository's `SUPPORTFLOW_BACKUP_TEST=1 python tests/integration/check_backup_restore.py` runs a synthetic `pg_dump`/`pg_restore` drill in a disposable Docker container; it does not back up or validate your deployment. The backup in that drill is deleted with its disposable container. Never restore over an existing database without an approved recovery plan.
- Monitor API error rates and 429/503 responses, PostgreSQL and Redis health, worker availability, queue depth, failed or stale jobs, model latency, and AI-provider cost. Alert on unexpected readiness failures and jobs stuck in `processing`. Administrators can inspect their own organization's jobs via `GET /api/v1/jobs/{kind}`; this is not a replacement for infrastructure metrics or cross-tenant operator monitoring.
- Inspect recent logs with `docker compose logs --tail=100 api worker`; redact credentials, invitation tokens, ticket text, and private data before sharing logs.
- An administrator may use the documented job recovery API for failed or stale work. Optional automatic recovery retries stale queued or processing work, but not failed jobs; exhausted automatic attempts remain stale and require operator attention. A 503 during queue publication can mean the delivery outcome is uncertain: check the job and recovery history before retrying. An old worker attempt is fenced from overwriting a new one, but duplicate AI calls can still occur.
- Keep migrations forward-compatible with the previously deployed application where possible. Several existing downgrades intentionally refuse to discard history. If rollback is needed, stop writes, follow a tested restore or forward-fix plan, and get approval before any destructive database action. Never reset volumes as a troubleshooting shortcut.
