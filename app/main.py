from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware

from app.schemas import InsightRequest, InsightResponse
from app.services.insights import (
    InvalidCandidateOutputError,
    ProviderFallbackError,
    RateLimitExceededError,
    ReviewInsightsService,
)


class DefaultUnavailableProvider:
    """Provider default bila belum dihubungkan ke adapter produksi/fake pada app.state."""

    def generate(self, payload: InsightRequest) -> str:
        raise ProviderFallbackError("No LLM provider configured.")


app = FastAPI(title="Product Review Insights API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173"],
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)
# Simpan instance service di app.state agar mudah diganti saat test menggunakan FakeLLM
app.state.insights_service = ReviewInsightsService(provider=DefaultUnavailableProvider())


def get_insights_service(request: Request) -> ReviewInsightsService:
    """Mengambil ReviewInsightsService aktif dari aplikasi."""
    return request.app.state.insights_service


@app.post(
    "/api/v1/review-insights",
    response_model=InsightResponse,
    status_code=status.HTTP_200_OK,
)
def create_review_insights(
    payload: InsightRequest,  # Gagal validasi input otomatis mengembalikan HTTP 422
    service: ReviewInsightsService = Depends(get_insights_service),
) -> InsightResponse:
    """Endpoint POST /api/v1/review-insights dengan mapping error 422 / 429 / 502 / 503."""
    try:
        return service.run(payload)
    except RateLimitExceededError as exc:
        # Pertahankan pemetaan limit lokal 429 dari Hands-on 13
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Local rate limit exceeded.",
        ) from exc
    except ProviderFallbackError as exc:
        # Pertahankan pemetaan fallback 503 dari Hands-on 13
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable.",
        ) from exc
    except InvalidCandidateOutputError as exc:
        # Kembalikan 502 dengan pesan aman tanpa membocorkan detail internal
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Invalid upstream response or evidence IDs.",
        ) from exc 