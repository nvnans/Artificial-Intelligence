# Hands-on 16 — Percakapan dan pengelolaan konteks

## Kontrak endpoint

Endpoint baru: `POST /api/v1/review-insights/conversation` (backend lokal pada port 8001).

- Giliran pertama mengirim `session_id: null`, pesan, serta `context` dengan `product_id` dan `reviews`. Backend memvalidasi context dengan skema Review Insights dan membuat tema tervalidasi melalui service yang sama.
- Giliran berikutnya mengirim `session_id` dari respons terakhir dan pesan baru. `context` tidak boleh dikirim lagi.
- Sukses mengembalikan HTTP 200 dengan `{ "session_id": "...", "reply": "..." }`.
- Pesan kosong, context awal yang hilang, context pada giliran lanjut, dan field yang tidak dikenal ditolak dengan HTTP 422.
- ID asing, kedaluwarsa, tidak dikenal, atau sesi pemilik lain menghasilkan HTTP 404 tanpa mengembalikan isi sesi.

Sesi disimpan di memori proses dengan TTL 30 menit sejak giliran sukses terakhir. Store berisi identitas demo server-side `local-demo-user`, context produk/ulasan, tema tervalidasi, riwayat pasangan pesan, working state tema/bukti, dan ringkasan. Restart backend menghapus semua sesi. Jika proyek belum memiliki autentikasi, identitas demo ini bukan mekanisme autentikasi untuk deployment.

## Alur lifecycle dan context

```text
Form produk/ulasan
  -> giliran pertama (session_id=null + context)
  -> ReviewInsightsService + evidence guard
  -> UUID sesi dan tema tervalidasi
  -> pemilihan tema eksplisit / klarifikasi bila ambigu
  -> context terbatas + pembalas deterministik
  -> simpan pasangan user-assistant dan working state setelah sukses
  -> giliran lanjutan (UUID sama, tanpa context)
```

Context pembalas memuat instruksi aplikasi, teks bukti yang terkait dengan tema, ringkasan state, maksimal dua pasangan user-assistant terakhir, daftar tema tervalidasi, dan pesan terbaru dengan role `user`. Saat riwayat dipangkas, ringkasan menyimpan tema aktif dan ID bukti tervalidasi. Jika pesan menyebut lebih dari satu tema atau tidak menyebut tema yang jelas, responder meminta klarifikasi; tidak memilih tema berdasarkan tebakan. Jika responder gagal, pasangan pesan baru tidak ditambahkan.

## Integrasi React

UI menampilkan form lanjutan setelah analisis one-shot berhasil. React mengirim context ulasan pada giliran pertama, menyimpan UUID untuk giliran selanjutnya, menampilkan loading/error dan transkrip, serta menyediakan tombol **Percakapan baru**. Mengubah product ID atau teks ulasan mengosongkan hasil dan state percakapan supaya sumber lama tidak tercampur. Pesan 404 menyarankan pengguna memulai percakapan baru.

## Verifikasi

Perintah yang dijalankan dari root proyek:

```text
python -m pytest -q
18 passed, 2 warnings
```

Test suite mencakup dua giliran dengan UUID yang sama dan urutan riwayat `user → assistant → user → assistant`, context awal/lanjutan, klarifikasi tema ambigu, pembatasan ke dua pasangan terakhir dan ringkasan tema/bukti, ID asing/kedaluwarsa/pemilik berbeda, UUID sesi baru, kehilangan state saat simulasi restart, dan kegagalan responder tanpa perubahan riwayat.

```text
cd review-ui
npm run build
tsc -b && vite build
✓ built in 223ms
```

Browser lokal pada `http://127.0.0.1:5173` menampilkan hasil analisis, tema, ID dan teks bukti, serta transkrip dua giliran. Untuk validasi UI tersebut, kedua endpoint API dijawab dengan route mock Playwright berisi data fiktif; ini memeriksa alur UI, bukan konektivitas provider Ollama Cloud. TestClient di atas menguji backend nyata di dalam proses dengan FakeLLM dan pembalas context perekam. Penghapusan store untuk skenario restart disimulasikan dalam tes; proses server tidak direstart secara manual.

Pylance tidak melaporkan diagnostic pada `app/main.py` atau `app/conversation.py`. Build TypeScript berhasil. Test run mencatat dua peringatan deprecation dari FastAPI/Starlette/httpx; tidak menggagalkan suite.
