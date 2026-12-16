# Dokumentasi Hands-on 14 — Test, Review, dan Milestone GitHub (`POST /api/v1/review-insights`)

**Endpoint target:** `POST /api/v1/review-insights`  
**Rujukan:** Bootcamp 20 Applied AI Engineering (Meeting 20)  
**Pendekatan pengujian:** Pengujian lokal deterministik menggunakan `pytest`, FastAPI `TestClient`, dan `FakeLLM` pada batas adapter/service tanpa API key dan tanpa panggilan Ollama Cloud.

---

## 1. Kontrak & Acceptance Criteria (Given–When–Then)

Kontrak layanan melanjutkan API dari Hands-on 12–13 pada endpoint `POST /api/v1/review-insights`:
- **Input:** `product_id` (string non-kosong setelah trim) dan `reviews` (`1–20` item `ReviewInput` berisi `review_id` dan `text` non-kosong setelah trim spasi tepi, serta `review_id` unik setelah normalisasi).
- **Output (`200`):** `product_id`, `themes` (maksimal 3 tema, masing-masing memiliki `name` dan `supporting_review_ids` minimal 1 ID yang berasal dari input dan tidak berulang dalam satu tema), serta `summary_status: "completed"`.
- **Pemetaan Error:**
  - `422`: Request melanggar kontrak input (ditolak sebelum provider dipanggil).
  - `429`: Batas *rate limit* lokal terlampaui (`RateLimitExceededError`, dipertahankan dari Hands-on 13).
  - `502`: Respons upstream rusak, melanggar skema, atau mengutip `supporting_review_ids` tidak sah/berulang.
  - `503`: Provider tidak tersedia / *fallback* gagal (`ProviderFallbackError`, dipertahankan dari Hands-on 13).

| AC ID | Fokus Kebutuhan | Acceptance Criteria (Given–When–Then) | Test Case Terhubung |
|---|---|---|---|
| **AC-01** | Hasil valid (HTTP 200) | **Given** request valid berisi 1–20 ulasan dengan `review_id` unik setelah normalisasi spasi dan `text` non-kosong,<br>**When** `POST /api/v1/review-insights` dipanggil dan `FakeLLM` mengembalikan tema valid dengan `supporting_review_ids` dari input,<br>**Then** sistem mengembalikan HTTP `200`, `product_id` sesuai request, `summary_status` bernilai `"completed"`, dan seluruh ID bukti sah serta tidak berulang dalam satu tema. | `TC-01`, `TC-07` (kasus 20 ulasan) |
| **AC-02** | Penolakan ID bukti tidak sah / berulang (HTTP 502 & unit guard) | **Given** ulasan input memiliki daftar `review_id` sah (misalnya `R01`, `R02`, `R03`),<br>**When** validator bukti menerima ID asing (`R99`), ID berulang dalam satu tema (`["R01", "R01"]` atau `["R01", " R01 "]`), maupun elemen non-string/unhashable,<br>**Then** `validate_evidence_ids` menolak (`ValueError`) dan endpoint mengembalikan HTTP `502` dengan pesan aman tanpa mengembalikan sukses palsu. | `test_unit_evidence_validation_rules`, `TC-05`, `test_upstream_unhashable_evidence_and_too_many_themes_return_502` |
| **AC-03** | Penolakan request invalid sebelum provider dipanggil (HTTP 422) | **Given** request melanggar aturan input (`reviews: []`, `text` atau `review_id` hanya spasi, `review_id` duplikat setelah trim seperti `"R01"` dan `" R01 "`, atau jumlah ulasan > 20),<br>**When** `POST /api/v1/review-insights` dipanggil,<br>**Then** sistem menolak request dengan HTTP `422` beserta detail terstruktur sebelum `FakeLLM`/provider dipanggil (`calls == 0`). | `TC-02`, `TC-03`, `TC-04`, `TC-07` (kasus 21 ulasan) |
| **AC-04** | Penolakan output upstream rusak / melanggar skema (HTTP 502) | **Given** request input valid,<br>**When** `FakeLLM` mengembalikan JSON tidak valid, payload bukan skema tema yang diharapkan, tema > 3, atau elemen bukti rusak,<br>**Then** sistem mengembalikan HTTP `502` dengan body error aman tanpa membocorkan kredensial atau traceback. | `TC-06`, `test_upstream_unhashable_evidence_and_too_many_themes_return_502` |

---

## 2. Test Matrix

| Test ID / Nama Tes | Skenario | Ekspektasi | Prioritas | Cakupan |
|---|---|---|---|---|
| `test_unit_evidence_validation_rules` | Unit test `validate_evidence_ids` (sah, ID asing, duplikat, non-string, unhashable, spasi kosong) | Sah lolos; lainnya `ValueError` | Tinggi | Unit *evidence guard* |
| `TC-01` (`test_tc01_single_valid_review`) | 1 ulasan valid dengan respons `FakeLLM` sesuai | HTTP `200`, `product_id` cocok, `summary_status == "completed"`, `calls == 1` | Tinggi | Happy path |
| `TC-02` (`test_tc02_empty_reviews_returns_422_without_calling_fake`) | `reviews: []` | HTTP `422`, detail menunjuk `reviews`, `calls == 0` | Tinggi | Input invalid 422 |
| `TC-03` (`test_tc03_whitespace_only_text_or_review_id_returns_422`) | `text` atau `review_id` hanya spasi | HTTP `422`, `calls == 0` | Tinggi | Input invalid 422 |
| `TC-04` (`test_tc04_duplicate_review_id_after_trim_returns_422`) | Duplikat `review_id` (`"R01"` dan `" R01 "`) | HTTP `422`, `calls == 0` | Tinggi | Normalisasi & keunikan ID |
| `TC-05` (`test_tc05_foreign_or_duplicate_evidence_ids_return_502`) | ID bukti asing (`R99`) & ID berulang (`["R01", "R01"]`) | HTTP `502` pada kedua variasi | Tinggi | Evidence guard 502 |
| `TC-06` (`test_tc06_malformed_or_schema_invalid_upstream_returns_502`) | JSON rusak & skema tema tidak valid (`supporting_review_ids: []`) | HTTP `502` tanpa traceback pada kedua variasi | Tinggi | Output upstream rusak 502 |
| `TC-07` (`test_tc07_twenty_valid_vs_twenty_one_reviews`) | 20 ulasan valid vs 21 ulasan | 20 ulasan -> `200`; 21 ulasan -> `422` (`calls` tidak bertambah) | Tinggi | Batas panjang 1–20 |
| `test_upstream_unhashable_evidence_and_too_many_themes_return_502` | Bukti unhashable (`[{"id": "R01"}]`) & 4 tema | HTTP `502` tanpa traceback (mencegah HTTP 500) | Tinggi | Edge case provider 502 |
| `test_rate_limit_and_provider_fallback_error_mappings` | `RateLimitExceededError` & `ProviderFallbackError` | HTTP `429` & HTTP `503` | Sedang | Reliability mapping Hands-on 13 |

---

## 3. Keluaran Aktual `python -m pytest -q`

> **Catatan pengujian:** Seluruh test suite dijalankan secara lokal memakai `FakeLLM` dengan respons tetap (*canned/scripted responses*) tanpa API key dan tanpa koneksi ke Ollama Cloud. Hasil ini membuktikan perilaku kontrak aplikasi (validasi input Pydantic, route FastAPI, service layer, parsing JSON, *evidence guard*, dan pemetaan status HTTP), **bukan** klaim kualitas semantik model produksi secara *live*.

```text
> python -m pytest -q
..........                                                               [100%]
============================== warnings summary ===============================
..\.venv\Lib\site-packages\fastapi\testclient.py:1
  C:\Users\novia\ai\Project_AI\..\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
10 passed, 1 warning in 1.97s
```

---

## 4. Penilaian Isi / Semantik Manual

Kontrak aplikasi dan *evidence guard* memastikan ID bukti benar-benar berasal dari input, tetapi tidak dapat menilai apakah label tema cocok secara makna dengan teks ulasan. Berikut perbandingan manualnya:

1. **Contoh didukung isi ulasan (Valid secara kontrak & semantik):**
   - **Input:** `{"review_id": "R01", "text": "Pengiriman cepat, kurir ramah."}`
   - **Output model:** `{"name": "Pengiriman", "supporting_review_ids": ["R01"]}`
   - **Penilaian:** `R01` terdaftar pada input **dan** teks ulasan memang membahas kecepatan pengiriman dan kurir.

2. **Contoh hanya mencantumkan ID sah tetapi tidak didukung isi (Valid secara kontrak, gagal secara semantik):**
   - **Input:** `{"review_id": "R01", "text": "Pengiriman cepat, kurir ramah."}`
   - **Output model:** `{"name": "Harga", "supporting_review_ids": ["R01"]}`
   - **Penilaian:** Sistem meloloskan respons dengan HTTP `200` karena `R01` memang ada di input dan format JSON valid, padahal teks `R01` sama sekali tidak menyinggung harga. Hal ini membuktikan perlunya evaluasi semantik/kualitas terpisah di luar tes kontrak deterministik.

---

## 5. Review Mandiri, Temuan, dan Perbaikan

### Temuan 1 — Potensi HTTP 500 saat `supporting_review_ids` berisi tipe non-string / *unhashable*
- **Tingkat dampak:** Tinggi (*High* — kebocoran error internal `500` alih-alih `502`).
- **Lokasi:** [app/services/insights.py](file:///c:/Users/novia/ai/Project_AI/app/services/insights.py) (`validate_evidence_ids` dan `parse_and_guard_themes`).
- **Masalah & Bukti:**
  1. `validate_evidence_ids` sebelumnya langsung menjalankan `set(supporting_ids)` tanpa memastikan tiap elemen bertipe `str` non-kosong. Jika model upstream mengembalikan objek/list di dalam array (mis. `[{"id": "R01"}]`), Python melempar `TypeError: unhashable type: 'dict'` yang tidak tertangkap sebagai `InvalidCandidateOutputError`, sehingga endpoint menghasilkan HTTP `500` alih-alih `502`.
  2. `Theme(...)` di `parse_and_guard_themes` sebelumnya berada di luar blok `try ... except`, dan `parse_and_guard_themes` belum memeriksa `isinstance(raw_text, str)`.
  3. Elemen dengan spasi tepi (mis. `["R01", " R01 "]`) belum dinormalisasi di `validate_evidence_ids` sebelum pengecekan duplikat.
- **Perbaikan yang diterapkan:**
  - Memvalidasi setiap elemen pada `supporting_review_ids` adalah `str` non-kosong lalu menormalisasinya dengan `.strip()` sebelum mengecek duplikasi dan keanggotaan `allowed_review_ids`.
  - Menambahkan penjagaan `isinstance(raw_text, str)` dan membungkus konstruksi `Theme(...)` di dalam `try ... except (ValueError, ValidationError)`.
- **Verifikasi ulang:** Ditambahkan assertion pada `test_unit_evidence_validation_rules` dan tes baru `test_upstream_unhashable_evidence_and_too_many_themes_return_502` — seluruh `10 passed`.

### Temuan 2 — Celah cakupan tes pemetaan `429`/`503`, isolasi state tes, dan dependensi tes
- **Tingkat dampak:** Sedang (*Medium* — keandalan regresi & reproduksibilitas lingkungan).
- **Lokasi:** [tests/test_review_insights.py](file:///c:/Users/novia/ai/Project_AI/tests/test_review_insights.py) dan [requirements.txt](file:///c:/Users/novia/ai/Project_AI/requirements.txt).
- **Masalah & Bukti:**
  - Pemetaan error `429` (`RateLimitExceededError`) dan `503` (`ProviderFallbackError`) pada `app/main.py` serta batas maksimal 3 tema belum teruji di test suite.
  - `create_client_with_fake` mengubah `app.state.insights_service` secara global tanpa memulihkannya setelah tes selesai.
  - `pytest` dan `httpx` belum tercatat pada `requirements.txt`.
- **Perbaikan yang diterapkan:**
  - Menambahkan fixture `restore_insights_service` (`autouse=True`) untuk menjaga isolasi `app.state.insights_service`.
  - Menambahkan `test_rate_limit_and_provider_fallback_error_mappings` dan `test_upstream_unhashable_evidence_and_too_many_themes_return_502`.
  - Menambahkan `pytest` dan `httpx` ke `requirements.txt`.
- **Verifikasi ulang:** Menjalankan `python -m pytest -q` dengan hasil `10 passed, 1 warning in 1.97s`.
