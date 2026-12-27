from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ReviewInput(BaseModel):
    """Satu ulasan produk yang dikirimkan pada request."""

    # Otomatis memangkas spasi di awal dan akhir string saat validasi
    model_config = ConfigDict(str_strip_whitespace=True)

    # Wajib berisi setelah trim spasi (menolak "" atau "   ")
    review_id: str = Field(..., min_length=1, description="ID unik ulasan dalam request")
    # Wajib berisi setelah trim spasi (menolak "" atau "   ")
    text: str = Field(..., min_length=1, description="Isi teks ulasan produk")


class InsightRequest(BaseModel):
    """Kontrak payload request untuk POST /api/v1/review-insights."""

    model_config = ConfigDict(str_strip_whitespace=True)

    product_id: str = Field(..., min_length=1, description="ID produk yang dianalisis")
    # Kontrak Hands-on 14 & Bootcamp 20: minimal 1 ulasan, maksimal 20 ulasan
    reviews: list[ReviewInput] = Field(
        ..., min_length=1, max_length=20, description="Daftar ulasan (1-20 item)"
    )

    @model_validator(mode="after")
    def validate_unique_normalized_ids(self) -> "InsightRequest":
        """Menolak review_id duplikat setelah proses strip/normalisasi spasi."""
        seen_ids: set[str] = set()
        for review in self.reviews:
            # Karena str_strip_whitespace=True aktif, 'R01' dan ' R01 ' sudah bernilai 'R01'
            if review.review_id in seen_ids:
                raise ValueError(f"Duplicate review_id '{review.review_id}' is not allowed.")
            seen_ids.add(review.review_id)
        return self


class Theme(BaseModel):
    """Satu tema hasil analisis beserta ID ulasan bukti pendukung."""

    name: str = Field(..., min_length=1, description="Nama tema")
    supporting_review_ids: list[str] = Field(
        ..., min_length=1, description="Daftar ID bukti non-kosong"
    )

    @field_validator("supporting_review_ids")
    @classmethod
    def validate_non_empty_ids(cls, ids: list[str]) -> list[str]:
        """Memastikan setiap ID bukti tidak kosong setelah di-strip."""
        cleaned = [item.strip() for item in ids if isinstance(item, str) and item.strip()]
        if len(cleaned) != len(ids) or not cleaned:
            raise ValueError("supporting_review_ids must contain non-empty review IDs.")
        return cleaned


class InsightResponse(BaseModel):
    """Kontrak respons akhir endpoint POST /api/v1/review-insights."""

    product_id: str = Field(..., min_length=1)
    themes: list[Theme] = Field(default_factory=list, max_length=3)
    summary_status: str = Field(default="completed", min_length=1)


class ConversationRequest(BaseModel):
    """Kontrak untuk satu giliran pada endpoint percakapan Review Insights."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    session_id: str | None = Field(
        default=None,
        min_length=1,
        description="UUID sesi dari respons sebelumnya; null untuk sesi baru",
    )
    message: str = Field(..., min_length=1, description="Pesan pengguna saat ini")
    # Context wajib pada giliran awal dan ditolak pada giliran lanjutan oleh route.
    context: InsightRequest | None = None


class ConversationResponse(BaseModel):
    """Jawaban percakapan beserta ID sesi untuk melanjutkan giliran berikutnya."""

    session_id: str = Field(..., min_length=1)
    reply: str = Field(..., min_length=1)
    topics: list[str] = Field(default_factory=list)
    source: str | None = None


class ConversationStreamRequest(BaseModel):
    """Kontrak follow-up chat streaming pada POST /api/v1/review-insights/conversation/stream."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    session_id: UUID = Field(..., description="UUID sesi percakapan aktif")
    turn_id: UUID = Field(
        ...,
        description="UUID pertanyaan dari klien; dipakai ulang saat Retry",
    )
    message: str = Field(
        ...,
        min_length=1,
        description="Pertanyaan lanjutan yang wajib non-kosong setelah trim",
    )