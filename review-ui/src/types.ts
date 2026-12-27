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
  // Metadata turn_id dan sitasi final yang baru ditambahkan setelah event done diterima.
  turnId?: string
  supportingReviewIds?: string[]
}

export type ConversationUiState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'error'; message: string; sessionNotFound?: boolean }

// Mode simulasi uji untuk follow-up chat streaming Hands-on 18.
export type ConversationStreamSimulationMode =
  | 'ok'
  | 'fail_before_save'
  | 'drop_after_save'
  | 'foreign_citation'

// Kontrak baris NDJSON dari POST /api/v1/review-insights/conversation/stream.
export type ConversationStreamEvent =
  | { type: 'start'; turn_id: string }
  | { type: 'delta'; text: string }
  | { type: 'done'; turn_id: string; supporting_review_ids: string[] }
  | { type: 'error'; message?: string }

// State giliran chat sementara selama streaming, Stop, atau sebelum Retry berhasil.
export type PendingConversationTurnState = {
  status: 'idle' | 'connecting' | 'streaming' | 'error' | 'canceled'
  turnId: string | null
  message: string
  partialText: string
  incomplete: boolean
  errorMessage?: string
  sessionNotFound?: boolean
}

// Satu status terpilih mencegah state loading, success, dan error bertabrakan.
export type RequestState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'success'; data: InsightResponse; resultId: string }
  | { status: 'error'; message: string }

// Mode simulasi endpoint stream untuk menguji alur sukses, error event, dan putus tanpa done.
export type StreamSimulationMode = 'ok' | 'error' | 'cutoff'

// Kontrak tiap baris NDJSON dari POST /api/v1/review-insights/stream.
export type StreamEvent =
  | { type: 'start' }
  | { type: 'delta'; text: string }
  | { type: 'done' }
  | { type: 'error'; message?: string }

// State machine eksplisit untuk preview streaming di browser (slide 13 Bootcamp 23).
export type PreviewStatus =
  | 'idle'
  | 'connecting'
  | 'streaming'
  | 'complete'
  | 'error'
  | 'canceled'

// State preview menjaga potongan teks tetap tersimpan dengan penanda belum lengkap saat gagal/batal.
export type PreviewState = {
  status: PreviewStatus
  text: string
  incomplete: boolean
  errorMessage?: string
}

// Catatan metrik per percobaan: hanya menyimpan ID, mode, status, dan angka waktu (tanpa teks ulasan).
export type LatencyTrialRecord = {
  id: string
  mode: 'json' | 'stream'
  status: 'success' | 'canceled' | 'error'
  firstVisibleMs: number | null
  completionMs: number | null
}

// Pilihan feedback UX pengguna terhadap hasil analisis terstruktur yang sudah selesai dan tervalidasi.
export type FeedbackChoice = 'helpful' | 'not_helpful'

// Penyimpanan lokal feedback hanya mencatat ID hasil, pilihan, dan alasan opsional tanpa teks mentah.
export type FeedbackRecord = {
  resultId: string
  choice: FeedbackChoice
  reason?: string
}
