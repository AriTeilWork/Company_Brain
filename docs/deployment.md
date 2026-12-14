# Deployment

Company Brain runs on three Proxmox LXC containers provided by the instructor (Debian 13). Each container has one role.

```text
Client ──HTTP──▶ LXC 1 Gateway ──HTTP :8000──▶ LXC 2 Application ──SQL :5432──▶ LXC 3 Data
                 Nginx                          FastAPI (Uvicorn)                PostgreSQL 17
```

| Container | Internal IP | Role | Runs |
| --- | --- | --- | --- |
| harri-lamp-22 | 10.0.3.122 | Gateway | Nginx on port 80 for HTTP, with an optional direct Desktop HTTPS configuration. Worker HTTPS uses `127.0.0.1:443` |
| harri-lamp-23 | 10.0.3.123 | Application | FastAPI backend as systemd service on 10.0.3.123:8000 |
| harri-lamp-24 | 10.0.3.124 | Data | PostgreSQL 17 on 10.0.3.124:5432 |

SSH access, public ports and passwords are in the instructor's email. They are not stored in this public repository.

The containers were created from a LAMP template. Apache and MariaDB are disabled on all three (`systemctl disable --now apache2 apache-htcacheclean mariadb`).

## LXC 1: Gateway (Nginx)

Configuration: [`deploy/nginx/company-brain.conf`](../deploy/nginx/company-brain.conf)

```bash
apt install -y nginx
cp company-brain.conf /etc/nginx/sites-available/company-brain
rm /etc/nginx/sites-enabled/default
ln -s /etc/nginx/sites-available/company-brain /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
```

| Path | Behaviour |
| --- | --- |
| `/health` | Gateway's own health check, returns `gateway ok` |
| `/api/` | Forwarded unchanged to FastAPI on 10.0.3.123:8000; never answered by the web client |
| `/api/v1/worker` and `/api/v1/worker/…` | HTTPS routes forwarded to FastAPI. The HTTP listener returns `403` for these paths |
| `/assets/…` | Built web client files from `/var/www/company-brain/assets`, cached for a year (file names contain a content hash). A missing file is `404` |
| Any other path, e.g. `/`, `/customers/CUST-002`, `/devices/LT-1042` | The web client's `index.html` (not cached), so direct links and refreshes work. The web client shows its own not-found page for unknown routes |

### Deploy the web client

The gateway serves the production build of `web/` (React/TypeScript) from
`/var/www/company-brain`. That path is a symlink to one release folder, so a new
version replaces the old one in a single step and a rollback only moves the
link. Node.js is not needed on the gateway: build on a development machine.

The browser only talks to the API through the gateway at `/api/v1/` on the same
origin (the default `VITE_API_BASE_URL`), so no API address is configured for
production. The web client never connects to PostgreSQL.

1. Build from the commit you want to deploy (Windows PowerShell or a Unix shell):

   ```sh
   cd web
   npm ci
   npm run build
   git rev-parse --short HEAD
   tar -czf ../company-brain-web.tar.gz -C dist .
   scp -P <gateway-ssh-port> ../company-brain-web.tar.gz root@<gateway-ssh-host>:/tmp/
   ```

2. On LXC 1, unpack it into a release folder named after the commit and switch the link:

   ```bash
   commit=<short-commit-hash>
   release=/var/www/company-brain-releases/$commit
   mkdir -p "$release"
   tar -xzf /tmp/company-brain-web.tar.gz -C "$release"
   test -f "$release/index.html"
   chmod -R a+rX /var/www/company-brain-releases
   ln -sfn "$release" /var/www/company-brain.new
   mv -T /var/www/company-brain.new /var/www/company-brain
   rm /tmp/company-brain-web.tar.gz
   ```

   `mv -T` renames the new link over the old one atomically. To roll back, run the
   same two link commands with an earlier release folder. Remove old releases
   from `/var/www/company-brain-releases` when they are no longer needed.

3. The first time, or after changing `company-brain.conf`, install the
   configuration and reload Nginx as shown above (`nginx -t && systemctl reload nginx`).
   A new web build alone needs no reload.

#### Deploy from GitHub Actions

Restrict the repository's `production` environment to deployments from
`main` and set these Actions secrets:

| Secret | Value |
| --- | --- |
| `WEB_DEPLOY_HOST` | LXC 1 SSH hostname reachable from the GitHub-hosted runner |
| `WEB_DEPLOY_PORT` | LXC 1 SSH port |
| `WEB_DEPLOY_USER` | SSH account with write access to `/var/www` and `/var/www/company-brain-releases` |
| `WEB_DEPLOY_SSH_KEY` | Private key for that account, usable without an interactive passphrase prompt |
| `WEB_DEPLOY_KNOWN_HOSTS` | Verified OpenSSH host key for that endpoint, using `[host]:port` for a non-default port |

Changes to `web/` or the web workflow deploy automatically when they land on
`main` and **Web checks** passes. To run it manually, open **Actions → Web
checks → Run workflow** and select `main`.

The deploy job publishes the checked build over SSH and atomically switches
the active symlink. It checks the homepage, an SPA route, and the proxied API
health endpoint through Nginx on the gateway. If a check fails, the job
restores the previous link, or removes the new link on a first deployment.
The job log records the deployed commit and previous target.

For local development the Vite dev server serves the client and proxies `/api/`
to FastAPI (see [web/README.md](../web/README.md#api-configuration)).
`npm run build` followed by `npm run preview` serves the production build locally.

### Direct HTTPS for Desktop

The external course web port `vamk.net:33022` forwards to port 80 on LXC 1.
With direct Desktop HTTPS enabled, Nginx sends plain HTTP to
`127.0.0.1:8080` and TLS to `127.0.0.1:8443`. Both internal web listeners
accept the PROXY protocol from the loopback stream proxy to retain the
client address.

1. Install the Debian `libnginx-mod-stream` package compatible with the
   installed Nginx.
2. Issue a certificate with DNS SAN `vamk.net` using the dedicated Desktop CA.
   Install the gateway certificate and its private key under
   `/etc/nginx/tls/company-brain-desktop/`. Set the key's permissions to `0600`
   and retain the CA signing key off the gateway.
3. Enable [the Desktop HTTPS site](../deploy/nginx/company-brain-desktop-https.conf.example).
   In the existing HTTP site, use `listen 127.0.0.1:8080 proxy_protocol default_server;`
   and add `set_real_ip_from 127.0.0.1;` and `real_ip_header proxy_protocol;`.
4. Include [the stream config](../deploy/nginx/company-brain-stream.conf.example)
   from the top level of `nginx.conf`. Run `nginx -t` and reload Nginx.
5. From a Desktop machine, check `https://vamk.net:33022/api/v1/health` using
   the Desktop CA and check `http://vamk.net:33022/`. Both public listeners
   return 403 for worker routes. To roll back, restore the HTTP site on port
   80 and remove the stream include and the enabled Desktop HTTPS site, then
   test and reload Nginx.

Build the installer and Linux binary with the public CA following the
[Desktop release instructions](../desktop/README.md#release-packages).
Renew the gateway leaf certificate before it expires using the same CA so
installed releases can continue to connect.

### Worker HTTPS listener

The worker reaches Nginx on `127.0.0.1:443` through the assigned SSH endpoint.
Regular clients continue to use the HTTP listener on port 80.

#### Issue the loopback certificate

Use a private CA on a trusted machine and issue a certificate with IP
`127.0.0.1` in its Subject Alternative Name (SAN). OpenSSL prompts for a
passphrase to protect the CA key.

```bash
umask 077
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 \
  -subj '/CN=Company Brain worker CA' -days 365 \
  -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' \
  -addext 'keyUsage=critical,keyCertSign,cRLSign' \
  -keyout worker-ca.key -out worker-ca.pem
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -noenc \
  -subj '/CN=127.0.0.1' -addext 'subjectAltName=IP:127.0.0.1' \
  -addext 'extendedKeyUsage=serverAuth' -keyout privkey.pem -out worker.csr
openssl x509 -req -in worker.csr -CA worker-ca.pem -CAkey worker-ca.key \
  -CAcreateserial -copy_extensions copy -days 90 -out fullchain.pem
openssl verify -CAfile worker-ca.pem -verify_ip 127.0.0.1 fullchain.pem
```

Keep `worker-ca.key` on the signing machine and give `worker-ca.pem` to the worker.

#### Enable the HTTPS site

1. Install `fullchain.pem` and `privkey.pem` under `/etc/nginx/tls/company-brain/`.
   Restrict the gateway private key to root.
2. Copy [`company-brain-https.conf.example`](../deploy/nginx/company-brain-https.conf.example)
   to `/etc/nginx/sites-available/company-brain-https`. Install the current HTTP
   site from `company-brain.conf` so it rejects worker routes.
3. Enable the HTTPS site and validate both configurations.

   ```bash
   ln -s /etc/nginx/sites-available/company-brain-https /etc/nginx/sites-enabled/
   nginx -t && systemctl reload nginx
   ```

#### Verify the connection from the worker

On the worker computer, use the assigned SSH host and port and an SSH account
that can forward to gateway loopback. Verify the gateway SSH host key and keep
the SSH session open while the worker runs.

```bash
ssh -NT -o ExitOnForwardFailure=yes -L 127.0.0.1:18443:127.0.0.1:443 \
  -p "$ssh_port" "$ssh_user@$ssh_host"
```

In a second terminal, check the forwarded HTTPS endpoint with the CA certificate.
Both health routes should return HTTP 200 with TLS verification enabled.

```bash
gateway=https://127.0.0.1:18443
curl --cacert /path/to/worker-ca.pem --fail --show-error --silent "$gateway/health"
curl --cacert /path/to/worker-ca.pem --fail --show-error --silent "$gateway/api/v1/health"
```

On Windows, Schannel clients can add `--ssl-revoke-best-effort` when the private
CA has no revocation endpoint. Certificate chain and IP checks still apply.

Verify that the existing HTTP health URLs return 200 and `/api/v1/worker/`
returns 403 over HTTP. Configure the worker's HTTPS URL and CA before adding
credentials. Redis stays inside LXC 2 and Ollama binds to the worker's loopback.

## LXC 2: Application (FastAPI)

Service unit: [`deploy/systemd/company-brain-backend.service`](../deploy/systemd/company-brain-backend.service)

```bash
apt install -y python3 python3-venv git postgresql-client curl
useradd --system --home-dir /opt/company-brain --shell /usr/sbin/nologin companybrain
git clone https://github.com/AriTeilWork/Company_Brain.git /opt/company-brain
python3 -m venv /opt/company-brain/.venv
/opt/company-brain/.venv/bin/pip install -r /opt/company-brain/backend/requirements.txt
chown -R companybrain:companybrain /opt/company-brain
```

Database settings are kept outside Git in `/etc/company-brain/backend.env` (owner root, `chmod 600`):

```text
DATABASE_URL=postgresql://company_brain:<password>@10.0.3.124:5432/company_brain
```

Install and start the service:

```bash
cp company-brain-backend.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now company-brain-backend
```

The backend runs as the unprivileged `companybrain` user and listens only on the internal IP.

### Deploy a new version

#### Deploy from GitHub Actions

Restrict the repository's `production` environment to deployments from
`main` and set these Actions secrets:

| Secret | Value |
| --- | --- |
| `BACKEND_DEPLOY_HOST` | LXC 2 SSH hostname reachable from the GitHub-hosted runner |
| `BACKEND_DEPLOY_PORT` | LXC 2 SSH port |
| `BACKEND_DEPLOY_SSH_KEY` | Private key for the LXC 2 root account, usable without an interactive passphrase prompt |
| `BACKEND_DEPLOY_KNOWN_HOSTS` | Verified OpenSSH host key for that endpoint, using `[host]:port` for a non-default port |

Changes to `backend/`, `deploy/backend/`, or the backend workflow deploy
automatically when they land on `main` and **Backend tests** passes. To run
it manually, open **Actions → Backend tests → Run workflow** and select
`main`.

After the PostgreSQL/Redis tests and Docker checks pass, the deploy job
fast-forwards the LXC 2 checkout to the tested commit, installs its
dependencies, runs `alembic upgrade head` with the service's environment file,
and restarts `company-brain-backend`. It checks `/api/v1/health` through the
gateway.

If dependency installation or migration fails, resolve the error and rerun
the same release. If the restart or health check fails after migration, check
the service logs and verify schema compatibility before rolling back the code.

#### Deploy manually

Run on LXC 2 after changes are merged to `main`:

```bash
runuser -u companybrain -- git -C /opt/company-brain pull
runuser -u companybrain -- /opt/company-brain/.venv/bin/pip install -r /opt/company-brain/backend/requirements.txt
```

### Apply database migrations

Migrations are not run on API startup. After every deployment that adds a file
in `backend/migrations/versions/`, apply them to the data container. The
settings file is readable only by root, so load it first and run Alembic as the
service user:

```bash
cd /opt/company-brain/backend
set -a; . /etc/company-brain/backend.env; set +a
runuser -u companybrain -- /opt/company-brain/.venv/bin/python -m alembic upgrade head
runuser -u companybrain -- /opt/company-brain/.venv/bin/python -m alembic current
unset DATABASE_URL
```

`alembic current` must end with `(head)`. Then restart the backend:

```bash
systemctl restart company-brain-backend
systemctl status company-brain-backend --no-pager
```

If the service does not start, check the log with
`journalctl -u company-brain-backend -n 50 --no-pager`.

## LXC 3: Data (PostgreSQL)

```bash
apt install -y postgresql
```

`/etc/postgresql/17/main/postgresql.conf`:

```text
listen_addresses = 'localhost,10.0.3.124'
```

`/etc/postgresql/17/main/pg_hba.conf` (appended line, only the application container may connect):

```text
host  company_brain  company_brain  10.0.3.123/32  scram-sha-256
```

Role and database (UTF-8):

```bash
runuser -u postgres -- psql \
  -c "CREATE ROLE company_brain LOGIN PASSWORD '<password>';" \
  -c "CREATE DATABASE company_brain OWNER company_brain ENCODING 'UTF8' LC_COLLATE 'C.UTF-8' LC_CTYPE 'C.UTF-8' TEMPLATE template0;"
systemctl restart postgresql
```

## Verification

| Check | Command | Expected result |
| --- | --- | --- |
| Gateway is public | `curl http://<public-web-address>/health` | `gateway ok` |
| Backend health through gateway | `curl http://<public-web-address>/api/v1/health` | `{"status":"healthy"}` |
| Backend reaches database through gateway | `curl http://<public-web-address>/api/v1/customers` | JSON list, e.g. `{"items":[],"total":0,"limit":20,"offset":0}` |
| Web client is served | Open `http://<public-web-address>/` in a browser | Company Brain web client (redirects to Devices) |
| Web routes survive refresh | Open `http://<public-web-address>/devices/LT-1042` directly and refresh | Same page, not an Nginx 404 |
| API is not a web route | `curl -i http://<public-web-address>/api/v1/devices/LT-9999` | `404` with JSON `{"detail":"Device not found"}` from FastAPI |
| Migrations are applied | `alembic current` (LXC 2, see above) | Revision ending with `(head)` |
| Backend runs | `systemctl status company-brain-backend` (LXC 2) | `active (running)` |
| Backend reaches database | `psql "$DATABASE_URL" -c "SELECT current_user;"` (LXC 2) | `company_brain` |
| Database is restricted | `psql "host=10.0.3.124 dbname=company_brain user=company_brain"` (LXC 1) | `no pg_hba.conf entry for host "10.0.3.122"` |

After loading the sample pack, use the [core workflow checklist](https://github.com/AriTeilWork/Company_Brain/wiki/Core-workflow-verification)
and record the deployed backend commit, Alembic revision and desktop commit.
