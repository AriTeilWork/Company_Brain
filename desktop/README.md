# Company Brain desktop

Avalonia UI 12.2.0, .NET 11, C#, CommunityToolkit.Mvvm, and Markdig.
The Guides, Customers, Devices and Ask screens read their data through the API.

## Build and run

From `desktop/` in PowerShell:

```powershell
.\dotnet.ps1 restore
.\dotnet.ps1 build CompanyBrain.Client.sln --no-restore
.\dotnet.ps1 run --project CompanyBrain.Client.csproj --no-build
```

`dotnet.ps1` prefers the SDK in `../.local/dotnet-sdk`, then the installed SDK.
`global.json` selects .NET 11. On Linux/macOS, use `dotnet` instead of the wrapper.
Backend setup: [backend/README.md](../backend/README.md).

## Release packages

Build the per-user Windows x64 installer and the Linux x64 executable on Windows
with PowerShell 7.3+, the .NET SDK, and Inno Setup 6.7+:

```powershell
.\Packaging\build-release.ps1 -Version 0.1.0 `
    -ApiBaseUrl 'https://<gateway-address>/api/v1/' `
    -InnoCompiler 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
```

The installer, Linux executable and SHA-256 checksums go in
`../.local/desktop-release/<version>/downloads/`. Both builds include the .NET
runtime and use the API address passed to the build. After downloading the
Linux executable, run `chmod +x Company-Brain-0.1.0-linux-x64` and launch it
from an active graphical session.

Add `-IncludeLinuxPackage` to also build a `.deb` with the Company Brain icon and
application-menu entry. This uses `dpkg-deb` in the default WSL distribution.
Install that package on Ubuntu or Debian with
`sudo apt install ./company-brain-desktop_<version>_amd64.deb`.

Use public endpoint configuration only.
The backend issues a separate polling token for each Ask request and keeps
worker credentials on the server and worker.

The course Desktop release uses `https://vamk.net:33022/api/v1/`. Pass that URL
as `-ApiBaseUrl` and provide the [gateway's public CA certificate](../deploy/nginx/company-brain-desktop-ca.pem)
with `-ApiCaFile`. The app uses that CA for its built-in API address, while TLS
still verifies the certificate chain and hostname. Leave `-ApiCaFile` unset
for an endpoint with a certificate trusted by the operating system.

## API

Development builds default to `http://127.0.0.1:8000/api/v1/`. To override the
address embedded in a release or use a gateway during development, set the API
URL before launching:

```powershell
$env:COMPANY_BRAIN_API_BASE_URL = 'http://<gateway-address>:<public-web-port>/api/v1/'
.\dotnet.ps1 run --project CompanyBrain.Client.csproj
```

Use the same environment variable in an IDE or packaged app. Unset it to
restore the default. The URL includes the API prefix; a trailing slash is added.

For a development HTTPS endpoint with a private CA, set
`COMPANY_BRAIN_API_CA_FILE` to the public CA certificate before launching.

`App` owns one `ApiClient` for the application lifetime and passes it to
`MainViewModel`. Reuse it in feature view models.

Await `GetAsync<T>(path, cancellationToken)` with relative paths such as
`customers?limit=20&offset=0`. Escape IDs/query values with `Uri.EscapeDataString`.
DTOs use snake_case JSON; lists use `ListResponse<T>`.

`ApiException` exposes `Kind`, `StatusCode` and JSON `Detail`. Caller cancellation
propagates as `OperationCanceledException`; timeout is 30 seconds.

The Guides screen requests `guides?q=...&limit=...&offset=...` and
`guides/{guide_id}`. Search results and detail responses come from the API's
current published-guide endpoints. Markdown is rendered in the client; internal
guide links stay in the reader, and only HTTPS external links are opened by the
platform.

The Customers screen requests `customers?q=...&limit=...&offset=...`, then
`customers/{customer_id}` and `customers/{customer_id}/devices?limit=100&offset=0`
for the selected customer. The Devices screen looks up one exact ID with
`devices/{device_id}`; there is no global device search endpoint. The customer
link on a device and the laptop links on a customer open the other record by
its real ID. A failed or not-found lookup clears the previous record, and a late
response never replaces a newer selection.

Customer and device views keep their ticket histories separate and load all
pages from `customers/{customer_id}/tickets` and `devices/{device_id}/tickets`.
Selecting a ticket loads `tickets/{ticket_id}` and scrolls to the details.
Ticket timestamps are displayed in UTC, and a missing device or resolution is
shown as “No associated laptop” or “Unresolved”.

The client loads all pages of the selected customer's support agreements from
`customers/{customer_id}/agreements` and shows the ID, title, plan and inclusive
validity dates. **Open PDF** downloads
`agreements/{agreement_id}/pdf` for that row (`ApiClient.GetBytesAsync`), checks
that it is a PDF, saves it with a sanitised name plus a random suffix, and opens
it in the platform's default PDF viewer through the window launcher. Files are
kept in the current user's private application-data folder
(`%LOCALAPPDATA%\CompanyBrain\agreements` on Windows,
`~/.local/share/CompanyBrain/agreements` on Linux), never in a shared temp folder;
on Unix the folders are `0700` and the files `0600`. Each running client uses its
own instance subfolder. Files older than one day are deleted before each
download, and the app removes only its own instance folder when it exits, so
another running client keeps its documents (a file still open in a viewer is
removed on a later run). A download started for one customer never
opens after switching to another. Download, save or viewer failures show an
error with **Retry** and leave the customer screen usable.

The Ask screen submits questions through the [Ask API](../docs/ask-api.md).
It polls with the job-specific token until an answer, insufficient evidence or
an error is returned. Leaving the screen or submitting a new question cancels
the current polling. **Retry** resubmits the last question after an error.
Guide citations open the cited revision and heading in the guide reader.
Agreement citations show the cited page and open the original PDF in the
default PDF viewer. Ticket citations open the current ticket details in Ask.

## Tests

HTTP, view-model and headless UI tests run without a server or visible window:

```powershell
.\dotnet.ps1 test CompanyBrain.Client.sln --filter 'TestCategory!=Integration'
```

For UI tests only, use `--filter 'TestCategory=UI'`.

Collect coverage for the desktop assembly (including its HTTP layer):

```powershell
.\dotnet.ps1 test CompanyBrain.Client.sln --filter 'TestCategory!=Integration' --settings Tests/coverage.runsettings --collect 'Code Coverage' --results-directory ../.local/results/coverage
```

Cobertura reports stay outside Git. UI tests check controls and bindings.

For the backend smoke check, start FastAPI first, then run:

```powershell
$env:COMPANY_BRAIN_SMOKE_BASE_URL = 'http://127.0.0.1:8000/'
.\dotnet.ps1 test CompanyBrain.Client.sln --filter 'TestCategory=Integration'
```

The smoke check reads `GET /`; it is skipped when its URL is unset.

## VS Code

Open `desktop/` and install the extensions in `.vscode/extensions.json`.
Install .NET 11 system-wide for C# Dev Kit and the Avalonia previewer.
Use `Ctrl+Shift+B` to build, `F5` to debug, or the `Company Brain: run` task.

## Assets

The UI uses Fluent 2 and Inter. MIT-licensed [Tabler](https://github.com/tabler/tabler-icons)
and [Heroicons](https://github.com/tailwindlabs/heroicons) sources and notices
are in `Assets/Icons/`.
