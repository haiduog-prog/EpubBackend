import os
import logging
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

mimetypes.add_type("image/webp", ".webp")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.api import api_v1_router
from app.api.auth import router as auth_router
from app.api.app_updates import page_router as app_updates_page_router
from app.api.app_updates import router as app_updates_router
from app.modules.translation.api import recover_pending_translation_jobs
from app.modules.library.application.facade import library_service
from app.modules.library.application.epub_build_worker import start_epub_build_worker, stop_epub_build_worker
from app.modules.library.seed import seed_demo_novel_if_empty
from app.modules.rpg.infrastructure.repository import rpg_repository

_TRUTHY_FLAGS = {"1", "true", "yes", "on"}
_DEV_APP_ENVS = {"development", "dev", "local"}


def validate_runtime_security_posture() -> None:
    """Prevent accidental insecure deployment in containers/Render with auth disabled."""
    in_hosted_runtime = (
        os.getenv("RENDER", "").strip().lower() in _TRUTHY_FLAGS
        or os.getenv("RUNNING_IN_DOCKER", "").strip().lower() in _TRUTHY_FLAGS
    )
    if not in_hosted_runtime:
        return

    app_env = os.getenv("APP_ENV", settings.app_env or "development").strip().lower()
    auth_req_env = os.getenv("AUTH_REQUIRED")
    auth_required = (
        auth_req_env.strip().lower() in _TRUTHY_FLAGS
        if auth_req_env is not None
        else settings.auth_required
    )
    if app_env in _DEV_APP_ENVS and not auth_required:
        msg = (
            f"Refusing to start in container/Render with APP_ENV={app_env} and AUTH_REQUIRED=false. "
            "Set APP_ENV=production and AUTH_REQUIRED=true."
        )
        logging.getLogger(__name__).critical(msg)
        raise RuntimeError(msg)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_runtime_security_posture()
    recover_pending_translation_jobs()
    library_service.recover_import_jobs()
    start_epub_build_worker()
    if settings.seed_demo_data and settings.app_env.lower() in {"development", "dev", "local", "test"}:
        seed_demo_novel_if_empty()
    try:
        rpg_repository.upsert_seed_templates()
    except Exception as exc:
        logging.getLogger(__name__).warning("Skipping RPG template seed on startup: %s", exc)
    yield
    stop_epub_build_worker()


app = FastAPI(
    title="EpubBackend API",
    version="2.0.0",
    description="Backend dịch truyện thuần Việt (v2) hỗ trợ EPUB, HTML và TXT với Claude API & Gemini API Structured Outputs.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API v1 router
app.include_router(api_v1_router)
app.include_router(auth_router)
app.include_router(app_updates_router)
app.include_router(app_updates_page_router)
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")


LOCAL_APP_ENVS = {"development", "dev", "local", "test"}
DEFAULT_STORAGE_DIR = Path(settings.local_storage_root)


def _mount_local_storage(target_app: FastAPI, storage_dir: Path = DEFAULT_STORAGE_DIR) -> bool:
    """Expose local blobs only in an explicitly local, non-production profile."""
    if (
        settings.storage_provider != "local"
        or settings.app_env.lower() not in LOCAL_APP_ENVS
    ):
        return False
    storage_dir.mkdir(parents=True, exist_ok=True)
    target_app.mount("/storage", StaticFiles(directory=str(storage_dir)), name="storage")
    return True


_mount_local_storage(app)


NO_CACHE_HEADERS = {
    "Cache-Control": "no-cache, no-store, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
}


def _mount_studio(target_app: FastAPI) -> bool:
    """Mount Studio API and UI only in explicitly local, non-production profile."""
    if (
        settings.storage_provider.lower() != "local"
        or settings.app_env.lower() not in LOCAL_APP_ENVS
    ):
        return False

    from fastapi import Depends
    from app.api.v1.studio import router as studio_router
    from app.auth import get_current_user

    target_app.include_router(
        studio_router,
        prefix="/api/v1",
        dependencies=[Depends(get_current_user)],
    )

    @target_app.get("/studio", response_class=HTMLResponse)
    def read_studio_ui():
        studio_path = os.path.join(os.path.dirname(__file__), "static", "studio.html")
        if os.path.exists(studio_path):
            with open(studio_path, "r", encoding="utf-8") as f:
                return Response(content=f.read(), media_type="text/html", headers=NO_CACHE_HEADERS)
        return "<h1>Studio UI unavailable</h1>"

    return True


_mount_studio(app)

reader_assets_dir = os.path.join(os.path.dirname(__file__), "static", "reader-tts")
if os.path.isdir(reader_assets_dir):
    app.mount("/reader-assets", StaticFiles(directory=reader_assets_dir), name="reader-assets")


@app.get("/login", response_class=HTMLResponse)
def read_login_ui():
    login_path = os.path.join(os.path.dirname(__file__), "static", "login.html")
    if os.path.exists(login_path):
        with open(login_path, "r", encoding="utf-8") as f:
            return Response(content=f.read(), media_type="text/html", headers=NO_CACHE_HEADERS)
    return "<h1>Login UI unavailable</h1>"


@app.get("/", response_class=HTMLResponse)
def read_root_ui():
    """Phục vụ màn hình Web UI Test cơ bản cho người dùng (Paste Text & Upload File)"""
    index_path = os.path.join(os.path.dirname(__file__), "static", "index.html")
    if os.path.exists(index_path):
        with open(index_path, "r", encoding="utf-8") as f:
            return Response(content=f.read(), media_type="text/html", headers=NO_CACHE_HEADERS)
    return "<h1>EpubBackend Online</h1>"


@app.get("/reader", response_class=HTMLResponse)
def read_reader_ui():
    """Serve the standalone public reading experience."""
    reader_path = os.path.join(os.path.dirname(__file__), "static", "reader.html")
    if os.path.exists(reader_path):
        with open(reader_path, "r", encoding="utf-8") as f:
            return Response(content=f.read(), media_type="text/html", headers=NO_CACHE_HEADERS)
    return "<h1>Reader UI unavailable</h1>"


RPG_STATIC_DIR = Path(__file__).resolve().parent / "static" / "rpg"
_RPG_STATIC_EXTS = {
    ".js", ".mjs", ".css", ".map", ".svg", ".png", ".jpg", ".jpeg",
    ".webp", ".ico", ".woff", ".woff2", ".ttf", ".json",
}


def _serve_rpg_index() -> Response:
    index_file = RPG_STATIC_DIR / "index.html"
    if index_file.is_file():
        return Response(
            content=index_file.read_text(encoding="utf-8"),
            media_type="text/html",
            headers=NO_CACHE_HEADERS,
        )
    return HTMLResponse(
        content=(
            "<h1>RPG UI chưa được build</h1>"
            "<p>Chạy <code>cd web/rpg &amp;&amp; npm install &amp;&amp; npm run build</code> "
            "để tạo <code>app/static/rpg/index.html</code>.</p>"
        ),
        status_code=503,
        headers=NO_CACHE_HEADERS,
    )


@app.get("/rpg/assets/{asset_path:path}")
def read_rpg_asset(asset_path: str):
    assets_root = (RPG_STATIC_DIR / "assets").resolve()
    candidate = (assets_root / asset_path).resolve()
    try:
        candidate.relative_to(assets_root)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Asset not found") from exc
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="Asset not found")
    return FileResponse(str(candidate))


@app.get("/rpg", response_class=HTMLResponse)
def read_rpg_root():
    return _serve_rpg_index()


@app.get("/rpg/{full_path:path}", response_class=HTMLResponse)
def read_rpg_spa_fallback(full_path: str):
    cleaned = full_path.strip("/")
    if cleaned.startswith("assets/") or Path(cleaned).suffix.lower() in _RPG_STATIC_EXTS:
        rpg_root = RPG_STATIC_DIR.resolve()
        candidate = (rpg_root / cleaned).resolve()
        try:
            candidate.relative_to(rpg_root)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail="File not found") from exc
        if candidate.is_file():
            media_type = "image/webp" if candidate.suffix.lower() == ".webp" else None
            return FileResponse(str(candidate), media_type=media_type)
        raise HTTPException(status_code=404, detail="File not found")
    return _serve_rpg_index()
