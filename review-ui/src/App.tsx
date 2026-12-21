import { useState, type FormEvent } from 'react'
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
    'Pengiriman cepat',
    'Kemasan rapi',
    'Paket terlambat',
  ])
  const [state, setState] = useState<RequestState>({ status: 'idle' })
  const [validationMessage, setValidationMessage] = useState('')
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [selectedTheme, setSelectedTheme] = useState('')
  const [conversationQuestion, setConversationQuestion] = useState('')
  const [conversationTurns, setConversationTurns] = useState<ConversationTurn[]>([])
  const [conversationState, setConversationState] =
    useState<ConversationUiState>({ status: 'idle' })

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
      setSelectedTheme(data.themes[0]?.name ?? '')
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
    if (!selectedTheme) {
      setConversationState({
        status: 'error',
        message: 'Pilih tema yang akan dibahas terlebih dahulu.',
      })
      return
    }

    const userMessage = conversationQuestion.trim()
    // Nama tema eksplisit menjaga working state selaras dengan pilihan pengguna.
    const message = `Tema pilihan: ${selectedTheme}. ${userMessage}`
    const request: ConversationRequest = {
      session_id: sessionId,
      message,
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
        { role: 'user', content: userMessage, theme: selectedTheme },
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
              <input
                value={draft}
                onChange={(event) => updateDraft(index, event.target.value)}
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
              <p className="conversation-help">
                Pilih tema dan tanyakan bukti atau penjelasan. Sesi baru mengirim
                ulang context ulasan yang sedang ditampilkan.
              </p>
              <form onSubmit={handleConversationSubmit}>
                <label>
                  Tema yang dibahas
                  <select
                    value={selectedTheme}
                    onChange={(event) => setSelectedTheme(event.target.value)}
                    disabled={
                      conversationState.status === 'loading' ||
                      state.data.themes.length === 0
                    }
                  >
                    {state.data.themes.map((theme) => (
                      <option key={theme.name} value={theme.name}>
                        {theme.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Pertanyaan
                  <textarea
                    value={conversationQuestion}
                    onChange={(event) =>
                      setConversationQuestion(event.target.value)
                    }
                    placeholder="Contoh: Ulasan mana yang mendukung tema itu?"
                    disabled={conversationState.status === 'loading'}
                  />
                </label>
                {conversationState.status === 'error' && (
                  <p className="error" role="alert">
                    {conversationState.message}
                  </p>
                )}
                {conversationState.status === 'loading' && (
                  <p className="status" role="status" aria-live="polite">
                    Memproses percakapan…
                  </p>
                )}
                <button
                  type="submit"
                  disabled={
                    conversationState.status === 'loading' ||
                    state.data.themes.length === 0
                  }
                >
                  {conversationState.status === 'loading'
                    ? 'Mengirim…'
                    : 'Kirim pertanyaan'}
                </button>
              </form>

              {conversationTurns.length > 0 && (
                <ol className="conversation-history" aria-live="polite">
                  {conversationTurns.map((turn, index) => (
                    <li className={`turn ${turn.role}`} key={`${index}-${turn.role}`}>
                      <strong>
                        {turn.role === 'user' ? 'Anda' : 'Review Insights'}
                      </strong>
                      {turn.theme && (
                        <span className="turn-theme">Tema: {turn.theme}</span>
                      )}
                      <p>{turn.content}</p>
                    </li>
                  ))}
                </ol>
              )}
            </section>
          </>
        )}
      </section>
    </main>
  )
}

export default App
