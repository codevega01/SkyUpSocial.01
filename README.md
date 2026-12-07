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
`http://127.0.0.1:8000`. The starter API stores posts in memory and clears them
when it restarts; it does not publish to social networks.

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
  _runtime/            Local browser runtime required by those pages
  canvas.json          Design canvas metadata
```
