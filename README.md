# SKYUPSOCIAL

Server-rendered FastAPI web application and publishing worker for managing and scheduling social media posts across channels.

## Run locally

Start PostgreSQL, apply migrations, and run the FastAPI server by following [`BACKEND/README.md`](./BACKEND/README.md).

Open `http://127.0.0.1:8000/` (which redirects to `/login` if unauthenticated). The app stores posts, workspace settings, and approval state in PostgreSQL, supports workspace registration, team invites, and authenticated media uploads. Posts and hosted articles can be scheduled for connected Facebook Pages, professional Instagram accounts, LinkedIn, X, TikTok inbox drafts, and manual WhatsApp Status sharing.

For scheduled publishing, keep the backend worker running with `py -m app.worker` from `BACKEND/`.

For a public pilot, use the production deployment guide in [`DEPLOYMENT.md`](./DEPLOYMENT.md).

## Project layout

```text
BACKEND/
  app/
    routes/            SSR page routes and JSON API handlers
    services/          Social publishing & OAuth token refresh
    static/            Shared CSS, JS, and social SVG icons
    templates/         Jinja2 HTML templates
    main.py            FastAPI application setup
    schemas.py         Request and response models
    worker.py          Scheduled publishing worker
  migrations/          Alembic database migrations
  requirements.txt     Backend dependencies
```
