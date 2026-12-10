# SKYUPSOCIAL

The codebase has two independent parts:

- [`BACKEND/`](./BACKEND/) contains the FastAPI application and its Python dependencies.
- [`FRONTEND/`](./FRONTEND/) contains the HTML pages and browser runtime files.

## Run locally

Start the backend by following [`BACKEND/README.md`](./BACKEND/README.md). In a
second terminal, serve the frontend:

```powershell
cd FRONTEND
py -m http.server 5500
```

Open `http://127.0.0.1:5500/Main.dc.html`. The API runs at
`http://127.0.0.1:8000`. It stores posts and approval state in PostgreSQL, supports
workspace registration and login, and accepts authenticated media uploads. Posts
can be scheduled for connected Facebook Pages, professional Instagram accounts,
LinkedIn, X, TikTok inbox drafts, and manual WhatsApp Status sharing. See the backend
guide for provider-specific setup and publishing limits.
For scheduled publishing, keep the backend worker running with `py -m app.worker`
from `BACKEND/`.

For a public pilot, use the production deployment guide in [`DEPLOYMENT.md`](./DEPLOYMENT.md).

## Project layout

```text
BACKEND/
  app/
    routes/            API route handlers
    main.py            FastAPI application setup
    schemas.py         Request and response models
  requirements.txt     Backend dependencies
FRONTEND/
  *.dc.html            Frontend pages
  app.js               Shared API client and theme helpers
  styles.css           Shared page styles
  _runtime/            Local browser runtime required by those pages
  canvas.json          Design canvas metadata
```
