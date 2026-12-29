# Product Review Insights API

Layanan **FastAPI** untuk mengekstrak tema ulasan produk beserta ID bukti pendukung, dengan validasi kontrak ketat dan *evidence guard*. Endpoint `POST /api/v1/review-insights` menyediakan analisis satu kali; `POST /api/v1/review-insights/stream` menambahkan preview progresif berformat NDJSON; `POST /api/v1/review-insights/conversation` dan `POST /api/v1/review-insights/conversation/stream` menyediakan percakapan lanjutan berbasis sesi dengan sitasi ulasan dan retry aman.

Proyek ini berlanjut dari **Hands-on 12** (kontrak API dasar), **Hands-on 13** (reliabilitas provider, *retry* selektif, *token bucket*, *telemetry* tersanitasi, dan pemetaan `429`/`503`), **Hands-on 14** (pengujian terstruktur dengan `pytest`, `TestClient`, `FakeLLM`), **Hands-on 15–16** (integrasi React + percakapan konteks), **Hands-on 17** (streaming NDJSON, UX state machine, pengukuran latensi), hingga **Hands-on 18** (chat streaming lanjutan, sitasi ulasan sesi, Stop, dan Retry idempoten).

## Struktur Proyek

* `app/main.py` — Route `POST /api/v1/review-insights`, `POST /api/v1/review-insights/stream`, `POST /api/v1/review-insights/conversation`, dan `POST /api/v1/review-insights/conversation/stream`, termasuk pemetaan error `422`/`404`/`409`/`429`/`502`/`503` dan mode stub demo.
* `app/conversation.py` — State sesi in-memory, `StoredTurnRecord` per `(session_id, turn_id)`, validasi sitasi sesi, klasifikasi konteks semantik, `OllamaConversationResponder`, dan `SimulatedConversationResponder` (stub deterministik berlabel).
* `app/schemas.py` — Kontrak Pydantic untuk analisis ulasan, tema, serta request/response percakapan dan follow-up stream.
* `app/services/insights.py` — `ReviewInsightsService`, protokol `LLMProvider`, parser output upstream, dan *evidence guard* (`validate_evidence_ids`, `parse_and_guard_themes`).
* `app/clients/llm.py` — Adapter HTTP Ollama Cloud dari Hands-on 13 (timeout per percobaan, `overall_budget_s`, *retry* dengan *backoff + jitter* dan `Retry-After`, serta estimasi biaya).
* `tests/test_review_insights.py`, `tests/test_conversation.py`, `tests/test_stream.py`, dan `tests/test_conversation_stream.py` — Test suite lokal untuk kontrak, evidence guard, streaming NDJSON, sitasi, kunci 409, simulasi retry, lifecycle sesi, dan log trace.
* `review-ui/src/api/stream.ts` & `review-ui/tests/stream.test.mjs` — Klien `fetch()` + `ReadableStream` NDJSON (preview & chat streaming) dan unit test parser.
* `review-ui/src/api/conversation.ts` — Klien React untuk memulai sesi percakapan dan pemetaan error sesi.
* `docs/hands-on_14.md` s.d. `docs/hands-on_18.md` — Dokumentasi acceptance criteria, kontrak, pengukuran latensi, dan bukti verifikasi tiap pertemuan.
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

Dokumentasi interaktif tersedia di `http://127.0.0.1:8000/docs` untuk endpoint analisis dan percakapan.

Untuk integrasi frontend React (Hands-on 15–18), jalankan backend pada port `8001` (gunakan `REVIEW_INSIGHTS_DEMO_MODE=1` untuk mode stub deterministik tanpa API key, atau isi `OLLAMA_API_KEY` dan `OLLAMA_MODEL` untuk mode live):

```powershell
$env:REVIEW_INSIGHTS_DEMO_MODE = "1"
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001
```

Contoh payload JSON untuk `POST /api/v1/review-insights`:

```json
{
  "product_id": "P-01",
  "reviews": [
    {"review_id": "R01", "text": "Pengiriman cepat, kurir ramah dan paket tiba sebelum estimasi."},
    {"review_id": "R02", "text": "Kemasan rapi dan aman dengan bubble wrap tebal tanpa penyok."},
    {"review_id": "R03", "text": "Proses pengiriman sempat terlambat satu hari dari jadwal, namun barang aman."}
  ]
}
```

> **Catatan Mode Live vs Stub & Batasan Diketahui:** Mode stub (`REVIEW_INSIGHTS_DEMO_MODE=1`) menghasilkan respons deterministik berlabel tanpa memanggil layanan model eksternal. Sesi percakapan disimpan di memori proses (hilang saat server restart) dan tidak ada API key atau kredensial yang disimpan di dalam repository.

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
* **`hands-on 16`** — Menambahkan `POST /api/v1/review-insights/conversation`, penyimpanan sesi demo process-local dengan TTL 30 menit, pemilihan otomatis antara tema ulasan dan contoh laporan fasilitas Hands-on 11, deteksi pertanyaan di luar konteks, serta UI chatbot bertema gelap. Hasil verifikasi dan batas simulasi dicatat di [docs/hands-on_16.md](docs/hands-on_16.md).
* **`hands-on 17`** — Menambahkan endpoint streaming NDJSON `POST /api/v1/review-insights/stream` (`StreamingResponse`, generator asinkron `asyncio.sleep`), pembacaan `ReadableStream` di React dengan buffering baris lengkap, status `connecting`/`streaming`/`complete`/`error`/`canceled`, tombol **Batalkan** (`AbortController`), live region, pengukuran latensi 5 percobaan per mode (`performance.now()`), serta kontrol feedback **Membantu**/**Kurang membantu**. Bukti pengujian, metrik, dan demo tersedia di [docs/hands-on_17.md](docs/hands-on_17.md).
* **`hands-on 18`** — Menambahkan endpoint follow-up chat streaming `POST /api/v1/review-insights/conversation/stream` (`session_id`, `turn_id`, `message`), validasi sitasi ulasan sesi, penyimpanan giliran final sebelum `done`, kunci konkurensi `409`, retry idempoten (replay hasil tersimpan tanpa memanggil pembalas lagi), serta tombol sitasi sesi, **Stop** (`AbortController`), dan **Retry** di React. Bukti pengujian dan simulasi tersedia di [docs/hands-on_18.md](docs/hands-on_18.md).
* **`hands-on 19`** — Merancang paket **Weekly Review Digest** dengan brief diklarifikasi, log asumsi, FR/NFR, user stories, acceptance criteria, fixture dua toko, kontrak API/CSV, trust boundary, technical backlog, dan decision log review AI tanpa implementasi kode baru. Paket desain tersedia di [docs/hands-on_19.md](docs/hands-on_19.md).
