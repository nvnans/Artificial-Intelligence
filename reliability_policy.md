# Kebijakan Reliability & Kontrol Biaya — Review Insights (`POST /api/v1/review-insights`)

## 1. Timeout & Anggaran Waktu
- **Timeout per percobaan (`attempt`):** Connect timeout **3 detik** dan read timeout **20 detik** (`timeout=(3.0, 20.0)`). Nilai ini berlaku per panggilan HTTP individual ke provider, bukan deadline total gabungan seluruh percobaan.
- **Anggaran waktu keseluruhan (`overall_budget_s`):** Ditetapkan **25 detik** per operasi. Sebelum melakukan `sleep` atau memulai percobaan berikutnya, adapter memeriksa sisa anggaran waktu. Jika jeda yang dibutuhkan (`Retry-After` atau backoff + jitter) melebihi sisa anggaran, penjadwalan percobaan berikutnya langsung dihentikan. Kebijakan ini menghentikan retry tambahan saat anggaran habis (bukan memaksa pemutusan paksa di tengah panggilan HTTP yang sedang berjalan).

## 2. Kebijakan Retry Selektif
- **Batas percobaan:** Maksimal **3 percobaan** ke provider per operasi (1 panggilan awal + maksimal 2 retry).
- **Error yang boleh di-retry (`transient`):** HTTP `429` dari provider, HTTP `5xx` sementara (`500`, `502`, `503`, `504`), `Timeout`, dan gangguan koneksi jaringan sementara.
- **Kondisi berhenti tanpa retry:** Request/payload tidak valid (`422` sebelum provider), error autentikasi/izin provider (`401`, `403`), request buruk (`400`), serta respons HTTP `200` yang gagal validasi skema atau mengutip `supporting_report_id` asing (`502`).
- **Backoff, Jitter, & `Retry-After`:** Jika header `Retry-After` (dalam detik) valid dan masih masuk dalam sisa anggaran, gunakan jeda tersebut. Jika tidak ada, gunakan backoff sekitar **1 detik** pada retry pertama dan **2 detik** pada retry kedua (maksimal 4 detik) ditambah **jitter kecil** (`0.0–0.25 s`) untuk menghindari *thundering herd*.

## 3. Fallback & Kejujuran Respons
- Jika provider gagal/tidak tersedia setelah batas percobaan atau anggaran habis, layanan **tidak** mengarang draf tiket/tema buatan.
- Endpoint mengembalikan status gagal yang jelas (`503` untuk kegagalan transient/provider tidak tersedia/budget habis; `502` untuk error kredensial/integrasi atau kandidat yang mengutip `report_id` asing) beserta `request_id`, pesan bahwa analisis belum tersedia, dan `raw_reports` agar petugas/pengguna tetap dapat membaca laporan/ulasan asli secara langsung.

## 4. Fair Usage (Token Bucket Per Pengguna)
- **Aturan bucket:** Kunci bucket memakai identitas pengguna (`X-User-Id`, dengan fallback IP klien jika header kosong), menggunakan **token bucket** berkapasitas **5 token** dan pengisian ulang **1 token per 10 detik** (`0.1 token/detik`).
- **Respons saat jatah lokal habis:** Jika token tidak cukup, request ditolak di pintu masuk dengan **HTTP 429** (`LOCAL_RATE_LIMIT_EXCEEDED`) dan **0 panggilan provider**. Sebaliknya, jika `429` berasal dari provider dan retry habis, endpoint mengembalikan **503**.
- **Perbedaan dengan batas lain:** *User rate limit* (token bucket) mengatur burst dan keadilan antar-pengguna; *app concurrency* membatasi jumlah request *in-flight* bersamaan agar sumber daya aplikasi tidak kehabisan; *provider quota* adalah batas pemakaian periode billing di sisi provider.

## 5. Telemetry, Penggunaan Token, & Kontrol Biaya
- **Field telemetry:** Setiap operasi mencatat satu event JSON (`request_id`, `operation`, `model_id`, `status`, `latency_ms`, `attempts`, `retry_count`, `input_tokens`, `output_tokens`, `partial_usage`, `estimated_cost_usd`) serta log per percobaan (`attempt`, `provider_status`, `outcome`, `planned_wait_s`, `latency_ms`, `usage_uncertain`, `prompt_eval_count`, `eval_count`).
- **Penanganan token tidak diketahui / parsial:** Jika token tidak tersedia atau ketidakpastian pemakaian muncul (misalnya setelah timeout), gunakan `null` pada angka token/biaya yang tidak diketahui. Jika hanya percobaan terakhir yang melaporkan token, tampilkan angka yang diketahui dengan `partial_usage: true`.
- **Sanitasi log:** API key, header autentikasi, prompt lengkap, dan teks laporan/ulasan mentah tidak pernah ditulis ke log.
- **Tindakan saat anggaran mendekati batas:** Ketika akumulasi estimasi biaya mencapai ambang peringatan (misalnya 80% anggaran periode), sistem mengaktifkan mode hemat dengan menghentikan panggilan LLM baru untuk beban non-prioritas dan mengarahkan pengguna ke ulasan/laporan asli.

## 6. Pemetaan Status HTTP Lokal
| Skenario / Kondisi | Panggilan Provider | Status HTTP Lokal | Perilaku |
|---|---|---|---|
| Payload invalid / kosong / duplikat `report_id` | 0 | `422` | Ditolak validasi skema sebelum service/adapter |
| Token bucket pengguna habis | 0 | `429` | Ditolak fair usage lokal (`LOCAL_RATE_LIMIT_EXCEEDED`) |
| Respons valid & `supporting_report_ids` cocok | 1–3 | `200` | Mengembalikan `FacilityInsightResponse` + `request_id` |
| Provider `401`/`403` atau `200` dengan ID asing | 1 | `502` | Tanpa retry; pesan aman + `request_id` + `raw_reports` |
| Provider `503` x3, `429` upstream habis retry, atau budget habis | 1–3 | `503` | Fallback jujur + `request_id` + `raw_reports` (tanpa tema palsu) |
``` 