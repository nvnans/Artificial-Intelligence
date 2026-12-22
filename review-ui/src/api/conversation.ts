import type { ConversationRequest, ConversationResponse } from '../types'

const API_URL = 'http://127.0.0.1:8001/api/v1/review-insights/conversation'

export async function postConversation(
  request: ConversationRequest,
): Promise<ConversationResponse> {
  let response: Response

  try {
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
    if (response.status === 404) {
      throw new Error(
        'Sesi tidak tersedia atau sudah berakhir. Klik "Percakapan baru" untuk memulai lagi.',
      )
    }
    if (response.status === 422) {
      throw new Error('Periksa pesan dan context percakapan.')
    }
    if (response.status === 429) {
      throw new Error('Permintaan terlalu sering. Tunggu sebentar lalu coba lagi.')
    }
    if (response.status === 502) {
      throw new Error('Respons AI tidak dapat diproses. Coba lagi nanti.')
    }
    if (response.status === 503) {
      throw new Error('Layanan AI sementara tidak tersedia. Coba lagi nanti.')
    }
    throw new Error(`Permintaan gagal dengan status HTTP ${response.status}.`)
  }

  try {
    const data = await response.json()
    if (
      typeof data?.session_id !== 'string' ||
      typeof data?.reply !== 'string' ||
      !data.reply.trim() ||
      !Array.isArray(data?.topics) ||
      !data.topics.every((topic: unknown) => typeof topic === 'string') ||
      !(
        data.source === null ||
        data.source === 'product_reviews' ||
        data.source === 'facility_reports' ||
        data.source === 'mixed'
      )
    ) {
      throw new Error('Invalid response shape')
    }
    return data as ConversationResponse
  } catch {
    throw new Error('Respons backend percakapan tidak valid.')
  }
}
