import type {
  ConversationStreamEvent,
  ConversationStreamSimulationMode,
  InsightRequest,
  StreamEvent,
  StreamSimulationMode,
} from '../types.ts'

const STREAM_API_URL = 'http://127.0.0.1:8001/api/v1/review-insights/stream'
const CONVERSATION_STREAM_API_URL =
  'http://127.0.0.1:8001/api/v1/review-insights/conversation/stream'

// Validasi dan parse satu baris NDJSON preview sebelum dipakai oleh state UI.
export function parseNdjsonEventLine(rawLine: string): StreamEvent {
  const parsed: unknown = JSON.parse(rawLine)
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    throw new Error('Baris NDJSON harus berupa objek JSON.')
  }

  const record = parsed as Record<string, unknown>
  if (record.type === 'start' || record.type === 'done') {
    return { type: record.type }
  }
  if (record.type === 'delta') {
    // Pastikan field text pada delta bertipe string agar aman dirender sebagai teks biasa.
    if (typeof record.text !== 'string') {
      throw new Error('Event delta harus memiliki field text bertipe string.')
    }
    return { type: 'delta', text: record.text }
  }
  if (record.type === 'error') {
    return {
      type: 'error',
      message: typeof record.message === 'string' ? record.message : undefined,
    }
  }

  throw new Error('Tipe event NDJSON tidak dikenali.')
}

// Validasi dan parse satu baris NDJSON chat streaming (memuat turn_id dan supporting_review_ids).
export function parseConversationStreamEventLine(
  rawLine: string,
): ConversationStreamEvent {
  const parsed: unknown = JSON.parse(rawLine)
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    throw new Error('Baris NDJSON chat harus berupa objek JSON.')
  }

  const record = parsed as Record<string, unknown>
  if (record.type === 'start') {
    if (typeof record.turn_id !== 'string' || !record.turn_id) {
      throw new Error('Event start chat wajib menyertakan turn_id.')
    }
    return { type: 'start', turn_id: record.turn_id }
  }
  if (record.type === 'delta') {
    if (typeof record.text !== 'string') {
      throw new Error('Event delta chat harus memiliki field text bertipe string.')
    }
    return { type: 'delta', text: record.text }
  }
  if (record.type === 'done') {
    if (
      typeof record.turn_id !== 'string' ||
      !record.turn_id ||
      !Array.isArray(record.supporting_review_ids) ||
      !record.supporting_review_ids.every((id) => typeof id === 'string')
    ) {
      throw new Error(
        'Event done chat wajib menyertakan turn_id dan supporting_review_ids string[].',
      )
    }
    return {
      type: 'done',
      turn_id: record.turn_id,
      supporting_review_ids: record.supporting_review_ids,
    }
  }
  if (record.type === 'error') {
    return {
      type: 'error',
      message: typeof record.message === 'string' ? record.message : undefined,
    }
  }

  throw new Error('Tipe event NDJSON chat tidak dikenali.')
}

// Hasil pembacaan stream agar caller tahu apakah stream benar-benar ditutup dengan event done.
export type NdjsonReadSummary<TEvent extends { type: string }> = {
  completedWithDone: boolean
  doneEvent?: TEvent
  errorEventMessage?: string
}

// Pembaca ReadableStream NDJSON generik: decode UTF-8, buffer sisa, dan parse hanya baris lengkap.
export async function consumeNdjsonLines<
  TEvent extends { type: string; message?: string },
>(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  parseLine: (rawLine: string) => TEvent,
  onEvent: (event: TEvent) => void,
): Promise<NdjsonReadSummary<TEvent>> {
  // Gunakan stream: true pada decoder agar karakter UTF-8 multi-byte yang terbelah antar-chunk aman.
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let sawDone = false
  let doneEvent: TEvent | undefined
  let errorEventMessage: string | undefined

  const handleParsedLine = (line: string) => {
    const event = parseLine(line)
    if (event.type === 'done') {
      sawDone = true
      doneEvent = event
    } else if (event.type === 'error') {
      errorEventMessage =
        event.message ?? 'Stream terhenti. Silakan coba lagi.'
    }
    onEvent(event)
  }

  while (true) {
    const { value, done } = await reader.read()
    if (done) {
      break
    }

    buffer += decoder.decode(value, { stream: true })

    // Pecah hanya pada batas newline; potongan terakhir yang belum ber-newline tetap di buffer.
    let newlineIndex = buffer.indexOf('\n')
    while (newlineIndex !== -1) {
      const line = buffer.slice(0, newlineIndex).trim()
      buffer = buffer.slice(newlineIndex + 1)

      if (line.length > 0) {
        handleParsedLine(line)
      }

      newlineIndex = buffer.indexOf('\n')
    }
  }

  // Flush sisa byte UTF-8 dari decoder setelah stream berakhir, lalu proses sisa buffer bila ada.
  buffer += decoder.decode()
  const trailing = buffer.trim()
  if (trailing.length > 0) {
    // Jika masih ada potongan JSON tidak lengkap saat EOF, JSON.parse akan gagal dan memicu status error.
    for (const part of trailing.split('\n')) {
      const line = part.trim()
      if (line.length > 0) {
        handleParsedLine(line)
      }
    }
  }

  return { completedWithDone: sawDone, doneEvent, errorEventMessage }
}

// Pertahankan signature Hands-on 17 agar pemanggil dan unit test lama tetap kompatibel.
export async function consumeNdjsonReader(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  onEvent: (event: StreamEvent) => void,
): Promise<NdjsonReadSummary<StreamEvent>> {
  return consumeNdjsonLines(reader, parseNdjsonEventLine, onEvent)
}

// Callback lifecycle yang dipisahkan agar komponen React tetap fokus pada manajemen state UI.
export type StreamPreviewCallbacks = {
  signal: AbortSignal
  simulate?: StreamSimulationMode
  delayS?: number
  onStart?: () => void
  onDelta: (text: string) => void
  onDone: () => void
  onError: (message: string) => void
  onCancel: () => void
}

// Kirim POST fetch() ke endpoint NDJSON preview, cek response.ok + response.body, dan kelola abort/error.
export async function streamInsightsPreview(
  request: InsightRequest,
  callbacks: StreamPreviewCallbacks,
): Promise<void> {
  const simulate = callbacks.simulate ?? 'ok'
  const delayS = callbacks.delayS ?? 0.25
  const url = `${STREAM_API_URL}?simulate=${encodeURIComponent(simulate)}&delay_s=${encodeURIComponent(String(delayS))}`

  let response: Response
  try {
    response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
      signal: callbacks.signal,
    })
  } catch (error) {
    // AbortError berasal dari pembatalan pengguna (AbortController), bukan kegagalan jaringan.
    if (
      callbacks.signal.aborted ||
      (error instanceof DOMException && error.name === 'AbortError')
    ) {
      callbacks.onCancel()
      return
    }
    callbacks.onError(
      'Tidak dapat terhubung ke backend stream. Periksa server port 8001.',
    )
    return
  }

  if (!response.ok) {
    if (response.status === 422) {
      callbacks.onError('Periksa product_id, isi ulasan, dan ID ulasan.')
      return
    }
    if (response.status === 429) {
      callbacks.onError(
        'Permintaan terlalu sering. Tunggu sebentar lalu coba lagi.',
      )
      return
    }
    if (response.status === 502 || response.status === 503) {
      callbacks.onError('Layanan preview sedang tidak tersedia. Coba lagi nanti.')
      return
    }
    callbacks.onError(`Stream gagal dengan status HTTP ${response.status}.`)
    return
  }

  // Pastikan browser mendukung dan menerima ReadableStream pada response.body.
  if (!response.body) {
    callbacks.onError('Browser atau respons tidak menyediakan stream body.')
    return
  }

  const reader = response.body.getReader()
  try {
    const summary = await consumeNdjsonReader(reader, (event) => {
      if (event.type === 'start') {
        callbacks.onStart?.()
      } else if (event.type === 'delta') {
        callbacks.onDelta(event.text)
      }
    })

    if (summary.errorEventMessage) {
      callbacks.onError(summary.errorEventMessage)
      return
    }
    // Koneksi yang tertutup tanpa event done bukan sukses; tandai gagal/belum lengkap.
    if (!summary.completedWithDone) {
      callbacks.onError('Koneksi stream terputus sebelum selesai.')
      return
    }
    callbacks.onDone()
  } catch (error) {
    if (
      callbacks.signal.aborted ||
      (error instanceof DOMException && error.name === 'AbortError')
    ) {
      callbacks.onCancel()
      return
    }
    callbacks.onError(
      error instanceof Error
        ? error.message
        : 'Gagal membaca stream preview NDJSON.',
    )
  } finally {
    reader.releaseLock()
  }
}

export type ConversationStreamRequestPayload = {
  session_id: string
  turn_id: string
  message: string
}

export type ConversationStreamCallbacks = {
  signal: AbortSignal
  simulate?: ConversationStreamSimulationMode
  delayS?: number
  onStart?: (turnId: string) => void
  onDelta: (text: string) => void
  onDone: (turnId: string, supportingReviewIds: string[]) => void
  onError: (message: string) => void
  onCancel: () => void
  onSessionNotFound: (message: string) => void
  onConflict: (message: string) => void
}

// Kirim follow-up chat streaming (session_id + turn_id + message) dan kelola sitasi serta recovery.
export async function streamConversationTurn(
  request: ConversationStreamRequestPayload,
  callbacks: ConversationStreamCallbacks,
): Promise<void> {
  const simulate = callbacks.simulate ?? 'ok'
  const delayS = callbacks.delayS ?? 0.2
  const url = `${CONVERSATION_STREAM_API_URL}?simulate=${encodeURIComponent(simulate)}&delay_s=${encodeURIComponent(String(delayS))}`

  let response: Response
  try {
    response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
      signal: callbacks.signal,
    })
  } catch (error) {
    if (
      callbacks.signal.aborted ||
      (error instanceof DOMException && error.name === 'AbortError')
    ) {
      callbacks.onCancel()
      return
    }
    callbacks.onError(
      'Tidak dapat terhubung ke backend percakapan. Periksa server port 8001.',
    )
    return
  }

  if (!response.ok) {
    if (response.status === 404) {
      callbacks.onSessionNotFound(
        'Sesi tidak tersedia atau sudah berakhir. Klik "Percakapan baru" untuk memulai lagi.',
      )
      return
    }
    if (response.status === 409) {
      // Ambil pesan detail 409 dari backend agar pengguna tahu kapan harus menunggu atau membuat turn baru.
      let conflictMessage =
        'Sesi masih memproses giliran sebelumnya. Harap tunggu sebelum mencoba lagi.'
      try {
        const body = (await response.json()) as { detail?: unknown }
        if (typeof body?.detail === 'string' && body.detail.trim()) {
          conflictMessage = body.detail
        }
      } catch {
        // Gunakan pesan default jika body 409 tidak berbentuk JSON.
      }
      callbacks.onConflict(conflictMessage)
      return
    }
    if (response.status === 422) {
      callbacks.onError('Periksa session_id, turn_id, dan pesan pertanyaan.')
      return
    }
    if (response.status === 429) {
      callbacks.onError(
        'Permintaan terlalu sering. Tunggu sebentar lalu coba lagi.',
      )
      return
    }
    if (response.status === 502 || response.status === 503) {
      callbacks.onError('Layanan AI sementara tidak tersedia. Coba Retry nanti.')
      return
    }
    callbacks.onError(
      `Stream percakapan gagal dengan status HTTP ${response.status}.`,
    )
    return
  }

  if (!response.body) {
    callbacks.onError('Browser atau respons tidak menyediakan stream body.')
    return
  }

  const reader = response.body.getReader()
  try {
    const summary = await consumeNdjsonLines(
      reader,
      parseConversationStreamEventLine,
      (event) => {
        if (event.type === 'start') {
          callbacks.onStart?.(event.turn_id)
        } else if (event.type === 'delta') {
          callbacks.onDelta(event.text)
        }
      },
    )

    if (summary.errorEventMessage) {
      callbacks.onError(summary.errorEventMessage)
      return
    }
    if (
      !summary.completedWithDone ||
      !summary.doneEvent ||
      summary.doneEvent.type !== 'done'
    ) {
      callbacks.onError('Koneksi stream chat terputus sebelum event done.')
      return
    }
    callbacks.onDone(
      summary.doneEvent.turn_id,
      summary.doneEvent.supporting_review_ids,
    )
  } catch (error) {
    if (
      callbacks.signal.aborted ||
      (error instanceof DOMException && error.name === 'AbortError')
    ) {
      callbacks.onCancel()
      return
    }
    callbacks.onError(
      error instanceof Error
        ? error.message
        : 'Gagal membaca stream percakapan NDJSON.',
    )
  } finally {
    reader.releaseLock()
  }
}
