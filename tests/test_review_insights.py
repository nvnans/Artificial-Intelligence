import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.main import app
from app.schemas import InsightRequest
from app.services.insights import (
    ProviderFallbackError,
    RateLimitExceededError,
    ReviewInsightsService,
    validate_evidence_ids,
)


@pytest.fixture(autouse=True)
def restore_insights_service() -> None:
    """Menjaga app.state.insights_service tetap terisolasi antar-tes."""
    original = app.state.insights_service
    yield
    app.state.insights_service = original


class FakeLLM:
    """Provider tiruan deterministik untuk pengujian lokal tanpa jaringan atau API key."""

    def __init__(self, canned_responses: list[str]) -> None:
        self._responses = list(canned_responses)
        # Menghitung jumlah pemanggilan agar bisa dibuktikan FakeLLM tidak dipanggil saat 422
        self.calls = 0

    def generate(self, payload: InsightRequest) -> str:
        self.calls += 1
        if not self._responses:
            raise AssertionError("FakeLLM dipanggil melebihi jumlah respons yang disiapkan.")
        return self._responses.pop(0)


def create_client_with_fake(responses: list[str]) -> tuple[TestClient, FakeLLM]:
    """Memasang FakeLLM ke app.state dan mengembalikan TestClient."""
    fake = FakeLLM(responses)
    app.state.insights_service = ReviewInsightsService(provider=fake)
    return TestClient(app), fake


def test_unit_evidence_validation_rules() -> None:
    """Unit test aturan bukti: ID sah lolos; ID asing atau duplikat memicu ValueError."""
    allowed = {"R01", "R02", "R03"}

    # Kasus sah: subset ID valid dan tidak berulang
    assert validate_evidence_ids(["R01", "R03"], allowed) == ["R01", "R03"]

    # Kasus ID asing (R99 tidak ada di input) harus ditolak
    with pytest.raises(ValueError):
        validate_evidence_ids(["R01", "R99"], allowed)

    # Kasus ID berulang dalam satu tema harus ditolak
    with pytest.raises(ValueError):
        validate_evidence_ids(["R02", "R02"], allowed)

    # Kasus tipe non-string, unhashable (dict), atau duplikat setelah normalisasi spasi harus ditolak (ValueError, bukan TypeError)
    with pytest.raises(ValueError):
        validate_evidence_ids(["R01", " R01 "], allowed)
    with pytest.raises(ValueError):
        validate_evidence_ids([123], allowed)  # type: ignore[list-item]
    with pytest.raises(ValueError):
        validate_evidence_ids([{"id": "R01"}], allowed)  # type: ignore[list-item]
    with pytest.raises(ValueError):
        validate_evidence_ids(["   "], allowed)


def test_tc01_single_valid_review() -> None:
    """TC-01: Satu ulasan valid dengan respons fake sesuai menghasilkan HTTP 200."""
    fake_json = json.dumps(
        {
            "themes": [
                {
                    "name": "Pengiriman",
                    "supporting_review_ids": ["R01"],
                }
            ]
        }
    )
    client, fake = create_client_with_fake([fake_json])

    res = client.post(
        "/api/v1/review-insights",
        json={
            "product_id": "P-01",
            "reviews": [{"review_id": "R01", "text": "Pengiriman cepat"}],
        },
    )

    assert res.status_code == 200
    data = res.json()
    assert data["product_id"] == "P-01"
    assert data["summary_status"] == "completed"
    assert data["themes"][0]["supporting_review_ids"] == ["R01"]
    assert fake.calls == 1


def test_ollama_provider_sends_reviews_to_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provider default meneruskan ulasan ke adapter tanpa memanggil jaringan saat dites."""
    captured: dict[str, object] = {}
    expected_output = '{"themes":[]}'

    def fake_call_model(messages: list[dict[str, str]], *, request_id: str) -> SimpleNamespace:
        captured["messages"] = messages
        captured["request_id"] = request_id
        return SimpleNamespace(content=expected_output)

    monkeypatch.setattr(main_module, "call_model_with_retry", fake_call_model)
    request = InsightRequest(
        product_id="P-01",
        reviews=[{"review_id": "R01", "text": "Pengiriman cepat"}],
    )

    result = main_module.OllamaCloudProvider().generate(request)

    assert result == expected_output
    assert json.loads(captured["messages"][1]["content"]) == {
        "product_id": "P-01",
        "reviews": [{"review_id": "R01", "text": "Pengiriman cepat"}],
    }
    assert str(captured["request_id"]).startswith("review-insights-")


def test_tc02_empty_reviews_returns_422_without_calling_fake() -> None:
    """TC-02: reviews=[] menghasilkan 422 dan FakeLLM tidak dipanggil."""
    client, fake = create_client_with_fake([])

    res = client.post(
        "/api/v1/review-insights",
        json={"product_id": "P-01", "reviews": []},
    )

    assert res.status_code == 422
    assert any("reviews" in str(item.get("loc", [])) for item in res.json()["detail"])
    assert fake.calls == 0


def test_tc03_whitespace_only_text_or_review_id_returns_422() -> None:
    """TC-03: text atau review_id hanya spasi menghasilkan 422 dan FakeLLM tidak dipanggil."""
    client, fake = create_client_with_fake([])

    res_blank_text = client.post(
        "/api/v1/review-insights",
        json={"product_id": "P-01", "reviews": [{"review_id": "R01", "text": "   "}]},
    )
    assert res_blank_text.status_code == 422

    res_blank_id = client.post(
        "/api/v1/review-insights",
        json={"product_id": "P-01", "reviews": [{"review_id": "  ", "text": "Bagus"}]},
    )
    assert res_blank_id.status_code == 422
    assert fake.calls == 0


def test_tc04_duplicate_review_id_after_trim_returns_422() -> None:
    """TC-04: ID ulasan duplikat ('R01' dan ' R01 ') menghasilkan 422."""
    client, fake = create_client_with_fake([])

    res = client.post(
        "/api/v1/review-insights",
        json={
            "product_id": "P-01",
            "reviews": [
                {"review_id": "R01", "text": "Pengiriman cepat"},
                {"review_id": " R01 ", "text": "Kemasan rapi"},
            ],
        },
    )

    assert res.status_code == 422
    assert fake.calls == 0


def test_tc05_foreign_or_duplicate_evidence_ids_return_502() -> None:
    """TC-05: ID bukti asing atau berulang dalam satu tema menghasilkan HTTP 502."""
    foreign_resp = json.dumps(
        {"themes": [{"name": "Harga", "supporting_review_ids": ["R99"]}]}
    )
    dup_resp = json.dumps(
        {"themes": [{"name": "Kemasan", "supporting_review_ids": ["R01", "R01"]}]}
    )
    client, fake = create_client_with_fake([foreign_resp, dup_resp])

    payload = {
        "product_id": "P-01",
        "reviews": [{"review_id": "R01", "text": "Kemasan aman"}],
    }

    r1 = client.post("/api/v1/review-insights", json=payload)
    assert r1.status_code == 502
    assert "detail" in r1.json()

    r2 = client.post("/api/v1/review-insights", json=payload)
    assert r2.status_code == 502
    assert "detail" in r2.json()
    assert fake.calls == 2


def test_tc06_malformed_or_schema_invalid_upstream_returns_502() -> None:
    """TC-06: JSON rusak atau melanggar skema tema menghasilkan 502 dengan pesan aman."""
    malformed = "{not valid json"
    invalid_schema = json.dumps(
        {"themes": [{"name": "Tema Kosong", "supporting_review_ids": []}]}
    )
    client, fake = create_client_with_fake([malformed, invalid_schema])

    payload = {
        "product_id": "P-01",
        "reviews": [{"review_id": "R01", "text": "Cukup baik"}],
    }

    r1 = client.post("/api/v1/review-insights", json=payload)
    assert r1.status_code == 502
    assert "traceback" not in r1.text.lower()

    r2 = client.post("/api/v1/review-insights", json=payload)
    assert r2.status_code == 502
    assert "traceback" not in r2.text.lower()
    assert fake.calls == 2


def test_tc07_twenty_valid_vs_twenty_one_reviews() -> None:
    """TC-07: 20 ulasan valid -> 200; 21 ulasan -> 422 sebelum FakeLLM dipanggil."""
    reviews_20 = [{"review_id": f"R{i:02d}", "text": f"Ulasan {i}"} for i in range(1, 21)]
    ok_20_resp = json.dumps(
        {"themes": [{"name": "Umum", "supporting_review_ids": ["R01", "R20"]}]}
    )

    client, fake = create_client_with_fake([ok_20_resp])

    # 20 ulasan valid -> HTTP 200
    r20 = client.post(
        "/api/v1/review-insights",
        json={"product_id": "P-20", "reviews": reviews_20},
    )
    assert r20.status_code == 200
    assert r20.json()["product_id"] == "P-20"
    assert fake.calls == 1

    # 21 ulasan -> HTTP 422 dan FakeLLM tetap tidak dipanggil lagi
    reviews_21 = reviews_20 + [{"review_id": "R21", "text": "Ulasan 21"}]
    r21 = client.post(
        "/api/v1/review-insights",
        json={"product_id": "P-21", "reviews": reviews_21},
    )
    assert r21.status_code == 422
    assert fake.calls == 1


def test_upstream_unhashable_evidence_and_too_many_themes_return_502() -> None:
    """Bukti unhashable/non-string atau tema > 3 harus menghasilkan 502 (bukan 500)."""
    unhashable_resp = json.dumps(
        {"themes": [{"name": "Harga", "supporting_review_ids": [{"id": "R01"}]}]}
    )
    too_many_themes_resp = json.dumps(
        {
            "themes": [
                {"name": "T1", "supporting_review_ids": ["R01"]},
                {"name": "T2", "supporting_review_ids": ["R01"]},
                {"name": "T3", "supporting_review_ids": ["R01"]},
                {"name": "T4", "supporting_review_ids": ["R01"]},
            ]
        }
    )
    client, fake = create_client_with_fake([unhashable_resp, too_many_themes_resp])
    payload = {
        "product_id": "P-01",
        "reviews": [{"review_id": "R01", "text": "Cukup baik"}],
    }

    r1 = client.post("/api/v1/review-insights", json=payload)
    assert r1.status_code == 502
    assert "traceback" not in r1.text.lower()

    r2 = client.post("/api/v1/review-insights", json=payload)
    assert r2.status_code == 502
    assert "traceback" not in r2.text.lower()
    assert fake.calls == 2


def test_rate_limit_and_provider_fallback_error_mappings() -> None:
    """Pemetaan error Hands-on 13: 429 untuk rate limit lokal dan 503 untuk provider fallback."""

    class RaisingProvider:
        def __init__(self, exc: Exception) -> None:
            self._exc = exc

        def generate(self, payload: InsightRequest) -> str:
            raise self._exc

    payload = {
        "product_id": "P-01",
        "reviews": [{"review_id": "R01", "text": "Bagus"}],
    }

    app.state.insights_service = ReviewInsightsService(
        provider=RaisingProvider(RateLimitExceededError("limit reached"))
    )
    res_429 = TestClient(app).post("/api/v1/review-insights", json=payload)
    assert res_429.status_code == 429
    assert res_429.json()["detail"] == "Local rate limit exceeded."

    app.state.insights_service = ReviewInsightsService(
        provider=RaisingProvider(ProviderFallbackError("upstream down"))
    )
    res_503 = TestClient(app).post("/api/v1/review-insights", json=payload)
    assert res_503.status_code == 503
    assert res_503.json()["detail"] == "Service temporarily unavailable."