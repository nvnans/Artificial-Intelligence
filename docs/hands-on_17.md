# Hands-on 17 — Streaming, UX, dan Pengukuran Latensi Review Insights

**Endpoint baru:** `POST http://127.0.0.1:8001/api/v1/review-insights/stream` (`application/x-ndjson`)  
**Endpoint tetap:** `POST http://127.0.0.1:8001/api/v1/review-insights` (`application/json`) dan `POST http://127.0.0.1:8001/api/v1/review-insights/conversation`  
**Rujukan:** Bootcamp 23 Applied AI Engineering (Meeting 23, slide 2–21).

---

## 1. Kontrak Event NDJSON

Endpoint `POST /api/v1/review-insights/stream` menerima body `InsightRequest` yang sama (`product_id` dan 1–20 `reviews` dengan `review_id` & `text` non-kosong unik). Input invalid tetap ditolak dengan **HTTP 422** sebelum stream dibuka.

Generator asinkron (`stream_review_insights_events` di `app/main.py`) menggunakan `await asyncio.sleep()` agar tidak memblokir event loop dan mengirim satu objek JSON per baris (`\n`):

```ndjson
{"type":"start"}
{"type":"delta","text":"[Simulasi Preview] Produk P-01 (3 ulasan):\n"}
{"type":"delta","text":"- R01: Lampu Ruang Rapat Melati mati...\n"}
{"type":"done"}
```

- **`start`**: stream berhasil dibuka; belum ada teks yang terlihat pengguna.
- **`delta`**: potongan teks preview simulasi untuk ditambahkan (*append*) secara progresif di UI (bukan JSON tervalidasi akhir).
- **`done`**: satu-satunya sinyal bahwa preview selesai utuh (`complete`).
- **`error`**: dikirim jika terjadi kegagalan setelah header HTTP 200 terkirim:
  `{"type":"error","message":"Preview terhenti. Silakan coba lagi."}`

Jika koneksi terputus tanpa `done` atau menyisakan potongan JSON yang tidak lengkap saat EOF, klien React menandai status `error` dan mempertahankan teks parsial dengan label **`belum lengkap`**.

---

## 2. Pengukuran Pengalaman Pengguna (`performance.now()`)

Pengukuran dilakukan terhadap backend lokal `http://127.0.0.1:8001` menggunakan payload fiktif 3 ulasan (`P-01`: `R01`, `R02`, `R03`) dengan total jeda simulasi yang disetarakan (**800 ms** pada kedua mode):
- **Mode JSON (`POST /api/v1/review-insights`)**: `REVIEW_INSIGHTS_DEMO_MODE=1`, `REVIEW_INSIGHTS_DEMO_DELAY_S=0.80` (`SimulatedFixtureProvider`).
- **Mode Stream (`POST /api/v1/review-insights/stream`)**: `simulate=ok&delay_s=0.20` (4 *delta* × `0.20 s` = `0.80 s`).

> **Catatan & keterbatasan perbandingan:** Pengukuran ini menggunakan jeda simulasi lokal (`time.sleep` pada fixture JSON vs `await asyncio.sleep` pada stream) dan diukur lewat `fetch()` + `performance.now()` di Node v26 terhadap `localhost:8001` tanpa *overhead* render DOM browser maupun latensi jaringan/inferensi live Ollama Cloud. Karena itu, angka ini membandingkan perilaku arsitektur transport dengan total jeda setara, bukan performa model produksi live.

### Tabel Metrik 5 Percobaan Sukses per Mode + 1 Uji Pembatalan

*(Sesuai aturan privasi metrik, tabel hanya mencatat ID percobaan, mode, status, dan angka waktu tanpa teks ulasan mentah.)*

| ID | Mode | Status | First Visible (ms) | Completion (ms) |
|---|---|---|---|---|
| `json-1` | `json` | `success` | `836.6` | `836.6` |
| `json-2` | `json` | `success` | `804.9` | `804.9` |
| `json-3` | `json` | `success` | `804.2` | `804.2` |
| `json-4` | `json` | `success` | `804.5` | `804.5` |
| `json-5` | `json` | `success` | `804.1` | `804.1` |
| `stream-1` | `stream` | `success` | `216.8` | `849.9` |
| `stream-2` | `stream` | `success` | `201.9` | `800.5` |
| `stream-3` | `stream` | `success` | `200.8` | `785.1` |
| `stream-4` | `stream` | `success` | `216.4` | `833.3` |
| `stream-5` | `stream` | `success` | `196.9` | `832.1` |
| `stream-cancel-1` | `stream` | `canceled` | `217.2` | `220.3` *(saat abort)* |

### Ringkasan Median & Tingkat Pembatalan

| Metrik | Mode JSON | Mode Stream NDJSON |
|---|---|---|
| **Median waktu ke teks pertama** | **`804.5 ms`** | **`201.9 ms`** |
| **Median waktu selesai** | **`804.5 ms`** | **`832.1 ms`** |
| **Tingkat pembatalan stream** | — | **`1 / 6` (`16.7%`)** |

**Kesimpulan:** Streaming mempercepat waktu hingga teks pertama terlihat (~75% lebih cepat dari `804.5 ms` menjadi `201.9 ms`), namun **tidak mempercepat total waktu penyelesaian** (`832.1 ms` vs `804.5 ms`) karena total komputasi/jeda simulasi tetap sama dan ada *overhead* framing per baris NDJSON.

---

## 3. Contoh Feedback Pengguna & Kegunaannya

Pada panel hasil analisis terstruktur yang sudah selesai dan tervalidasi (`state.status === 'success'`), pengguna dapat memilih **Membantu** atau **Kurang membantu** beserta alasan opsional. Data disimpan lokal tanpa menyertakan teks ulasan mentah:

```json
{
  "resultId": "res-1",
  "choice": "helpful",
  "reason": "Tema mudah dipahami dan ID bukti R01-R03 sesuai."
}
```

**Kegunaan sebagai sinyal UX:**
- Sinyal *feedback* menunjukkan persepsi kegunaan dan kejelasan penyajian hasil dari sudut pandang pengguna (terpisah dari metrik latensi `performance.now()`).
- Pilihan **Membantu** tidak membuktikan kebenaran faktual atau validitas kontrak; validitas bukti tetap dijaga oleh Pydantic dan *evidence guard* di backend (`ReviewInsightsService`).

---

## 4. Verifikasi Skenario Terkontrol

| Skenario | Input / Kondisi | Status Akhir | Yang Terlihat di Aplikasi / Bukti |
|---|---|---|---|
| **Stream sukses** | `POST /api/v1/review-insights/stream?simulate=ok&delay_s=0.20` dengan 3 ulasan | `complete` (`incomplete: false`) | Delta pertama terlihat pada ~201.9 ms sebelum `done`, teks bertambah progresif di panel preview terpisah, lalu status berubah menjadi `complete`. |
| **Batas chunk berubah** | Baris JSON terbelah 2 chunk, karakter UTF-8 `…` terbelah, dan 2 event dalam 1 chunk (`tests/stream.test.mjs`) | `complete` | `consumeNdjsonReader` menahan potongan di buffer, menggabungkan UTF-8 (`TextDecoder(..., { stream: true })`), dan mem-parse 5/5 event dalam urutan yang tepat. |
| **Error di tengah (`error`)** | `simulate=error` (mengirim `start`, 1 `delta`, lalu `{"type":"error",...}`) | `error` (`incomplete: true`) | Potongan teks dari delta pertama dipertahankan dengan badge **`belum lengkap`** dan pesan `Preview terhenti. Silakan coba lagi.`. |
| **Putus tanpa `done` (`cutoff`)** | `simulate=cutoff` (mengirim `start`, 1 `delta`, lalu stream tutup tanpa `done`) & EOF JSON terpotong | `error` (`incomplete: true`) | Parser menolak menganggap sukses; status menjadi `error` dan potongan teks dipertahankan dengan label **`belum lengkap`**. |
| **Pengguna membatalkan** | Tombol **Batalkan** (`AbortController.abort()`) setelah delta pertama tiba | `canceled` (`incomplete: true`) | Penantian browser berhenti (`AbortError`), potongan teks dipertahankan dengan label **`belum lengkap`**, catatan jujur tampil bahwa proses server tidak dijamin berhenti, dan tombol submit kembali aktif. |
| **Regresi proyek** | `POST /api/v1/review-insights`, `POST /api/v1/review-insights/conversation`, `tests/test_review_insights.py`, `tests/test_conversation.py`, `tests/test_stream.py` | Semua lulus (`33 passed`) | Analisis satu kali tetap mengembalikan JSON kontrak yang sama; seluruh tes percakapan Hands-on 16 dan log trace 503 lulus tanpa regresi. |

---

## 5. Hasil Aktual Tes & Build

- **Backend & Regresi (`python -m pytest -q` dari root `Project_AI`):**
  ```text
  .................................                                        [100%]
  33 passed, 2 warnings in 1.00s
  ```
- **Build & Lint Frontend (`review-ui/`):**
  ```text
  > tsc -b && vite build
  ✓ 20 modules transformed.
  dist/index.html                   0.46 kB │ gzip:  0.30 kB
  dist/assets/index-B1ym5pV7.css    6.09 kB │ gzip:  2.05 kB
  dist/assets/index-C9vATnbb.js   236.33 kB │ gzip: 73.53 kB
  ✓ built in 196ms

  > oxlint
  Found 0 warnings and 0 errors.
  ```
- **Unit Test Parser NDJSON (`node --test tests/stream.test.mjs` di `review-ui/`):**
  ```text
  ℹ tests 5
  ℹ pass 5
  ℹ fail 0
  ```

---

## 6. Cara Menjalankan Demo

### Jalankan Backend (Port `8001`) dan Frontend (`5173`)
Terminal 1 (Backend, dari `Project_AI`, mode demo lokal tanpa API key dengan jeda setara `0.80 s` pada mode JSON):
```powershell
$env:REVIEW_INSIGHTS_DEMO_MODE = "1"
$env:REVIEW_INSIGHTS_DEMO_DELAY_S = "0.80"
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001
```
Terminal 2 (Frontend, dari `Project_AI\review-ui`):
```powershell
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```
Buka `http://127.0.0.1:5173` di browser.

### Menjalankan Skenario Demo di UI
1. **Demo Sukses:** Pilih mode simulasi `Normal (start -> delta -> done)`, klik **Lihat preview**, amati status `connecting` -> `streaming` -> `complete`. Klik **Analisis** untuk membandingkan hasil terstruktur, cek **Metrik UX**, lalu pilih **Membantu** / **Kurang membantu**.
2. **Stream Terputus:** Pilih `Simulasi error di tengah stream` atau `Simulasi putus tanpa event done`, klik **Lihat preview** -> status menjadi `error` dan teks parsial tetap tampil dengan label **`belum lengkap`**.
3. **Pembatalan:** Pilih `Normal`, klik **Lihat preview**, lalu segera klik **Batalkan** saat delta muncul -> status menjadi `canceled` dengan label **`belum lengkap`**, dan pengguna langsung bisa mengirim permintaan baru.
