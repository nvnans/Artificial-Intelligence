from dataclasses import dataclass, field
import json
import os
import random
import time
from typing import Any, Callable
import requests


class LLMClientError(Exception):
    """Exception terkontrol untuk kegagalan konfigurasi atau panggilan ke Ollama Cloud."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        transient: bool = False,
        retry_after_s: float | None = None,
        usage_uncertain: bool = False,
        prompt_eval_count: int | None = None,
        eval_count: int | None = None,
        attempt_logs: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        # Status HTTP upstream jika tersedia (misalnya 401, 429, 503)
        self.status_code = status_code
        # Menandai apakah error layak di-retry secara terbatas
        self.transient = transient
        # Nilai Retry-After dalam detik jika dikirim provider
        self.retry_after_s = retry_after_s
        # Menandai ketidakpastian pemakaian token (misalnya setelah timeout)
        self.usage_uncertain = usage_uncertain
        # Metadata token input & output Ollama Cloud jika tersedia
        self.prompt_eval_count = prompt_eval_count
        self.eval_count = eval_count
        # Riwayat log per percobaan yang sudah terjadi sebelum error
        self.attempt_logs = attempt_logs or []


@dataclass
class ProviderCallOutcome:
    """Hasil akhir panggilan adapter setelah kontrol timeout, budget, dan retry."""

    content: str
    attempts: int
    retry_count: int
    prompt_eval_count: int | None
    eval_count: int | None
    partial_usage: bool = False
    attempt_logs: list[dict[str, Any]] = field(default_factory=list)


def estimate_cost_usd(
    input_tokens: int | None,
    output_tokens: int | None,
    *,
    input_rate_per_1m: float = 0.50,
    output_rate_per_1m: float = 2.00,
) -> float | None:
    """Menghitung estimasi biaya (USD) dengan tarif fiktif latihan; None jika token tidak diketahui."""
    if input_tokens is None or output_tokens is None:
        return None
    # Rumus: (jumlah_token / 1.000.000) * tarif per 1 juta token
    input_cost = (input_tokens / 1_000_000) * input_rate_per_1m
    output_cost = (output_tokens / 1_000_000) * output_rate_per_1m
    return round(input_cost + output_cost, 8)


def call_model_stub_blueprint() -> str:
    """Stub draf tiket berdasarkan kasus blueprint (Ruang Rapat Melati: rep_102, rep_103 & rep_101)."""
    return json.dumps(
        {
            "items": [
                {
                    "location": "Ruang Rapat Melati",
                    "category": "Kebocoran air / Ruang bocor",
                    "summary": "Laporan menyebutkan kebocoran air di plafon Ruang Rapat Melati hingga menetes ke meja.",
                    "supporting_report_ids": ["rep_102", "rep_103"],
                    "clarification_prompt": None,
                },
                {
                    "location": "Ruang Rapat Melati",
                    "category": "Lampu mati / Kelistrikan",
                    "summary": "Laporan menyebutkan lampu di Ruang Rapat Melati mati sejak pagi.",
                    "supporting_report_ids": ["rep_101"],
                    "clarification_prompt": None,
                },
            ]
        },
        ensure_ascii=False,
    )


def call_model_raw(
    messages: list[dict[str, str]],
    *,
    timeout: tuple[float, float] = (3.0, 20.0),
) -> dict[str, Any]:
    """Mengirim satu panggilan HTTP ke Ollama Cloud dan mengembalikan konten + metadata token."""
    # Membaca kredensial dan nama model dari environment variable (tidak di-hardcode)
    api_key = os.environ.get("OLLAMA_API_KEY")
    model = os.environ.get("OLLAMA_MODEL")
    if not api_key or not model:
        raise LLMClientError(
            "Konfigurasi OLLAMA_API_KEY atau OLLAMA_MODEL belum tersedia.",
            status_code=401,
            transient=False,
        )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
    }

    try:
        # Batas timeout (3s connect, 20s read) berlaku per percobaan HTTP
        response = requests.post(
            "https://ollama.com/api/chat",
            headers=headers,
            json=payload,
            timeout=timeout,
        )
    except requests.Timeout as exc:
        # Timeout berarti hasil tidak pasti (provider mungkin sempat memproses)
        raise LLMClientError(
            "Timeout saat menunggu respons layanan model upstream.",
            status_code=None,
            transient=True,
            usage_uncertain=True,
        ) from exc
    except requests.RequestException as exc:
        # Gangguan koneksi sementara layak dicoba ulang dalam batas attempt & budget
        raise LLMClientError(
            "Layanan model upstream gagal dihubungi.",
            status_code=None,
            transient=True,
            usage_uncertain=True,
        ) from exc

    # Parsing header Retry-After dalam detik bila tersedia
    retry_after_raw = response.headers.get("Retry-After")
    retry_after_s: float | None = None
    if retry_after_raw is not None:
        try:
            retry_after_s = max(0.0, float(retry_after_raw))
        except ValueError:
            retry_after_s = None

    if response.status_code == 200:
        data = response.json()
        content = data.get("message", {}).get("content")
        if not content:
            raise LLMClientError(
                "Respons model tidak berisi konten teks asisten.",
                status_code=200,
                transient=False,
            )
        # Ambil angka token Ollama Cloud bila ada; None jika tidak dilaporkan
        prompt_tokens = data.get("prompt_eval_count") if isinstance(data.get("prompt_eval_count"), int) else None
        eval_tokens = data.get("eval_count") if isinstance(data.get("eval_count"), int) else None
        return {
            "content": content,
            "prompt_eval_count": prompt_tokens,
            "eval_count": eval_tokens,
        }

    if response.status_code == 429:
        # 429 dari provider bersifat transient; hormati Retry-After jika tersedia
        raise LLMClientError(
            "Rate limit dari provider (429).",
            status_code=429,
            transient=True,
            retry_after_s=retry_after_s,
            usage_uncertain=False,
        )

    if response.status_code in (500, 502, 503, 504):
        # Error 5xx sementara dapat di-retry maksimal hingga batas attempt & budget
        raise LLMClientError(
            f"Layanan model upstream tidak tersedia ({response.status_code}).",
            status_code=response.status_code,
            transient=True,
            retry_after_s=retry_after_s,
            usage_uncertain=True,
        )

    if response.status_code in (401, 403):
        # Kredensial/izin tidak valid: hentikan langsung tanpa retry
        raise LLMClientError(
            f"Autentikasi/izin ke provider gagal ({response.status_code}).",
            status_code=response.status_code,
            transient=False,
            usage_uncertain=False,
        )

    # Status 4xx lain (misalnya 400): jangan di-retry otomatis
    raise LLMClientError(
        f"Permintaan ke provider ditolak ({response.status_code}).",
        status_code=response.status_code,
        transient=False,
        usage_uncertain=False,
    )


def call_model_with_retry(
    messages: list[dict[str, str]],
    *,
    request_id: str,
    max_attempts: int = 3,
    timeout: tuple[float, float] = (3.0, 20.0),
    overall_budget_s: float = 25.0,
    provider_fn: Callable[[list[dict[str, str]]], dict[str, Any]] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    jitter_fn: Callable[[], float] = lambda: random.uniform(0.0, 0.25),
) -> ProviderCallOutcome:
    """Menjalankan panggilan provider dengan retry selektif, backoff+jitter, Retry-After, dan budget."""
    start_ts = time.monotonic()
    attempt_logs: list[dict[str, Any]] = []

    def _invoke(msgs: list[dict[str, str]], _to: tuple[float, float]) -> dict[str, Any]:
        if provider_fn is not None:
            return provider_fn(msgs)
        return call_model_raw(msgs, timeout=_to)

    for attempt in range(1, max_attempts + 1):
        # Cek sisa anggaran waktu sebelum memulai percobaan
        remaining_before = overall_budget_s - (time.monotonic() - start_ts)
        if remaining_before <= 0:
            raise LLMClientError(
                "Anggaran waktu operasi habis sebelum percobaan berikutnya.",
                status_code=503,
                transient=False,
                usage_uncertain=True,
                attempt_logs=attempt_logs,
            )

        attempt_start = time.monotonic()
        try:
            res = _invoke(messages, timeout)
            attempt_latency_ms = round((time.monotonic() - attempt_start) * 1000, 2)
            p_tok = res.get("prompt_eval_count")
            e_tok = res.get("eval_count")

            attempt_logs.append(
                {
                    "request_id": request_id,
                    "attempt": attempt,
                    "provider_status": 200,
                    "outcome": "success",
                    "planned_wait_s": 0.0,
                    "latency_ms": attempt_latency_ms,
                    "usage_uncertain": False,
                    "prompt_eval_count": p_tok,
                    "eval_count": e_tok,
                }
            )

            # Tandai partial_usage=True jika hanya percobaan ke-2/ke-3 yang melampirkan angka token
            partial_usage = attempt > 1 and (p_tok is not None or e_tok is not None)

            return ProviderCallOutcome(
                content=res["content"],
                attempts=attempt,
                retry_count=attempt - 1,
                prompt_eval_count=p_tok,
                eval_count=e_tok,
                partial_usage=partial_usage,
                attempt_logs=attempt_logs,
            )

        except LLMClientError as err:
            attempt_latency_ms = round((time.monotonic() - attempt_start) * 1000, 2)

            # Berhenti segera jika error tidak bersifat transient (misalnya 401/403/400)
            if not err.transient:
                attempt_logs.append(
                    {
                        "request_id": request_id,
                        "attempt": attempt,
                        "provider_status": err.status_code,
                        "outcome": "stopped_non_retryable",
                        "planned_wait_s": 0.0,
                        "latency_ms": attempt_latency_ms,
                        "usage_uncertain": err.usage_uncertain,
                        "prompt_eval_count": err.prompt_eval_count,
                        "eval_count": err.eval_count,
                    }
                )
                err.attempt_logs = attempt_logs
                raise

            # Berhenti jika batas maksimum percobaan (default 3) sudah tercapai
            if attempt >= max_attempts:
                attempt_logs.append(
                    {
                        "request_id": request_id,
                        "attempt": attempt,
                        "provider_status": err.status_code,
                        "outcome": "exhausted",
                        "planned_wait_s": 0.0,
                        "latency_ms": attempt_latency_ms,
                        "usage_uncertain": err.usage_uncertain,
                        "prompt_eval_count": err.prompt_eval_count,
                        "eval_count": err.eval_count,
                    }
                )
                err.attempt_logs = attempt_logs
                raise

            # Tentukan jeda: gunakan Retry-After jika tersedia; jika tidak, backoff ~1s lalu ~2s + jitter kecil
            if err.retry_after_s is not None:
                planned_wait = float(err.retry_after_s)
            else:
                backoff = min(float(2 ** (attempt - 1)), 4.0)
                planned_wait = round(backoff + jitter_fn(), 4)

            remaining_after = overall_budget_s - (time.monotonic() - start_ts)

            # Hentikan sebelum sleep atau percobaan berikutnya jika jeda melebihi sisa budget
            if planned_wait > remaining_after:
                attempt_logs.append(
                    {
                        "request_id": request_id,
                        "attempt": attempt,
                        "provider_status": err.status_code,
                        "outcome": "stopped_budget_exceeded",
                        "planned_wait_s": planned_wait,
                        "latency_ms": attempt_latency_ms,
                        "usage_uncertain": err.usage_uncertain,
                        "prompt_eval_count": err.prompt_eval_count,
                        "eval_count": err.eval_count,
                    }
                )
                raise LLMClientError(
                    "Jeda retry melebihi sisa anggaran waktu; percobaan berikutnya dibatalkan.",
                    status_code=err.status_code or 503,
                    transient=False,
                    retry_after_s=planned_wait,
                    usage_uncertain=err.usage_uncertain,
                    attempt_logs=attempt_logs,
                )

            attempt_logs.append(
                {
                    "request_id": request_id,
                    "attempt": attempt,
                    "provider_status": err.status_code,
                    "outcome": "retry_scheduled",
                    "planned_wait_s": planned_wait,
                    "latency_ms": attempt_latency_ms,
                    "usage_uncertain": err.usage_uncertain,
                    "prompt_eval_count": err.prompt_eval_count,
                    "eval_count": err.eval_count,
                }
            )
            sleep_fn(planned_wait)

    raise LLMClientError("Gagal memanggil layanan model.", status_code=503, attempt_logs=attempt_logs) 