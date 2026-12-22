# Hands-on 16 — Percakapan dan pengelolaan konteks

## Kontrak endpoint

Endpoint baru: `POST /api/v1/review-insights/conversation` (backend lokal pada port 8001).

- Giliran pertama mengirim `session_id: null`, pesan, serta `context` dengan `product_id` dan `reviews`. Backend memvalidasi context dengan skema Review Insights dan membuat tema tervalidasi melalui service yang sama.
- Giliran berikutnya mengirim `session_id` dari respons terakhir dan pesan baru. `context` tidak boleh dikirim lagi.
- Sukses mengembalikan HTTP 200 dengan `{ "session_id": "...", "reply": "...", "topics": [], "source": null }`.
- `source` berisi `product_reviews`, `facility_reports`, `mixed`, atau `null` bila pertanyaan di luar konteks.
- Pesan kosong, context awal yang hilang, context pada giliran lanjut, dan field yang tidak dikenal ditolak dengan HTTP 422.
- ID asing, kedaluwarsa, tidak dikenal, atau sesi pemilik lain menghasilkan HTTP 404 tanpa mengembalikan isi sesi.

Sesi disimpan di memori proses dengan TTL 30 menit sejak giliran sukses terakhir. Store berisi identitas demo server-side `local-demo-user`, context produk/ulasan, tema tervalidasi, riwayat pasangan pesan, working state tema/bukti, dan ringkasan. Restart backend menghapus semua sesi. Jika proyek belum memiliki autentikasi, identitas demo ini bukan mekanisme autentikasi untuk deployment.

## Alur lifecycle dan context

```text
Form produk/ulasan
  -> giliran pertama (session_id=null + context)
  -> ReviewInsightsService + evidence guard
  -> UUID sesi dan tema tervalidasi
  -> AI mengklasifikasikan pertanyaan ke topik yang didukung bukti
  -> AI menjawab dari bukti topik terpilih / meminta klarifikasi / menolak di luar konteks
  -> simpan pasangan user-assistant dan working state setelah sukses
  -> giliran lanjutan (UUID sama, tanpa context)
```

Context percakapan memuat topik ulasan produk yang sudah tervalidasi, contoh laporan fasilitas dari Hands-on 11, ringkasan state, maksimal dua pasangan user-assistant terakhir, serta pertanyaan terbaru. Pengguna tidak perlu memilih tema atau menggunakan istilah persis: AI mengklasifikasikan topik berdasarkan makna, termasuk parafrasa dan bahasa informal. Klasifikasi dan penyusunan jawaban dilakukan terpisah; ID topik hasil klasifikasi harus cocok dengan daftar yang disediakan. Pesan tanpa permintaan bermakna seperti `tes tes` ditolak deterministik dengan `pertanyaan tidak sesuai`; pertanyaan lain di luar semua konteks mendapat respons yang sama dari klasifikasi AI.

Contoh fasilitas (`rep_101`–`rep_103` dan kasus lokasi ambigu `rep_204`) adalah data uji tetap dari Hands-on 11, bukan laporan operasional baru. Untuk konteks fasilitas, chatbot tidak boleh menebak lokasi yang tidak didukung bukti, tidak meneruskan tiket otomatis, dan meminta klarifikasi bila lokasi laporan ambigu. Perubahan state/history baru disimpan setelah responder berhasil.

## Integrasi React

UI menampilkan form percakapan setelah analisis one-shot berhasil. Tidak ada dropdown tema: React mengirim pertanyaan asli, menampilkan topik/sumber yang terdeteksi otomatis, menyimpan UUID untuk giliran selanjutnya, serta menyediakan tombol **Percakapan baru**. Riwayat ditampilkan dalam panel scroll internal dan otomatis mengikuti pesan terbaru, sementara composer tetap di bawah seperti aplikasi chat. Teks bantuan dan contoh placeholder dihapus. UI memakai tema gelap. Mengubah product ID atau teks ulasan mengosongkan hasil dan state percakapan supaya sumber lama tidak tercampur. Pesan 404 menyarankan pengguna memulai percakapan baru.

Draft awal UI berisi tiga laporan fasilitas panjang untuk skenario lampu mati dan kebocoran plafon Hands-on 11. Form masih memakai ID R01-R03 dan kontrak `product_id`/`reviews[]` dari endpoint analisis yang sudah ada.

## Verifikasi

Perintah yang dijalankan dari root proyek:

```text
python -m pytest -q
26 passed, 2 warnings
```

Test suite mencakup dua giliran dengan UUID yang sama, context awal/lanjutan, klasifikasi topik hasil parafrasa, penolakan `tes tes`, routing ke bukti laporan fasilitas, klarifikasi lokasi ambigu, pembatasan ke dua pasangan terakhir, ID asing/kedaluwarsa/pemilik berbeda, dan kegagalan responder tanpa perubahan riwayat.

```text
cd review-ui
npm run build
tsc -b && vite build
✓ build berhasil
npm run lint
✓ lint berhasil
```

Browser lokal pada `http://127.0.0.1:5173` menampilkan hasil analisis, tema, ID dan teks bukti, serta transkrip dua giliran. Untuk validasi UI tersebut, kedua endpoint API dijawab dengan route mock Playwright berisi data fiktif; ini memeriksa alur UI, bukan konektivitas provider Ollama Cloud. TestClient di atas menguji backend nyata di dalam proses dengan FakeLLM dan pembalas context perekam. Penghapusan store untuk skenario restart disimulasikan dalam tes; proses server tidak direstart secara manual.

Pylance tidak melaporkan diagnostic pada `app/main.py` atau `app/conversation.py`. Build TypeScript berhasil. Test run mencatat dua peringatan deprecation dari FastAPI/Starlette/httpx; tidak menggagalkan suite.
