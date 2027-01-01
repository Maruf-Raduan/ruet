"""Builds the app: event API and worker."""

import asyncio
import contextlib
from collections.abc import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from sqlalchemy import text

from app.cases.clock import CityClock
from app.cases.services import Services
from app.cases.timer import CaseTimer
from app.city.client import CityClient
from app.config import Settings
from app.db import create_engine, create_sessions, create_tables
from app.ingest.api import router as events_router
from app.llm.client import create_llm
from app.masking import configure_logging
from app.portal.api import router as portal_router
from app.portal.seed import seed_portal
from app.redis_store import store as redis_store
from app.worker.worker import Worker


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        engine = create_engine(settings.database_url)
        await create_tables(engine)
        city = CityClient(settings.city_url, settings.city_key.get_secret_value())
        app.state.settings = settings
        app.state.sessions = create_sessions(engine)
        await seed_portal(app.state.sessions)
        llm = create_llm(settings, app.state.sessions)
        app.state.services = Services(app.state.sessions, city, llm, CityClock(city))
        app.state.worker = Worker(app.state.services, settings.city_url)
        app.state.worker_task = asyncio.create_task(app.state.worker.run())
        timer_task = asyncio.create_task(CaseTimer(app.state.services).run())
        try:
            yield
        finally:
            app.state.worker_task.cancel()
            timer_task.cancel()
            await asyncio.gather(app.state.worker_task, timer_task, return_exceptions=True)
            await city.close()
            await redis_store.close()
            await engine.dispose()

    app = FastAPI(title="Golden Hour", lifespan=lifespan)
    app.include_router(events_router)
    app.include_router(portal_router)

    @app.get("/health")
    async def health(request: Request) -> dict[str, str]:
        if request.app.state.worker_task.done():
            raise HTTPException(503, "The worker has stopped")
        async with request.app.state.sessions() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app
