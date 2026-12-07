# SKYUPSOCIAL backend

FastAPI starter API for post submissions and approval status.

## Layout

- `app/main.py` creates the FastAPI application and configures middleware.
- `app/routes/posts.py` contains post endpoints and the in-memory store.
- `app/schemas.py` defines request and response models.
- `requirements.txt` lists backend dependencies.

## Run locally

```powershell
cd BACKEND
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API listens at `http://127.0.0.1:8000`. Interactive API docs are available
at `http://127.0.0.1:8000/docs`.

## Endpoints

- `GET /api/health` — health check
- `POST /api/posts` — submit a post for approval
- `GET /api/posts` — list submitted posts
- `GET /api/posts/{post_id}` — get one post
- `PATCH /api/posts/{post_id}/status` — set a post to `approved`, `rejected`,
  or `posted`

Posts are held in memory for this starter and are cleared when the API restarts.
