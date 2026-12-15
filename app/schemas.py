from typing import Literal
from pydantic import BaseModel, Field, field_validator


class FacilityReportInput(BaseModel):
    """Skema satu laporan fasilitas bebas yang dikirim oleh petugas/klien."""

    # ID unik laporan sumber (misalnya rep_101, rep_102, rep_103)
    report_id: str = Field(min_length=1)
    # Kanal opsional asal laporan (misalnya helpdesk_form atau chat)
    channel: str | None = None
    # Waktu pelaporan opsional dari sumber
    reported_at: str | None = None
    # Isi teks laporan bebas wajib ada dan tidak kosong
    text: str = Field(min_length=1)

    @field_validator("report_id", "text")
    @classmethod
    def reject_blank_required_fields(cls, value: str) -> str:
        """Menolak string kosong atau yang hanya berisi spasi."""
        # Memastikan nilai bukan hanya spasi sehingga input buruk langsung ditolak 422
        if not value.strip():
            raise ValueError("Field wajib tidak boleh kosong atau hanya berisi spasi")
        return value


class FacilityInsightRequest(BaseModel):
    """Skema body request untuk menyusun draf tiket fasilitas dalam cakupan tertentu."""

    # ID cakupan gedung/area/antrean fasilitas (misalnya LT-02)
    facility_scope_id: str = Field(min_length=1)
    # Minimal harus ada 1 laporan pada request yang diproses
    reports: list[FacilityReportInput] = Field(min_length=1)

    @field_validator("facility_scope_id")
    @classmethod
    def reject_blank_scope(cls, value: str) -> str:
        """Menolak facility_scope_id yang hanya berisi spasi."""
        if not value.strip():
            raise ValueError("facility_scope_id tidak boleh kosong atau hanya berisi spasi")
        return value

    @field_validator("reports")
    @classmethod
    def reject_duplicate_report_ids(cls, reports: list[FacilityReportInput]) -> list[FacilityReportInput]:
        """Memastikan setiap report_id unik dalam satu request."""
        seen_ids: set[str] = set()
        for report in reports:
            if report.report_id in seen_ids:
                raise ValueError(f"Duplikat report_id ditemukan: {report.report_id}")
            seen_ids.add(report.report_id)
        return reports


class DraftTicketItem(BaseModel):
    """Skema draf tiket / kelompok tema fasilitas untuk diperiksa petugas helpdesk."""

    # Lokasi pasti jika jelas; bernilai None jika ambigu
    location: str | None = None
    # Label kategori fasilitas singkat untuk diperiksa petugas
    category: str = Field(min_length=1)
    # Ringkasan netral isi laporan tanpa menambah fakta baru
    summary: str = Field(min_length=1)
    # Minimal satu ID laporan sumber yang valid dari request
    supporting_report_ids: list[str] = Field(min_length=1)
    # Pertanyaan klarifikasi opsional jika lokasi ambigu / membutuhkan konfirmasi petugas
    clarification_prompt: str | None = None


class FacilityInsightResponse(BaseModel):
    """Kontrak respons sukses endpoint draf tiket fasilitas (dipertahankan dari Hands-on 12)."""

    # ID cakupan fasilitas yang divalidasi dari request
    facility_scope_id: str
    # Daftar draf tiket/tema (maksimal 3 item)
    items: list[DraftTicketItem] = Field(max_length=3)
    # Status hasil analisis
    summary_status: Literal["ok", "needs_review", "completed"]
    # ID pelacakan request yang sama di route, service, dan adapter
    request_id: str | None = None


class FallbackInsightResponse(BaseModel):
    """Kontrak respons jujur saat layanan analisis gagal/tidak tersedia (tanpa tema palsu)."""

    # Kode error terstruktur untuk klien
    error: str
    # Pesan aman bahwa analisis belum tersedia
    message: str
    # Correlation ID untuk pelacakan insiden
    request_id: str
    # Ulasan asli tetap disertakan agar petugas tetap bisa membaca tanpa AI
    raw_reports: list[FacilityReportInput] 