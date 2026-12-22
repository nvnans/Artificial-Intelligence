import { useEffect, useRef, useState, type FormEvent } from 'react'
import { postConversation } from './api/conversation'
import { postInsights } from './api/insights'
import type {
  ConversationRequest,
  ConversationTurn,
  ConversationUiState,
  InsightRequest,
  RequestState,
} from './types'
import './App.css'

function App() {
  // Draft lokal tetap tersimpan saat request gagal agar pengguna bisa mencoba lagi.
  const [productId, setProductId] = useState('P-01')
  const [drafts, setDrafts] = useState([
    'Sejak pagi ini lampu di Ruang Rapat Melati tidak menyala. Sakelar sudah dicoba beberapa kali, tetapi lampu tetap mati, sementara lampu di lorong luar masih menyala. Ruangan menjadi cukup gelap untuk dipakai rapat. Belum ada yang membongkar sakelar atau panel listrik; mohon petugas memeriksa sumber gangguannya sebelum jadwal rapat berikutnya.',
    'Di Ruang Rapat Melati terlihat rembesan air di bagian plafon dekat meja rapat. Awalnya hanya tampak noda lembap, tetapi semakin siang terlihat tetesan kecil. Saya tidak tahu apakah sumbernya dari pipa atau bagian atap, jadi belum berani menyimpulkan penyebabnya. Mohon dicek agar area dan peralatan di bawahnya tidak terkena air.',
    'Plafon di Ruang Rapat Melati tampak bocor dan airnya sudah menetes ke meja. Saya memindahkan dokumen yang ada di sana supaya tidak basah, tetapi permukaan meja masih lembap dan tetesan terus muncul saat saya meninggalkan ruangan. Saya belum tahu sumber kebocorannya. Mohon petugas memeriksa plafon dan mengamankan area sebelum ruangan dipakai lagi.',
  ])
  const [state, setState] = useState<RequestState>({ status: 'idle' })
  const [validationMessage, setValidationMessage] = useState('')
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [conversationQuestion, setConversationQuestion] = useState('')
  const [conversationTurns, setConversationTurns] = useState<ConversationTurn[]>([])
  const [conversationState, setConversationState] =
    useState<ConversationUiState>({ status: 'idle' })
  const chatHistoryRef = useRef<HTMLOListElement>(null)

  useEffect(() => {
    const history = chatHistoryRef.current
    if (history) {
      history.scrollTop = history.scrollHeight
    }
  }, [conversationTurns, conversationState.status])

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
    // Perubahan sumber ulasan membatalkan sesi agar context lama tidak tercampur.
    setSessionId(null)
    setConversationTurns([])
    setConversationState({ status: 'idle' })
    setState({ status: 'idle' })
  }

  const buildInsightRequest = (): InsightRequest => ({
    product_id: productId.trim(),
    reviews: drafts.map((text, index) => ({
      review_id: `R0${index + 1}`,
      text: text.trim(),
    })),
  })

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setValidationMessage('')

    // Validasi sebelum fetch untuk mencegah request yang pasti ditolak backend.
    if (!productId.trim()) {
      setValidationMessage('Product ID tidak boleh kosong.')
      return
    }

    if (drafts.some((draft) => !draft.trim())) {
      setValidationMessage('Semua tiga ulasan harus diisi.')
      return
    }

    // Status loading menonaktifkan submit ganda; hasil masuk ke success atau error.
    setState({ status: 'loading' })
    try {
      const data = await postInsights(buildInsightRequest())
      setState({ status: 'success', data })
      setSessionId(null)
      setConversationTurns([])
      setConversationState({ status: 'idle' })
    } catch (error) {
      setState({
        status: 'error',
        message:
          error instanceof Error
            ? error.message
            : 'Analisis gagal. Silakan coba lagi.',
      })
    }
  }

  const startNewConversation = () => {
    // Keep the validated one-shot analysis, but begin a fresh server-side session.
    setSessionId(null)
    setConversationTurns([])
    setConversationQuestion('')
    setConversationState({ status: 'idle' })
  }

  const handleConversationSubmit = async (
    event: FormEvent<HTMLFormElement>,
  ) => {
    event.preventDefault()
    if (state.status !== 'success') {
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
    const request: ConversationRequest = {
      session_id: sessionId,
      message: userMessage,
    }
    if (sessionId === null) {
      request.context = buildInsightRequest()
    }

    setConversationState({ status: 'loading' })
    try {
      const data = await postConversation(request)
      setSessionId(data.session_id)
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
      setConversationState({
        status: 'error',
        message:
          error instanceof Error
            ? error.message
            : 'Percakapan gagal. Silakan coba lagi.',
      })
    }
  }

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
              disabled={
                state.status === 'loading' ||
                conversationState.status === 'loading'
              }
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
                disabled={
                  state.status === 'loading' ||
                  conversationState.status === 'loading'
                }
              />
            </label>
          ))}

          {validationMessage && (
            <p className="validation" role="alert">
              {validationMessage}
            </p>
          )}

          <button
            type="submit"
            disabled={
              state.status === 'loading' ||
              conversationState.status === 'loading'
            }
          >
            {state.status === 'loading' ? 'Menganalisis ulasan…' : 'Analisis'}
          </button>
        </form>

        {/* Umumkan proses ke pembaca layar dan cegah submit berulang. */}
        {state.status === 'loading' && (
          <p className="status" role="status" aria-live="polite">
            Menganalisis ulasan…
          </p>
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
                Status: <strong>{state.data.summary_status}</strong>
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
              <div className="chat-window">
                <ol
                  className="conversation-history"
                  aria-live="polite"
                  ref={chatHistoryRef}
                >
                  {conversationTurns.map((turn, index) => (
                    <li className={`turn ${turn.role}`} key={`${index}-${turn.role}`}>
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
                    </li>
                  ))}
                </ol>
                {conversationState.status === 'loading' && (
                  <p className="chat-status" role="status" aria-live="polite">
                    Sedang mengetik…
                  </p>
                )}
              </div>
              {conversationState.status === 'error' && (
                <p className="error chat-error" role="alert">
                  {conversationState.message}
                </p>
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
                  disabled={conversationState.status === 'loading'}
                  rows={1}
                />
                <button
                  type="submit"
                  aria-label="Kirim pesan"
                  disabled={conversationState.status === 'loading'}
                >
                  {conversationState.status === 'loading' ? '…' : 'Kirim'}
                </button>
              </form>
            </section>
          </>
        )}
      </section>
    </main>
  )
}

export default App
