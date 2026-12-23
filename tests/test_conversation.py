import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import cast

import pytest
from fastapi.testclient import TestClient

from app.conversation import (
    ConversationContext,
    ConversationReply,
    ConversationSession,
    OllamaConversationResponder,
)
from app.main import app, get_conversation_user_id
from app.schemas import InsightRequest
from app.services.insights import (
    InvalidCandidateOutputError,
    ProviderFallbackError,
    ReviewInsightsService,
)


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

    def generate(self, context: ConversationContext) -> ConversationReply:
        if self.fail:
            raise RuntimeError("Responder unavailable")
        self.contexts.append(context)
        message = context["current_message"]["content"].casefold()
        selected = [
            topic
            for topic in context["available_topics"]
            if topic["name"].casefold() in message
        ]
        if not selected:
            selected = [
                topic
                for topic in context["available_topics"]
                if topic["name"] in context["active_state"]["active_topics"]
            ]
        if not selected:
            selected = context["available_topics"][:1]
        topics = tuple(topic["name"] for topic in selected)
        evidence_ids = tuple(
            dict.fromkeys(
                evidence["evidence_id"]
                for topic in selected
                for evidence in topic["evidence"]
            )
        )
        sources = {topic["source"] for topic in selected}
        source = next(iter(sources)) if len(sources) == 1 else "mixed"
        return ConversationReply(
            text=f"{', '.join(topics)}: {', '.join(evidence_ids)}",
            topics=topics,
            source=source,
            evidence_ids=evidence_ids,
        )


def responder_context(
    message: str = "Apa penyebab keterlambatan?",
) -> ConversationContext:
    return {
        "trusted_instructions": "Jawab sesuai context.",
        "summary": None,
        "active_state": {
            "active_topics": [],
            "evidence_ids": ["R01"],
        },
        "history": [],
        "current_message": {"role": "user", "content": message},
        "product_id": "P-01",
        "facility_scope_id": "LT-02",
        "available_topics": [
            {
                "topic_id": "review:1",
                "source": "product_reviews",
                "name": "Pengiriman",
                "evidence": [
                    {"evidence_id": "R01", "text": "Pesanan terlambat."}
                ],
            },
            {
                "topic_id": "facility:leak",
                "source": "facility_reports",
                "name": "Kebocoran air / Ruang bocor",
                "evidence": [
                    {
                        "evidence_id": "rep_102",
                        "text": "Ada kebocoran air di Ruang Rapat Melati dekat plafon.",
                    }
                ],
            },
        ],
    }


def test_ollama_responder_answers_relevant_questions(monkeypatch) -> None:
    responses = iter(
        [
            SimpleNamespace(
                content='{"decision":"answer","topic_ids":["review:1"],"clarification":""}'
            ),
            SimpleNamespace(content='{"reply":"Pesanan tiba terlambat."}'),
        ]
    )
    monkeypatch.setattr(
        "app.conversation.call_model_with_retry",
        lambda *_args, **_kwargs: next(responses),
    )

    result = OllamaConversationResponder().generate(responder_context())

    assert result.text == "Pesanan tiba terlambat."
    assert result.topics == ("Pengiriman",)
    assert result.source == "product_reviews"


def test_ollama_responder_returns_fixed_reply_for_off_topic_questions(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "app.conversation.call_model_with_retry",
        lambda *_args, **_kwargs: pytest.fail("Probe-only text must skip the model"),
    )

    result = OllamaConversationResponder().generate(
        responder_context("tes tes")
    )

    assert result.text == "pertanyaan tidak sesuai"
    assert result.topics == ()


def test_ollama_responder_accepts_paraphrased_product_question(monkeypatch) -> None:
    responses = iter(
        [
            SimpleNamespace(
                content='{"decision":"answer","topic_ids":["review:1"],"clarification":""}'
            ),
            SimpleNamespace(content='{"reply":"Status pelacakan sempat tidak berubah."}'),
        ]
    )
    monkeypatch.setattr(
        "app.conversation.call_model_with_retry",
        lambda *_args, **_kwargs: next(responses),
    )

    result = OllamaConversationResponder().generate(
        responder_context("Kok paketnya nyampe telat ya?")
    )

    assert result.text == "Status pelacakan sempat tidak berubah."
    assert result.topics == ("Pengiriman",)


def test_ollama_responder_routes_facility_question_to_report_evidence(
    monkeypatch,
) -> None:
    responses = iter(
        [
            SimpleNamespace(
                content='{"decision":"answer","topic_ids":["facility:leak"],"clarification":""}'
            ),
            SimpleNamespace(
                content='{"reply":"Laporan rep_102 dan rep_103 menyebut plafon bocor di Ruang Rapat Melati."}'
            ),
        ]
    )
    monkeypatch.setattr(
        "app.conversation.call_model_with_retry",
        lambda *_args, **_kwargs: next(responses),
    )

    result = OllamaConversationResponder().generate(
        responder_context("Di ruangan mana air menetes dari plafon?")
    )

    assert result.topics == ("Kebocoran air / Ruang bocor",)
    assert result.source == "facility_reports"
    assert result.evidence_ids == ("rep_102",)


def test_ollama_responder_returns_clarification_for_ambiguous_topic(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "app.conversation.call_model_with_retry",
        lambda *_args, **_kwargs: SimpleNamespace(
            content=(
                '{"decision":"clarify","topic_ids":["facility:ambiguous-location"],'
                '"clarification":"Lampu mati di Ruang Rapat Melati atau Pantry Lt. 3?"}'
            )
        ),
    )

    context = responder_context("Di ruangan mana lampunya mati?")
    context["available_topics"].append(
        {
            "topic_id": "facility:ambiguous-location",
            "source": "facility_reports",
            "name": "Lokasi lampu mati belum jelas",
            "evidence": [
                {
                    "evidence_id": "rep_204",
                    "text": (
                        "Tadi lewat Ruang Rapat Melati sama Ruang Pantry Lt. 3, "
                        "lampunya mati, tapi belum sempat cek di ruangan mana."
                    ),
                }
            ],
        }
    )

    result = OllamaConversationResponder().generate(context)

    assert result.text == "Lampu mati di Ruang Rapat Melati atau Pantry Lt. 3?"
    assert result.evidence_ids == ("rep_204",)


def test_ollama_responder_rejects_invalid_model_response(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.conversation.call_model_with_retry",
        lambda *_args, **_kwargs: SimpleNamespace(content="not JSON"),
    )

    with pytest.raises(InvalidCandidateOutputError, match="not valid JSON"):
        OllamaConversationResponder().generate(responder_context())


def test_ollama_responder_rejects_unrecognized_topic_id(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.conversation.call_model_with_retry",
        lambda *_args, **_kwargs: SimpleNamespace(
            content=(
                '{"decision":"answer","topic_ids":["invented-topic"],'
                '"clarification":""}'
            )
        ),
    )

    with pytest.raises(
        InvalidCandidateOutputError,
        match="invalid decision or topic IDs",
    ):
        OllamaConversationResponder().generate(responder_context())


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
    session = app.state.conversation_sessions[session_id]
    assert session.active_topics == ["Pengiriman"]
    assert session.evidence_ids == ["R01", "R03"]
    assert len(responder.contexts[-1]["available_topics"]) >= 4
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


def test_question_can_reference_multiple_topics_without_manual_selection(
    client_and_responder,
) -> None:
    client, responder = client_and_responder
    response = client.post(
        "/api/v1/review-insights/conversation",
        json=first_turn("Bandingkan tema Pengiriman dan Kemasan."),
    )

    assert response.status_code == 200
    assert set(response.json()["topics"]) == {"Pengiriman", "Kemasan"}
    context = responder.contexts[0]
    assert len(context["available_topics"]) >= 4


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
    assert context["summary"] == "Topik terakhir: Pengiriman."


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


def test_conversation_provider_error_is_mapped_to_service_unavailable(
    client_and_responder,
) -> None:
    client, _ = client_and_responder

    class UnavailableResponder:
        def generate(self, _context: ConversationContext) -> ConversationReply:
            raise ProviderFallbackError("Ollama Cloud request failed.")

    app.state.conversation_responder = UnavailableResponder()
    response = client.post(
        "/api/v1/review-insights/conversation",
        json=first_turn(),
    )

    assert response.status_code == 503


def test_conversation_503_emits_sanitized_trace_logs(
    client_and_responder,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Kegagalan 503 pada conversation mencatat fase, kesiapan env, dan upstream_status tanpa bocor secret."""
    client, _ = client_and_responder
    # Simulasikan kondisi API key belum terpasang di terminal saat OllamaConversationResponder dipanggil.
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    app.state.conversation_responder = OllamaConversationResponder()

    with caplog.at_level("INFO", logger="uvicorn.error"):
        response = client.post(
            "/api/v1/review-insights/conversation",
            json=first_turn(),
        )

    assert response.status_code == 503
    messages = "\n".join(record.getMessage() for record in caplog.records)
    assert "Conversation LLM call failed" in messages
    assert "has_api_key=False" in messages
    assert "has_model=False" in messages
    assert "HTTP 503 mapped" in messages
    assert "phase=conversation_responder:OllamaConversationResponder" in messages
