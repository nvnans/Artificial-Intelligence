import { useState, type FormEvent } from 'react'
import { postInsights } from './api/insights'
import type { RequestState, ReviewInput } from './types'
import './App.css'

function App() {
  const [productId, setProductId] = useState('P-01')
  const [drafts, setDrafts] = useState([
    'Pengiriman cepat',
    'Kemasan rapi',
    'Paket terlambat',
  ])
  const [state, setState] = useState<RequestState>({ status: 'idle' })
  const [validationMessage, setValidationMessage] = useState('')

  const updateDraft = (index: number, value: string) => {
    setDrafts((current) =>
      current.map((draft, draftIndex) =>
        draftIndex === index ? value : draft,
      ),
    )
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setValidationMessage('')

    if (!productId.trim()) {
      setValidationMessage('Product ID tidak boleh kosong.')
      return
    }

    if (drafts.some((draft) => !draft.trim())) {
      setValidationMessage('Semua tiga ulasan harus diisi.')
      return
    }

    const reviews: ReviewInput[] = drafts.map((text, index) => ({
      review_id: `R0${index + 1}`,
      text: text.trim(),
    }))

    setState({ status: 'loading' })
    try {
      const data = await postInsights({
        product_id: productId.trim(),
        reviews,
      })
      setState({ status: 'success', data })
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

  return (
    <main className="page-shell">
      <section className="card">
        <h1>Review Insights</h1>
        <form onSubmit={handleSubmit} noValidate>
          <label>
            Product ID
            <input
              value={productId}
              onChange={(event) => setProductId(event.target.value)}
              disabled={state.status === 'loading'}
            />
          </label>

          {drafts.map((draft, index) => (
            <label key={`R0${index + 1}`}>
              R0{index + 1}
              <input
                value={draft}
                onChange={(event) => updateDraft(index, event.target.value)}
                disabled={state.status === 'loading'}
              />
            </label>
          ))}

          {validationMessage && (
            <p className="validation" role="alert">
              {validationMessage}
            </p>
          )}

          <button type="submit" disabled={state.status === 'loading'}>
            {state.status === 'loading' ? 'Menganalisis ulasan…' : 'Analisis'}
          </button>
        </form>

        {state.status === 'loading' && (
          <p className="status" role="status" aria-live="polite">
            Menganalisis ulasan…
          </p>
        )}

        {state.status === 'error' && (
          <p className="error" role="alert">
            {state.message}
          </p>
        )}

        {state.status === 'success' && (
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
        )}
      </section>
    </main>
  )
}

export default App
