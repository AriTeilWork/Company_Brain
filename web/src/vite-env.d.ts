/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** API base URL. Defaults to the same-origin gateway path `/api/v1/`. */
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
