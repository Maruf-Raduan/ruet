"""All portal routes in one router."""

from fastapi import APIRouter

from app.portal import admin, auth, documents, notices, runs

router = APIRouter()
for module in (auth, admin, runs, documents, notices):
    router.include_router(module.router)
