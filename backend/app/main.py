"""API giriş noktası."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.bootstrap import ensure_initial_admin
from app.config import get_settings
from app.db import SessionLocal
from app.routers import admin, auth, documents, library, system, users

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        ensure_initial_admin(db)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    is_prod = settings.environment == "production"
    app = FastAPI(
        title=f"{settings.app_name} API",
        version=__version__,
        lifespan=lifespan,
        # Canlıda API belgesi kapalı; geliştirmede /api/docs adresinde açık.
        docs_url=None if is_prod else "/api/docs",
        redoc_url=None,
        openapi_url=None if is_prod else "/api/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Content-Disposition"],
    )

    prefix = "/api/v1"
    app.include_router(system.router, prefix=prefix)
    app.include_router(auth.router, prefix=prefix)
    app.include_router(users.router, prefix=prefix)
    app.include_router(documents.router, prefix=prefix)
    app.include_router(library.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)
    if settings.web_dir and (settings.web_dir / "index.html").is_file():
        mount_web(app, settings.web_dir.resolve())
    return app


def mount_web(app: FastAPI, web_dir: Path) -> None:
    """Web panelini aynı adresten sunar; tek alan adı yeterli olur, CORS gerekmez."""
    no_cache = {"Cache-Control": "no-cache"}
    if (web_dir / "assets").is_dir():
        # Dosya adları içerik özetini taşıdığı için süresiz önbelleklenebilir.
        app.mount("/assets", StaticFiles(directory=web_dir / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "Bulunamadı.")
        target = (web_dir / path).resolve()
        if path and target.is_file() and web_dir in target.parents:
            return FileResponse(target, headers=no_cache if target.suffix in (".html", ".js", ".webmanifest") else None)
        # Uygulama içi adresler (/belge/..., /tara) tek sayfalık uygulamaya yönlenir.
        return FileResponse(web_dir / "index.html", headers=no_cache)


app = create_app()
