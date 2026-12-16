# Dokumentasi Hands-on 14 — Test, Review, dan Milestone GitHub (`POST /api/v1/review-insights`)

**Endpoint target:** `POST /api/v1/review-insights`  
**Pendekatan pengujian:** Pengujian lokal deterministik menggunakan `pytest`, FastAPI `TestClient`, dan `FakeLLM` pada batas adapter/service tanpa API key dan tanpa panggilan Ollama Cloud.

---

# Facility Ticket Drafts API

Layanan FastAPI pada endpoint `POST /api/v1/review-insights` untuk menyusun draf tiket dan insight fasilitas (`location`, `category`, `summary`, `supporting_report_ids`, `clarification_prompt`, dan `summary_status`) dari laporan bebas petugas/klien. Proyek ini melanjutkan kontrak API dari Hands-on 12 dengan menambahkan mekanisme reliability dan kontrol biaya pada Hands-on 13 (timeout, retry selektif, fair usage / token bucket, fallback jujur, telemetry tersanitasi, dan estimasi biaya).

## Tujuan & Fungsi Utama

* **Penyusunan Draf Tiket & Klarifikasi:** Mengubah laporan bebas per cakupan fasilitas (`facility_scope_id`) menjadi draf terstruktur (`"ok"` atau `"needs_review"` bila lokasi ambigu) untuk diperiksa petugas helpdesk.
* **Validasi Bukti Ketat:** Memastikan setiap `supporting_report_ids` merujuk pada `report_id` yang benar-benar ada pada `reports` input (`502` tanpa retry dan tanpa mengarang tema palsu bila ditemukan ID asing atau pelanggaran skema).
* **Ketahanan & Batas Waktu:** Menangani error sementara (`429` dengan penghormatan `Retry-After`, `503` berulang) dengan retry terbatas, menghentikan retry lebih awal jika jeda melebihi sisa anggaran waktu (`overall_budget_s`), serta berhenti tanpa retry pada error non-transient (`401`).
* **Kontrol Pemakaian & Fallback Jujur:** Membatasi burst lokal per pengguna menggunakan token bucket (`429` dengan 0 panggilan provider saat jatah habis), menolak input tidak valid (`422`), dan mengembalikan `request_id` beserta `raw_reports` saat gagal.
* **Telemetry Tersanitasi & Kontrol Biaya:** Mencatat event operasi dan log per percobaan (`request_id`, `status`, latensi, jumlah percobaan/retry, token, dan `estimated_cost_usd`) tanpa mengekspos API key, header autentikasi, prompt penuh, maupun teks laporan mentah.

## Struktur Proyek

* `app/main.py` — Route `POST /api/v1/review-insights`, penetapan satu `request_id`, token bucket limiter per pengguna, dan pencatatan telemetry terstruktur.
* `app/schemas.py` — Kontrak input (`facility_scope_id`, `reports` dengan `report_id` unik & teks non-kosong), respons sukses (`200`), dan respons fallback (`502`/`503`).
* `app/services/insights.py` — Validasi keanggotaan `supporting_report_ids` terhadap `reports` input, penandaan lokasi ambigu (`needs_review`), pemetaan status error, dan penyusunan event operasi.
* `app/clients/llm.py` — Adapter Ollama Cloud dengan batas timeout per percobaan (`connect=3s`, `read=20s`), `overall_budget_s`, retry maksimal 3 percobaan dengan backoff + jitter & penghormatan `Retry-After`, ekstraksi token (`prompt_eval_count`, `eval_count`), dan penghitung estimasi biaya.
* `simulate_scenarios.py` — Skrip simulasi lokal deterministik untuk menguji ulang seluruh skenario kegagalan, retry, budget, dan rate limit.
* `reliability_policy.md` — Kebijakan reliability dan kontrol biaya satu halaman.
* `hands-on_13_report.md` — Laporan hasil simulasi lokal, cuplikan telemetry tersanitasi, dan perhitungan biaya.

## Persiapan Environment

Dari folder proyek (`hands-on-13`), pastikan dependensi terpasang pada Python / virtual environment yang digunakan:

```bash
.venv\Scripts\python.exe -m pip install -r requirements.txt

## 1. Acceptance Criteria (Given–When–Then) & Pemetaan Test Case

| AC ID | Fokus Kebutuhan | Acceptance Criteria (Given–When–Then) | Test Case Terhubung |
|---|---|---|---|
| **AC-01** | Hasil valid (HTTP 200) | **Given** request valid berisi 1–20 ulasan dengan `review_id` unik setelah normalisasi spasi dan `text` non-kosong,<br>**When** `POST /api/v1/review-insights` dipanggil dan `FakeLLM` mengembalikan payload tema yang valid serta `supporting_review_ids` merujuk ke ID input,<br>**Then** sistem mengembalikan HTTP `200`, `product_id` sesuai request, `summary_status` bernilai `"completed"`, dan seluruh ID bukti sah serta tidak berulang dalam satu tema. | `TC-01`, `TC-07` (kasus 20 ulasan) |
| **AC-02** | Penolakan ID bukti tidak sah / berulang (HTTP 502 & unit guard) | **Given** ulasan input memiliki ID sah (misalnya `R01`, `R02`),<br>**When** validator bukti menerima ID asing (`R99`) atau ID berulang dalam satu tema (`["R01", "R01"]`), atau `POST /api/v1/review-insights` menerima output `FakeLLM` dengan kondisi tersebut,<br>**Then** validator menolak (`ValueError`) dan endpoint mengembalikan HTTP `502` dengan body error yang aman tanpa mengembalikan sukses palsu. | Unit test `validate_evidence_ids`, `TC-05` |
| **AC-03** | Penolakan request invalid sebelum provider dipanggil (HTTP 422) | **Given** request melanggar aturan input (`reviews: []`, `text` atau `review_id` hanya spasi, `review_id` duplikat setelah trim seperti `"R01"` dan `" R01 "`, atau jumlah ulasan > 20),<br>**When** `POST /api/v1/review-insights` dipanggil,<br>**Then** sistem menolak request dengan HTTP `422` dan detail error terstruktur sebelum `FakeLLM`/provider dipanggil (`call_count == 0`). | `TC-02`, `TC-03`, `TC-04`, `TC-07` (kasus 21 ulasan) |
| **AC-04** | Penolakan output upstream rusak / melanggar skema (HTTP 502) | **Given** request input valid,<br>**When** `FakeLLM` mengembalikan JSON rusak (tidak dapat di-parse) atau JSON yang melanggar skema tema,<br>**Then** sistem mengembalikan HTTP `502` dengan pesan kesalahan yang aman tanpa membocorkan detail internal, kredensial, atau traceback. | `TC-06` |

---

## 2. Keluaran `python -m pytest -q` & Catatan `FakeLLM`

> **Catatan pengujian:** Seluruh test case (`TC-01` s.d. `TC-07` dan unit test aturan bukti) dijalankan secara lokal menggunakan `FakeLLM` dengan respons tetap (*canned/scripted responses*) untuk memverifikasi alur route, service, parsing, validasi skema, dan *evidence guard* tanpa API key dan tanpa koneksi ke Ollama Cloud. Hasil ini membuktikan perilaku kontrak aplikasi, bukan klaim kualitas semantik model produksi secara live.

```text
(.venv) PS C:\Users\novia\ai\Project_AI> python -m pytest -q
........                                                                                                          [100%]
=================================================== warnings summary ===================================================
..\.venv\Lib\site-packages\fastapi\testclient.py:1
  C:\Users\novia\ai\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
8 passed, 1 warning in 0.42s
7 passed in 0.42s 

# Product Review Insights — Hands-on 14

Proyek aplikasi **Review Insights** yang melanjutkan pekerjaan dari Hands-on 12 dan Hands-on 13 pada endpoint **`POST /api/v1/review-insights`**, dilengkapi dengan kontrak validasi request & bukti (`1–20` ulasan, normalisasi & keunikan ID, *evidence guard*, serta pemetaan status HTTP `200`, `422`, `429`, `502`, dan `503`), test suite lokal berbasis `pytest` + `TestClient` + `FakeLLM`, serta dokumentasi review dan acceptance criteria.

## Struktur Proyek

- `app/` — Source code aplikasi FastAPI (schema/validasi Pydantic, service layer, adapter/provider, dan route endpoint)[cite: 1, 25]
- `tests/` — Test suite lokal (`TC-01` s.d. `TC-07`, unit test aturan bukti, dan pengujian berbasis `FakeLLM`)
- `docs/hands-on_14.md` — Acceptance criteria (Given–When–Then), pemetaan ke test case, output `pytest`, contoh penilaian isi/semantik manual, serta temuan dan perbaikan review mandiri
- `README.md` — Panduan menjalankan server dan test suite serta riwayat proyek[cite: 1]
- `.gitignore` — Mengabaikan `.env`, `.venv/`, `__pycache__/`, `.pytest_cache/`, serta file lokal/kredensial[cite: 1]

## Instalasi & Konfigurasi Lokal

Pastikan Anda berada di folder root proyek dan menggunakan virtual environment (`.venv`). Jangan menyimpan API key, kredensial lokal, atau data pelanggan asli di dalam repository[cite: 1].

```powershell
# 1. Buat & aktifkan virtual environment (jika belum ada)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Pasang dependensi proyek (termasuk pytest dan httpx untuk TestClient)
python -m pip install -r requirements.txt
# Jika pytest atau httpx belum tercatat di requirements.txt, pasang langsung:
python -m pip install pytest httpx 