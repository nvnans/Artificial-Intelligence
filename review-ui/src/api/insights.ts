import type { InsightRequest, InsightResponse } from '../types'

const API_URL = 'http://127.0.0.1:8001/api/v1/review-insights'

// Satu pintu request agar URL, kontrak, dan pemetaan error tidak tersebar di komponen.
export async function postInsights(
  request: InsightRequest,
): Promise<InsightResponse> {
  let response: Response

  try {
    // Fetch hanya reject untuk kegagalan jaringan; error HTTP diperiksa di bawah.
    response = await fetch(API_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
    })
  } catch {
    throw new Error(
      'Tidak dapat terhubung ke backend. Periksa server backend dan koneksi.',
    )
  }

  if (!response.ok) {
    // Terjemahkan status API menjadi petunjuk yang bisa dilakukan pengguna.
    if (response.status === 422) {
      throw new Error('Periksa product_id, isi ulasan, dan ID ulasan.')
    }
    if (response.status === 502) {
      throw new Error('Hasil analisis tidak dapat diproses. Coba lagi nanti.')
    }
    if (response.status === 503) {
      throw new Error('Analisis sedang tidak tersedia. Coba lagi nanti.')
    }
    if (response.status === 429) {
      throw new Error('Permintaan terlalu sering. Tunggu sebentar lalu coba lagi.')
    }
    throw new Error(`Permintaan gagal dengan status HTTP ${response.status}.`)
  }

  try {
    // JSON adalah input tak tepercaya; cek struktur minimum sebelum UI menggunakannya.
    const data = await response.json()
    if (
      typeof data?.product_id !== 'string' ||
      typeof data?.summary_status !== 'string' ||
      !Array.isArray(data?.themes)
    ) {
      throw new Error('Invalid response shape')
    }
    return data as InsightResponse
  } catch {
    throw new Error('Respons backend tidak dapat dibaca sebagai JSON yang valid.')
  }
}
