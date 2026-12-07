from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.posts import router as posts_router


app = FastAPI(title="SKYUPSOCIAL API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(posts_router)


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
