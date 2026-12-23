# CSS Study Assistant | Docker Compose

This add-on targets the existing CSS project. Extract it into the same directory as the original Compose file, `src`, `sql` and your local `.env`. It does not contain your application, credentials, data or base Compose file. It adds a Compose override, a Dockerfile, an allowlist for build inputs, API dependencies, a PostgreSQL initialization script and a one-time source edit.

## First launch from PowerShell

Save your files, stop the Windows Uvicorn process with Ctrl+C, and keep Docker Desktop running. Run from the existing repository root, using your Python 3.13 environment:

```powershell
python .\docker\configure_db_host.py
git diff -- src/css_assistant
docker compose config --quiet
docker compose config --services
```

Check for both `db` and `api` before proceeding. If your project already had a Compose override, merge the settings instead of replacing that file. If you normally specify the base file with `-f`, also specify `-f compose.override.yaml` on every Compose command. Keep the existing project directory and Compose project name so the database reuses its named volume.

```powershell
docker compose up -d --build --wait
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/health
docker compose exec -T api python src/css_assistant/check_database.py
Start-Process http://127.0.0.1:8000/
```

The health endpoint checks the API process. The database script checks the actual login from the API container and counts rows. Expect 100 rows for the original populated database. Then ask the thesis question in the browser to exercise the model calls. Neither building the API image nor starting it calls the embedding or generation service in the supplied implementation.

## Configuration

The original database service uses PostgreSQL 17 with pgvector, user `css_user`, database `css_assistant`, and the named volume `css_postgres_data`. The two bind mounts add first-run SQL files to that service. The original host port mapping for PostgreSQL stays in place for Windows scripts.

The API gets these settings from Compose at runtime. Keep values in your project-root `.env` and out of Git:

- `CSS_DB_PASSWORD`
- `AZURE_EMBEDDING_ENDPOINT`, `AZURE_EMBEDDING_API_KEY`, `AZURE_EMBEDDING_DEPLOYMENT`
- `AZURE_OPENAI_API_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_API_DEPLOYMENT`

Use the same working endpoint values as your local scripts. The API container sets `CSS_DB_HOST=db`; Windows scripts default to `127.0.0.1`. No `.env` or JSON data file is copied into the image. Avoid sharing the full output of `docker compose config` as it can contain resolved keys.

The Python helper replaces literal loopback hosts in `psycopg.connect` calls in `retrieval/database_search.py`, `import_chunks.py` and `check_database.py` if present. It checks all files before writing. If your code differs, the equivalent manual change is to import `os` and use `host=os.getenv("CSS_DB_HOST", "127.0.0.1")` for each database connection. Do not edit the Uvicorn host in main.py. The Dockerfile launches Uvicorn separately and binds to all interfaces inside the container; Compose publishes the API only on host loopback.

## Database lifecycle

An initialized PostgreSQL volume keeps its existing tables. The SQL files run only on a fresh volume, enabling pgvector before creating the chunks table. They do not populate the table. If you unexpectedly see zero rows, check the project name and mounted volume first. Never run `docker compose down -v` to troubleshoot this setup: it can remove the stored chunks.

For an intentionally fresh database with a prepared `data/processed/embedded_chunks.json` on Windows, use the existing virtual environment and import script from the host once:

```powershell
python .\src\css_assistant\import_chunks.py
```

The importer skips existing IDs. It does not regenerate embeddings or refresh modified content. If you have no prepared file, run the project's PDF ingestion and embedding steps before the import. Running the embedding step makes model requests.

## Daily use

- Start: `docker compose up -d --wait`
- Stop without deleting data: `docker compose stop`
- Rebuild after changing Python, HTML or dependencies: `docker compose up -d --build --wait`
- Inspect startup errors: `docker compose logs --tail=60 api db`. Redact any credentials before sharing.
- If port 8000 is in use, stop the old Windows server. If only `db` appears in the services list, check the extraction directory and any explicit Compose file selection.

The runtime dependencies cover the imports shown for this application. If a local module imports another third-party library, add that package to `docker/requirements-api.txt` and rebuild. This configuration is for a local demonstration; no public gateway or authentication is provided.
