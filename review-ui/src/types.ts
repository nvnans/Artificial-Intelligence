// Bentuk setiap ulasan sesuai request FastAPI.
export type ReviewInput = {
  review_id: string
  text: string
}

// Payload API mengikuti kontrak backend Hands-on 14.
export type InsightRequest = {
  product_id: string
  reviews: ReviewInput[]
}

// Tema hanya membawa nama dan ID ulasan yang menjadi bukti.
export type Theme = {
  name: string
  supporting_review_ids: string[]
}

// Respons yang digunakan UI; backend mengirim status ringkasan dan daftar tema.
export type InsightResponse = {
  product_id: string
  summary_status: string
  themes: Theme[]
}

// Permintaan percakapan mengirim context hanya pada giliran pertama.
export type ConversationRequest = {
  session_id: string | null
  message: string
  context?: InsightRequest
}

export type ConversationResponse = {
  session_id: string
  reply: string
  topics: string[]
  source: 'product_reviews' | 'facility_reports' | 'mixed' | null
}

export type ConversationTurn = {
  role: 'user' | 'assistant'
  content: string
  topics?: string[]
  source?: 'product_reviews' | 'facility_reports' | 'mixed'
}

export type ConversationUiState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'error'; message: string }

// Satu status terpilih mencegah state loading, success, dan error bertabrakan.
export type RequestState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'success'; data: InsightResponse }
  | { status: 'error'; message: string }
