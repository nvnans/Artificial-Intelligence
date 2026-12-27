import { useEffect, useRef, useState, type FormEvent } from 'react'
import { postConversation } from './api/conversation'
import { postInsights } from './api/insights'
import { streamConversationTurn, streamInsightsPreview } from './api/stream'
import type {
  ConversationRequest,
  ConversationStreamSimulationMode,
  ConversationTurn,
  ConversationUiState,
  FeedbackChoice,
  FeedbackRecord,
  InsightRequest,
  LatencyTrialRecord,
  PendingConversationTurnState,
  PreviewState,
  RequestState,
  ReviewInput,
  StreamSimulationMode,
} from './types'
import './App.css'

// Hitung nilai median (ms) untuk membandingkan distribusi latensi antar-mode secara adil.
function computeMedianMs(values: number[]): number | null {
  if (values.length === 0) {
    return null
  }
  const sorted = [...values].sort((a, b) => a - b)
  const mid = Math.floor(sorted.length / 2)
  if (sorted.length % 2 === 1) {
    return sorted[mid]
  }
  return (sorted[mid - 1] + sorted[mid]) / 2
}

// Format angka milidetik dengan satu desimal agar mudah dibaca di tabel metrik.
function formatMs(value: number | null): string {
  return value === null ? '-' : `${value.toFixed(1)} ms`
}

// Buat UUID v4 klien untuk setiap pertanyaan baru agar Retry memakai turn_id yang sama.
function createTurnUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (char) => {
    const rand = Math.floor(Math.random() * 16)
    const value = char === 'x' ? rand : (rand & 0x3) | 0x8
    return value.toString(16)
  })
}

const INITIAL_PENDING_TURN: PendingConversationTurnState = {
  status: 'idle',
  turnId: null,
  message: '',
  partialText: '',
  incomplete: false,
}

function App() {
  // Draft lokal tetap tersimpan saat request gagal agar pengguna bisa mencoba lagi.
  const [productId, setProductId] = useState('P-01')
  const [drafts, setDrafts] = useState([
    'Pengiriman cepat, kurir ramah dan paket tiba sebelum estimasi.',
    'Kemasan rapi dan aman dengan bubble wrap tebal tanpa penyok.',
    'Proses pengiriman sempat terlambat satu hari dari jadwal, namun barang aman.',
  ])
  const [state, setState] = useState<RequestState>({ status: 'idle' })
  const [validationMessage, setValidationMessage] = useState('')
  // State preview stream terpisah dari hasil terstruktur agar teks sementara tidak dianggap final.
  const [preview, setPreview] = useState<PreviewState>({
    status: 'idle',
    text: '',
    incomplete: false,
  })
  // Pengumuman live region hanya diperbarui saat transisi status, bukan setiap delta masuk.
  const [previewAnnouncement, setPreviewAnnouncement] = useState('')
  const [streamSimMode, setStreamSimMode] =
    useState<StreamSimulationMode>('ok')
  // Penyimpanan metrik latensi lokal: hanya mencatat ID, mode, status, dan angka waktu.
  const [latencyTrials, setLatencyTrials] = useState<LatencyTrialRecord[]>([])
  // Penyimpanan feedback UX lokal per ID hasil tervalidasi (tanpa menyimpan teks ulasan).
  const [feedbackRecords, setFeedbackRecords] = useState<
    Record<string, FeedbackRecord>
  >({})
  const [sessionId, setSessionId] = useState<string | null>(null)
  // Snapshot ulasan saat sesi dimulai agar perubahan draf form tidak mencemari sitasi sesi aktif.
  const [sessionReviews, setSessionReviews] = useState<ReviewInput[]>([])
  const [draftsChangedDuringSession, setDraftsChangedDuringSession] =
    useState(false)
  const [conversationQuestion, setConversationQuestion] = useState('')
  const [conversationTurns, setConversationTurns] = useState<ConversationTurn[]>([])
  const [conversationState, setConversationState] =
    useState<ConversationUiState>({ status: 'idle' })
  // State giliran streaming sementara (delta, Stop, dan Retry aman sebelum masuk riwayat final).
  const [pendingTurn, setPendingTurn] =
    useState<PendingConversationTurnState>(INITIAL_PENDING_TURN)
  const [chatSimMode, setChatSimMode] =
    useState<ConversationStreamSimulationMode>('ok')
  // Melacak sitasi yang dibuka per giliran percakapan (key: turn index -> review_id).
  const [openedCitations, setOpenedCitations] = useState<
    Record<string, string | null>
  >({})
  const chatHistoryRef = useRef<HTMLOListElement>(null)
  const previewAbortRef = useRef<AbortController | null>(null)
  const conversationAbortRef = useRef<AbortController | null>(null)
  const trialCounterRef = useRef(0)
  const resultCounterRef = useRef(0)

  useEffect(() => {
    const history = chatHistoryRef.current
    if (history) {
      history.scrollTop = history.scrollHeight
    }
  }, [conversationTurns, conversationState.status, pendingTurn.partialText, pendingTurn.status])

  const updateDraft = (index: number, value: string) => {
    // Ubah hanya field yang diedit tanpa mengganti isi kolom lain.
    resetForReviewChange()
    setDrafts((current) =>
      current.map((draft, draftIndex) =>
        draftIndex === index ? value : draft,
      ),
    )
  }

  const resetForReviewChange = () => {
    // Pertahankan batas antara ulasan sesi aktif dan perubahan draf form; sesi aktif tidak tertimpa.
    if (sessionId !== null) {
      setDraftsChangedDuringSession(true)
      return
    }
    setState({ status: 'idle' })
    setPreview({ status: 'idle', text: '', incomplete: false })
    setPreviewAnnouncement('')
  }

  // Validasi form bersama untuk mode JSON maupun mode stream preview agar aturan konsisten.
  const validateFormInputs = (): boolean => {
    setValidationMessage('')
    if (!productId.trim()) {
      setValidationMessage('Product ID tidak boleh kosong.')
      return false
    }
    if (drafts.some((draft) => !draft.trim())) {
      setValidationMessage('Semua tiga ulasan harus diisi.')
      return false
    }
    return true
  }

  const buildInsightRequest = (): InsightRequest => ({
    product_id: productId.trim(),
    reviews: drafts.map((text, index) => ({
      review_id: `R0${index + 1}`,
      text: text.trim(),
    })),
  })

  // Flag terpusat untuk mencegah submit ganda selama analisis JSON, stream, atau chat aktif.
  const isChatStreaming =
    pendingTurn.status === 'connecting' || pendingTurn.status === 'streaming'
  const isBusy =
    state.status === 'loading' ||
    preview.status === 'connecting' ||
    preview.status === 'streaming' ||
    conversationState.status === 'loading' ||
    isChatStreaming

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (isBusy || !validateFormInputs()) {
      return
    }

    // Catat waktu mulai dengan jam browser yang sama (performance.now) untuk perbandingan adil.
    const requestStart = performance.now()
    trialCounterRef.current += 1
    const trialId = `json-${trialCounterRef.current}`

    // Status loading menonaktifkan submit ganda; hasil masuk ke success atau error.
    setState({ status: 'loading' })
    try {
      const data = await postInsights(buildInsightRequest())
      resultCounterRef.current += 1
      const resultId = `res-${resultCounterRef.current}`
      setState({ status: 'success', data, resultId })
      setSessionId(null)
      setSessionReviews([])
      setDraftsChangedDuringSession(false)
      setConversationTurns([])
      setConversationState({ status: 'idle' })
      setPendingTurn(INITIAL_PENDING_TURN)
      setOpenedCitations({})

      // Pada mode JSON penuh, teks pertama tampil setelah seluruh respons selesai dirender.
      requestAnimationFrame(() => {
        const renderedMs = Number((performance.now() - requestStart).toFixed(1))
        setLatencyTrials((current) => [
          ...current,
          {
            id: trialId,
            mode: 'json',
            status: 'success',
            firstVisibleMs: renderedMs,
            completionMs: renderedMs,
          },
        ])
      })
    } catch (error) {
      const failedMs = Number((performance.now() - requestStart).toFixed(1))
      setLatencyTrials((current) => [
        ...current,
        {
          id: trialId,
          mode: 'json',
          status: 'error',
          firstVisibleMs: null,
          completionMs: failedMs,
        },
      ])
      setState({
        status: 'error',
        message:
          error instanceof Error
            ? error.message
            : 'Analisis gagal. Silakan coba lagi.',
      })
    }
  }

  // Jalankan preview progresif melalui POST NDJSON + ReadableStream dengan AbortController.
  const handlePreview = async () => {
    if (isBusy || !validateFormInputs()) {
      return
    }

    const controller = new AbortController()
    previewAbortRef.current = controller
    const requestStart = performance.now()
    let firstVisibleMs: number | null = null
    let outcomeRecorded = false

    trialCounterRef.current += 1
    const trialId = `stream-${trialCounterRef.current}`

    // Bersihkan preview lama saat mulai permintaan baru dan umumkan transisi awal.
    setPreview({ status: 'connecting', text: '', incomplete: false })
    setPreviewAnnouncement('Menghubungkan ke stream preview…')

    await streamInsightsPreview(buildInsightRequest(), {
      signal: controller.signal,
      simulate: streamSimMode,
      delayS: 0.25,
      onStart: () => {
        // Status tetap connecting sampai delta pertama benar-benar terlihat pengguna.
      },
      onDelta: (chunkText) => {
        // Rekam waktu ke teks pertama hanya pada kedatangan delta pertama.
        if (firstVisibleMs === null) {
          firstVisibleMs = Number((performance.now() - requestStart).toFixed(1))
          setPreviewAnnouncement('Menerima preview stream…')
        }
        // Tambahkan potongan teks secara progresif tanpa mengganti preview yang sudah terlihat.
        setPreview((current) => ({
          status: 'streaming',
          text: current.text + chunkText,
          incomplete: true,
        }))
      },
      onDone: () => {
        previewAbortRef.current = null
        const completionMs = Number((performance.now() - requestStart).toFixed(1))
        setPreview((current) => ({
          status: 'complete',
          text: current.text,
          incomplete: false,
        }))
        setPreviewAnnouncement('Preview stream selesai.')
        if (!outcomeRecorded) {
          outcomeRecorded = true
          setLatencyTrials((current) => [
            ...current,
            {
              id: trialId,
              mode: 'stream',
              status: 'success',
              firstVisibleMs: firstVisibleMs ?? completionMs,
              completionMs,
            },
          ])
        }
      },
      onError: (message) => {
        previewAbortRef.current = null
        const failedMs = Number((performance.now() - requestStart).toFixed(1))
        // Pertahankan potongan teks yang sudah terlihat dan beri penanda belum lengkap.
        setPreview((current) => ({
          status: 'error',
          text: current.text,
          incomplete: true,
          errorMessage: message,
        }))
        setPreviewAnnouncement('Preview terhenti dan belum lengkap.')
        if (!outcomeRecorded) {
          outcomeRecorded = true
          setLatencyTrials((current) => [
            ...current,
            {
              id: trialId,
              mode: 'stream',
              status: 'error',
              firstVisibleMs,
              completionMs: failedMs,
            },
          ])
        }
      },
      onCancel: () => {
        previewAbortRef.current = null
        const canceledMs = Number((performance.now() - requestStart).toFixed(1))
        // Pertahankan potongan teks saat dibatalkan dan tandai belum lengkap.
        setPreview((current) => ({
          status: 'canceled',
          text: current.text,
          incomplete: true,
        }))
        setPreviewAnnouncement('Preview dibatalkan oleh pengguna.')
        if (!outcomeRecorded) {
          outcomeRecorded = true
          setLatencyTrials((current) => [
            ...current,
            {
              id: trialId,
              mode: 'stream',
              status: 'canceled',
              firstVisibleMs,
              completionMs: canceledMs,
            },
          ])
        }
      },
    })
  }

  // Batalkan penantian browser pada stream aktif menggunakan AbortController.
  const handleCancelPreview = () => {
    previewAbortRef.current?.abort()
  }

  // Simpan pilihan feedback pengguna di state lokal berdasarkan resultId tanpa teks ulasan.
  const handleSelectFeedback = (resultId: string, choice: FeedbackChoice) => {
    setFeedbackRecords((current) => ({
      ...current,
      [resultId]: {
        resultId,
        choice,
        reason: current[resultId]?.reason ?? '',
      },
    }))
  }

  const handleFeedbackReasonChange = (resultId: string, reason: string) => {
    setFeedbackRecords((current) => {
      const existing = current[resultId]
      if (!existing) {
        return current
      }
      return {
        ...current,
        [resultId]: { ...existing, reason },
      }
    })
  }

  const startNewConversation = () => {
    // Batalkan stream yang masih aktif (bila ada) lalu mulai sesi percakapan baru yang bersih.
    conversationAbortRef.current?.abort()
    conversationAbortRef.current = null
    setSessionId(null)
    setSessionReviews([])
    setDraftsChangedDuringSession(false)
    setConversationTurns([])
    setConversationQuestion('')
    setConversationState({ status: 'idle' })
    setPendingTurn(INITIAL_PENDING_TURN)
    setOpenedCitations({})
  }

  // Buka/tutup panel teks ulasan asli dari snapshot sessionReviews berdasarkan review_id sitasi.
  const handleToggleCitation = (turnKey: string, reviewId: string) => {
    setOpenedCitations((current) => ({
      ...current,
      [turnKey]: current[turnKey] === reviewId ? null : reviewId,
    }))
  }

  // Jalankan streaming follow-up NDJSON (dipakai baik saat submit baru maupun saat Retry).
  const runFollowupStream = async (
    activeSessionId: string,
    turnId: string,
    userMessage: string,
    simulateMode: ConversationStreamSimulationMode,
  ) => {
    const controller = new AbortController()
    conversationAbortRef.current = controller
    setConversationState({ status: 'idle' })
    // Ganti preview percobaan lama dan tampilkan status connecting untuk turn ini.
    setPendingTurn({
      status: 'connecting',
      turnId,
      message: userMessage,
      partialText: '',
      incomplete: false,
      sessionNotFound: false,
    })

    await streamConversationTurn(
      {
        session_id: activeSessionId,
        turn_id: turnId,
        message: userMessage,
      },
      {
        signal: controller.signal,
        simulate: simulateMode,
        delayS: 0.2,
        onDelta: (chunkText) => {
          // Tampilkan delta hanya di area jawaban sementara sampai event done diterima.
          setPendingTurn((current) => ({
            ...current,
            status: 'streaming',
            partialText: current.partialText + chunkText,
            incomplete: true,
          }))
        },
        onDone: (doneTurnId, supportingReviewIds) => {
          conversationAbortRef.current = null
          // Pindahkan jawaban final dan sitasi ke riwayat resmi hanya setelah event done.
          setPendingTurn((current) => {
            const finalReply = current.partialText.trim()
            setConversationTurns((history) => [
              ...history,
              { role: 'user', content: userMessage, turnId: doneTurnId },
              {
                role: 'assistant',
                content: finalReply,
                turnId: doneTurnId,
                supportingReviewIds,
              },
            ])
            return INITIAL_PENDING_TURN
          })
          setConversationQuestion('')
        },
        onError: (message) => {
          conversationAbortRef.current = null
          // Pertahankan potongan teks di layar dan tandai belum lengkap agar bisa di-Retry.
          setPendingTurn((current) => ({
            ...current,
            status: 'error',
            incomplete: true,
            errorMessage: message,
          }))
        },
        onCancel: () => {
          conversationAbortRef.current = null
          setPendingTurn((current) => ({
            ...current,
            status: 'canceled',
            incomplete: true,
            errorMessage: 'Stream dihentikan pengguna.',
          }))
        },
        onSessionNotFound: (message) => {
          conversationAbortRef.current = null
          setPendingTurn((current) => ({
            ...current,
            status: 'error',
            incomplete: true,
            sessionNotFound: true,
            errorMessage: message,
          }))
        },
        onConflict: (message) => {
          conversationAbortRef.current = null
          setPendingTurn((current) => ({
            ...current,
            status: 'error',
            incomplete: true,
            errorMessage: message,
          }))
        },
      },
    )
  }

  // Hentikan stream follow-up aktif via AbortController dan tandai teks sementara belum lengkap.
  const handleStopChatStream = () => {
    conversationAbortRef.current?.abort()
  }

  // Ulangi pertanyaan yang gagal/terputus dengan session_id, turn_id, dan message yang sama persis.
  const handleRetryChatTurn = async () => {
    if (
      !sessionId ||
      !pendingTurn.turnId ||
      !pendingTurn.message ||
      isChatStreaming
    ) {
      return
    }
    setChatSimMode('ok')
    await runFollowupStream(
      sessionId,
      pendingTurn.turnId,
      pendingTurn.message,
      'ok',
    )
  }

  const handleConversationSubmit = async (
    event: FormEvent<HTMLFormElement>,
  ) => {
    event.preventDefault()
    if (state.status !== 'success' || isChatStreaming || conversationState.status === 'loading') {
      return
    }
    if (!conversationQuestion.trim()) {
      setConversationState({
        status: 'error',
        message: 'Pertanyaan tidak boleh kosong.',
      })
      return
    }
    const userMessage = conversationQuestion.trim()

    // Giliran pertama membuat sesi di /conversation dan mengunci snapshot sessionReviews.
    if (sessionId === null) {
      const contextSnapshot = buildInsightRequest()
      const request: ConversationRequest = {
        session_id: null,
        message: userMessage,
        context: contextSnapshot,
      }

      setConversationState({ status: 'loading' })
      try {
        const data = await postConversation(request)
        setSessionId(data.session_id)
        setSessionReviews(contextSnapshot.reviews)
        setDraftsChangedDuringSession(false)
        setConversationTurns((current) => [
          ...current,
          {
            role: 'user',
            content: userMessage,
            topics: data.topics,
            source: data.source ?? undefined,
          },
          { role: 'assistant', content: data.reply },
        ])
        setConversationQuestion('')
        setConversationState({ status: 'idle' })
      } catch (error) {
        const errMsg =
          error instanceof Error
            ? error.message
            : 'Percakapan gagal. Silakan coba lagi.'
        setConversationState({
          status: 'error',
          message: errMsg,
          sessionNotFound: errMsg.includes('Sesi tidak tersedia'),
        })
      }
      return
    }

    // Pertanyaan lanjutan memakai endpoint streaming NDJSON dengan turn_id baru.
    const turnId = createTurnUuid()
    setConversationQuestion('')
    await runFollowupStream(sessionId, turnId, userMessage, chatSimMode)
  }

  // Hitung ringkasan agregat UX: median first-visible, median completion, dan tingkat pembatalan.
  const jsonSuccessTrials = latencyTrials.filter(
    (trial) => trial.mode === 'json' && trial.status === 'success',
  )
  const streamSuccessTrials = latencyTrials.filter(
    (trial) => trial.mode === 'stream' && trial.status === 'success',
  )
  const streamStartedCount = latencyTrials.filter(
    (trial) => trial.mode === 'stream',
  ).length
  const streamCanceledCount = latencyTrials.filter(
    (trial) => trial.mode === 'stream' && trial.status === 'canceled',
  ).length
  const cancellationRate =
    streamStartedCount > 0 ? streamCanceledCount / streamStartedCount : 0

  const jsonMedianFirst = computeMedianMs(
    jsonSuccessTrials
      .map((trial) => trial.firstVisibleMs)
      .filter((value): value is number => value !== null),
  )
  const jsonMedianComplete = computeMedianMs(
    jsonSuccessTrials
      .map((trial) => trial.completionMs)
      .filter((value): value is number => value !== null),
  )
  const streamMedianFirst = computeMedianMs(
    streamSuccessTrials
      .map((trial) => trial.firstVisibleMs)
      .filter((value): value is number => value !== null),
  )
  const streamMedianComplete = computeMedianMs(
    streamSuccessTrials
      .map((trial) => trial.completionMs)
      .filter((value): value is number => value !== null),
  )

  return (
    <main className="page-shell">
      <section className="card">
        <h1>Review Insights</h1>
        <form onSubmit={handleSubmit} noValidate>
          {/* Field tetap editable selain selama request berlangsung. */}
          <label>
            Product ID
            <input
              value={productId}
              onChange={(event) => {
                resetForReviewChange()
                setProductId(event.target.value)
              }}
              disabled={isBusy}
            />
          </label>

          {/* ID tampilan dan ID payload sama-sama tetap R01-R03. */}
          {drafts.map((draft, index) => (
            <label key={`R0${index + 1}`}>
              R0{index + 1}
              <textarea
                value={draft}
                onChange={(event) => updateDraft(index, event.target.value)}
                rows={4}
                disabled={isBusy}
              />
            </label>
          ))}

          {/* Pemilih skenario stream simulasi untuk mempermudah pengujian demo terkontrol. */}
          <label className="sim-mode-label">
            Mode simulasi preview stream
            <select
              value={streamSimMode}
              onChange={(event) =>
                setStreamSimMode(event.target.value as StreamSimulationMode)
              }
              disabled={isBusy}
            >
              <option value="ok">Normal (start -&gt; delta -&gt; done)</option>
              <option value="error">Simulasi error di tengah stream</option>
              <option value="cutoff">Simulasi putus tanpa event done</option>
            </select>
          </label>

          {validationMessage && (
            <p className="validation" role="alert">
              {validationMessage}
            </p>
          )}

          <div className="form-actions">
            <button type="submit" disabled={isBusy}>
              {state.status === 'loading' ? 'Menganalisis ulasan…' : 'Analisis'}
            </button>
            <button
              type="button"
              className="secondary-button"
              onClick={handlePreview}
              disabled={isBusy}
            >
              {preview.status === 'connecting' || preview.status === 'streaming'
                ? 'Memuat preview…'
                : 'Lihat preview'}
            </button>
            {(preview.status === 'connecting' ||
              preview.status === 'streaming') && (
              <button
                type="button"
                className="danger-button"
                onClick={handleCancelPreview}
              >
                Batalkan
              </button>
            )}
          </div>
        </form>

        {/* Live region khusus perubahan status; tidak mengumumkan tiap delta token. */}
        <p className="visually-hidden" role="status" aria-live="polite">
          {previewAnnouncement}
        </p>

        {/* Umumkan proses ke pembaca layar dan cegah submit berulang untuk mode JSON. */}
        {state.status === 'loading' && (
          <p className="status" role="status" aria-live="polite">
            Menganalisis ulasan…
          </p>
        )}

        {/* Panel preview simulasi dibuat terpisah secara visual dari hasil terstruktur final. */}
        {preview.status !== 'idle' && (
          <section
            className="preview-panel"
            aria-label="Preview simulasi streaming"
          >
            <div className="preview-header">
              <h2>Preview Simulasi (Streaming NDJSON)</h2>
              <div className="preview-badges">
                <span className={`status-badge status-${preview.status}`}>
                  {preview.status}
                </span>
                {preview.incomplete && (
                  <span className="status-badge badge-incomplete">
                    belum lengkap
                  </span>
                )}
              </div>
            </div>
            <p className="preview-note">
              Preview teks biasa (simulasi progresif, bukan hasil JSON
              tervalidasi akhir).
            </p>
            {/* Render teks biasa (bukan innerHTML) di area dengan min-height agar tidak melompat. */}
            <pre className="preview-text">
              {preview.text ||
                (preview.status === 'connecting'
                  ? 'Menghubungkan ke stream preview…'
                  : '')}
            </pre>
            {preview.status === 'error' && preview.errorMessage && (
              <p className="error" role="alert">
                {preview.errorMessage}
              </p>
            )}
            {preview.status === 'canceled' && (
              <p className="cancel-note">
                Preview dibatalkan di browser (belum lengkap). Pembatalan
                menghentikan penantian browser, tetapi tidak menjamin proses di
                sisi server/provider ikut berhenti.
              </p>
            )}
          </section>
        )}

        {/* Error ditampilkan tanpa menghapus nilai form. */}
        {state.status === 'error' && (
          <p className="error" role="alert">
            {state.message}
          </p>
        )}

        {/* Hasil dan bukti hanya dirender dari respons API. */}
        {state.status === 'success' && (
          <>
            <section className="results" aria-label="Hasil review insights">
              <p>
                Status: <strong>{state.data.summary_status}</strong>{' '}
                <span className="result-id-tag">({state.resultId})</span>
              </p>
              {state.data.themes.length === 0 ? (
                <p>Tidak ada tema yang dikembalikan.</p>
              ) : (
                state.data.themes.map((theme) => (
                  <article
                    className="theme"
                    key={`${theme.name}-${theme.supporting_review_ids.join('-')}`}
                  >
                    <h2>{theme.name}</h2>
                    <div className="evidence" aria-label="ID bukti">
                      {theme.supporting_review_ids.map((reviewId) => {
                        // Teks sumber dipasangkan hanya dengan ID bukti yang dikenal.
                        const index = ['R01', 'R02', 'R03'].indexOf(reviewId)
                        const source = index >= 0 ? drafts[index] : undefined
                        return (
                          <span className="chip" key={reviewId}>
                            <strong>{reviewId}</strong>
                            {source ? ` · ${source}` : ''}
                          </span>
                        )
                      })}
                    </div>
                  </article>
                ))
              )}

              {/* Kontrol feedback UX pada hasil tervalidasi; sinyal UX terpisah dari metrik latensi. */}
              <div className="feedback-box" aria-label="Feedback hasil analisis">
                <p className="feedback-question">
                  Apakah hasil analisis ini membantu?
                </p>
                <div className="feedback-buttons">
                  <button
                    type="button"
                    className={
                      feedbackRecords[state.resultId]?.choice === 'helpful'
                        ? 'feedback-btn active'
                        : 'secondary-button'
                    }
                    onClick={() =>
                      handleSelectFeedback(state.resultId, 'helpful')
                    }
                  >
                    Membantu
                  </button>
                  <button
                    type="button"
                    className={
                      feedbackRecords[state.resultId]?.choice === 'not_helpful'
                        ? 'feedback-btn active'
                        : 'secondary-button'
                    }
                    onClick={() =>
                      handleSelectFeedback(state.resultId, 'not_helpful')
                    }
                  >
                    Kurang membantu
                  </button>
                </div>
                {feedbackRecords[state.resultId] && (
                  <div className="feedback-followup">
                    <label>
                      Alasan singkat (opsional)
                      <input
                        value={feedbackRecords[state.resultId].reason ?? ''}
                        onChange={(event) =>
                          handleFeedbackReasonChange(
                            state.resultId,
                            event.target.value,
                          )
                        }
                        placeholder="Contoh: Tema cepat terbaca dan bukti sesuai"
                      />
                    </label>
                    <p className="feedback-saved">
                      Tersimpan lokal untuk{' '}
                      <code>{state.resultId}</code>:{' '}
                      <strong>
                        {feedbackRecords[state.resultId].choice === 'helpful'
                          ? 'Membantu'
                          : 'Kurang membantu'}
                      </strong>
                      {feedbackRecords[state.resultId].reason
                        ? ` — ${feedbackRecords[state.resultId].reason}`
                        : ''}
                    </p>
                  </div>
                )}
              </div>
            </section>

            <section className="conversation" aria-label="Percakapan review insights">
              <div className="conversation-heading">
                <h2>Percakapan lanjutan</h2>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={startNewConversation}
                  disabled={conversationState.status === 'loading'}
                >
                  Percakapan baru
                </button>
              </div>
              {sessionId !== null && (
                <div className="chat-sim-controls">
                  <p className="preview-note">
                    Sesi aktif: <code>{sessionId}</code>
                    {draftsChangedDuringSession
                      ? ' — Draf form berubah; sitasi sesi aktif tetap merujuk ulasan saat sesi dimulai.'
                      : ''}
                  </p>
                  <label className="sim-mode-label">
                    Mode simulasi follow-up stream
                    <select
                      value={chatSimMode}
                      onChange={(event) =>
                        setChatSimMode(
                          event.target.value as ConversationStreamSimulationMode,
                        )
                      }
                      disabled={isChatStreaming}
                    >
                      <option value="ok">Normal (stream + simpan + done)</option>
                      <option value="fail_before_save">
                        Simulasi putus sebelum jawaban tersimpan
                      </option>
                      <option value="drop_after_save">
                        Simulasi putus sesudah simpan (hilang done)
                      </option>
                      <option value="foreign_citation">
                        Simulasi sitasi asing (R99)
                      </option>
                    </select>
                  </label>
                </div>
              )}
              <div className="chat-window">
                <ol
                  className="conversation-history"
                  aria-live="polite"
                  ref={chatHistoryRef}
                >
                  {conversationTurns.map((turn, index) => {
                    const turnKey = `${index}-${turn.turnId ?? turn.role}`
                    const activeCitationId = openedCitations[turnKey] ?? null
                    // Cocokkan sitasi hanya dengan snapshot sessionReviews (bukan drafts form).
                    const activeCitationReview = activeCitationId
                      ? sessionReviews.find(
                          (item) => item.review_id === activeCitationId,
                        )
                      : undefined

                    return (
                      <li className={`turn ${turn.role}`} key={turnKey}>
                        <strong>
                          {turn.role === 'user' ? 'Anda' : 'Review Insights'}
                        </strong>
                        {turn.topics && turn.topics.length > 0 && (
                          <span className="turn-theme">
                            {turn.source === 'facility_reports'
                              ? 'Laporan fasilitas'
                              : turn.source === 'mixed'
                                ? 'Ulasan dan fasilitas'
                                : 'Ulasan produk'}
                            {' · '}
                            {turn.topics.join(', ')}
                          </span>
                        )}
                        <p>{turn.content}</p>

                        {/* Render tombol sitasi setelah jawaban final diterima lewat event done. */}
                        {turn.role === 'assistant' &&
                          turn.supportingReviewIds &&
                          turn.supportingReviewIds.length > 0 && (
                            <div
                              className="citation-list"
                              aria-label="Sitasi ulasan sesi"
                            >
                              <span className="citation-label">Sitasi:</span>
                              {turn.supportingReviewIds.map((reviewId) => (
                                <button
                                  type="button"
                                  key={reviewId}
                                  className={
                                    activeCitationId === reviewId
                                      ? 'citation-button active'
                                      : 'citation-button'
                                  }
                                  onClick={() =>
                                    handleToggleCitation(turnKey, reviewId)
                                  }
                                >
                                  {reviewId}
                                </button>
                              ))}
                            </div>
                          )}

                        {/* Tampilkan isi ulasan asli dari sesi atau 'Evidence unavailable' bila tak ada. */}
                        {activeCitationId && (
                          <div
                            className="citation-drawer"
                            role="region"
                            aria-label={`Detail sitasi ${activeCitationId}`}
                          >
                            <strong>{activeCitationId}</strong>:{' '}
                            {activeCitationReview
                              ? activeCitationReview.text
                              : 'Evidence unavailable'}
                          </div>
                        )}
                      </li>
                    )
                  })}

                  {/* Tampilan jawaban sementara selama streaming, Stop, atau sebelum Retry. */}
                  {pendingTurn.status !== 'idle' && (
                    <li
                      className="turn assistant pending-turn"
                      aria-label="Jawaban sementara"
                    >
                      <div className="pending-turn-header">
                        <strong>Review Insights (sementara)</strong>
                        {pendingTurn.incomplete && (
                          <span className="status-badge badge-incomplete">
                            belum lengkap
                          </span>
                        )}
                      </div>
                      <p className="pending-question">
                        Pertanyaan: {pendingTurn.message}
                      </p>
                      <p>
                        {pendingTurn.partialText ||
                          (pendingTurn.status === 'connecting'
                            ? 'Menghubungkan stream percakapan…'
                            : '')}
                      </p>
                      {(pendingTurn.status === 'error' ||
                        pendingTurn.status === 'canceled') && (
                        <div className="pending-recovery">
                          {pendingTurn.errorMessage && (
                            <p className="error chat-error" role="alert">
                              {pendingTurn.errorMessage}
                            </p>
                          )}
                          <div className="form-actions">
                            {!pendingTurn.sessionNotFound && (
                              <button
                                type="button"
                                className="secondary-button"
                                onClick={handleRetryChatTurn}
                              >
                                Retry
                              </button>
                            )}
                            {pendingTurn.sessionNotFound && (
                              <button
                                type="button"
                                className="secondary-button"
                                onClick={startNewConversation}
                              >
                                Percakapan baru
                              </button>
                            )}
                          </div>
                        </div>
                      )}
                    </li>
                  )}
                </ol>
                {(conversationState.status === 'loading' || isChatStreaming) && (
                  <div className="chat-stream-bar">
                    <p className="chat-status" role="status" aria-live="polite">
                      {isChatStreaming
                        ? 'Menerima jawaban streaming…'
                        : 'Memulai sesi percakapan…'}
                    </p>
                    {isChatStreaming && (
                      <button
                        type="button"
                        className="danger-button"
                        onClick={handleStopChatStream}
                      >
                        Stop
                      </button>
                    )}
                  </div>
                )}
              </div>
              {conversationState.status === 'error' && (
                <div className="chat-error-box">
                  <p className="error chat-error" role="alert">
                    {conversationState.message}
                  </p>
                  {conversationState.sessionNotFound && (
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={startNewConversation}
                    >
                      Percakapan baru
                    </button>
                  )}
                </div>
              )}
              <form
                className="chat-composer"
                onSubmit={handleConversationSubmit}
              >
                <label className="visually-hidden" htmlFor="chat-question">
                  Pesan
                </label>
                <textarea
                  id="chat-question"
                  value={conversationQuestion}
                  onChange={(event) =>
                    setConversationQuestion(event.target.value)
                  }
                  disabled={
                    conversationState.status === 'loading' || isChatStreaming
                  }
                  rows={1}
                />
                <button
                  type="submit"
                  aria-label="Kirim pesan"
                  disabled={
                    conversationState.status === 'loading' || isChatStreaming
                  }
                >
                  {conversationState.status === 'loading' || isChatStreaming
                    ? '…'
                    : 'Kirim'}
                </button>
              </form>
            </section>
          </>
        )}

        {/* Panel metrik latensi & pembatalan menggunakan jam performance.now() tanpa teks ulasan. */}
        {latencyTrials.length > 0 && (
          <section className="metrics-panel" aria-label="Metrik UX dan latensi">
            <div className="preview-header">
              <h2>Metrik UX (performance.now)</h2>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setLatencyTrials([])}
                disabled={isBusy}
              >
                Reset metrik
              </button>
            </div>
            <div className="metrics-summary">
              <div className="metric-card">
                <span className="metric-label">Mode JSON (sukses: {jsonSuccessTrials.length})</span>
                <strong>Teks pertama: {formatMs(jsonMedianFirst)}</strong>
                <span>Selesai: {formatMs(jsonMedianComplete)}</span>
              </div>
              <div className="metric-card">
                <span className="metric-label">Mode Stream (sukses: {streamSuccessTrials.length})</span>
                <strong>Teks pertama: {formatMs(streamMedianFirst)}</strong>
                <span>Selesai: {formatMs(streamMedianComplete)}</span>
              </div>
              <div className="metric-card">
                <span className="metric-label">Tingkat pembatalan stream</span>
                <strong>{(cancellationRate * 100).toFixed(1)}%</strong>
                <span>
                  {streamCanceledCount} dibatalkan / {streamStartedCount} dimulai
                </span>
              </div>
            </div>
            <table className="metrics-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Mode</th>
                  <th>Status</th>
                  <th>First visible</th>
                  <th>Completion</th>
                </tr>
              </thead>
              <tbody>
                {latencyTrials.map((trial) => (
                  <tr key={trial.id}>
                    <td>{trial.id}</td>
                    <td>{trial.mode}</td>
                    <td>{trial.status}</td>
                    <td>{formatMs(trial.firstVisibleMs)}</td>
                    <td>{formatMs(trial.completionMs)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
      </section>
    </main>
  )
}

export default App
