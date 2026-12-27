# Hands-on 18 — Chat Streaming dengan Sitasi dan Retry Aman

**Endpoint baru:** `POST http://127.0.0.1:8001/api/v1/review-insights/conversation/stream` (`application/x-ndjson`)  
**Endpoint sesi awal:** `POST http://127.0.0.1:8001/api/v1/review-insights/conversation` (`application/json`)  
**Rujukan:** Meeting 24 (Applied AI Engineering) & Hands-on 18.

---

## 1. Kontrak Event & Aturan Backend

1. **Sesi awal:** Dibuat via `POST /api/v1/review-insights/conversation` (`session_id: null`, `context`, `message`). Backend mengembalikan UUID `session_id` dan menyimpan snapshot ulasan sesi.
2. **Follow-up streaming:** `POST /api/v1/review-insights/conversation/stream` menerima:
   - `session_id` (UUID sesi aktif — diperiksa keberadaan, masa berlaku, dan pemiliknya sebelum membuka stream; bila tidak tersedia mengembalikan **HTTP 404**).
   - `turn_id` (UUID giliran dari klien — dipakai ulang saat **Retry**).
   - `message` (pertanyaan lanjutan non-kosong setelah trim; input invalid mengembalikan **HTTP 422**).
3. **Kunci konkurensi & konsistensi (`HTTP 409`):**
   - Satu sesi hanya mengizinkan satu pemrosesan aktif (`active_turn_id`). Permintaan baru saat giliran masih berjalan mendapat **HTTP 409** dengan pesan agar pengguna menunggu.
   - Menggunakan ulang `turn_id` yang sama untuk `message` berbeda mendapat **HTTP 409**.
4. **Format event NDJSON:**
   ```ndjson
   {"type":"start","turn_id":"bbec1222-6639-4fd4-a51b-eafd800d190a"}
   {"type":"delta","text":"[Mode Demo] Tema Pengiriman merangkum masukan pada ulasan R01, R03. "}
   {"type":"delta","text":"Buka sitasi ulasan untuk memeriksa konteksnya."}
   {"type":"done","turn_id":"bbec1222-6639-4fd4-a51b-eafd800d190a","supporting_review_ids":["R01","R03"]}
   ```
   - Setiap ID pada `supporting_review_ids` divalidasi terhadap ulasan sesi (`validate_conversation_citations`). ID asing (`R99`) memicu event `error` tanpa menyimpan riwayat atau sitasi.
   - Penyimpanan pasangan `(user, assistant)` + `StoredTurnRecord` diselesaikan **sebelum** `done` dikirim.
   - Pada UI React, setiap ID sitasi membuka ulasan asli dari snapshot sesi (terpisah dari perubahan draf form; jika tidak tersedia, UI menampilkan `Evidence unavailable`).

---

## 2. Bukti Dua Giliran Lanjutan (Tema Pengiriman)

Data ulasan fiktif produk `P-01`:
- `R01`: `"Pengiriman cepat, kurir ramah dan paket tiba sebelum estimasi."`
- `R02`: `"Kemasan rapi dan aman dengan bubble wrap tebal tanpa penyok."`
- `R03`: `"Proses pengiriman sempat terlambat satu hari dari jadwal, namun barang aman."`

Hasil verifikasi live terhadap `http://127.0.0.1:8001` (`REVIEW_INSIGHTS_DEMO_MODE=1`, stub deterministik berlabel):
1. **Giliran lanjutan 1 (`"Jelaskan tema Pengiriman"`):**
   - Stream mengirim `start`, >= 2 `delta`, lalu `done` dengan `supporting_review_ids: ["R01", "R03"]`.
   - Klik tombol sitasi `R01` / `R03` menampilkan teks asli dari snapshot sesi (tetap terjaga meskipun draf form diubah).
2. **Giliran lanjutan 2 (`"Ulasan mana yang mendukung tema itu?"`):**
   - Menggunakan `session_id` yang sama; konteks `active_topics` mengarahkan rujukan `"tema itu"` ke tema **Pengiriman**, mengalirkan teks bertahap, dan menutup dengan `supporting_review_ids: ["R01", "R03"]`.
3. **Uji sitasi asing (`simulate=foreign_citation`):**
   - Responder menyertakan `R99` -> ditolak validator, stream mengirim `{"type":"error","message":"Sitasi atau respons AI tidak valid terhadap ulasan sesi."}`, tidak ada `done`, dan riwayat sesi tetap bersih.

---

## 3. Hasil Dua Simulasi Retry & Stop

| Skenario | Kondisi Awal | Perilaku Setelah Retry (`session_id` & `turn_id` sama) | Bukti Riwayat & Panggilan Pembalas |
|---|---|---|---|
| **Simulasi 1: Putus sebelum riwayat disimpan (`fail_before_save`)** | Stream mengirim 1 delta lalu event `error` sebelum disimpan; UI mempertahankan potongan teks dengan badge **`belum lengkap`**. | Retry mengirim `turn_id` & `message` sama (`simulate=ok`), mengganti preview lama, dan menutup dengan `done` + sitasi `["R01", "R03"]`. | Tepat **1 pasangan pesan final** (`user` + `assistant`) tersimpan di `session.history`. |
| **Simulasi 2: Server sudah simpan, browser hilang `done` (`drop_after_save`)** | Server menyimpan turn (`status="succeeded"`), mengirim 1 delta, lalu menutup stream tanpa `done`; UI menandai **`belum lengkap`**. | Server memutar ulang jawaban & sitasi tersimpan lewat NDJSON **tanpa memanggil responder lagi**. | `responder.calls` tetap **1** (tidak bertambah) dan `session.history` tetap **1 pasangan final** (tanpa duplikasi). |
| **Pengguna menekan Stop (`AbortController`)** | Stream dibatalkan saat delta berjalan. | Teks sementara dipertahankan di layar dengan label **`belum lengkap`** dan berada di luar riwayat final; Retry tetap dapat dijalankan dengan `turn_id` yang sama. | Kunci `active_turn_id` dilepas pada blok `finally` sehingga sesi tidak terkunci. |

---

## 4. Hasil Aktual Tes & Build

- **Backend (`..\.venv\Scripts\python.exe -m pytest -q` dari `Project_AI`):**
  ```text
  ........................................                                 [100%]
  40 passed, 2 warnings in 2.14s
  ```
- **Build & Lint Frontend (`review-ui/`):**
  ```text
  > tsc -b && vite build
  ✓ 20 modules transformed.
  dist/index.html                   0.46 kB │ gzip:  0.30 kB
  dist/assets/index-BKRKyPyW.css    7.00 kB │ gzip:  2.23 kB
  dist/assets/index-CmS1Ur56.js   242.97 kB │ gzip: 74.62 kB
  ✓ built in 424ms

  > oxlint
  Found 0 warnings and 0 errors.
  ```
- **Unit Test Parser & Client Stream (`node --test tests\stream.test.mjs` di `review-ui/`):**
  ```text
  ℹ tests 6
  ℹ pass 6
  ℹ fail 0
  ```

---

## 5. Cara Menjalankan Demo dari Repository

### Catatan Mode Demo vs Live & Batasan Diketahui
- **Mode Stub Deterministik (tanpa API key):** Atur `$env:REVIEW_INSIGHTS_DEMO_MODE = "1"` untuk menjalankan seluruh alur (`Analisis`, `Percakapan` awal, dan `Follow-up Streaming` dengan sitasi) memakai `SimulatedFixtureProvider` dan `SimulatedConversationResponder` yang diberi label jelas.
- **Mode Live AI:** Kosongkan/hapus `REVIEW_INSIGHTS_DEMO_MODE` lalu atur `$env:OLLAMA_API_KEY` dan `$env:OLLAMA_MODEL` di environment terminal. Tidak ada API key atau secret yang disimpan di repository.

### Menjalankan Backend (Port `8001`) & Frontend (`5173`)
Terminal 1 (Backend, dari `Project_AI`):
```powershell
$env:REVIEW_INSIGHTS_DEMO_MODE = "1"
$env:REVIEW_INSIGHTS_DEMO_DELAY_S = "0.25"
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001
```
Terminal 2 (Frontend, dari `Project_AI\review-ui`):
```powershell
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```
Buka `http://127.0.0.1:5173`:
1. Klik **Analisis** untuk menghasilkan tema **Pengiriman** (`R01`, `R03`) dan **Kemasan** (`R02`).
2. Mulai sesi di **Percakapan lanjutan** (giliran pertama), lalu kirim pertanyaan lanjutan 1: `"Jelaskan tema Pengiriman"` dan pertanyaan lanjutan 2: `"Ulasan mana yang mendukung tema itu?"`.
3. Klik chip sitasi **`R01`** atau **`R03`** untuk membuka isi ulasan asli dari snapshot sesi (coba ubah salah satu teks draf form di atas lalu klik ulang sitasi untuk memastikan sitasi tetap merujuk ulasan sesi awal).
4. Uji **Stop** saat jawaban masih mengalir, atau pilih mode simulasi **`Simulasi putus sebelum jawaban tersimpan`** / **`Simulasi putus sesudah simpan (hilang done)`** lalu klik **Retry**.
