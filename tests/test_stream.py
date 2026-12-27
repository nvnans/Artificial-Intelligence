import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.main import SimulatedFixtureProvider, app, stream_review_insights_events
from app.schemas import InsightRequest
from app.services.insights import ReviewInsightsService


@pytest.fixture(autouse=True)
def restore_stream_state() -> None:
    """Memulihkan app.state setelah tiap tes agar skenario tetap terisolasi."""
    original_stream_fn = app.state.stream_events_fn
    original_insights_service = app.state.insights_service
    yield
    app.state.stream_events_fn = original_stream_fn
    app.state.insights_service = original_insights_service


def _sample_payload() -> dict[str, object]:
    """Payload ulasan fiktif untuk menguji endpoint stream NDJSON."""
    return {
        "product_id": "P-01",
        "reviews": [
            {"review_id": "R01", "text": "Pengiriman cepat dan kurir ramah."},
            {"review_id": "R02", "text": "Kemasan rapi tanpa penyok."},
            {"review_id": "R03", "text": "Paket sempat terlambat satu hari."},
        ],
    }


def test_stream_invalid_payload_returns_422_before_stream() -> None:
    """Input invalid (reviews kosong atau ID duplikat) ditolak 422 sebelum stream dibuka."""
    client = TestClient(app)

    empty_res = client.post(
        "/api/v1/review-insights/stream",
        json={"product_id": "P-01", "reviews": []},
    )
    assert empty_res.status_code == 422

    dup_res = client.post(
        "/api/v1/review-insights/stream",
        json={
            "product_id": "P-01",
            "reviews": [
                {"review_id": "R01", "text": "Bagus"},
                {"review_id": " R01 ", "text": "Cepat"},
            ],
        },
    )
    assert dup_res.status_code == 422


def test_stream_success_ndjson_order_and_media_type() -> None:
    """Alur sukses mengirim application/x-ndjson dengan urutan start, >=2 delta, lalu done."""
    client = TestClient(app)

    with client.stream(
        "POST",
        "/api/v1/review-insights/stream?simulate=ok&delay_s=0",
        json=_sample_payload(),
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("application/x-ndjson")
        events = [json.loads(line) for line in response.iter_lines() if line.strip()]

    assert events[0] == {"type": "start"}
    assert events[-1] == {"type": "done"}
    deltas = [ev for ev in events if ev["type"] == "delta"]
    assert len(deltas) >= 2
    combined_preview = "".join(ev["text"] for ev in deltas)
    assert "[Simulasi Preview]" in combined_preview


def test_stream_error_mid_stream_emits_error_event_and_no_done() -> None:
    """Kegagalan setelah stream dimulai mengirim event error dan menutup tanpa done."""
    client = TestClient(app)

    with client.stream(
        "POST",
        "/api/v1/review-insights/stream?simulate=error&delay_s=0",
        json=_sample_payload(),
    ) as response:
        assert response.status_code == 200
        events = [json.loads(line) for line in response.iter_lines() if line.strip()]

    assert events[0] == {"type": "start"}
    assert any(ev["type"] == "delta" for ev in events)
    assert events[-1] == {
        "type": "error",
        "message": "Preview terhenti. Silakan coba lagi.",
    }
    assert all(ev["type"] != "done" for ev in events)


def test_stream_cutoff_closes_without_done() -> None:
    """Stream yang putus di tengah berhenti setelah delta tanpa mengirim event done."""
    client = TestClient(app)

    with client.stream(
        "POST",
        "/api/v1/review-insights/stream?simulate=cutoff&delay_s=0",
        json=_sample_payload(),
    ) as response:
        assert response.status_code == 200
        events = [json.loads(line) for line in response.iter_lines() if line.strip()]

    assert events[0] == {"type": "start"}
    assert any(ev["type"] == "delta" for ev in events)
    assert all(ev["type"] != "done" for ev in events)
    assert all(ev["type"] != "error" for ev in events)


def test_stream_async_generator_runs_concurrently() -> None:
    """Generator memakai asyncio.sleep agar coroutine lain tetap berjalan bersamaan."""
    payload = InsightRequest(
        product_id="P-01",
        reviews=[{"review_id": "R01", "text": "Pengiriman cepat"}],
    )

    async def collect_two_concurrently() -> tuple[list[dict[str, object]], list[dict[str, object]]]:
        async def collect_one() -> list[dict[str, object]]:
            items: list[dict[str, object]] = []
            async for line in stream_review_insights_events(payload, delay_s=0.01):
                items.append(json.loads(line))
            return items

        return await asyncio.gather(collect_one(), collect_one())

    first, second = asyncio.run(collect_two_concurrently())
    assert first[0] == {"type": "start"}
    assert first[-1] == {"type": "done"}
    assert second[0] == {"type": "start"}
    assert second[-1] == {"type": "done"}


def test_simulated_fixture_provider_passes_evidence_guard() -> None:
    """Mode fixture menghasilkan respons JSON valid yang lolos validasi bukti."""
    app.state.insights_service = ReviewInsightsService(
        provider=SimulatedFixtureProvider(delay_s=0.0)
    )
    client = TestClient(app)

    res = client.post("/api/v1/review-insights", json=_sample_payload())
    assert res.status_code == 200
    body = res.json()
    assert body["product_id"] == "P-01"
    assert body["summary_status"] == "completed"
    assert len(body["themes"]) == 2
    assert body["themes"][0]["name"] == "Pengiriman"
    assert body["themes"][0]["supporting_review_ids"] == ["R01", "R03"]
    assert body["themes"][1]["name"] == "Kemasan"
    assert body["themes"][1]["supporting_review_ids"] == ["R02"]
