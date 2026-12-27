import assert from 'node:assert/strict'
import test from 'node:test'
import {
  consumeNdjsonReader,
  streamConversationTurn,
  streamInsightsPreview,
} from '../src/api/stream.ts'

// Helper membuat ReadableStreamDefaultReader dari potongan byte UTF-8 terkontrol.
function readerFromChunks(chunks) {
  const encoder = new TextEncoder()
  const stream = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(
          typeof chunk === 'string' ? encoder.encode(chunk) : chunk,
        )
      }
      controller.close()
    },
  })
  return stream.getReader()
}

test('stream sukses: menerima start, beberapa delta, dan done secara berurutan', async () => {
  const reader = readerFromChunks([
    '{"type":"start"}\n',
    '{"type":"delta","text":"Tema pengiriman: "}\n',
    '{"type":"delta","text":"pengiriman cepat."}\n',
    '{"type":"done"}\n',
  ])
  const events = []
  const summary = await consumeNdjsonReader(reader, (ev) => events.push(ev))

  assert.equal(summary.completedWithDone, true)
  assert.equal(summary.errorEventMessage, undefined)
  assert.deepEqual(events, [
    { type: 'start' },
    { type: 'delta', text: 'Tema pengiriman: ' },
    { type: 'delta', text: 'pengiriman cepat.' },
    { type: 'done' },
  ])
})

test('batas chunk berubah: baris terbelah ke dua chunk, UTF-8 terbelah, dan banyak baris dalam satu chunk', async () => {
  const encoder = new TextEncoder()
  // Karakter UTF-8 multi-byte ("…") sengaja dibelah di tengah byte antara dua chunk.
  const fullLine = '{"type":"delta","text":"Pengiriman… "}\n'
  const bytes = encoder.encode(fullLine)
  const splitPoint = fullLine.indexOf('…') + 1

  const reader = readerFromChunks([
    '{"type":"start"}\n{"type":"de',
    'lta","text":"Awal: "}\n',
    bytes.slice(0, splitPoint),
    bytes.slice(splitPoint),
    '{"type":"delta","text":"Akhir."}\n{"type":"done"}\n',
  ])

  const events = []
  const summary = await consumeNdjsonReader(reader, (ev) => events.push(ev))

  assert.equal(summary.completedWithDone, true)
  assert.deepEqual(events, [
    { type: 'start' },
    { type: 'delta', text: 'Awal: ' },
    { type: 'delta', text: 'Pengiriman… ' },
    { type: 'delta', text: 'Akhir.' },
    { type: 'done' },
  ])
})

test('potongan JSON tidak lengkap saat stream berakhir harus memicu error', async () => {
  const reader = readerFromChunks([
    '{"type":"start"}\n',
    '{"type":"delta","text":"Bagian awal"}\n',
    '{"type":"del',
  ])
  const events = []

  await assert.rejects(
    () => consumeNdjsonReader(reader, (ev) => events.push(ev)),
    SyntaxError,
  )
  assert.equal(events.length, 2)
})

test('stream putus tanpa event done tidak dianggap complete', async () => {
  const reader = readerFromChunks([
    '{"type":"start"}\n',
    '{"type":"delta","text":"Potongan teks"}\n',
  ])
  const events = []
  const summary = await consumeNdjsonReader(reader, (ev) => events.push(ev))

  assert.equal(summary.completedWithDone, false)
  assert.equal(events.length, 2)
})

test('event error dan pembatalan AbortController ditangani sesuai state machine', async () => {
  const originalFetch = globalThis.fetch
  try {
    // 1. Simulasi event error setelah satu delta tiba
    globalThis.fetch = async () =>
      new Response(
        new ReadableStream({
          start(controller) {
            const enc = new TextEncoder()
            controller.enqueue(enc.encode('{"type":"start"}\n'))
            controller.enqueue(enc.encode('{"type":"delta","text":"Sebagian "}\n'))
            controller.enqueue(
              enc.encode(
                '{"type":"error","message":"Preview terhenti. Silakan coba lagi."}\n',
              ),
            )
            controller.close()
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/x-ndjson' } },
      )

    let received = ''
    let errorMsg = ''
    await streamInsightsPreview(
      { product_id: 'P-01', reviews: [{ review_id: 'R01', text: 'Bagus' }] },
      {
        signal: new AbortController().signal,
        onDelta: (t) => {
          received += t
        },
        onDone: () => assert.fail('Tidak boleh selesai sukses'),
        onError: (msg) => {
          errorMsg = msg
        },
        onCancel: () => assert.fail('Tidak boleh canceled'),
      },
    )
    assert.equal(received, 'Sebagian ')
    assert.equal(errorMsg, 'Preview terhenti. Silakan coba lagi.')

    // 2. Simulasi pembatalan pengguna via AbortController
    const abortController = new AbortController()
    globalThis.fetch = (_url, init) =>
      new Promise((_resolve, reject) => {
        init.signal.addEventListener('abort', () => {
          reject(new DOMException('Aborted', 'AbortError'))
        })
      })

    let canceled = false
    const promise = streamInsightsPreview(
      { product_id: 'P-01', reviews: [{ review_id: 'R01', text: 'Bagus' }] },
      {
        signal: abortController.signal,
        onDelta: () => { },
        onDone: () => assert.fail('Tidak boleh selesai sukses'),
        onError: () => assert.fail('Abort tidak boleh dianggap network error'),
        onCancel: () => {
          canceled = true
        },
      },
    )
    abortController.abort()
    await promise
    assert.equal(canceled, true)
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('streamConversationTurn: sukses dengan sitasi, 409 conflict, 404 session missing, dan Stop AbortController', async () => {
  const originalFetch = globalThis.fetch
  const turnId = 'bbec1222-6639-4fd4-a51b-eafd800d190a'
  const reqPayload = {
    session_id: '11111111-1111-4111-8111-111111111111',
    turn_id: turnId,
    message: 'Jelaskan tema Pengiriman',
  }

  try {
    // 1. Alur sukses: start -> 2 delta -> done dengan supporting_review_ids
    globalThis.fetch = async () =>
      new Response(
        new ReadableStream({
          start(controller) {
            const enc = new TextEncoder()
            controller.enqueue(
              enc.encode(`{"type":"start","turn_id":"${turnId}"}\n`),
            )
            controller.enqueue(
              enc.encode('{"type":"delta","text":"Dua ulasan membahas "}\n'),
            )
            controller.enqueue(
              enc.encode('{"type":"delta","text":"kecepatan pengiriman."}\n'),
            )
            controller.enqueue(
              enc.encode(
                `{"type":"done","turn_id":"${turnId}","supporting_review_ids":["R01","R03"]}\n`,
              ),
            )
            controller.close()
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/x-ndjson' } },
      )

    let text = ''
    let doneIds = []
    await streamConversationTurn(reqPayload, {
      signal: new AbortController().signal,
      onDelta: (chunk) => {
        text += chunk
      },
      onDone: (_id, ids) => {
        doneIds = ids
      },
      onError: () => assert.fail('Tidak boleh error'),
      onCancel: () => assert.fail('Tidak boleh cancel'),
      onSessionNotFound: () => assert.fail('Tidak boleh 404'),
      onConflict: () => assert.fail('Tidak boleh 409'),
    })
    assert.equal(text, 'Dua ulasan membahas kecepatan pengiriman.')
    assert.deepEqual(doneIds, ['R01', 'R03'])

    // 2. HTTP 409 conflict
    globalThis.fetch = async () =>
      new Response(
        JSON.stringify({ detail: 'Harap tunggu giliran aktif selesai.' }),
        { status: 409, headers: { 'Content-Type': 'application/json' } },
      )
    let conflictMsg = ''
    await streamConversationTurn(reqPayload, {
      signal: new AbortController().signal,
      onDelta: () => { },
      onDone: () => assert.fail('Tidak boleh done'),
      onError: () => assert.fail('409 harus masuk onConflict'),
      onCancel: () => assert.fail('Tidak boleh cancel'),
      onSessionNotFound: () => assert.fail('Tidak boleh 404'),
      onConflict: (msg) => {
        conflictMsg = msg
      },
    })
    assert.equal(conflictMsg, 'Harap tunggu giliran aktif selesai.')

    // 3. HTTP 404 session not found
    globalThis.fetch = async () => new Response('{}', { status: 404 })
    let notFoundTriggered = false
    await streamConversationTurn(reqPayload, {
      signal: new AbortController().signal,
      onDelta: () => { },
      onDone: () => assert.fail('Tidak boleh done'),
      onError: () => assert.fail('404 harus masuk onSessionNotFound'),
      onCancel: () => assert.fail('Tidak boleh cancel'),
      onSessionNotFound: () => {
        notFoundTriggered = true
      },
      onConflict: () => assert.fail('Tidak boleh 409'),
    })
    assert.equal(notFoundTriggered, true)
  } finally {
    globalThis.fetch = originalFetch
  }
})
