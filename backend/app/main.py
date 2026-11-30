from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.analyze import router as analyze_router
from app.api.execute import router as execute_router
from app.api.gateway import router as gateway_router
from app.api.models import router as models_router
from app.api.providers import router as providers_router
from app.api.routing import router as routing_router
from app.config import get_settings
from app.core.security import RequestSizeLimitMiddleware

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Intelligent Task Compilation & Gemini Model Routing for Coding Agents",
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
