import json
from typing import Protocol
from pydantic import ValidationError

from app.schemas import InsightRequest, InsightResponse, Theme


class LLMProvider(Protocol):
    """Kontrak provider LLM agar implementasi asli maupun FakeLLM dapat diinjeksikan."""

    def generate(self, payload: InsightRequest) -> str:
        """Mengembalikan string JSON mentah dari model/provider."""
        ...


class InvalidCandidateOutputError(Exception):
    """Dilempar saat respons upstream rusak, melanggar skema, atau gagal validasi bukti."""


class RateLimitExceededError(Exception):
    """Dilempar saat batas rate limit lokal terlampaui (dipetakan ke HTTP 429)."""


class ProviderFallbackError(Exception):
    """Dilempar saat fallback/provider gagal tersedia (dipetakan ke HTTP 503)."""


def validate_evidence_ids(
    supporting_ids: list[str],
    allowed_review_ids: set[str],
) -> list[str]:
    """
    Memvalidasi daftar ID bukti untuk satu tema:
    1. Harus ada minimal 1 ID dan seluruh elemen harus berupa string non-kosong.
    2. Tidak boleh ada ID berulang dalam tema yang sama (setelah normalisasi spasi).
    3. Setiap ID harus merupakan subset dari review_id yang dikirim pada request.
    """
    if not isinstance(supporting_ids, list) or not supporting_ids:
        raise ValueError("supporting_review_ids must not be empty.")

    normalized_ids: list[str] = []
    for rid in supporting_ids:
        if not isinstance(rid, str) or not rid.strip():
            raise ValueError("Each supporting_review_id must be a non-empty string.")
        normalized_ids.append(rid.strip())

    # Tolak duplikasi ID bukti dalam satu tema yang sama
    if len(normalized_ids) != len(set(normalized_ids)):
        raise ValueError("Duplicate supporting_review_ids are not allowed in a theme.")

    # Tolak ID bukti yang tidak berasal dari daftar review_id input
    unknown_ids = [rid for rid in normalized_ids if rid not in allowed_review_ids]
    if unknown_ids:
        raise ValueError(f"Unknown supporting_review_ids: {unknown_ids}")

    return normalized_ids


def parse_and_guard_themes(raw_text: str, allowed_review_ids: set[str]) -> list[Theme]:
    """Mem-parse JSON upstream, memvalidasi bentuk tema, dan menjalankan evidence guard."""
    if not isinstance(raw_text, str):
        raise InvalidCandidateOutputError("Upstream response must be a JSON string.")
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise InvalidCandidateOutputError("Upstream response is not valid JSON.") from exc

    if not isinstance(parsed, dict) or not isinstance(parsed.get("themes"), list):
        raise InvalidCandidateOutputError("Upstream JSON must contain a 'themes' list.")

    if len(parsed["themes"]) > 3:
        raise InvalidCandidateOutputError("Too many themes returned by upstream.")

    validated_themes: list[Theme] = []
    for item in parsed["themes"]:
        if not isinstance(item, dict):
            raise InvalidCandidateOutputError("Each theme item must be an object.")

        name = item.get("name")
        evidence_ids = item.get("supporting_review_ids")

        if not isinstance(name, str) or not name.strip():
            raise InvalidCandidateOutputError("Theme 'name' must be a non-empty string.")
        if not isinstance(evidence_ids, list) or not evidence_ids:
            raise InvalidCandidateOutputError("Theme 'supporting_review_ids' must be non-empty.")

        try:
            # Jalankan evidence guard dan validasi skema Theme sebelum dikembalikan ke klien
            checked_ids = validate_evidence_ids(evidence_ids, allowed_review_ids)
            validated_themes.append(
                Theme(
                    name=name.strip(),
                    supporting_review_ids=checked_ids,
                )
            )
        except (ValueError, ValidationError) as exc:
            raise InvalidCandidateOutputError(str(exc)) from exc

    return validated_themes


class ReviewInsightsService:
    """Service layer yang memproses request tervalidasi melalui provider yang diinjeksikan."""

    def __init__(self, provider: LLMProvider) -> None:
        self.provider = provider

    def run(self, payload: InsightRequest) -> InsightResponse:
        # Kumpulan ID ulasan sah dari request klien
        allowed_ids = {review.review_id for review in payload.reviews}
        # Panggil provider (pada saat tes, provider adalah FakeLLM)
        raw_output = self.provider.generate(payload)
        themes = parse_and_guard_themes(raw_output, allowed_ids)

        return InsightResponse(
            product_id=payload.product_id,
            themes=themes,
            summary_status="completed",
        ) 