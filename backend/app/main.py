from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.analytics import router as analytics_router
from app.api.analyze import router as analyze_router
from app.api.execute import router as execute_router
from app.api.gateway import router as gateway_router
from app.api.models import router as models_router
from app.api.providers import router as providers_router
from app.api.routing import router as routing_router
from app.config import get_settings
from app.core.security import RequestSizeLimitMiddleware
from app.database.db import get_db_manager
from app.services.analytics_service import get_analytics_service
from app.services.execution_service import get_execution_service

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db_manager = get_db_manager()
    await db_manager.init_db()
    analytics = get_analytics_service()
    execution_service = get_execution_service()
    execution_service.set_persistence_hook(analytics.record_execution)
    yield
    await db_manager.close()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Intelligent Task Compilation & Gemini Model Routing for Coding Agents",
    lifespan=lifespan,
)

app.add_middleware(
    RequestSizeLimitMiddleware,
    max_body_bytes=settings.max_request_body_bytes,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(providers_router)
app.include_router(analyze_router)
app.include_router(models_router)
app.include_router(routing_router)
app.include_router(execute_router)
app.include_router(gateway_router)
app.include_router(analytics_router)


@app.get("/health", tags=["system"])
async def health_check() -> dict:
    """Basic health check endpoint."""
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "provider": "google-gemini",
        "gemini_configured": settings.gemini_configured,
    }
