# Local development environment

Run PostgreSQL and FastAPI with Docker Compose, and the Avalonia desktop client
on your machine. Run the commands below from the repository root.

## Required software

| Software | Required for |
| --- | --- |
| [Git](https://git-scm.com/install/) and access to this repository | Cloning and updating the source code. |
| [Docker Desktop or Docker Engine with the Compose plugin](https://docs.docker.com/compose/install/) | Running PostgreSQL and the backend. On Windows, start Docker Desktop with Linux containers enabled. |
| [.NET 11 SDK](https://dotnet.microsoft.com/en-us/download/dotnet/11.0) | Building and running the desktop client. Install SDK 11.0.100 or a later compatible 11.0 SDK, as selected by `desktop/global.json`. |
| [Python 3.13](https://www.python.org/downloads/) | Only needed when running the backend outside Docker; see the [backend instructions](../backend/README.md#local-development). |

Docker supplies PostgreSQL 17 and Python 3.13. Python packages and NuGet packages
are installed by the build and restore commands; they do not need separate setup.
An internet connection is needed for the first build.

Verify Git and the running Docker engine:

```sh
git --version
docker version
docker compose version
```

`docker version` should report both a client and a server.

## Get the source and configure the environment

```sh
git clone https://github.com/AriTeilWork/Company_Brain.git
cd Company_Brain
```

Copy the environment template once. In Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

On Linux/macOS:

```sh
cp .env.example .env
```

Edit `.env` and replace `POSTGRES_PASSWORD=change-me` with your local development
password. Keep `DATABASE_URL` in sync with `POSTGRES_USER`, `POSTGRES_PASSWORD`,
`POSTGRES_PORT`, and `POSTGRES_DB`; its host is `localhost` for a backend running
directly on your machine. `.env` is ignored by Git and must stay local.

Compose derives its own backend `DATABASE_URL` from `POSTGRES_*`, using `db:5432`.
If your credentials contain URL-reserved characters, percent-encode them in
`DATABASE_URL` and set `COMPOSE_DATABASE_URL` with the same encoded credentials
and host `db:5432`, following `.env.example`.

## Start and verify the backend

```sh
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

Wait for `db` to show `healthy` and `backend` to be running. Apply the database
migrations explicitly; API startup does not run them:

```sh
docker compose exec backend python -m alembic upgrade head
docker compose exec backend python -m alembic current
docker compose exec backend python -m database.check
```

The migration status should show `(head)`, and the database check should print
`PostgreSQL SELECT 1: 1`.

- API: <http://127.0.0.1:8000/>
- Swagger UI: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/api/v1/health> returns HTTP 200 and `{"status":"healthy"}`.

Install the test dependencies in the local backend container, then run the test
suite with PostgreSQL checks enabled:

```sh
docker compose exec -T backend python -m pip install -r requirements-dev.txt
docker compose exec -T -e COMPANY_BRAIN_TEST_POSTGRES=1 -e COMPANY_BRAIN_TEST_POSTGRES_MIGRATIONS=1 backend python -m pytest -q
```

The migration tests create and remove their own temporary PostgreSQL schemas.

For the instructor scenario, use a fresh Compose database and load the course
sample pack in the order given in the [core workflow checklist](https://github.com/AriTeilWork/Company_Brain/wiki/Core-workflow-verification).

## Build and run the desktop client

In Windows PowerShell:

```powershell
.\desktop\dotnet.ps1 --version
.\desktop\dotnet.ps1 restore CompanyBrain.Client.sln
.\desktop\dotnet.ps1 build CompanyBrain.Client.sln --no-restore
.\desktop\dotnet.ps1 test CompanyBrain.Client.sln --no-build --filter 'TestCategory!=Integration'
.\desktop\dotnet.ps1 run --project CompanyBrain.Client.csproj --no-build
```

The SDK version should start with `11.0`. The wrapper uses an SDK in
`.local/dotnet-sdk` when present, otherwise the installed SDK.

On Linux/macOS, run the same commands with `dotnet` instead of
`.\desktop\dotnet.ps1`, from `desktop/` so `global.json` is used.

The desktop client's default API address is `http://127.0.0.1:8000/api/v1/`.
Customers, Devices and Support guides use the configured API. Ask shows a
labelled sample answer. See the [desktop instructions](../desktop/README.md) for API
configuration, the backend smoke test, and optional VS Code extensions.

## Stop and troubleshoot

Close the desktop app and stop the containers with:

```sh
docker compose down
```

This preserves database data. Run `docker compose up --build -d` to start again.
To delete the local database as well, use `docker compose down -v`, then restart
and reapply the migrations.

- Docker cannot connect: start Docker Desktop or the Docker Engine service and rerun `docker version`.
- Port 5432 is occupied: change `POSTGRES_PORT` and the port in the host `DATABASE_URL` in `.env`. Compose still uses `db:5432` internally.
- Port 8000 is occupied: stop the other backend process or container before starting this stack.
- Database authentication fails after editing credentials: an existing volume keeps its original PostgreSQL credentials. Restore those credentials, or delete the local database with `docker compose down -v` if its data can be discarded.
- A service fails: inspect `docker compose logs backend db`.
- The .NET SDK is missing or incompatible: install the .NET 11 SDK, reopen the terminal, and rerun the version check.

Deployment to the project's LXC containers is covered in the separate
[deployment instructions](deployment.md).
