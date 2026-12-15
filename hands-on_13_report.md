# Laporan Hands-on 13 — Reliability dan Kontrol Biaya untuk Review Insights

## 1. Integrasi dengan Hands-on 12 & Kontrak Blueprint
Implementasi melanjutkan endpoint **`POST /api/v1/review-insights`** dari Hands-on 12 dengan mempertahankan skema `FacilityInsightRequest` (`facility_scope_id` dan `reports` berisi `report_id` & `text`) serta `FacilityInsightResponse` (`items` dengan `location`, `category`, `summary`, `supporting_report_ids`, `clarification_prompt`, dan `summary_status` `"ok"` / `"needs_review"`). Validasi bukti memastikan setiap `supporting_report_ids` merujuk pada `report_id` yang benar-benar dikirim pada `reports` input.

## 2. Hasil Simulasi Lokal & Pengujian Endpoint
Simulasi lokal dijalankan melalui `simulate_scenarios.py` menggunakan stub/mock pada fungsi provider dan `sleep_fn` sehingga seluruh skenario dapat diulang secara deterministik.

| Skenario Simulasi | Jumlah Panggilan Provider | Jeda Terencana (`s`) | Status HTTP Lokal | Ada Tema/Item? | Ringkasan Hasil |
|---|---|---|---|---|---|
| `429` dengan `Retry-After: 3`, lalu `200` valid | 2 | `[3.0]` | `200` | Ya (tervalidasi) | Menghormati jeda `3.0s` (dalam budget), lalu lolos validasi ID bukti |
| `503` tiga kali | 3 | `[~1.0–1.25, ~2.0–2.25]` | `503` | Tidak (fallback tanpa tema buatan) | Berhenti di percobaan ke-3; mengembalikan `503`, `request_id`, dan `raw_reports` |
| `401` | 1 | `[]` | `502` | Tidak | Berhenti langsung tanpa retry; mengembalikan `502` dengan pesan aman |
| `200` dengan kandidat mengutip ID asing (`rep_999`) | 1 | `[]` | `502` | Tidak | Ditolak validator di service layer karena `rep_999` tidak ada pada input |
| Request lokal invalid | 0 | `[]` | `422` | Tidak | Ditolak validasi skema sebelum menyentuh service/provider |
| Jatah lokal habis (request ke-6 pada token bucket) | 0 | `[]` | `429` | Tidak | Ditolak di pintu masuk oleh `TokenBucketLimiter` tanpa memanggil provider |
| `Retry-After: 30s` > sisa budget (`5s`) | 1 | `[]` | `503` | Tidak | Dihentikan sebelum `sleep` atau percobaan ke-2 karena melebihi budget |

*Catatan pengujian di `/docs` (`127.0.0.1:8000/docs`):* Saat menjalankan mode stub blueprint yang mengembalikan `rep_101`, `rep_102`, dan `rep_103`, pengiriman request dengan `reports` lengkap (`rep_101`, `rep_102`, `rep_103`) mengembalikan **`200`**, sedangkan pengiriman `reports` yang kehilangan salah satu ID tersebut mengembalikan **`502`** (`failed_502_invalid_output`) dengan `attempts: 1` dan `retry_count: 0`.

## 3. Cuplikan Telemetry Tersanitasi
Pada telemetry, `status` di level event operasi menunjukkan hasil akhir operasi/endpoint, sedangkan `provider_status` pada log per percobaan menunjukkan status dari provider (jika tersedia). Nilai `latency_ms` pada simulasi memakai `time.monotonic()` dengan `sleep_fn` stub sehingga jeda waktu tidak memakan waktu tunggu nyata. Tidak ada API key, header autentikasi, prompt lengkap, maupun teks laporan mentah yang dicatat.

### Skenario `429 -> 200`
```json
{
  "operation_event": {
    "request_id": "req-sim-429-200",
    "operation": "review_insights",
    "model_id": "stub-blueprint-model",
    "status": "success",
    "latency_ms": 0.45,
    "attempts": 2,
    "retry_count": 1,
    "input_tokens": 1500,
    "output_tokens": 500,
    "partial_usage": false,
    "estimated_cost_usd": 0.00175
  },
  "attempt_logs": [
    {
      "request_id": "req-sim-429-200",
      "attempt": 1,
      "provider_status": 429,
      "outcome": "retry_scheduled",
      "planned_wait_s": 3.0,
      "latency_ms": 0.06,
      "usage_uncertain": false,
      "prompt_eval_count": null,
      "eval_count": null
    },
    {
      "request_id": "req-sim-429-200",
      "attempt": 2,
      "provider_status": 200,
      "outcome": "success",
      "planned_wait_s": 0.0,
      "latency_ms": 0.09,
      "usage_uncertain": false,
      "prompt_eval_count": 1500,
      "eval_count": 500
    }
  ]
}

### Skenario 503 Tiga Kali
{
  "operation_event": {
    "request_id": "req-sim-503-x3",
    "operation": "review_insights",
    "model_id": "stub-blueprint-model",
    "status": "failed_503",
    "latency_ms": 0.32,
    "attempts": 3,
    "retry_count": 2,
    "input_tokens": null,
    "output_tokens": null,
    "partial_usage": false,
    "estimated_cost_usd": null
  }
}

### Skenario 401
{
  "operation_event": {
    "request_id": "req-sim-401",
    "operation": "review_insights",
    "model_id": "stub-blueprint-model",
    "status": "failed_502",
    "latency_ms": 0.15,
    "attempts": 1,
    "retry_count": 0,
    "input_tokens": null,
    "output_tokens": null,
    "partial_usage": false,
    "estimated_cost_usd": null
  }
}
