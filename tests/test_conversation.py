import json
from datetime import datetime, timedelta, timezone
from typing import cast

import pytest
from fastapi.testclient import TestClient

from app.conversation import ConversationContext, ConversationSession
from app.main import app, get_conversation_user_id
from app.schemas import InsightRequest
from app.services.insights import ReviewInsightsService


THEMES = [
    {"name": "Pengiriman", "supporting_review_ids": ["R01", "R03"]},
    {"name": "Kemasan", "supporting_review_ids": ["R02"]},
]


class FakeLLM:
    """Provider deterministik agar tes tidak bergantung pada layanan eksternal."""

    def generate(self, _payload: InsightRequest) -> str:
        return json.dumps({"themes": THEMES})


class RecordingResponder:
    """Simpan context yang benar-benar diteruskan ke pembalas sesi."""

    def __init__(self) -> None:
        self.contexts: list[ConversationContext] = []
        self.fail = False

    def generate(self, context: ConversationContext) -> str:
        if self.fail:
            raise RuntimeError("Responder unavailable")
        self.contexts.append(context)
        clarification = context["clarification"]
        if clarification:
            return clarification
        theme = context["active_state"]["active_theme"]
        evidence = context["active_state"]["evidence_ids"]
        return f"{theme}: {', '.join(evidence)}"


@pytest.fixture
def client_and_responder():
    """Isolasi penyimpanan sesi dan dependency aplikasi di antara tes."""
    original_service = app.state.insights_service
    original_sessions = app.state.conversation_sessions
    original_responder = app.state.conversation_responder
    original_overrides = app.dependency_overrides.copy()
    responder = RecordingResponder()
    app.state.insights_service = ReviewInsightsService(provider=FakeLLM())
    app.state.conversation_sessions = {}
    app.state.conversation_responder = responder
    try:
        yield TestClient(app, raise_server_exceptions=False), responder
    finally:
        app.state.insights_service = original_service
        app.state.conversation_sessions = original_sessions
        app.state.conversation_responder = original_responder
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original_overrides)


def first_turn(message: str = "Jelaskan tema Pengiriman.") -> dict[str, object]:
    return {
        "session_id": None,
        "message": message,
        "context": {
            "product_id": "P-01",
            "reviews": [
                {"review_id": "R01", "text": "Pesanan cepat sampai."},
                {"review_id": "R02", "text": "Kotak tidak rusak."},
                {"review_id": "R03", "text": "Pengiriman terlambat."},
            ],
        },
    }


def test_two_turn_conversation_reuses_session_and_theme_state(client_and_responder) -> None:
    client, responder = client_and_responder

    first = client.post(
        "/api/v1/review-insights/conversation", json=first_turn()
    )
    assert first.status_code == 200
    session_id = first.json()["session_id"]

    second = client.post(
        "/api/v1/review-insights/conversation",
        json={
            "session_id": session_id,
            "message": "Tunjukkan bukti tema Pengiriman.",
        },
    )

    assert second.status_code == 200
    assert second.json()["session_id"] == session_id
    context = responder.contexts[-1]
    assert context["active_state"] == {
        "active_theme": "Pengiriman",
        "evidence_ids": ["R01", "R03"],
    }
    session = app.state.conversation_sessions[session_id]
    assert [turn["role"] for turn in session.history] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]


def test_new_session_requires_context_and_followup_rejects_context(
    client_and_responder,
) -> None:
    client, _ = client_and_responder
    endpoint = "/api/v1/review-insights/conversation"

    missing_context = client.post(
        endpoint, json={"session_id": None, "message": "Pengiriman"}
    )
    assert missing_context.status_code == 422

    first = client.post(endpoint, json=first_turn())
    assert first.status_code == 200
    followup_with_context = client.post(
        endpoint,
        json={
            "session_id": first.json()["session_id"],
            "message": "Lanjut Pengiriman.",
            "context": first_turn()["context"],
        },
    )
    assert followup_with_context.status_code == 422

    blank_message = client.post(endpoint, json={**first_turn(), "message": "   "})
    assert blank_message.status_code == 422


def test_ambiguous_theme_requests_clarification_without_guessing(
    client_and_responder,
) -> None:
    client, responder = client_and_responder
    response = client.post(
        "/api/v1/review-insights/conversation",
        json=first_turn("Bandingkan tema Pengiriman dan Kemasan."),
    )

    assert response.status_code == 200
    assert "belum jelas" in response.json()["reply"]
    context = responder.contexts[0]
    assert context["active_state"]["active_theme"] is None
    assert context["clarification"] is not None
    assert [item["review_id"] for item in context["evidence"]] == [
        "R01",
        "R03",
        "R02",
    ]


def test_context_keeps_two_recent_pairs_and_summarizes_validated_state(
    client_and_responder,
) -> None:
    client, responder = client_and_responder
    first = client.post(
        "/api/v1/review-insights/conversation", json=first_turn()
    )
    session_id = first.json()["session_id"]

    for turn_number in range(2, 5):
        response = client.post(
            "/api/v1/review-insights/conversation",
            json={
                "session_id": session_id,
                "message": f"Pertanyaan {turn_number} tentang Pengiriman.",
            },
        )
        assert response.status_code == 200

    context = responder.contexts[-1]
    assert len(context["history"]) == 4
    assert [turn["role"] for turn in context["history"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert context["summary"] == (
        "Tema aktif: Pengiriman; ID bukti tervalidasi: R01, R03."
    )


def test_foreign_expired_and_unknown_sessions_return_not_found(client_and_responder) -> None:
    client, _ = client_and_responder
    endpoint = "/api/v1/review-insights/conversation"
    started = client.post(endpoint, json=first_turn())
    session_id = started.json()["session_id"]

    app.dependency_overrides[get_conversation_user_id] = lambda: "another-user"
    foreign = client.post(
        endpoint, json={"session_id": session_id, "message": "Lanjutkan"}
    )
    assert foreign.status_code == 404

    app.dependency_overrides[get_conversation_user_id] = lambda: "local-demo-user"
    session = cast(ConversationSession, app.state.conversation_sessions[session_id])
    session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    expired = client.post(
        endpoint, json={"session_id": session_id, "message": "Lanjutkan"}
    )
    unknown = client.post(
        endpoint, json={"session_id": "not-a-session", "message": "Lanjutkan"}
    )
    assert expired.status_code == 404
    assert unknown.status_code == 404
    assert session_id not in app.state.conversation_sessions


def test_new_conversations_get_distinct_ids_and_restart_clears_sessions(
    client_and_responder,
) -> None:
    client, _ = client_and_responder
    endpoint = "/api/v1/review-insights/conversation"
    first = client.post(endpoint, json=first_turn())
    second = client.post(endpoint, json=first_turn())
    first_id = first.json()["session_id"]
    second_id = second.json()["session_id"]
    assert first_id != second_id

    # Mengosongkan store meniru hilangnya state process-local saat backend restart.
    app.state.conversation_sessions.clear()
    after_restart = client.post(
        endpoint, json={"session_id": first_id, "message": "Lanjutkan"}
    )
    assert after_restart.status_code == 404

    new_session = client.post(endpoint, json=first_turn())
    assert new_session.status_code == 200
    assert new_session.json()["session_id"] not in {first_id, second_id}


def test_responder_failure_does_not_commit_new_session_or_history(
    client_and_responder,
) -> None:
    client, responder = client_and_responder
    responder.fail = True
    initial = client.post(
        "/api/v1/review-insights/conversation", json=first_turn()
    )
    assert initial.status_code == 500
    assert app.state.conversation_sessions == {}

    responder.fail = False
    started = client.post(
        "/api/v1/review-insights/conversation", json=first_turn()
    )
    session_id = started.json()["session_id"]
    session = app.state.conversation_sessions[session_id]
    history_before = list(session.history)

    responder.fail = True
    followup = client.post(
        "/api/v1/review-insights/conversation",
        json={"session_id": session_id, "message": "Lanjut Pengiriman."},
    )
    assert followup.status_code == 500
    assert session.history == history_before
