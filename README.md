# Company_Brain
Company Brain is an internal IT support application for Ember Island IT Services, designed to help technicians manage customer and laptop records, review support agreements and tickets, and access troubleshooting guides. The backend is deployed across three Proxmox LXC containers.

## Repository structure

```text
Company_Brain/
├── backend/    # Backend services, APIs and server-side logic
├── desktop/    # Desktop application code and assets
├── docs/       # Project documentation
└── web/        # React/TypeScript web client
```

See [Repository structure](docs/repository-structure.md) for directory responsibilities.

See [Local development environment](docs/local-development.md) to run PostgreSQL and the FastAPI backend locally with Docker Compose.

See [Deployment](docs/deployment.md) for what runs in each LXC container and how to deploy it.

## Backend

The initial FastAPI application lives in [`backend/`](backend/). See the
[backend setup and run instructions](backend/README.md) to start Uvicorn and
open Swagger UI at `/docs`.

## Desktop UI preview

The Avalonia desktop mockup lives in [`desktop/`](desktop/). It includes Devices,
Customers, Support guides and Ask screens with static sample data.

Install the .NET 11 SDK, then run from the repository root:

```sh
dotnet run --project desktop/CompanyBrain.Client.csproj
```

See [desktop setup and VS Code instructions](desktop/README.md).

## Web client

The React, TypeScript and Vite web client lives in [`web/`](web/). It is a
scaffold for now. Install Node.js 22 LTS, then run from `web/`:

```sh
npm ci
npm run dev
```

See [web setup and commands](web/README.md).
