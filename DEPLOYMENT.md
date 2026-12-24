# SKYUPSOCIAL pilot deployment

This is a single-VPS pilot deployment, not a horizontally scaled production design.
It uses Docker Compose, Caddy-managed HTTPS, a private PostgreSQL service, one API
process (including auth throttling), one publishing worker, and persistent upload and
database volumes.

## Assisted setup

Run these commands from the repository root with the backend Python environment
activated. Use your own DNS hostname and operations email in place of the samples.

```sh
python scripts/prepare_pilot.py --init --domain social.yourdomain.org --email ops@yourdomain.org
python scripts/prepare_pilot.py --require-meta
docker compose --env-file .env.production -f docker-compose.production.yml config --quiet
```

The first command creates the private file if needed, fills blank secrets, and
updates the single-domain URLs for all providers. Existing keys and the publishing
switch are preserved. Keep one authoritative copy of the keys for each deployment.
Register the printed Meta callback in your app and enter META_APP_ID and
META_APP_SECRET directly in the private file before running the second command.
It checks local settings only. Follow the deployment steps below and then run
`python scripts/prepare_pilot.py --verify-site` to check the public HTTPS endpoint.

On Windows, run `.\scripts\test-pilot.ps1` with Docker and BACKEND/.venv available
to exercise the migrations, pilot and simulated Meta workflow in a disposable database.

## Before the first deploy

Use a supported Linux VPS with Docker Engine and the Compose plugin. Point the domain
and any needed subdomain at the VPS public IP. Allow inbound TCP 80 and 443 (and UDP
443 for HTTP/3); do not expose PostgreSQL or port 8000 in the VPS firewall. Keep SSH
restricted to your administration IPs. Ensure the VPS has enough disk for uploads,
PostgreSQL, and backups.

For manual setup only, copy `.env.production.example` to a new `.env.production`. Set
the domain, operations email, and every secret. Generate fresh values on the VPS:

```sh
openssl rand -hex 32       # POSTGRES_PASSWORD (hex is URL-safe)
openssl rand -hex 48       # JWT_SECRET
openssl rand -hex 32       # MEDIA_SIGNING_SECRET
openssl rand -hex 24       # REGISTRATION_INVITE_CODE
```

Generate `TOKEN_ENCRYPTION_KEY` as a URL-safe base64 encoding of 32 random bytes.
This OpenSSL command prints a valid Fernet key:

```sh
openssl rand -base64 32 | tr '+/' '-_'
```

Put the same database password in `POSTGRES_PASSWORD` and in `DATABASE_URL`; keep
the URL-safe hex password unescaped. Set `PUBLIC_DOMAIN`, `CADDY_EMAIL`, and
`ALLOWED_HOSTS` to your real domain. `CORS_ORIGINS`, `FRONTEND_URL`, and
`PUBLIC_API_BASE_URL` must use that domain over HTTPS. Never commit or send
`.env.production` to anyone.
Set the file permissions to owner-only (`chmod 600 .env.production`) and encrypt the
VPS disks or the persisted volumes at the host layer where available.

The production API refuses to start when critical secrets, HTTPS URLs, allowed
hosts, or the pilot invite code are missing or invalid. Account creation requires
the invite code. Give it only to pilot participants through a separate channel.

## Before inviting testers

Keep PUBLISHING_ENABLED=false for the first cohort. The worker stays idle and
approval and retry requests are blocked. Recreate both API and worker when
changing this setting. Stop any older workers before upgrading. Previously
approved posts may publish when the worker is enabled. Review those posts first.

Use an isolated database and dedicated test accounts. Confirm HTTPS, secure
cookies, invite acceptance, logout, workspace isolation, uploads and deletion
on the actual pilot domain. Test a backup restore on a separate host. Give
participants a support contact, explain who can see their uploads, and agree
on data deletion dates. Use synthetic content until these checks pass.

Before enabling live publishing, verify each configured provider with a
dedicated test account and explicit permission to publish. To pause delivery,
stop the worker, set PUBLISHING_ENABLED=false and recreate the services.
Check the provider for in-flight posts before retrying them.

## Start the pilot

Back up any existing database before applying migrations. From the repository root:

```sh
docker compose --env-file .env.production -f docker-compose.production.yml up -d db
docker compose --env-file .env.production -f docker-compose.production.yml --profile tools run --build --rm migrate
docker compose --env-file .env.production -f docker-compose.production.yml up --build -d
```

Caddy obtains and renews HTTPS certificates after DNS points to the VPS and ports 80
and 443 are reachable. Open `https://YOUR_DOMAIN/login`; API readiness is at
`https://YOUR_DOMAIN/api/ready`. API docs are disabled in production. Register the
provider callback URLs from `.env.production` exactly in each social platform's
developer console. Social providers may require their own app review and credentials.

## Backups and updates

Back up PostgreSQL and the `skyupsocial_prod_media` volume together on a regular
schedule with `scripts/backup-pilot.sh`, encrypt backups off-host, and periodically
test a restore. Schedule that script with cron or your VPS backup scheduler. Keep the
`skyupsocial_prod_caddy_data` volume so certificate state persists. Before an update,
take a backup, deploy the new image, run the migration command above, then recreate
the services:

```sh
docker compose --env-file .env.production -f docker-compose.production.yml up --build -d
```

Monitor container health, disk space, and worker logs. If the database volume or
media volume is lost, post records or uploaded content may be unrecoverable.

## Pilot limitations

- Keep one API process and one worker for this stack; the auth throttle is in-memory
  and is not shared between replicas.
- X and LinkedIn publish text only. TikTok sends video to the account inbox for the
  user to finish in TikTok. WhatsApp Status is a manual share flow.
- Provider refresh tokens are used where providers grant them; Meta Page tokens or
  provider grants that cannot be refreshed require account reconnection.
- Local media volumes are persistent but not an object-storage service. Back them
  up and monitor free space.
- There is no managed email delivery, audit log, support workflow, or multi-region
  failover in this pilot package.
