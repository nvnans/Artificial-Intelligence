import json
import os
import random
import time
from typing import Any, Callable
from app.clients.llm import (
    LLMClientError,
    ProviderCallOutcome,
    call_model_stub_blueprint,
    call_model_with_retry,
    estimate_cost_usd,
)
from app.schemas import (
    DraftTicketItem,
    FacilityInsightRequest,
    FacilityInsightResponse,
)


class InvalidModelOutputError(Exception):
    """Exception saat output kandidat tidak valid atau merujuk ke report_id yang tidak dikirim."""


class LocalQuotaExceededError(Exception):
    """Exception saat token bucket lokal per pengguna kehabisan jatah."""


class TokenBucketLimiter:
    """Rate limiter token bucket per kunci pengguna (default: kapasitas 5, refill 1 token / 10 detik)."""

    def __init__(self, capacity: float = 5.0, refill_per_sec: float = 0.1) -> None:
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self._state: dict[str, tuple[float, float]] = {}

    def allow_request(self, user_key: str, now_ts: float, cost: float = 1.0) -> bool:
        """Memeriksa dan mengonsumsi token; mengembalikan False jika jatah lokal habis."""
        tokens, last_ts = self._state.get(user_key, (self.capacity, now_ts))
        elapsed = max(0.0, now_ts - last_ts)
        refilled = min(self.capacity, tokens + elapsed * self.refill_per_sec)

        if refilled < cost:
            self._state[user_key] = (refilled, now_ts)
            return False

        self._state[user_key] = (refilled - cost, now_ts)
        return True


def _build_messages(payload: FacilityInsightRequest) -> list[dict[str, str]]:
    """Menyusun prompt instruksi dan daftar laporan tanpa mengekspos data sensitif di log."""
    reports_text = "\n".join(
        f"- report_id={rep.report_id} | text={rep.text}" for rep in payload.reports
    )
    return [
        {
            "role": "system",
            "content": (
                "Kelompokkan laporan fasilitas menjadi maksimal 3 item draf tiket JSON. "
                "Gunakan hanya report_id yang tersedia pada daftar input."
            ),
        },
        {
            "role": "user",
            "content": f"facility_scope_id={payload.facility_scope_id}\n{reports_text}",
        },
    ]


def _parse_and_validate_items(raw_text: str, valid_report_ids: set[str]) -> tuple[list[DraftTicketItem], str]:
    """Mengurai JSON kandidat, memvalidasi ID bukti, dan menentukan summary_status."""
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise InvalidModelOutputError("Format JSON kandidat tidak dapat diurai.") from exc

    raw_items = parsed.get("items") if isinstance(parsed, dict) else None
    if not isinstance(raw_items, list):
        raise InvalidModelOutputError("Field 'items' pada kandidat harus berupa list.")

    if len(raw_items) > 3:
        raise InvalidModelOutputError("Jumlah draf tiket melebihi batas maksimal (3 item).")

    validated_items: list[DraftTicketItem] = []
    has_ambiguous_location = False

    for raw_item in raw_items:
        item = DraftTicketItem.model_validate(raw_item)

        for rep_id in item.supporting_report_ids:
            if rep_id not in valid_report_ids:
                raise InvalidModelOutputError(f"ID laporan tidak dikenali dalam request: {rep_id}")

        if item.location is None or not item.location.strip():
            item.location = None
            has_ambiguous_location = True
            if not item.clarification_prompt:
                item.clarification_prompt = (
                    "Mohon konfirmasi lokasi kerusakan secara spesifik sebelum tiket diteruskan."
                )

        validated_items.append(item)

    status = "needs_review" if has_ambiguous_location else "ok"
    return validated_items, status


def build_facility_insights_with_telemetry(
    payload: FacilityInsightRequest,
    *,
    request_id: str,
    user_key: str = "default-user",
    limiter: TokenBucketLimiter | None = None,
    use_stub: bool = True,
    provider_fn: Callable[[list[dict[str, str]]], dict[str, Any]] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    jitter_fn: Callable[[], float] = lambda: random.uniform(0.0, 0.25),
    now_fn: Callable[[], float] = time.time,
    overall_budget_s: float = 25.0,
) -> dict[str, Any]:
    """Menjalankan alur lengkap Hands-on 12 + Hands-on 13 dan mengembalikan respons + event telemetry."""
    op_start = time.monotonic()
    model_id = os.environ.get("OLLAMA_MODEL", "stub-blueprint-model")

    if limiter is not None and not limiter.allow_request(user_key=user_key, now_ts=now_fn()):
        raise LocalQuotaExceededError("Jatah permintaan lokal per pengguna telah habis.")

    valid_report_ids: set[str] = {report.report_id for report in payload.reports}
    messages = _build_messages(payload)

    outcome: ProviderCallOutcome | None = None
    try:
        if use_stub and provider_fn is None:
            stub_text = call_model_stub_blueprint()
            latency_ms = round((time.monotonic() - op_start) * 1000, 2)
            outcome = ProviderCallOutcome(
                content=stub_text,
                attempts=1,
                retry_count=0,
                prompt_eval_count=None,
                eval_count=None,
                partial_usage=False,
                attempt_logs=[
                    {
                        "request_id": request_id,
                        "attempt": 1,
                        "provider_status": 200,
                        "outcome": "stub_success",
                        "planned_wait_s": 0.0,
                        "latency_ms": latency_ms,
                        "usage_uncertain": False,
                        "prompt_eval_count": None,
                        "eval_count": None,
                    }
                ],
            )
        else:
            outcome = call_model_with_retry(
                messages,
                request_id=request_id,
                max_attempts=3,
                timeout=(3.0, 20.0),
                overall_budget_s=overall_budget_s,
                provider_fn=provider_fn,
                sleep_fn=sleep_fn,
                jitter_fn=jitter_fn,
            )

        items, summary_status = _parse_and_validate_items(outcome.content, valid_report_ids)
        latency_ms = round((time.monotonic() - op_start) * 1000, 2)
        est_cost = estimate_cost_usd(outcome.prompt_eval_count, outcome.eval_count)

        operation_event = {
            "request_id": request_id,
            "operation": "review_insights",
            "model_id": model_id,
            "status": "success",
            "latency_ms": latency_ms,
            "attempts": outcome.attempts,
            "retry_count": outcome.retry_count,
            "input_tokens": outcome.prompt_eval_count,
            "output_tokens": outcome.eval_count,
            "partial_usage": outcome.partial_usage,
            "estimated_cost_usd": est_cost,
        }

        response_model = FacilityInsightResponse(
            facility_scope_id=payload.facility_scope_id,
            items=items,
            summary_status=summary_status,
            request_id=request_id,
        )

        return {
            "http_status": 200,
            "body": response_model.model_dump(),
            "operation_event": operation_event,
            "attempt_logs": outcome.attempt_logs,
        }

    except InvalidModelOutputError as exc:
        latency_ms = round((time.monotonic() - op_start) * 1000, 2)
        attempts = outcome.attempts if outcome else 1
        retry_count = outcome.retry_count if outcome else 0
        in_tok = outcome.prompt_eval_count if outcome else None
        out_tok = outcome.eval_count if outcome else None

        operation_event = {
            "request_id": request_id,
            "operation": "review_insights",
            "model_id": model_id,
            "status": "failed_502_invalid_output",
            "latency_ms": latency_ms,
            "attempts": attempts,
            "retry_count": retry_count,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "partial_usage": outcome.partial_usage if outcome else False,
            "estimated_cost_usd": estimate_cost_usd(in_tok, out_tok),
        }

        return {
            "http_status": 502,
            "body": {
                "error": "INVALID_MODEL_OUTPUT",
                "message": f"{exc} Ulasan asli tetap tersedia untuk dibaca langsung.",
                "request_id": request_id,
                "raw_reports": [rep.model_dump() for rep in payload.reports],
            },
            "operation_event": operation_event,
            "attempt_logs": outcome.attempt_logs if outcome else [],
        }

    except LLMClientError as exc:
        latency_ms = round((time.monotonic() - op_start) * 1000, 2)
        mapped_status = 502 if exc.status_code in (401, 403) else 503
        attempts = len(exc.attempt_logs) if exc.attempt_logs else 1
        retry_count = sum(1 for log in exc.attempt_logs if log.get("outcome") == "retry_scheduled")

        operation_event = {
            "request_id": request_id,
            "operation": "review_insights",
            "model_id": model_id,
            "status": f"failed_{mapped_status}",
            "latency_ms": latency_ms,
            "attempts": attempts,
            "retry_count": retry_count,
            "input_tokens": exc.prompt_eval_count,
            "output_tokens": exc.eval_count,
            "partial_usage": False,
            "estimated_cost_usd": estimate_cost_usd(exc.prompt_eval_count, exc.eval_count),
        }

        return {
            "http_status": mapped_status,
            "body": {
                "error": "AI_SERVICE_UNAVAILABLE" if mapped_status == 503 else "UPSTREAM_AUTH_ERROR",
                "message": "Analisis belum tersedia. Coba lagi nanti atau baca ulasan asli secara langsung.",
                "request_id": request_id,
                "raw_reports": [rep.model_dump() for rep in payload.reports],
            },
            "operation_event": operation_event,
            "attempt_logs": exc.attempt_logs,
        }


def build_facility_insights(
    payload: FacilityInsightRequest,
    use_stub: bool = True,
) -> FacilityInsightResponse:
    """Wrapper kompatibilitas Hands-on 12 yang mengembalikan FacilityInsightResponse."""
    res = build_facility_insights_with_telemetry(
        payload=payload,
        request_id="req-compat-h12",
        use_stub=use_stub,
    )
    if res["http_status"] != 200:
        raise InvalidModelOutputError(res["body"].get("message", "Gagal menyusun insight."))
    return FacilityInsightResponse.model_validate(res["body"])


# Alias diletakkan paling akhir setelah semua class & fungsi terdefinisi
LocalRateLimitExceeded = LocalQuotaExceededError
generate_facility_insights = build_facility_insights_with_telemetry 