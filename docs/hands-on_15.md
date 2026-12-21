# Hands-on 15 - Integrasi React dan FastAPI

## Ringkasan

Hands-on 15 menghubungkan frontend React + TypeScript dengan endpoint
`POST http://127.0.0.1:8001/api/v1/review-insights`.

Implementasi mencakup:

- form `product_id` dan tiga ulasan R01-R03;
- normalisasi spasi tepi dan validasi browser;
- API client terpusat pada `src/api/insights.ts`;
- state union untuk `idle`, `loading`, `success`, dan `error`;
- penanganan HTTP 422, 502, 503, 429, kegagalan koneksi, dan JSON tidak valid;
- render tema, `summary_status`, dan `supporting_review_ids`;
- kecocokan ID bukti dengan teks ulasan yang dikirim;
- CORS spesifik untuk origin `http://127.0.0.1:5173`.

Tidak ada provider key atau data rahasia yang ditambahkan ke frontend.

## Perintah Verifikasi

Backend:

```powershell
$env:OLLAMA_API_KEY = "API_KEY_ANDA"
$env:OLLAMA_MODEL = "NAMA_MODEL_OLLAMA"
python -m uvicorn app.main:app --reload --port 8001
```

Atur kedua environment variable di terminal PowerShell yang sama sebelum
menjalankan backend. `app.main` menghubungkan service ke adapter Ollama Cloud;
key dan model dibaca dari environment, bukan disimpan di source code.

Frontend:

```powershell
cd review-ui
npm install
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Build frontend:

```powershell
npm run build
```

Test backend:

```powershell
python -m pytest -q
```

## Hasil Aktual

- `npm run build`: berhasil; Vite menghasilkan `dist/index.html` dan aset bundle.
- `python -m pytest -q` menggunakan virtual environment proyek:
  `11 passed, 1 warning`.
- Warning pytest berasal dari deprecation pada TestClient/`httpx` bawaan FastAPI dan tidak menggagalkan tes.
- Backend menggunakan adapter Ollama Cloud. Request valid membutuhkan `OLLAMA_API_KEY` dan `OLLAMA_MODEL` yang valid; kegagalan konfigurasi atau upstream dipetakan menjadi 503, sedangkan rate limit upstream menjadi 429. Alur sukses lokal diuji melalui FakeLLM agar tidak membutuhkan jaringan atau API key.
- Integrasi langsung dengan Ollama Cloud memerlukan key dan model yang aktif; tes lokal tidak mengirim request ke layanan eksternal.

## Kontrak Browser ke Backend

Payload contoh:

```json
{
  "product_id": "P-01",
  "reviews": [
    {"review_id": "R01", "text": "Pengiriman cepat"},
    {"review_id": "R02", "text": "Kemasan rapi"},
    {"review_id": "R03", "text": "Paket terlambat"}
  ]
}
```

Kontrak respons 200:

```json
{
  "product_id": "P-01",
  "summary_status": "completed",
  "themes": [
    {
      "name": "Pengiriman",
      "supporting_review_ids": ["R01", "R03"]
    }
  ]
}
```

## Matriks Skenario

| Skenario | Expected UI | Bukti teknis |
|---|---|---|
| Tiga ulasan valid | POST satu kali, loading terlihat, lalu tema dan ID bukti tampil | Network harus mencatat method POST, URL port 8001, payload 3 review, dan status 200 jika provider tersedia |
| Kolom berisi spasi | Pesan validasi lokal, nol POST baru | Handler menolak sebelum `postInsights` dipanggil |
| ID duplikat | HTTP 422, pesan validasi, isi form tetap tersedia | Pydantic menolak `review_id` duplikat sebelum provider dipanggil |
| Backend dihentikan | Pesan koneksi, tidak ada status HTTP, isi form tetap tersedia | `fetch()` menolak dan API client memetakan kegagalan ke pesan koneksi |
| Provider/upstream gagal | HTTP 502 | API client menampilkan bahwa hasil analisis tidak dapat diproses |
| Kredensial/upstream tidak tersedia | HTTP 503 | API client menampilkan bahwa analisis sedang tidak tersedia |
| Rate limit upstream | HTTP 429 | API client meminta pengguna mencoba lagi nanti |

Gunakan Network tab dengan filter Fetch/XHR untuk memeriksa method, URL, payload,
status, dan response. Gunakan Console untuk mengecek CORS atau JavaScript error.
