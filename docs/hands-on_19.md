# Hands-on 19 — Weekly Review Digest dengan Bantuan AI

**Rujukan:** Meeting 25 Applied AI Engineering, slide 3–22  
**Status:** Paket desain siap untuk handoff ke Meeting 26  
**Keputusan latihan:** Tidak boleh diperlakukan sebagai fakta stakeholder produksi

## 1. Brief yang diklarifikasi

> Setiap Senin, tampilkan keluhan utama pelanggan dari minggu lalu kepada manajer toko. Tandai masalah mendesak dan sediakan ekspor.

Pada latihan ini, “minggu lalu” didefinisikan sebagai minggu kalender sebelumnya: Senin 00.00 hingga sebelum Senin berikutnya 00.00, menggunakan zona **Asia/Jakarta**. Tampilan Senin merangkum minggu yang baru berakhir. Digest hanya boleh berisi ulasan dari toko yang ditugaskan kepada manajer. CSV harus berisi tema, jumlah, ID ulasan pendukung, dan rentang tanggal; identitas atau data pribadi pelanggan tidak boleh diekspor.

### 1.1 Fakta dari brief

| Fakta | Bukti/keputusan |
|---|---|
| Manajer membutuhkan ringkasan keluhan mingguan | Pernyataan stakeholder |
| Ringkasan ditampilkan setiap Senin | Pernyataan stakeholder |
| Masalah mendesak harus ditandai | Pernyataan stakeholder |
| Ekspor harus disediakan | Pernyataan stakeholder |

### 1.2 Lima pertanyaan klarifikasi

| Urutan | Prioritas | Pertanyaan | Dampak salah | Pemilik |
|---|---|---|---|---|
| 1 | P0 | Manajer mana boleh membaca atau mengekspor toko mana? | Kebocoran lintas toko | Pemilik bisnis |
| 2 | P0 | Apa definisi resmi “mendesak” dan bagaimana false positive ditangani? | Eskalasi keliru | Pemilik bisnis |
| 3 | P1 | Apakah zona waktu dan batas minggu adalah Asia/Jakarta? | Total mingguan dan pemisahan pergantian hari salah | Pemilik produk |
| 4 | P1 | Kolom dan format apa yang diizinkan keluar melalui ekspor? | Kebocoran data pribadi atau format tidak dapat dipakai | Pemilik produk |
| 5 | P2 | Bagaimana perlakuan ulasan yang diedit atau diterima setelah batas minggu? | ID atau jumlah dapat berubah setelah cutoff | Pemilik data |

Pertanyaan 1–4 telah dijawab oleh keputusan latihan. Pertanyaan 5 masih terbuka dan tidak menjadi P0 untuk scope Meeting 25.

### 1.3 Keputusan latihan

| Topik | Keputusan latihan |
|---|---|
| Akses | Manajer hanya boleh melihat dan mengekspor digest untuk toko yang ditugaskan. |
| Periode | Minggu berjalan Senin 00.00 hingga sebelum Senin berikutnya 00.00 dalam Asia/Jakarta. Tampilan Senin merangkum minggu yang baru berakhir. |
| Urgensi | Flag mendesak hanya berasal dari aturan simulasi yang disepakati. LLM hanya menjelaskan hasil aturan; eskalasi perlu persetujuan manusia. |
| Ekspor | CSV berisi tema, jumlah, ID ulasan pendukung, dan rentang tanggal. Tidak ada data pribadi pelanggan. |

Aturan simulasi fixture:

```text
URGENT_IF_TEXT_CONTAINS: ["pengiriman terlambat", "keamanan"]
```

Aturan ini hanya untuk latihan. Dalam implementasi produksi, teks kandidat dan daftar kata kunci harus disetujui pemilik bisnis.

### 1.4 Asumsi dan batasan

| Tipe | Pernyataan | Pemilik/penanganan |
|---|---|---|
| Asumsi | Penugasan toko disediakan oleh konteks keamanan backend. | Pemilik identitas |
| Asumsi | Data ulasan sudah memiliki `store_id`, `review_id`, waktu ulasan, dan teks. | Pemilik backend |
| Batasan | Tidak ada database, broker, atau layanan cloud baru yang diwajibkan. | Baseline on-demand |
| Batasan | LLM tidak boleh mengubah aturan urgensi, ID bukti, jumlah, atau cakupan. | Batasan implementasi |

## 2. Requirements

### 2.1 Functional requirements

| ID | Goal | Requirement | Alasan | Prioritas | Bukti selesai |
|---|---|---|---|---|---|
| FR-01 | Permintaan digest | Manajer yang berwenang dapat meminta digest minggu lalu untuk satu toko yang ditugaskan. | Mendukung ringkasan Senin mingguan | P0 | AC-01 mengembalikan hanya ulasan toko dan minggu yang tepat |
| FR-02 | Pengelompokan keluhan | Backend mengelompokkan ulasan yang lolos filter menjadi tema, dengan jumlah unik dan ID ulasan pendukung. | Membuat keluhan dapat diperiksa | P0 | Jumlah dan `review_ids` cocok dengan fixture, tidak ada duplikat |
| FR-03 | Urgensi | Flag mendesak hanya ditulis dari aturan yang disetujui dan menampilkan aturan serta ID bukti. | Mencegah eskalasi tanpa dasar | P0 | AC-01 menunjukkan hanya R01 sebagai contoh dan mencantumkan aturan simulasi |
| FR-04 | Ekspor | Manajer dapat mengekspor digest toko yang berwenang ke CSV dengan cakupan toko dan minggu yang sama. | Mendukung distribusi internal | P1 | AC-04 hanya berisi kolom yang diizinkan |

### 2.2 Nonfunctional requirement

| ID | Goal | Requirement | Alasan | Prioritas | Bukti selesai |
|---|---|---|---|---|---|
| NFR-01 | Perlindungan toko dan data | Pemeriksaan penugasan wajib dilakukan di server sebelum pengambilan data dan sebelum ekspor; data pribadi dan ulasan di luar scope tidak boleh keluar. | Menjaga privacy lintas toko | P0 | AC-02 menolak toko tidak ditugaskan tanpa payload digest |

## 3. User stories

- **US-01 / Digest:** Sebagai manajer toko, saya ingin melihat digest minggu lalu untuk toko yang ditugaskan agar dapat memprioritaskan keluhan berulang.
- **US-02 / Urgensi:** Sebagai manajer toko, saya ingin melihat masalah mendesak beserta aturan dan bukti pendukung agar dapat memutuskan tindak lanjut secara manusiawi.
- **US-03 / Ekspor:** Sebagai manajer toko, saya ingin mengekspor digest yang diizinkan sebagai CSV agar dapat membagikan ringkasan tanpa data pribadi pelanggan.

Versi AI awal yang menyatakan “manajer dapat melihat semua toko” ditolak karena bertentangan dengan keputusan akses.

## 4. Fixture dan acceptance criteria

Rentang fixture: **2026-12-07 00.00 sampai 2026-12-14 00.00 Asia/Jakarta**.

| ID | Store | Review | Waktu | Teks | Ekspektasi |
|---|---|---|---|---|---|
| R01 | S1 | R01 | 2026-12-07 10:00 | Pengiriman terlambat dua hari | Masuk; tema Pengiriman; mendesak menurut aturan simulasi |
| R02 | S1 | R02 | 2026-12-12 09:00 | Kemasan penyok | Masuk; tema Kemasan; tidak mendesak |
| R03 | S1 | R03 | 2026-12-14 00.00 tepat | Pengiriman terlambat pada batas akhir | Tidak masuk karena batas akhir eksklusif |
| R04 | S2 | R04 | 2026-12-10 11:00 | Pelayanannya lambat | Toko lain; tidak boleh bocor |

### AC-01 — Digest berwenang dan bukti unik

```gherkin
GIVEN manager A ditugaskan ke S1
AND fixture berisi R01, R02, R03, dan R04
WHEN manager A meminta digest S1 untuk minggu 2026-12-07
THEN response berisi hanya R01 dan R02
AND jumlah tema Shipping/Pengiriman adalah 1 untuk R01
AND jumlah tema Kemasan adalah 1 untuk R02
AND R03 di batas akhir tidak dimasukkan
AND R04 dari S2 tidak dimasukkan
AND R01 memiliki flag urgent_review_ids dengan rule_id dan bukti R01
```

### AC-02 — Toko tidak ditugaskan ditolak

```gherkin
GIVEN manager A tidak ditugaskan ke S2
WHEN A meminta digest atau ekspor S2
THEN server mengembalikan 403
AND tidak ada digest, review, atau tema dari S2
```

### AC-03 — Minggu kosong

```gherkin
GIVEN tidak ada ulasan yang lolos dalam interval mingguan
WHEN digest diminta
THEN response 200 berisi themes: []
AND urgent_review_ids: []
AND tidak ada tema atau ID yang direkayasa
```

### AC-04 — CSV berizin

```gherkin
GIVEN request ekspor untuk S1 pada minggu 2026-12-07
WHEN request diekspor
THEN CSV hanya memuat store_id, week_start, week_end, theme, count, review_ids, dan urgency fields yang diizinkan
AND review_ids unik berasal dari R01/R02
AND tidak ada nama, alamat, nomor telepon, atau ulasan S2
```

## 5. Traceability

| Tujuan | Requirement | User story | Acceptance criterion |
|---|---|---|---|
| Ringkas keluhan mingguan | FR-01, FR-02 | US-01 | AC-01 |
| Lindungi data lintas toko | NFR-01 | US-01, US-03 | AC-02, AC-04 |
| Tandai urgensi terarah aturan | FR-03 | US-02 | AC-01 |
| Ekspor aman | FR-04, NFR-01 | US-03 | AC-04 |
| Tangani minggu kosong | FR-02 | US-01 | AC-03 |

## 6. Arsitektur proposal

```text
React
  |
  | store_id + week_start
  v
FastAPI endpoint
  |
  +--> Pemeriksaan penugasan di backend (dari security context)
  |      |
  |      +-- ditolak 403 jika tidak berwenang
  |      +-- lanjut hanya jika berwenang
  v
ReviewInsightsService
  |
  +--> Ambil ulasan toko
  +--> Filter Asia/Jakarta [week_start, week_start+7 hari)
  +--> Agregasi tema deterministik
  +--> Terapkan aturan urgensi simulasi
  +--> Kirim konteks ulasan yang lolos ke AI adapter
  v
AI adapter
  |
  +--> Hanya susun label tema/penjelasan
  +--> Tidak boleh mengubah count, scope, atau evidence IDs
  v
Backend validator
  |
  +--> Validasi schema
  +--> Validasi setiap review_id terhadap sumber yang lolos filter
  +--> Pastikan count = jumlah review_id unik
  v
React digest / CSV
```

Identitas dan penugasan berasal dari konteks keamanan server, bukan request field atau flag `is_admin` pada frontend. Pemeriksaan otorisasi harus dilakukan sebelum query ulasan dan diulang pada route ekspor.

### 6.1 Kontrak API

```http
GET /api/v1/stores/S1/review-digest?week_start=2026-12-07
```

Contoh respons 200:

```json
{
  "store_id": "S1",
  "week_start": "2026-12-07",
  "week_end": "2026-12-14",
  "themes": [
    {
      "label": "Pengiriman",
      "count": 1,
      "review_ids": ["R01"]
    },
    {
      "label": "Kemasan",
      "count": 1,
      "review_ids": ["R02"]
    }
  ],
  "urgent_review_ids": ["R01"],
  "urgent_flags": [
    {
      "review_id": "R01",
      "rule_id": "URGENT_IF_TEXT_CONTAINS",
      "matched_text": "pengiriman terlambat",
      "explanation": "Review cocok dengan aturan urgensi simulasi."
    }
  ]
}
```

| Status | Kondisi |
|---|---|
| 400 | `week_start` bukan tanggal ISO yang valid atau bukan Senin |
| 403 | Store tidak ada dalam penugasan pengguna |
| 200 | Minggu valid dan kosong: `themes: []`, `urgent_review_ids: []`, `urgent_flags: []` |
| 502 | Output AI tidak lolos schema atau evidence guard |

### 6.2 Kontrak CSV

Kolom:

```csv
store_id,week_start,week_end,theme,count,review_ids,urgent,rule_id
S1,2026-12-07,2026-12-14,Pengiriman,1,R01,true,URGENT_IF_TEXT_CONTAINS
S1,2026-12-07,2026-12-14,Kemasan,1,R02,false,
```

Ekspor melarang data pribadi dan wajib memanggil otorisasi serta filter minggu yang sama seperti digest. Jika pengguna tidak berwenang, endpoint ekspor mengembalikan 403; CSV tidak dibuat atau dikirimkan.

## 7. Pilihan arsitektur

| Kriteria | Option A: on-demand | Option B: precomputed |
|---|---|---|
| Freshness | Tinggi, dihitung saat permintaan | Boleh basi hingga jadwal berikutnya |
| Latensi | Lebih lambat saat buka digest | Lebih cepat saat dibaca |
| Kompleksitas | Rendah | Tinggi: scheduler, penyimpanan, invalidasi, relasi akses |
| Data volume | Sesuai kebutuhan saat itu | Bisa mahal jika banyak toko/minggu |
| Implementasi | Cepat | Membutuhkan desain tambahan |

**Baseline latihan:** Option A on-demand. Option B hanya relevan jika volume data/latensi terukur menunjukkan on-demand terlalu lambat atau beban mingguan harus dijadwalkan. Option B dicatat sebagai alternatif masa depan, bukan fitur tambahan yang disepakati.

## 8. Technical backlog

| ID | Owner | Dependensi | Kompleksitas | Requirement | Acceptance evidence |
|---|---|---|---|---|---|
| TASK-01 | Backend/Contract | None | S | FR-01, FR-02 | Schema request/response dan validasi `week_start` |
| TASK-02 | Backend | TASK-01 | M | NFR-01, FR-01 | Unit test 403 untuk S2 dan tidak ada payload lintas toko |
| TASK-03 | Backend | TASK-02 | M | FR-01, FR-02 | Fixture R01-R03, filter batas, count dan review_id unik |
| TASK-04 | AI/Rules | TASK-02 | M | FR-03 | Hanya R01 diberi flag oleh aturan simulasi dan bukti cocok |
| TASK-05 | Frontend | TASK-03, TASK-04 | M | FR-04, NFR-01 | Empty state, digest view, 403 view, dan CSV kolom terbatas |

Tidak ada task yang menambah infrastruktur baru tanpa persetujuan terpisah.

## 9. Prompt evidence dan review

### Prompt klarifikasi

```text
You are a product analyst. From the stakeholder brief below, list 5 clarification
questions ranked by implementation risk. Separate stated facts from assumptions.
Do not invent answers. For each question, return question | why it matters |
decision owner | P0/P1/P2.
```

Respons AI harus diuji manusia: setidaknya akses antartoko, urgensi, timezone, ekspor, dan batas data.

### Prompt gap review

```text
Review FR-01..04 and NFR-01 plus AC-01..04. Identify ambiguous terms, missing
negative cases, privacy gaps, and contradictions. Do not rewrite approved
constraints. Return gap | severity | proposed clarification | affected IDs.
```

### Prompt decomposition

```text
Act as a senior engineer. Using approved requirements and ACs, propose 5 technical
tasks with ID, owner, dependency, complexity S/M/L, impacted requirement IDs, and
completion evidence. Do not write source code. Flag alternatives; do not silently
add services or features.
```

## 10. AI decision log

| Usulan AI | Status | Alasan | Perubahan akhir |
|---|---|---|---|
| “Manajer dapat melihat semua toko agar dapat membandingkan performa.” | REJECT | Bertentangan dengan keputusan akses dan menyebabkan kebocoran lintas toko. | Manajer hanya melihat toko yang ditugaskan. Semua query dan ekspor memakai gate backend. |
| “ID bukti dapat dibuat LLM jika review sumber tidak disebutkan.” | REJECT | ID palsu dapat mengubah bukti dan count. | Semua `review_id` harus berasal dari set ulasan yang lolos filter, dan output AI divalidasi. |
| “Frontend dapat mengirim `is_admin=true` untuk melewati otorisasi.” | REJECT | Klaim otorisasi tidak boleh berasal dari klien. | Backend membaca security context server dan memeriksa penugasan; frontend tidak memegang keputusan izin. |
| “Satu tema diberi level urgensi dengan label yang ditulis model.” | REVISE | LLM tidak boleh mendelegasikan eskalasi. | Urgensi dihitung dari rule_id yang disetujui; LLM hanya menghasilkan penjelasan kandidat yang divalidasi. |
| “Precompute digest dengan scheduler dan database cache.” | REVISE | Belum dibuktikan sebagai kebutuhan dan menambah infrastruktur. | Pertahankan on-demand sebagai baseline; dokumentasikan precompute sebagai alternatif masa depan. |

Kriteria self-review:

- **Complete:** semua artefak tugas tersedia.
- **Consistent:** ID FR/NFR, story, AC, task, dan API menggunakan scope yang sama.
- **Safe:** tidak ada bypass otorisasi, data pribadi, atau bukti lintas toko.
- **Testable:** fixture berisi awal/batas, toko lain, dan minggu kosong.
- **Minimal:** tidak ada database, broker, atau deployment baru pada baseline.

## 11. Threat model singkat

| Risiko | Severity | Control |
|---|---|---|
| AI mengubah authorization atau store scope | High | Cek penugasan server sebelum query dan ekspor |
| AI membuat review_id palsu atau count tidak cocok | High | Evidence guard dan hitung dari set review_id unik |
| CSV membocorkan data pribadi atau toko lain | High | Whitelist kolom, filter scope, otorisasi ulang |
| Urgensi dibuat model tanpa aturan | High | Urgensi hanya dari rule engine; model hanya menjelaskan |
| Infrastruktur berlebih | Medium | Baseline on-demand; precompute sebagai alternatif |

## 12. Handoff readiness

Paket ini **SIAP** untuk Meeting 26 karena tidak ada pertanyaan P0 yang tersisa di luar keputusan latihan.

Checklist:

- [x] Lima pertanyaan klarifikasi dengan prioritas dan pemilik.
- [x] Empat FR dan satu NFR dengan bukti selesai.
- [x] Tiga user stories.
- [x] Empat acceptance criteria dengan fixture.
- [x] Satu diagram data flow dan trust boundary.
- [x] Kontrak digest dan CSV.
- [x] Lima task teknis dengan dependensi dan traceability.
- [x] Option on-demand dan alternative precomputed.
- [x] Decision log AI dengan status ACCEPT/REVISE/REJECT.

Pertanyaan P2 tentang ulasan yang diedit atau masuk setelah cutoff tetap menjadi item konfirmasi pemilik data. Tidak memblokir baseline latihan.
