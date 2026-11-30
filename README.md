# Company Brain

Internal IT support application for Ember Island IT Services. The project brings customer and device records, support information and troubleshooting guides into one workspace.

**Status:** in development. The backend implements customer search, customer details and CSV import. The desktop screens currently use sample data; connecting them to the API is ongoing.

## Technology

| Component | Stack |
| --- | --- |
| Backend | Python 3.13, FastAPI, SQLAlchemy, PostgreSQL 17, Alembic |
| Desktop | C#, .NET 11, Avalonia, CommunityToolkit.Mvvm |
| Development and deployment | Docker Compose, Nginx, systemd, Proxmox LXC |
| Verification | Backend tests with PostgreSQL in GitHub Actions; desktop HTTP, view-model and headless UI tests |

## Implemented

- Customer search with pagination and a customer detail endpoint.
- Validated CSV customer import with upserts and rollback on invalid input.
- Database migrations for customers, devices and support guide revisions.
- Desktop previews for Devices, Customers, Support guides and Ask.
- A shared desktop HTTP client with configurable API address and error handling.
- Local development, testing and deployment instructions.

Device and support guide database models are present; this does not imply that every planned API or desktop workflow is complete.

## Run locally

Clone the repository and follow the [local development guide](docs/local-development.md) to configure `.env`, start PostgreSQL and FastAPI with Docker Compose, and apply the migrations.

Once the backend is running:

- Swagger UI: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/api/v1/health>

For the desktop preview, install the .NET 11 SDK and run:

```sh
dotnet run --project desktop/CompanyBrain.Client.csproj
```

See the [desktop guide](desktop/README.md) for SDK selection, API configuration and test commands.

## Repository

| Directory | Contents |
| --- | --- |
| [backend/](backend/) | API routes, services, database models, migrations and tests |
| [desktop/](desktop/) | Avalonia client, HTTP layer and tests |
| [docs/](docs/) | Architecture, local setup and deployment documentation |

## Documentation

- [Backend setup, endpoints and tests](backend/README.md)
- [Desktop setup and tests](desktop/README.md)
- [Repository structure](docs/repository-structure.md)
- [Local development](docs/local-development.md)
- [Deployment across three Proxmox LXC containers](docs/deployment.md)
- [Project architecture](https://github.com/AriTeilWork/Company_Brain/wiki/Architecture)
