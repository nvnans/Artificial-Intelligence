import json
from datetime import datetime, timedelta, timezone
from typing import cast
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.conversation import (
    ConversationContext,
    ConversationReply,
    ConversationSession,
    SimulatedConversationResponder,
)
from app.main import SimulatedFixtureProvider, app, get_conversation_user_id
from app.services.insights import ReviewInsightsService


class CountingSimulatedResponder:
    """Membungkus SimulatedConversationResponder untuk menghitung pemanggilan nyata saat uji Retry."""

    def __init__(self) -> None:
        self._inner = SimulatedConversationResponder()
        self.calls = 0

    def generate(self, context: ConversationContext) -> ConversationReply:
        self.calls += 1
        return self._inner.generate(context)


@pytest.fixture
def stream_chat_client() -> tuple[TestClient, CountingSimulatedResponder]:
    """Menyiapkan TestClient terisolasi dengan fixture tema Pengiriman dan responder deterministik."""
    original_service = app.state.insights_service
    original_responder = app.state.conversation_responder
    original_sessions = app.state.conversation_sessions
    original_overrides = dict(app.dependency_overrides)

    counting_responder = CountingSimulatedResponder()
    app.state.insights_service = ReviewInsightsService(
        provider=SimulatedFixtureProvider(delay_s=0.0)
    )
    app.state.conversation_responder = counting_responder
    app.state.conversation_sessions = {}

    try:
        yield TestClient(app), counting_responder
    finally:
        app.state.insights_service = original_service
        app.state.conversation_responder = original_responder
        app.state.conversation_sessions = original_sessions
        app.dependency_overrides = original_overrides


def _start_shipping_session(client: TestClient) -> str:
    """Membuat sesi awal dengan tema Pengiriman (R01, R03) dan Kemasan (R02)."""
    res = client.post(
        "/api/v1/review-insights/conversation",
        json={
            "session_id": None,
            "message": "Ringkas tema ulasan produk ini.",
            "context": {
                "product_id": "P-01",
                "reviews": [
                    {"review_id": "R01", "text": "Pengiriman cepat dan kurir ramah."},
                    {"review_id": "R02", "text": "Kemasan rapi dan aman."},
                    {"review_id": "R03", "text": "Paket pengiriman sempat terlambat satu hari."},
                ],
            },
        },
    )
    assert res.status_code == 200
    return str(res.json()["session_id"])


def test_conversation_stream_rejects_invalid_input_422_and_missing_session_404(
    stream_chat_client: tuple[TestClient, CountingSimulatedResponder],
) -> None:
    """Input invalid mendapat 422 dan sesi tak dikenal/kedaluwarsa/asing mendapat 404 sebelum stream."""
    client, _ = stream_chat_client
    session_id = _start_shipping_session(client)
    turn_id = str(uuid4())

    # 1. Message kosong setelah trim -> HTTP 422
    blank_res = client.post(
        "/api/v1/review-insights/conversation/stream",
        json={"session_id": session_id, "turn_id": turn_id, "message": "   "},
    )
    assert blank_res.status_code == 422

    # 2. session_id bukan UUID valid -> HTTP 422
    bad_uuid_res = client.post(
        "/api/v1/review-insights/conversation/stream",
        json={"session_id": "bukan-uuid", "turn_id": turn_id, "message": "Halo"},
    )
    assert bad_uuid_res.status_code == 422

    # 3. UUID sesi tidak dikenal -> HTTP 404
    unknown_res = client.post(
        "/api/v1/review-insights/conversation/stream",
        json={"session_id": str(uuid4()), "turn_id": turn_id, "message": "Jelaskan tema Pengiriman"},
    )
    assert unknown_res.status_code == 404

    # 4. Sesi milik pengguna lain -> HTTP 404
    app.dependency_overrides[get_conversation_user_id] = lambda: "other-user"
    foreign_owner_res = client.post(
        "/api/v1/review-insights/conversation/stream",
        json={"session_id": session_id, "turn_id": turn_id, "message": "Jelaskan tema Pengiriman"},
    )
    assert foreign_owner_res.status_code == 404

    # 5. Sesi kedaluwarsa -> HTTP 404
    app.dependency_overrides[get_conversation_user_id] = lambda: "local-demo-user"
    session = cast(ConversationSession, app.state.conversation_sessions[session_id])
    session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    expired_res = client.post(
        "/api/v1/review-insights/conversation/stream",
        json={"session_id": session_id, "turn_id": turn_id, "message": "Jelaskan tema Pengiriman"},
    )
    assert expired_res.status_code == 404


def test_two_followups_with_same_session_uuid_preserve_active_topic_and_citations(
    stream_chat_client: tuple[TestClient, CountingSimulatedResponder],
) -> None:
    """Dua pertanyaan lanjutan memakai session_id sama mempertahankan tema aktif dan sitasi valid."""
    client, _ = stream_chat_client
    session_id = _start_shipping_session(client)

    turn1_id = str(uuid4())
    with client.stream(
        "POST",
        "/api/v1/review-insights/conversation/stream?delay_s=0",
        json={
            "session_id": session_id,
            "turn_id": turn1_id,
            "message": "Jelaskan tema Pengiriman",
        },
    ) as res1:
        assert res1.status_code == 200
        assert res1.headers["content-type"].startswith("application/x-ndjson")
        events1 = [json.loads(line) for line in res1.iter_lines() if line.strip()]

    assert events1[0] == {"type": "start", "turn_id": turn1_id}
    assert len([ev for ev in events1 if ev["type"] == "delta"]) >= 2
    assert events1[-1] == {
        "type": "done",
        "turn_id": turn1_id,
        "supporting_review_ids": ["R01", "R03"],
    }

    # Pertanyaan lanjutan kedua memakai rujukan "tema itu" -> harus mengarah ke tema aktif Pengiriman.
    turn2_id = str(uuid4())
    with client.stream(
        "POST",
        "/api/v1/review-insights/conversation/stream?delay_s=0",
        json={
            "session_id": session_id,
            "turn_id": turn2_id,
            "message": "Ulasan mana yang mendukung tema itu?",
        },
    ) as res2:
        assert res2.status_code == 200
        events2 = [json.loads(line) for line in res2.iter_lines() if line.strip()]

    assert events2[0] == {"type": "start", "turn_id": turn2_id}
    assert events2[-1] == {
        "type": "done",
        "turn_id": turn2_id,
        "supporting_review_ids": ["R01", "R03"],
    }
    full_reply2 = "".join(ev["text"] for ev in events2 if ev["type"] == "delta")
    assert "Pengiriman" in full_reply2


def test_unclear_reference_asks_clarification_with_empty_citations(
    stream_chat_client: tuple[TestClient, CountingSimulatedResponder],
) -> None:
    """Rujukan yang belum jelas meminta klarifikasi dan mengirim daftar sitasi kosong."""
    client, _ = stream_chat_client
    session_id = _start_shipping_session(client)
    turn_id = str(uuid4())

    with client.stream(
        "POST",
        "/api/v1/review-insights/conversation/stream?delay_s=0",
        json={
            "session_id": session_id,
            "turn_id": turn_id,
            "message": "Bagaimana soal bagian yang tadi?",
        },
    ) as res:
        assert res.status_code == 200
        events = [json.loads(line) for line in res.iter_lines() if line.strip()]

    assert events[-1] == {
        "type": "done",
        "turn_id": turn_id,
        "supporting_review_ids": [],
    }


def test_foreign_citation_emits_error_and_leaves_history_unchanged(
    stream_chat_client: tuple[TestClient, CountingSimulatedResponder],
) -> None:
    """ID sitasi asing (R99) ditolak sebelum done, mengirim error, dan tidak menyimpan riwayat."""
    client, _ = stream_chat_client
    session_id = _start_shipping_session(client)
    session = cast(ConversationSession, app.state.conversation_sessions[session_id])
    history_before = list(session.history)

    turn_id = str(uuid4())
    with client.stream(
        "POST",
        "/api/v1/review-insights/conversation/stream?simulate=foreign_citation&delay_s=0",
        json={
            "session_id": session_id,
            "turn_id": turn_id,
            "message": "Jelaskan tema Pengiriman",
        },
    ) as res:
        assert res.status_code == 200
        events = [json.loads(line) for line in res.iter_lines() if line.strip()]

    assert events[0] == {"type": "start", "turn_id": turn_id}
    assert events[-1]["type"] == "error"
    assert all(ev["type"] != "done" for ev in events)
    assert session.history == history_before


def test_simulation_1_fail_before_save_then_retry_same_turn_id(
    stream_chat_client: tuple[TestClient, CountingSimulatedResponder],
) -> None:
    """Simulasi 1: putus sebelum riwayat disimpan -> Retry dengan turn_id sama menghasilkan 1 pasangan final."""
    client, _ = stream_chat_client
    session_id = _start_shipping_session(client)
    session = cast(ConversationSession, app.state.conversation_sessions[session_id])
    initial_len = len(session.history)
    turn_id = str(uuid4())
    message = "Jelaskan tema Pengiriman"

    # Percobaan 1: putus sebelum disimpan
    with client.stream(
        "POST",
        "/api/v1/review-insights/conversation/stream?simulate=fail_before_save&delay_s=0",
        json={"session_id": session_id, "turn_id": turn_id, "message": message},
    ) as res_fail:
        assert res_fail.status_code == 200
        fail_events = [json.loads(line) for line in res_fail.iter_lines() if line.strip()]

    assert fail_events[-1]["type"] == "error"
    assert len(session.history) == initial_len

    # Percobaan 2 (Retry dengan session_id, turn_id, dan message yang sama)
    with client.stream(
        "POST",
        "/api/v1/review-insights/conversation/stream?simulate=ok&delay_s=0",
        json={"session_id": session_id, "turn_id": turn_id, "message": message},
    ) as res_retry:
        assert res_retry.status_code == 200
        retry_events = [json.loads(line) for line in res_retry.iter_lines() if line.strip()]

    assert retry_events[-1] == {
        "type": "done",
        "turn_id": turn_id,
        "supporting_review_ids": ["R01", "R03"],
    }
    # Pastikan tepat satu pasangan pesan (user + assistant) ditambahkan.
    assert len(session.history) == initial_len + 2


def test_simulation_2_drop_after_save_then_retry_replays_without_calling_responder(
    stream_chat_client: tuple[TestClient, CountingSimulatedResponder],
) -> None:
    """Simulasi 2: server sudah menyimpan jawaban tapi done hilang -> Retry replay tanpa memanggil responder."""
    client, responder = stream_chat_client
    session_id = _start_shipping_session(client)
    session = cast(ConversationSession, app.state.conversation_sessions[session_id])
    initial_len = len(session.history)
    calls_after_init = responder.calls
    turn_id = str(uuid4())
    message = "Jelaskan tema Pengiriman"

    # Percobaan 1: server menyimpan jawaban final, tetapi menutup koneksi tanpa mengirim event done
    with client.stream(
        "POST",
        "/api/v1/review-insights/conversation/stream?simulate=drop_after_save&delay_s=0",
        json={"session_id": session_id, "turn_id": turn_id, "message": message},
    ) as res_drop:
        assert res_drop.status_code == 200
        drop_events = [json.loads(line) for line in res_drop.iter_lines() if line.strip()]

    assert all(ev["type"] != "done" for ev in drop_events)
    assert len(session.history) == initial_len + 2
    assert responder.calls == calls_after_init + 1

    # Percobaan 2 (Retry): harus memutar ulang jawaban tersimpan tanpa memanggil responder atau menduplikasi history
    with client.stream(
        "POST",
        "/api/v1/review-insights/conversation/stream?simulate=ok&delay_s=0",
        json={"session_id": session_id, "turn_id": turn_id, "message": message},
    ) as res_retry:
        assert res_retry.status_code == 200
        retry_events = [json.loads(line) for line in res_retry.iter_lines() if line.strip()]

    assert retry_events[0] == {"type": "start", "turn_id": turn_id}
    assert retry_events[-1] == {
        "type": "done",
        "turn_id": turn_id,
        "supporting_review_ids": ["R01", "R03"],
    }
    assert responder.calls == calls_after_init + 1
    assert len(session.history) == initial_len + 2


def test_409_when_session_busy_or_turn_id_reused_with_different_message(
    stream_chat_client: tuple[TestClient, CountingSimulatedResponder],
) -> None:
    """Sesi aktif memproses turn atau turn_id dipakai ulang dengan pesan beda mengembalikan 409."""
    client, _ = stream_chat_client
    session_id = _start_shipping_session(client)
    session = cast(ConversationSession, app.state.conversation_sessions[session_id])

    # 1. Simulasikan sesi masih memproses turn lain -> HTTP 409 dengan pesan tunggu
    session.active_turn_id = str(uuid4())
    busy_res = client.post(
        "/api/v1/review-insights/conversation/stream",
        json={
            "session_id": session_id,
            "turn_id": str(uuid4()),
            "message": "Jelaskan tema Pengiriman",
        },
    )
    assert busy_res.status_code == 409
    assert "tunggu" in busy_res.json()["detail"].lower()

    # Lepaskan lock dan jalankan satu turn sukses
    session.active_turn_id = None
    turn_id = str(uuid4())
    with client.stream(
        "POST",
        "/api/v1/review-insights/conversation/stream?delay_s=0",
        json={
            "session_id": session_id,
            "turn_id": turn_id,
            "message": "Jelaskan tema Pengiriman",
        },
    ) as ok_res:
        assert ok_res.status_code == 200
        _ = list(ok_res.iter_lines())

    # 2. Gunakan turn_id yang sama dengan pesan berbeda -> HTTP 409
    mismatch_res = client.post(
        "/api/v1/review-insights/conversation/stream",
        json={
            "session_id": session_id,
            "turn_id": turn_id,
            "message": "Pertanyaan yang berbeda sama sekali",
        },
    )
    assert mismatch_res.status_code == 409
