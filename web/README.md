# Company Brain web client

React 19, TypeScript and Vite. This is the scaffold for the browser version of
the technician client (#101). The API client, app shell and feature screens are
added in later tasks; this page does not call the API yet.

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

## Build output

`npm run build` always writes to `web/dist/`: `index.html` plus hashed files in
`dist/assets/`. The folder is recreated on each build and is not committed
(`web/.gitignore`). Nginx will serve this folder in production (#112).

## Structure

```text
web/
├── index.html          # HTML entry point
├── src/
│   ├── main.tsx        # Mounts the React app
│   ├── App.tsx         # Placeholder page
│   ├── App.test.tsx    # Smoke test
│   └── index.css
├── vite.config.ts      # Vite build and Vitest settings
├── tsconfig*.json      # TypeScript settings for the app and the Vite config
└── package.json        # Scripts and dependencies
```

The web client talks only to the FastAPI API. It never connects to PostgreSQL.
The backend and the desktop client are not changed by this folder.
