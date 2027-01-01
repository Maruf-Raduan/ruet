"""All portal routes in one router."""

from fastapi import APIRouter

from app.portal import admin, auth, cases, corrections, documents, notices, runs

router = APIRouter()
for module in (auth, admin, runs, cases, corrections, documents, notices):
    router.include_router(module.router)
