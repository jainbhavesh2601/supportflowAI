# Browser-to-worker acceptance

The demonstration was exercised in a real headless Edge browser against a disposable Compose stack with PostgreSQL/pgvector, Redis, FastAPI, and Celery. Ollama ran locally with `nomic-embed-text` and `llama3.2`. A synthetic organization registered and signed in, created a ticket, uploaded a text document, waited for ingestion, generated a draft, checked its citation and source excerpt, and approved it. No customer message was sent and no hosted AI service was called. The database used temporary storage; the user's existing database was not touched.

- Files changed: `app/static/app.js` (source excerpts), `tests/browser/compose.live.yml`, `tests/browser/live-check.cjs`, `tests/browser/demo-check.cjs`, CI, README, changelog, plan, and phase reports.
- Commands: `docker compose ... config --quiet`, `docker compose ... up -d --wait db redis`, `docker compose ... run --rm --build api alembic upgrade head`, `docker compose ... up -d --build api worker`, `node tests/browser/live-check.cjs`, `node tests/browser/demo-check.cjs`, JavaScript syntax checks, `ruff check .`, `ruff format --check .`, `pytest -q`, and `pip-audit`.
- Results: the real browser-to-worker journey and the simulated browser regression check passed; 52 pytest tests passed with four service integration tests skipped in that run. Linting, formatting, JavaScript syntax checks, and the dependency audit passed. The unpublished local package could not be audited via PyPI; one third-party TestClient deprecation warning remains. Hosted CI has not run.
- Concepts: citations identify the retrieved document and page, while an expandable excerpt makes the evidence available to the reviewer. The API still validates model output and performs tenant authorization; a citation does not by itself prove the answer is correct.
- Limitations: this is one synthetic, local-provider run, not proof of reliability across models or inputs. The test does not exercise real customer delivery, all UI features, worker crash recovery, or production deployment. Manual refresh is still needed for job progress. Operational hardening and production safeguards described in the deployment guide remain open.
- Next: address the remaining release blockers, including automatic recovery, broader audit and rate-limit coverage, token revocation, dependency locking, and deployment validation.

## Reproduce on Windows

Use this only for disposable test data. The Compose file uses a temporary PostgreSQL filesystem and a separate Redis instance; stopping the stack discards its data. It calls Ollama on the host and needs the two models already installed. Use a new isolated browser profile and do not expose its debugging port to a network. Docker Desktop, Edge, and Node 22 or newer are required.

From the repository root in PowerShell, choose unused ports if 18777 or 18778 are occupied:

```powershell
$project = 'sf-browser-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$env:SF_BROWSER_TEST_PASSWORD = [guid]::NewGuid().ToString('N')
$env:SF_BROWSER_TEST_JWT = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$env:SF_BROWSER_AI_KEY = 'ollama'
$env:SF_BROWSER_HOST_PORT = '18777'
$emptyEnv = New-TemporaryFile
$compose = @('--env-file', $emptyEnv.FullName, '-p', $project, '-f', 'tests/browser/compose.live.yml')
docker compose @compose up -d --wait db redis
docker compose @compose run --rm --build api alembic upgrade head
docker compose @compose up -d --build api worker
$profile = Join-Path $env:TEMP "$project-profile"
$edge = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
$browser = Start-Process $edge -ArgumentList @('--headless=new', '--disable-gpu', '--remote-debugging-port=18778', "--user-data-dir=`"$profile`"", 'http://127.0.0.1:18777/') -WindowStyle Hidden -PassThru
$env:SUPPORTFLOW_BROWSER_TEST = '1'
node tests/browser/live-check.cjs
```

If you change the ports, also set `SUPPORTFLOW_BROWSER_APP` to the local demo URL including its trailing slash, and `SUPPORTFLOW_BROWSER_DEBUG` to the local debugging URL. The script creates synthetic records. On completion, stop only this test browser and project:

```powershell
Stop-Process -Id $browser.Id
docker compose @compose down --remove-orphans
Remove-Item -LiteralPath $emptyEnv.FullName
```

The test stack is intentionally separate from the normal Compose configuration and does not read or migrate the application's persistent database. The test is manual and is not run by hosted CI because it needs a local Ollama instance.
