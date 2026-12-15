import json
import logging
import uuid
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from app.schemas import FacilityInsightRequest
from app.services.insights import (
    LocalQuotaExceededError,
    TokenBucketLimiter,
    build_facility_insights_with_telemetry,
)

# Menginisialisasi logger terstruktur untuk event operasi & percobaan
logger = logging.getLogger("review_insights")
logging.basicConfig(level=logging.INFO, format="%(message)s")

# Menginisialisasi aplikasi FastAPI untuk penyusunan draf tiket fasilitas
app = FastAPI(title="Facility Ticket Drafts API")

# Token bucket per pengguna: kapasitas 5 burst, isi ulang 1 token setiap 10 detik
user_limiter = TokenBucketLimiter(capacity=5.0, refill_per_sec=0.1)


@app.post("/api/v1/review-insights")
def create_review_insights(
    payload: FacilityInsightRequest,
    request: Request,
    x_user_id: str | None = Header(default=None),
    x_request_id: str | None = Header(default=None),
) -> JSONResponse:
    """Endpoint POST untuk menyusun draf tiket fasilitas dengan kontrol reliability & telemetry."""
    # Menggunakan satu request_id yang sama di route, service, dan adapter
    request_id = x_request_id or f"req-{uuid.uuid4().hex[:8]}"
    # Menentukan kunci bucket per pengguna (header X-User-Id atau fallback IP klien)
    user_key = x_user_id or (request.client.host if request.client else "anonymous")

    try:
        result = build_facility_insights_with_telemetry(
            payload=payload,
            request_id=request_id,
            user_key=user_key,
            limiter=user_limiter,
            use_stub=True,
        )
        # Mencatat event operasi dan log per percobaan tanpa data sensitif/teks ulasan
        logger.info(
            json.dumps(
                {
                    "operation_event": result["operation_event"],
                    "attempt_logs": result["attempt_logs"],
                },
                ensure_ascii=False,
            )
        )
        return JSONResponse(status_code=result["http_status"], content=result["body"])

    except LocalQuotaExceededError:
        # Menolak request saat jatah token bucket lokal habis sebelum memanggil provider (429)
        logger.info(
            json.dumps(
                {
                    "operation_event": {
                        "request_id": request_id,
                        "operation": "review_insights",
                        "status": "rejected_local_429",
                        "attempts": 0,
                        "retry_count": 0,
                        "input_tokens": None,
                        "output_tokens": None,
                        "estimated_cost_usd": None,
                    }
                },
                ensure_ascii=False,
            )
        )
        return JSONResponse(
            status_code=429,
            content={
                "error": "LOCAL_RATE_LIMIT_EXCEEDED",
                "message": "Batas permintaan lokal tercapai. Tunggu beberapa saat sebelum mencoba lagi.",
                "request_id": request_id,
            },
        ) 