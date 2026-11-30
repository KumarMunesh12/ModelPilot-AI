from fastapi import APIRouter, Depends

from app.providers.gemini_provider import (
    GeminiProvider,
    ProviderStatusResponse,
    get_gemini_provider,
)

router = APIRouter(prefix="/api", tags=["providers"])


@router.get("/providers", response_model=ProviderStatusResponse)
async def get_providers(
    provider: GeminiProvider = Depends(get_gemini_provider),
) -> ProviderStatusResponse:
    """Report Google Gemini provider connectivity and verified model availability."""
    return await provider.check_connectivity()
