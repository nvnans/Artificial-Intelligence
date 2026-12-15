# Facility Ticket Drafts API — Hands-on 13

Layanan FastAPI pada endpoint **`POST /api/v1/review-insights`** untuk menyusun draf tiket fasilitas (`location`, `category`, `summary`, `supporting_report_ids`, `clarification_prompt`, dan `summary_status`) dari laporan bebas petugas/klien, dilanjutkan dengan kebijakan timeout, retry selektif, *fair usage* (token bucket), fallback jujur, *telemetry* tersanitasi, dan estimasi biaya pada **Hands-on 13**.

## Struktur Proyek
- `app/main.py` — Route `POST /api/v1/review-insights`, penetapan satu `request_id`, *token bucket limiter* per pengguna, dan pencatatan *telemetry* terstruktur.
- `app/schemas.py` — Kontrak input (`facility_scope_id`, `reports` dengan `report_id` unik & teks non-kosong), respons sukses (`200`), dan respons fallback (`502`/`503`).
- `app/services/insights.py` — Validasi keanggotaan `supporting_report_ids` terhadap `reports` input, penandaan lokasi ambigu (`needs_review`), pemetaan status error, dan penyusunan event operasi.
- `app/clients/llm.py` — Adapter Ollama Cloud dengan batas timeout per percobaan (`connect=3s`, `read=20s`), `overall_budget_s`, retry maksimal 3 percobaan dengan backoff + jitter & penghormatan `Retry-After`, ekstraksi token (`prompt_eval_count`, `eval_count`), dan penghitung estimasi biaya.
- `simulate_scenarios.py` — Skrip simulasi lokal deterministik untuk menguji ulang seluruh skenario kegagalan, retry, budget, dan rate limit.
- `reliability_policy.md` — Kebijakan reliability dan kontrol biaya satu halaman.
- `hands-on_13_report.md` — Laporan hasil simulasi lokal, cuplikan telemetry tersanitasi, dan perhitungan biaya.

## Persiapan Environment
Dari folder proyek (`hands-on-13`), pastikan dependensi terpasang pada Python / virtual environment yang digunakan:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

### Simulasi Lab Hands-on 13
.\.venv\Scripts\python.exe simulate_scenarios.py

### Menjalankan Server FastAPI & Menguji di /docs
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

