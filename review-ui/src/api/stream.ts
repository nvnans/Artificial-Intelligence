import type {
  InsightRequest,
  StreamEvent,
  StreamSimulationMode,
} from '../types.ts'

const STREAM_API_URL = 'http://127.0.0.1:8001/api/v1/review-insights/stream'

// Validasi dan parse satu baris NDJSON utuh sebelum dipakai oleh state UI.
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

// Hasil pembacaan stream agar caller tahu apakah stream benar-benar ditutup dengan event done.
export type NdjsonReadSummary = {
  completedWithDone: boolean
  errorEventMessage?: string
}

// Baca ReadableStream bertahap, decode UTF-8, buffer sisa baris, dan parse hanya baris lengkap.
export async function consumeNdjsonReader(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  onEvent: (event: StreamEvent) => void,
): Promise<NdjsonReadSummary> {
  // Gunakan stream: true pada decoder agar karakter UTF-8 multi-byte yang terbelah antar-chunk aman.
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let sawDone = false
  let errorEventMessage: string | undefined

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
        const event = parseNdjsonEventLine(line)
        if (event.type === 'done') {
          sawDone = true
        } else if (event.type === 'error') {
          errorEventMessage =
            event.message ?? 'Preview terhenti. Silakan coba lagi.'
        }
        onEvent(event)
      }

      newlineIndex = buffer.indexOf('\n')
    }
  }

  // Flush sisa byte UTF-8 dari decoder setelah stream berakhir, lalu proses sisa buffer bila ada.
  buffer += decoder.decode()
  const trailing = buffer.trim()
  if (trailing.length > 0) {
    // Jika masih ada potongan JSON tidak lengkap saat EOF, JSON.parse akan gagal dan memicu status error.
    const trailingLines = trailing.split('\n')
    for (const part of trailingLines) {
      const line = part.trim()
      if (line.length === 0) {
        continue
      }
      const event = parseNdjsonEventLine(line)
      if (event.type === 'done') {
        sawDone = true
      } else if (event.type === 'error') {
        errorEventMessage =
          event.message ?? 'Preview terhenti. Silakan coba lagi.'
      }
      onEvent(event)
    }
  }

  return { completedWithDone: sawDone, errorEventMessage }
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

// Kirim POST fetch() ke endpoint NDJSON, cek response.ok + response.body, dan kelola abort/error.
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
