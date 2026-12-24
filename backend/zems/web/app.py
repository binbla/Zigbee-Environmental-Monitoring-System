import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ..config import CONFIGS, ROOT, Settings
from ..db import make_engine
from . import auth, live, preferences, rooms, routes
from .ai import router as ai_router
from .ai.settings import AISettings


DIST = ROOT / "frontend" / "dist"


def create_app(settings=None, engine=None, dist=DIST, preferences_path=CONFIGS / "web.json", ai_settings_path=CONFIGS / "ai.local.json"):
    settings = settings or Settings()
    engine = engine or make_engine(settings)

    @asynccontextmanager
    async def lifespan(app):
        jobs = [asyncio.create_task(app.state.live.listen()), asyncio.create_task(app.state.live.distribute())]
        try:
            yield
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            engine.dispose()

    app = FastAPI(title="ZEMS", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = engine
    app.state.preferences = preferences.Preferences(settings, preferences_path)
    app.state.settings = app.state.preferences.started
    app.state.ai_settings = AISettings(app.state.settings, ai_settings_path)
    app.state.live = live.Live(engine, app.state.preferences)
    app.state.signin_limit = auth.SignInLimit()
    app.include_router(ai_router)
    app.include_router(auth.router)
    app.include_router(preferences.router)
    app.include_router(routes.router)
    app.include_router(rooms.router)
    app.include_router(live.router)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        if path == "api" or path.startswith("api/") or not (dist / "index.html").is_file():
            raise HTTPException(404)
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return app
