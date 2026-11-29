import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from backend.app.core.config import settings
from backend.app.db.schema import init_db
from backend.app.api.endpoints import public_router as public_api_router, router as api_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Initialize local SQLite database schema and templates
    init_db()
    yield

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="SonoAxis 100% Local Speech Recognition and Clinical Ultrasound Reporting Suite",
    lifespan=lifespan
)

# CORS restricted to configured explicit origins (loopback defaults)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API Routers FIRST so /api/* is prioritized
app.include_router(public_api_router)
app.include_router(api_router)

# Legacy testing interface static directory
static_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "static"))
os.makedirs(static_dir, exist_ok=True)
app.mount("/static", StaticFiles(directory=static_dir), name="static")

# Production React frontend static assets directory (optional if not yet built)
assets_dir = os.path.join(settings.FRONTEND_DIST_DIR, "assets")
if os.path.isdir(assets_dir):
    app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

# SPA catch-all route for frontend navigation
@app.get("/{full_path:path}")
def serve_spa(full_path: str = ""):
    clean_path = full_path.lstrip("/")
    if clean_path == "api" or clean_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not Found")

    dist_root = Path(settings.FRONTEND_DIST_DIR).resolve()

    # Serve existing built asset/file only if safely contained inside FRONTEND_DIST_DIR
    if clean_path:
        try:
            direct_file = (dist_root / clean_path).resolve()
            if direct_file.is_relative_to(dist_root) and direct_file.is_file():
                return FileResponse(str(direct_file))
        except (OSError, ValueError):
            pass

    # Return React index.html for client-side routes (/, /reports, /patients, etc.)
    react_index = dist_root / "index.html"
    if react_index.is_file():
        return FileResponse(
            str(react_index),
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"}
        )
    return {"message": "SonoAxis service running. Frontend dist not built."}
