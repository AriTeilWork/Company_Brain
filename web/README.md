# Company Brain web client

React 19, TypeScript and Vite. The browser version of the technician client.
It has responsive navigation and route placeholders for customers, devices,
and support guides. The typed API client is in `src/api/`; feature screens are
added in later tasks.

## Requirements

- Node.js 22 LTS, 22.13 or newer (recorded in `.nvmrc` and `package.json`
  `engines`). Vite needs 22.12+ and the jsdom test environment 22.13+.
- npm, included with Node.js.

Check with `node --version`.

## Commands

Run from `web/`:

| Command | What it does |
| --- | --- |
| `npm ci` | Install the exact dependency versions from `package-lock.json`. |
| `npm run dev` | Start the development server at <http://localhost:5173> with hot reload. |
| `npm run build` | Type-check, then build the production files into `web/dist/`. |
| `npm run preview` | Serve the built `dist/` locally to check the production build. |
| `npm run lint` | Lint with oxlint. |
| `npm run typecheck` | Type-check with TypeScript. |
| `npm test` | Run the tests once with Vitest (jsdom). |

Use `npm install <package>` only when adding a dependency, and commit the
updated `package-lock.json`.

## Routes and navigation

The browser routes are `/customers`, `/customers/:customerId`, `/devices`,
`/devices/:deviceId`, `/guides`, and `/guides/:guideId`. The root route
redirects to `/devices`; unknown paths show a not-found page. Each route can
be opened directly and refreshed, both in the Vite development server and
through the production gateway, which serves `index.html` for these routes and
keeps forwarding `/api/` requests to FastAPI.

The `/guides` route searches current published guides through
`GET /api/v1/guides?q=...&limit=...&offset=...`. Search terms and pagination
are kept in the URL. Selecting a result loads its current published revision
from `GET /api/v1/guides/{guide_id}` and renders its Markdown headings,
paragraphs, lists, and links. Internal guide links open the matching guide in
the web client; external web links open safely in a new tab. Raw HTML and
unsafe link protocols are not rendered as executable content.
`/customers` searches customers by ID or organisation name. The submitted
search and page are kept in the address (`/customers?q=West+Quay&offset=20`),
so refresh and the back button keep them, and a result opens
`/customers/:customerId`.

`/customers/:customerId` loads the customer from `GET /api/v1/customers/{id}`
and its registered laptops from `GET /api/v1/customers/{id}/devices`
and support agreements from `GET /api/v1/customers/{id}/agreements`
independently, so a failure loading either list still shows the customer
details and other successful data. Agreement rows show their inclusive validity
dates and open the original PDF in a new browser tab. Each laptop links to
`/devices/:deviceId`.

The customer page also shows the customer's ticket history, newest first
(`GET /api/v1/customers/{id}/tickets`). Selecting a ticket loads it from
`GET /api/v1/tickets/{id}` and keeps it in the URL as `?ticket=<id>`, so the
selection survives a refresh and is cleared when another customer is opened.

`/devices` looks up one laptop by its exact ID through
`GET /api/v1/devices/{id}` (there is no device search) and opens
`/devices/:deviceId`, which can also be opened directly. The device's customer
links to its customer page. Device details include ticket history from
`GET /api/v1/devices/{id}/tickets`; selecting a ticket opens its shared detail
view and keeps its ID in the URL.

The navigation uses a left sidebar on wider screens and a compact top
navigation on narrow screens. The web client contains no fabricated customer,
device, agreement, ticket, or guide records.

## API configuration

The web client calls only the FastAPI API, never the database. By default it
sends requests to **`/api/v1/` on the same origin**:

- **Production:** Nginx serves the web build and forwards `/api/` to FastAPI on
  the same host, so no extra configuration is needed.
- **Development:** `npm run dev` proxies `/api/` to the local backend at
  `http://127.0.0.1:8000`. Start FastAPI first (see
  [backend/README.md](../backend/README.md)), then open <http://localhost:5173>.

To change this, copy `.env.example` to `.env.local` (git-ignored):

| Variable | Default | Used by |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `/api/v1/` | The browser: where API calls go. Set an absolute URL only for an API on another origin; that API must allow CORS. |
| `VITE_API_PROXY_TARGET` | `http://127.0.0.1:8000` | The dev server: where `/api/` is forwarded during `npm run dev`, e.g. `http://vamk.net:33022` to use the deployed API. |

`VITE_API_BASE_URL` is built into the bundle, so rebuild after changing it.

## Ask Company Brain

Open **Ask** in the sidebar or go to `/ask`. Try “Where is the current pickup
point for a loan laptop?” with the course sample data. The web app uses the
existing [Ask API](../docs/ask-api.md). The backend needs Ask
enabled, Redis, indexed source passages and a connected worker for questions
that require inference.

The page shows the queue and worker status, then the answer with sources.
Guide links open the cited revision and heading. Agreement links open the
cited PDF page. Timestamped inventory and handover records show their source
time. Confirm current stock before promising a loan unit.

A laptop ID entered in Support guides also gives a link to the device lookup.

## Calling the API

Import from `src/api`:

```ts
import { api, isAbortError, isApiError, pathSegment, useLatestRequest } from './api'
import type { ListResponse } from './api'

const nextSignal = useLatestRequest() // inside a component

try {
  const device = await api.getJson<Device>(`devices/${pathSegment(id)}`, { signal: nextSignal() })
} catch (error) {
  if (isAbortError(error)) return // the user started a newer request or left the screen
  if (isApiError(error, 'not-found')) showNotFound()
  else if (isApiError(error, 'network')) showOffline()
  else showError()
}
```

- Paths are relative to the base URL (`customers`, not `/customers`) and cannot
  leave it. Put record IDs through `pathSegment()`. `query` values are encoded,
  and empty ones are left out.
- Failures are `ApiError`s with a `kind`: `not-found` (404), `validation`
  (400/422), `server` (5xx), `unexpected-status`, `network`, `timeout` (30 s) or
  `invalid-response`. `status` and the FastAPI `detail` are included when known.
- `useLatestRequest()` aborts the previous request when a new one starts and
  everything still running when the component unmounts. Aborted requests reject
  with an `AbortError`, which screens should ignore.
- `api.getBlob(path, accept)` downloads binary files such as agreement PDFs.

## Continuous integration

`.github/workflows/web.yml` runs `npm ci`, lint, type-check, tests and the
production build on pushes and pull requests that change `web/`.

## Build output

`npm run build` always writes to `web/dist/`: `index.html` plus hashed files in
`dist/assets/`. The folder is recreated on each build and is not committed
(`web/.gitignore`). In production the gateway Nginx serves it from
`/var/www/company-brain`, returns `index.html` for web routes and forwards
`/api/` to FastAPI; see [Deploy the web client](../docs/deployment.md#deploy-the-web-client).

## Structure

```text
web/
├── index.html          # HTML entry point
├── src/
│   ├── api/            # API client, errors, request cancellation, API models
│   ├── features/       # Feature screens
│   ├── main.tsx        # Mounts the React app
│   ├── App.tsx         # Shared shell, navigation, and route declarations
│   ├── App.test.tsx    # Navigation and route tests
│   └── index.css
├── .env.example        # API configuration variables
├── vite.config.ts      # Vite build, dev proxy and Vitest settings
├── tsconfig*.json      # TypeScript settings for the app and the Vite config
└── package.json        # Scripts and dependencies
```

The web client talks only to the FastAPI API. It never connects to PostgreSQL.
The backend and the desktop client are not changed by this folder.

The Company Brain flame mark is stored in `src/assets/fire.svg` so the web
client can be built independently. Its Heroicons license is in
`src/assets/HEROICONS-LICENSE.txt`.
