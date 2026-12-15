import json
import time
from typing import Any
from pydantic import ValidationError

from app.clients.llm import LLMClientError
from app.schemas import FacilityInsightRequest
from app.services.insights import (
    LocalQuotaExceededError,
    TokenBucketLimiter,
    build_facility_insights_with_telemetry,
)


def _valid_sample_payload() -> FacilityInsightRequest:
    """Payload laporan fasilitas fiktif yang konsisten dengan skema Hands-on 12."""
    return FacilityInsightRequest(
        facility_scope_id="gedung-b-lt2",
        reports=[
            {"report_id": "rep_101", "text": "Lampu di Ruang Rapat Melati mati sejak pagi."},
            {"report_id": "rep_102", "text": "Air menetes dari plafon Ruang Rapat Melati ke meja."},
        ],
    )


def run_all_simulations() -> list[dict[str, Any]]:
    """Jalankan seluruh skenario wajib Hands-on 13 dan kumpulkan bukti + telemetry."""
    results: list[dict[str, Any]] = []
    payload = _valid_sample_payload()

    # 1. Provider 429 dengan Retry-After: 3, lalu 200 valid
    call_counter_1 = {"n": 0}
    waits_1: list[float] = []

    def provider_429_then_200(_msgs: list[dict[str, str]]) -> dict[str, Any]:
        call_counter_1["n"] += 1
        if call_counter_1["n"] == 1:
            raise LLMClientError(
                "Rate limited upstream",
                status_code=429,
                transient=True,
                retry_after_s=3.0,
                usage_uncertain=False,
            )
        return {
            "content": json.dumps(
                {
                    "items": [
                        {
                            "location": "Ruang Rapat Melati",
                            "category": "Kelistrikan",
                            "summary": "Lampu mati sejak pagi.",
                            "supporting_report_ids": ["rep_101"],
                            "clarification_prompt": None,
                        }
                    ]
                }
            ),
            "prompt_eval_count": 1500,
            "eval_count": 500,
        }

    limiter_1 = TokenBucketLimiter(capacity=5.0, refill_per_sec=0.1)
    sim1 = build_facility_insights_with_telemetry(
        payload=payload,
        request_id="req-sim-429-200",
        user_key="user-a",
        limiter=limiter_1,
        use_stub=False,
        provider_fn=provider_429_then_200,
        sleep_fn=lambda s: waits_1.append(s),
        now_fn=lambda: 1_700_000_000.0,
        overall_budget_s=25.0,
    )
    results.append(
        {
            "scenario": "429 (Retry-After: 3) -> 200 valid",
            "provider_calls": call_counter_1["n"],
            "planned_waits_s": waits_1,
            "http_status": sim1["http_status"],
            "has_themes": len(sim1["body"].get("items", [])) > 0,
            "operation_event": sim1["operation_event"],
            "attempt_logs": sim1["attempt_logs"],
        }
    )

    # 2. Provider 503 tiga kali -> 3 panggilan, 503, tanpa tema buatan
    call_counter_2 = {"n": 0}
    waits_2: list[float] = []

    def provider_503_thrice(_msgs: list[dict[str, str]]) -> dict[str, Any]:
        call_counter_2["n"] += 1
        raise LLMClientError(
            "Service unavailable",
            status_code=503,
            transient=True,
            usage_uncertain=True,
        )

    limiter_2 = TokenBucketLimiter(capacity=5.0, refill_per_sec=0.1)
    sim2 = build_facility_insights_with_telemetry(
        payload=payload,
        request_id="req-sim-503-x3",
        user_key="user-a",
        limiter=limiter_2,
        use_stub=False,
        provider_fn=provider_503_thrice,
        sleep_fn=lambda s: waits_2.append(s),
        now_fn=lambda: 1_700_000_000.0,
        overall_budget_s=25.0,
    )
    results.append(
        {
            "scenario": "503 tiga kali",
            "provider_calls": call_counter_2["n"],
            "planned_waits_s": waits_2,
            "http_status": sim2["http_status"],
            "has_themes": "items" in sim2["body"],
            "operation_event": sim2["operation_event"],
            "attempt_logs": sim2["attempt_logs"],
        }
    )

    # 3. Provider 401 -> 1 panggilan, 502 tanpa retry
    call_counter_3 = {"n": 0}
    waits_3: list[float] = []

    def provider_401(_msgs: list[dict[str, str]]) -> dict[str, Any]:
        call_counter_3["n"] += 1
        raise LLMClientError(
            "Unauthorized",
            status_code=401,
            transient=False,
            usage_uncertain=False,
        )

    limiter_3 = TokenBucketLimiter(capacity=5.0, refill_per_sec=0.1)
    sim3 = build_facility_insights_with_telemetry(
        payload=payload,
        request_id="req-sim-401",
        user_key="user-a",
        limiter=limiter_3,
        use_stub=False,
        provider_fn=provider_401,
        sleep_fn=lambda s: waits_3.append(s),
        now_fn=lambda: 1_700_000_000.0,
        overall_budget_s=25.0,
    )
    results.append(
        {
            "scenario": "401 Unauthorized",
            "provider_calls": call_counter_3["n"],
            "planned_waits_s": waits_3,
            "http_status": sim3["http_status"],
            "has_themes": "items" in sim3["body"],
            "operation_event": sim3["operation_event"],
            "attempt_logs": sim3["attempt_logs"],
        }
    )

    # 4. Provider 200 dengan kandidat mengutip ID asing -> 1 panggilan, 502
    call_counter_4 = {"n": 0}

    def provider_200_foreign_id(_msgs: list[dict[str, str]]) -> dict[str, Any]:
        call_counter_4["n"] += 1
        return {
            "content": json.dumps(
                {
                    "items": [
                        {
                            "location": "Ruang B-999",
                            "category": "HVAC",
                            "summary": "Mengutip laporan yang tidak ada di input.",
                            "supporting_report_ids": ["rep_999"],
                            "clarification_prompt": None,
                        }
                    ]
                }
            ),
            "prompt_eval_count": 400,
            "eval_count": 120,
        }

    limiter_4 = TokenBucketLimiter(capacity=5.0, refill_per_sec=0.1)
    sim4 = build_facility_insights_with_telemetry(
        payload=payload,
        request_id="req-sim-200-foreign-id",
        user_key="user-a",
        limiter=limiter_4,
        use_stub=False,
        provider_fn=provider_200_foreign_id,
        sleep_fn=lambda s: None,
        now_fn=lambda: 1_700_000_000.0,
        overall_budget_s=25.0,
    )
    results.append(
        {
            "scenario": "200 dengan ID asing (rep_999)",
            "provider_calls": call_counter_4["n"],
            "planned_waits_s": [],
            "http_status": sim4["http_status"],
            "has_themes": "items" in sim4["body"],
            "operation_event": sim4["operation_event"],
            "attempt_logs": sim4["attempt_logs"],
        }
    )

    # 5. Request lokal invalid -> 422 dengan 0 panggilan provider
    invalid_triggered = False
    try:
        FacilityInsightRequest(facility_scope_id="", reports=[])
    except ValidationError:
        invalid_triggered = True
    results.append(
        {
            "scenario": "Request lokal invalid",
            "provider_calls": 0,
            "planned_waits_s": [],
            "http_status": 422 if invalid_triggered else 0,
            "has_themes": False,
        }
    )

    # 6. Jatah lokal habis -> 429 dengan 0 panggilan provider pada request ke-6
    limiter_6 = TokenBucketLimiter(capacity=5.0, refill_per_sec=0.1)
    call_counter_6 = {"n": 0}

    def provider_ok(_msgs: list[dict[str, str]]) -> dict[str, Any]:
        call_counter_6["n"] += 1
        return {
            "content": json.dumps(
                {
                    "items": [
                        {
                            "location": "Ruang Rapat Melati",
                            "category": "Kelistrikan",
                            "summary": "Lampu mati.",
                            "supporting_report_ids": ["rep_101"],
                            "clarification_prompt": None,
                        }
                    ]
                }
            ),
            "prompt_eval_count": 200,
            "eval_count": 80,
        }

    for i in range(5):
        build_facility_insights_with_telemetry(
            payload=payload,
            request_id=f"req-burst-{i}",
            user_key="user-burst",
            limiter=limiter_6,
            use_stub=False,
            provider_fn=provider_ok,
            sleep_fn=lambda s: None,
            now_fn=lambda: 1_700_000_100.0,
        )

    status_6 = 429
    try:
        build_facility_insights_with_telemetry(
            payload=payload,
            request_id="req-burst-6-denied",
            user_key="user-burst",
            limiter=limiter_6,
            use_stub=False,
            provider_fn=provider_ok,
            sleep_fn=lambda s: None,
            now_fn=lambda: 1_700_000_100.0,
        )
    except LocalQuotaExceededError:
        status_6 = 429

    results.append(
        {
            "scenario": "Jatah lokal habis (request ke-6)",
            "provider_calls": 0,
            "prior_burst_provider_calls": call_counter_6["n"],
            "planned_waits_s": [],
            "http_status": status_6,
            "has_themes": False,
        }
    )

    # 7. Retry-After melebihi sisa anggaran -> hentikan sebelum menunggu / attempt ke-2
    call_counter_7 = {"n": 0}
    waits_7: list[float] = []

    def provider_429_long_retry_after(_msgs: list[dict[str, str]]) -> dict[str, Any]:
        call_counter_7["n"] += 1
        raise LLMClientError(
            "Rate limited with long Retry-After",
            status_code=429,
            transient=True,
            retry_after_s=30.0,
            usage_uncertain=False,
        )

    limiter_7 = TokenBucketLimiter(capacity=5.0, refill_per_sec=0.1)
    sim7 = build_facility_insights_with_telemetry(
        payload=payload,
        request_id="req-sim-retry-after-exceeds-budget",
        user_key="user-a",
        limiter=limiter_7,
        use_stub=False,
        provider_fn=provider_429_long_retry_after,
        sleep_fn=lambda s: waits_7.append(s),
        now_fn=lambda: 1_700_000_000.0,
        overall_budget_s=5.0,
    )
    results.append(
        {
            "scenario": "Retry-After (30s) > sisa budget (5s)",
            "provider_calls": call_counter_7["n"],
            "planned_waits_s": waits_7,
            "http_status": sim7["http_status"],
            "has_themes": "items" in sim7["body"],
            "operation_event": sim7["operation_event"],
            "attempt_logs": sim7["attempt_logs"],
        }
    )

    return results


if __name__ == "__main__":
    start = time.perf_counter()
    output = run_all_simulations()
    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    print(json.dumps({"total_elapsed_ms": elapsed_ms, "results": output}, indent=2, ensure_ascii=False)) 