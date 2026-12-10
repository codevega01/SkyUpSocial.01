# SKYUPSOCIAL backend

FastAPI API for post submissions and approval status, backed by PostgreSQL.

## Local setup

1. Copy `.env.example` to `.env` and set a local database password. Keep `.env`
   private; it contains credentials.
2. Start PostgreSQL from this directory:

   ```powershell
   docker compose up -d db
   ```

3. Create and activate a Python environment, then install dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

4. Apply the database migrations and start the API:

   ```powershell
   alembic upgrade head
   uvicorn app.main:app --reload
   ```

The API listens at `http://127.0.0.1:8000`; interactive docs are at
`http://127.0.0.1:8000/docs`. Serve `FRONTEND/` on port 5500 as described in
the repository README. Submitted posts are stored in PostgreSQL and survive API
restarts.

## Production pilot

For a small pilot on a Linux VPS, use the root-level
[`DEPLOYMENT.md`](../DEPLOYMENT.md) and `docker-compose.production.yml`. That stack
serves the frontend and API from one HTTPS origin, keeps PostgreSQL private, and
persists database, upload, and Caddy certificate data in named volumes. Do not use
the local Python static server or the development `.env` for a public deployment.

## Endpoints

- `GET /api/health` — health check
- `POST /api/posts` — submit a post for approval
- `GET /api/posts` — list submitted posts, newest first
- `GET /api/posts/{post_id}` — get one post
- `PATCH /api/posts/{post_id}/status` — set a post to `approved`, `rejected`,
  or `posted`

Authentication uses bearer tokens. Register a workspace at `POST /api/auth/register`,
then use the returned token for post and media endpoints. Post creation, listing,
media retrieval, and status changes are scoped to the authenticated workspace.
Scheduled times are stored as timezone-aware timestamps and submissions still
require review. The publishing worker dispatches approved posts at their scheduled
time. Facebook Pages and professional Instagram accounts are supported when Meta
OAuth is configured. Uploads are stored locally under `MEDIA_DIR`; use persistent
storage before deploying.


Additional endpoints:

- `POST /api/auth/register` and `POST /api/auth/login` create a workspace or sign in.
- `GET /api/auth/me` validates the current session.
- `POST /api/media/upload` accepts authenticated JPG, PNG, WebP, MP4, or WebM uploads (25 MB limit).
- `GET /api/media/{tenant_id}/{stored_name}` serves media to authenticated members of that workspace.

`POST /api/posts` accepts an optional `scheduled_at` ISO 8601 timestamp with timezone.
Scheduled posts remain pending approval. After an owner/admin approves them, the
worker publishes them at the scheduled time to connected, supported accounts.


## Meta publishing setup

Meta support covers Facebook Pages and professional Instagram accounts connected
to those Pages. Create a Meta developer app, enable Facebook Login and the required
Pages/Instagram products, configure its exact callback URI to match
`META_REDIRECT_URI`, then set `META_APP_ID`, `META_APP_SECRET`, and
`META_GRAPH_API_VERSION` in `.env`. Meta may require App Review before other users
can grant publishing permissions.

Generate token encryption and media signing secrets; keep them stable and private:

```powershell
py -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
py -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set the first output as `TOKEN_ENCRYPTION_KEY`, the second as
`MEDIA_SIGNING_SECRET`. For Instagram publishing, set `PUBLIC_API_BASE_URL` to the
public HTTPS address serving this API and persist `MEDIA_DIR`; Meta must be able to
fetch the short-lived signed media URL. Facebook media uploads are sent server to
server.

Run the API and the publishing worker in separate terminals. The worker dispatches
approved posts when their scheduled time arrives:

```powershell
py -m app.worker
```

A single worker process is intended for this first version. Facebook Page text,
photo, and video posts and Instagram photo/Reel publishing are implemented. LinkedIn
and X support text posts. TikTok videos are sent to the user's TikTok inbox as drafts;
the user must finish publishing in TikTok. WhatsApp Business is marked for manual
Status sharing and the Posts screen offers the browser's native share sheet when
available. WhatsApp's messaging API does not publish Status posts.

Set the relevant `LINKEDIN_*`, `X_*`, or `TIKTOK_*` values from `.env.example` and
register each exact callback URI with that provider. Provider apps may require review,
approved scopes, and production access. X and LinkedIn media publishing is not yet
enabled; the composer blocks media posts to those providers. TikTok inbox upload
requires a TikTok app with `video.upload` permission and an MP4 upload. Only supported
provider/account combinations will appear as connected in the composer.
