# Product Review Insights API

Layanan **FastAPI** pada endpoint `POST /api/v1/review-insights` untuk mengekstrak tema ulasan produk beserta ID bukti pendukung (`product_id`, `themes[]` dengan `name` dan `supporting_review_ids`, serta `summary_status`) dengan validasi kontrak ketat, *evidence guard*, dan pemetaan status error yang jelas (`200`, `422`, `429`, `502`, `503`).

Proyek ini berlanjut dari **Hands-on 12** (kontrak API dasar), **Hands-on 13** (reliabilitas provider, *retry* selektif, *token bucket*, *telemetry* tersanitasi, dan pemetaan `429`/`503`), hingga **Hands-on 14** (pengujian terstruktur dengan `pytest`, `TestClient`, `FakeLLM`, *acceptance criteria*, dan *code review*).

## Struktur Proyek

* `app/main.py` — Route `POST /api/v1/review-insights` beserta pemetaan error `422`, `429`, `502`, dan `503`.
* `app/schemas.py` — Kontrak Pydantic untuk request (`1–20` ulasan, trim spasi, penolakan string kosong dan `review_id` duplikat) dan response (`Theme`, `InsightResponse`).
* `app/services/insights.py` — `ReviewInsightsService`, protokol `LLMProvider`, parser output upstream, dan *evidence guard* (`validate_evidence_ids`, `parse_and_guard_themes`).
* `app/clients/llm.py` — Adapter HTTP Ollama Cloud dari Hands-on 13 (timeout per percobaan, `overall_budget_s`, *retry* dengan *backoff + jitter* dan `Retry-After`, serta estimasi biaya).
* `tests/test_review_insights.py` — Test suite lokal (`TC-01` s.d. `TC-07`, unit test aturan bukti, dan pemetaan error `429`/`503`/`502`) berbasis `FakeLLM` tanpa API key.
* `docs/hands-on_14.md` — Dokumentasi *Acceptance Criteria* (`AC-01` s.d. `AC-04`), test matrix, keluaran aktual `pytest`, penilaian semantik manual, serta temuan dan perbaikan review mandiri.
* `reliability_policy.md` & `hands-on_13_report.md` — Kebijakan reliabilitas dan laporan simulasi Hands-on 13.
* `requirements.txt` — Dependensi proyek (`fastapi`, `uvicorn`, `pydantic`, `requests`, `pytest`, `httpx`).
* `.gitignore` — Mengabaikan `.env`, `.venv/`, `__pycache__/`, `*.py[cod]`, dan `.pytest_cache/`.

## Persiapan Environment

Dari folder root proyek (`Project_AI`), pastikan *virtual environment* aktif dan dependensi terpasang:

```powershell
# Jika memakai venv di folder induk workspace
..\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Atau jika membuat .venv di dalam Project_AI
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Jangan menyimpan API key, kredensial lokal, atau data pelanggan asli di dalam repository.

## Menjalankan Server FastAPI

```powershell
python -m uvicorn app.main:app --reload --port 8000
```

Dokumentasi interaktif tersedia di `http://127.0.0.1:8000/docs` pada endpoint `POST /api/v1/review-insights`.

Untuk integrasi Hands-on 15, jalankan backend pada port `8001`:

```powershell
python -m uvicorn app.main:app --reload --port 8001
```

Kemudian jalankan frontend React pada terminal terpisah:

```powershell
cd review-ui
npm install
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Buka `http://127.0.0.1:5173`.

## Menjalankan Test Suite Lokal

Suite pengujian menggunakan `FakeLLM` sehingga berjalan deterministik tanpa API key dan tanpa koneksi ke Ollama Cloud:

```powershell
python -m pytest -q
```

Untuk output per test case:

```powershell
python -m pytest -v
```

## Riwayat Proyek

* **`hands-on 13`** — Menambahkan kebijakan reliabilitas pada adapter LLM (`app/clients/llm.py`), batas timeout & budget waktu, *token bucket*, *telemetry* tersanitasi, pemetaan status `429`/`502`/`503`, serta laporan simulasi pada [reliability_policy.md](reliability_policy.md) dan [hands-on_13_report.md](hands-on_13_report.md).
* **`hands-on 14`** — Memperkuat kontrak `POST /api/v1/review-insights` (`1–20` ulasan, normalisasi & keunikan `review_id`, *evidence guard* ketat termasuk penjagaan tipe non-string/unhashable), membangun test suite lokal `pytest` + `TestClient` + `FakeLLM` (`10 passed`), menyusun pemetaan acceptance criteria, penilaian semantik manual, dan temuan review mandiri. Bukti pengujian dan laporan lengkap tersedia di [docs/hands-on_14.md](docs/hands-on_14.md).
* **`hands-on 15`** — Menghubungkan React + TypeScript dengan FastAPI melalui `POST /api/v1/review-insights`, termasuk form `product_id` dan R01-R03, state union `idle/loading/success/error`, validasi lokal, pemetaan HTTP `422/502/503/429`, pemetaan kegagalan koneksi, pencocokan sumber ulasan, CORS spesifik, serta dokumentasi bukti browser/build/test pada [docs/hands-on_15.md](docs/hands-on_15.md).
