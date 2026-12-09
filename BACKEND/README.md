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

## Endpoints

- `GET /api/health` — health check
- `POST /api/posts` — submit a post for approval
- `GET /api/posts` — list submitted posts, newest first
- `GET /api/posts/{post_id}` — get one post
- `PATCH /api/posts/{post_id}/status` — set a post to `approved`, `rejected`,
  or `posted`

The current post table permits nullable tenant and creator IDs until
authentication and tenant assignment are implemented.
