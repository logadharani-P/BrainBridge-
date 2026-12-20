from fastapi import APIRouter

from app.api.v1.routes import ai, assistant, dashboard, documents, health, profile

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(profile.router)
api_router.include_router(dashboard.router)
api_router.include_router(ai.router)
api_router.include_router(assistant.router)
api_router.include_router(documents.router)
