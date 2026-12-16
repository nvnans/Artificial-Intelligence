# Facility Ticket Drafts API

Layanan **FastAPI** pada endpoint `POST /api/v1/review-insights` untuk menyusun draf tiket dan *insight* fasilitas (`location`, `category`, `summary`, `supporting_report_ids`, `clarification_prompt`, dan `summary_status`) dari laporan bebas petugas/klien. Proyek ini melanjutkan kontrak API dari **Hands-on 12** dengan menambahkan mekanisme *reliability* dan kontrol biaya pada **Hands-on 13** (batas *timeout*, *retry* selektif, *fair usage* / *token bucket*, *fallback* jujur, *telemetry* tersanitasi, dan estimasi biaya).

## Tujuan & Fungsi Utama

* **Penyusunan Draf Tiket & Klarifikasi:** Mengubah laporan bebas per cakupan fasilitas (`facility_scope_id`) menjadi draf terstruktur (`"ok"` atau `"needs_review"` bila lokasi ambigu) untuk diperiksa petugas *helpdesk*.
* **Validasi Bukti Ketat:** Memastikan setiap `supporting_report_ids` merujuk pada `report_id` yang benar-benar ada pada `reports` input (`502` tanpa *retry* dan tanpa mengarang tema palsu bila ditemukan ID asing atau pelanggaran skema).
* **Ketahanan & Batas Waktu:** Menangani *error* sementara (`429` dengan penghormatan `Retry-After`, `503` berulang) dengan *retry* terbatas, menghentikan *retry* lebih awal jika jeda melebihi sisa anggaran waktu (`overall_budget_s`), serta berhenti tanpa *retry* pada *error* non-transient (`401`).
* **Kontrol Pemakaian & Fallback Jujur:** Membatasi *burst* lokal per pengguna menggunakan *token bucket* (`429` dengan `0` panggilan *provider* saat jatah habis), menolak input tidak valid (`422`), dan mengembalikan `request_id` beserta `raw_reports` saat gagal.
* **Telemetry Tersanitasi & Kontrol Biaya:** Mencatat *event* operasi dan log per percobaan (`request_id`, `status`, latensi, jumlah percobaan/*retry*, token, dan `estimated_cost_usd`) tanpa mengekspos API key, *header* autentikasi, *prompt* penuh, maupun teks laporan mentah.

## Struktur Proyek

* `app/main.py` — *Route* `POST /api/v1/review-insights`, penetapan satu `request_id`, *token bucket limiter* per pengguna, dan pencatatan *telemetry* terstruktur.
* `app/schemas.py` — Kontrak input (`facility_scope_id`, `reports` dengan `report_id` unik & teks non-kosong), respons sukses (`200`), dan respons *fallback* (`502`/`503`).
* `app/services/insights.py` — Validasi keanggotaan `supporting_report_ids` terhadap `reports` input, penandaan lokasi ambigu (`needs_review`), pemetaan status *error*, dan penyusunan *event* operasi.
* `app/clients/llm.py` — *Adapter* Ollama Cloud dengan batas *timeout* per percobaan (`connect=3s`, `read=20s`), `overall_budget_s`, *retry* maksimal 3 percobaan dengan *backoff + jitter* & penghormatan `Retry-After`, ekstraksi token (`prompt_eval_count`, `eval_count`), dan penghitung estimasi biaya.
* `simulate_scenarios.py` — Skrip simulasi lokal deterministik untuk menguji ulang seluruh skenario kegagalan, *retry*, *budget*, dan *rate limit*.
* `reliability_policy.md` — Kebijakan *reliability* dan kontrol biaya satu halaman.
* `hands-on_13_report.md` — Laporan hasil simulasi lokal, cuplikan *telemetry* tersanitasi, dan perhitungan biaya.

## Persiapan Environment

Dari folder proyek (`hands-on-13`), pastikan dependensi terpasang pada Python / *virtual environment* yang digunakan:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

*(Opsional)* Untuk panggilan Ollama Cloud langsung (bukan mode *stub*/simulasi):

```powershell
$env:OLLAMA_API_KEY="isi_api_key_anda"
$env:OLLAMA_MODEL="nama_model_ollama_cloud"
```

## Menjalankan Simulasi Lab Hands-on 13

Jalankan skrip simulasi lokal untuk mereproduksi seluruh skenario (`429 -> 200`, `503 x 3`, `401`, `200` dengan ID asing, *request* lokal invalid `422`, *token bucket* habis `429`, dan `Retry-After` melebihi sisa *budget*):

```powershell
.venv\Scripts\python.exe simulate_scenarios.py
```

## Menjalankan Server FastAPI & Menguji di `/docs`

```powershell
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Buka `http://127.0.0.1:8000/docs` pada endpoint `POST /api/v1/review-insights`:

* **Sukses (`200`):** Kirim `facility_scope_id` (misalnya `"LT-02"`) dan `reports` yang memuat `rep_101`, `rep_102`, dan `rep_103` (sesuai kasus *blueprint* Ruang Rapat Melati).
* **ID Asing (`502`):** Kirim `reports` yang menghilangkan salah satu `supporting_report_ids` (misalnya tanpa `rep_103`); validator menolak dengan `502` (`attempts: 1`, `retry_count: 0`) dan mengembalikan `raw_reports` tanpa mengarang tema palsu.
* **Input Invalid (`422`):** Kirim `reports: []` atau duplikat `report_id`; ditolak dengan `422` dan `0` panggilan *provider*.
* **Rate Limit Lokal (`429`):** Kirim *request* berulang dengan *header* `X-User-Id` yang sama (kapasitas 5 token, isi ulang 1 token / 10 detik); klik ke-6 dalam *burst* mengembalikan `429` (`LOCAL_RATE_LIMIT_EXCEEDED`).

## Dokumentasi Terkait

* Lihat `reliability_policy.md` untuk detail kebijakan *timeout*, *retry*, *fallback*, *fair usage*, dan pemetaan status HTTP.
* Lihat `hands-on_13_report.md` untuk hasil simulasi lokal, cuplikan *telemetry* tersanitasi, dan perhitungan dampak *retry* terhadap biaya.
=======
Facility Ticket Drafts API 

Layanan FastAPI pada endpoint POST /api/v1/review-insights untuk menyusun draf tiket dan insight fasilitas (location, category, summary, supporting_report_ids, clarification_prompt, dan summary_status) dari laporan bebas petugas/klien. Proyek ini melanjutkan kontrak API dari Hands-on 12 dengan menambahkan mekanisme reliability dan kontrol biaya pada Hands-on 13 (timeout, retry selektif, fair usage / token bucket, fallback jujur, telemetry tersanitasi, dan estimasi biaya).

Tujuan & Fungsi Utama

Penyusunan Draf Tiket & Klarifikasi: Mengubah laporan bebas per cakupan fasilitas (facility_scope_id) menjadi draf terstruktur ("ok" atau "needs_review" bila lokasi ambigu) untuk diperiksa petugas helpdesk.

Validasi Bukti Ketat: Memastikan setiap supporting_report_ids merujuk pada report_id yang benar-benar ada pada reports input (502 tanpa retry dan tanpa mengarang tema palsu bila ditemukan ID asing atau pelanggaran skema).

Ketahanan & Batas Waktu: Menangani error sementara (429 dengan penghormatan Retry-After, 503 berulang) dengan retry terbatas, menghentikan retry lebih awal jika jeda melebihi sisa anggaran waktu (overall_budget_s), serta berhenti tanpa retry pada error non-transient (401).

Kontrol Pemakaian & Fallback Jujur: Membatasi burst lokal per pengguna menggunakan token bucket (429 dengan 0 panggilan provider saat jatah habis), menolak input tidak valid (422), dan mengembalikan request_id beserta raw_reports saat gagal.

Telemetry Tersanitasi & Kontrol Biaya: Mencatat event operasi dan log per percobaan (request_id, status, latensi, jumlah percobaan/retry, token, dan estimated_cost_usd) tanpa mengekspos API key, header autentikasi, prompt penuh, maupun teks laporan mentah.

Struktur Proyek

app/main.py — Route POST /api/v1/review-insights, penetapan satu request_id, token bucket limiter per pengguna, dan pencatatan telemetry terstruktur.

app/schemas.py — Kontrak input (facility_scope_id, reports dengan report_id unik & teks non-kosong), respons sukses (200), dan respons fallback (502/503).

app/services/insights.py — Validasi keanggotaan supporting_report_ids terhadap reports input, penandaan lokasi ambigu (needs_review), pemetaan status error, dan penyusunan event operasi.

app/clients/llm.py — Adapter Ollama Cloud dengan batas timeout per percobaan (connect=3s, read=20s), overall_budget_s, retry maksimal 3 percobaan dengan backoff + jitter & penghormatan Retry-After, ekstraksi token (prompt_eval_count, eval_count), dan penghitung estimasi biaya.

simulate_scenarios.py — Skrip simulasi lokal deterministik untuk menguji ulang seluruh skenario kegagalan, retry, budget, dan rate limit.

reliability_policy.md — Kebijakan reliability dan kontrol biaya satu halaman.

hands-on_13_report.md — Laporan hasil simulasi lokal, cuplikan telemetry tersanitasi, dan perhitungan biaya.

Persiapan Environment

Dari folder proyek (hands-on-13), pastikan dependensi terpasang pada Python / virtual environment yang digunakan:

.\.venv\Scripts\python.exe -m pip install -r requirements.txt


(Opsional) Untuk panggilan Ollama Cloud langsung (bukan mode stub/simulasi):

$env:OLLAMA_API_KEY="isi_api_key_anda"
$env:OLLAMA_MODEL="nama_model_ollama_cloud"


Menjalankan Simulasi Lab Hands-on 13

Jalankan skrip simulasi lokal untuk mereproduksi seluruh skenario (429 -> 200, 503 x 3, 401, 200 dengan ID asing, request lokal invalid 422, token bucket habis 429, dan Retry-After melebihi sisa budget):

.\.venv\Scripts\python.exe simulate_scenarios.py


Menjalankan Server FastAPI & Menguji di /docs

.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000


Buka http://127.0.0.1:8000/docs pada endpoint POST /api/v1/review-insights:

Sukses (200): Kirim facility_scope_id (misalnya "LT-02") dan reports yang memuat rep_101, rep_102, dan rep_103 (sesuai kasus blueprint Ruang Rapat Melati).

ID Asing (502): Kirim reports yang menghilangkan salah satu supporting_report_ids (misalnya tanpa rep_103); validator menolak dengan 502 (attempts: 1, retry_count: 0) dan mengembalikan raw_reports tanpa mengarang tema palsu.

Input Invalid (422): Kirim reports: [] atau duplikat report_id; ditolak dengan 422 dan 0 panggilan provider.

Rate Limit Lokal (429): Kirim request berulang dengan header X-User-Id yang sama (kapasitas 5 token, isi ulang 1 token / 10 detik); klik ke-6 dalam burst mengembalikan 429 (LOCAL_RATE_LIMIT_EXCEEDED).

Dokumentasi Terkait

Lihat reliability_policy.md untuk detail kebijakan timeout, retry, fallback, fair usage, dan pemetaan status HTTP.

Lihat hands-on_13_report.md untuk hasil simulasi lokal, cuplikan telemetry tersanitasi, dan perhitungan dampak retry terhadap biaya.
