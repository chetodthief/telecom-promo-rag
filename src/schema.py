"""Metadata schemas and SHA-256 hashing utilities for True/dtac Enterprise Promotion RAG.

Defines strict Pydantic v2 models supporting:
- 3 fixed lifecycle statuses: current_active, legacy_active, archived
- 5 fixed section-level chunks: overview, price_and_net, fup_and_speed, privileges, fineprint
- Section-level SHA-256 Delta Sync tracking
- Numeric telecom specs for range filtering (±100-200 THB) and citations
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Brand = Literal["true", "dtac"]
LifecycleStatus = Literal["current_active", "legacy_active", "archived"]
SectionType = Literal[
    "overview",
    "price_and_net",
    "fup_and_speed",
    "privileges",
    "fineprint",
]
SyncAction = Literal[
    "skip",
    "new",
    "partial_upsert",
    "expired_to_legacy",
    "archived",
    "payload_update",
]

REQUIRED_SECTIONS: tuple[SectionType, ...] = (
    "overview",
    "price_and_net",
    "fup_and_speed",
    "privileges",
    "fineprint",
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_EXPORT_PATH = PROJECT_ROOT / "metadata_schema.json"


def compute_sha256(text: str) -> str:
    """Compute a deterministic UTF-8 SHA-256 hex digest with normalized line endings.

    Normalizes CRLF/CR to LF and trims outer whitespace so Windows/Linux line ending
    differences do not trigger false-positive Delta Sync updates.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class PromoSpecs(BaseModel):
    """Structured numeric specifications for telecom promotion filtering and comparison."""

    model_config = ConfigDict(extra="forbid")

    monthly_price_thb: int = Field(
        ...,
        gt=0,
        description="ค่าบริการรายเดือน (บาท/เดือน ไม่รวม VAT 7%)",
        examples=[499],
    )
    vat_excluded: bool = Field(
        default=True,
        description="ระบุว่าราคายังไม่รวมภาษีมูลค่าเพิ่ม 7% หรือไม่",
    )
    data_quota_gb: float | None = Field(
        default=None,
        ge=0,
        description="ปริมาณอินเทอร์เน็ตความเร็วสูงสุด (GB); None หากเป็นเน็ตไม่อั้นความเร็วคงที่",
        examples=[40.0],
    )
    is_unlimited_data: bool = Field(
        default=True,
        description="ใช้งานอินเทอร์เน็ตต่อเนื่องได้ไม่จำกัด (ติด FUP เมื่อครบโควต้า) หรือไม่",
    )
    max_speed_mbps: float | None = Field(
        default=None,
        gt=0,
        description="ความเร็วอินเทอร์เน็ตสูงสุด 5G/4G (Mbps)",
        examples=[1000.0],
    )
    fup_speed_mbps: float | None = Field(
        default=None,
        ge=0,
        description="ความเร็วต่อเนื่องหลังใช้ครบโควต้า FUP (หน่วย Mbps)",
        examples=[4.0],
    )
    fup_speed_kbps: int | None = Field(
        default=None,
        ge=0,
        description="ความเร็วต่อเนื่อง FUP (หน่วย Kbps เช่น 384 หรือ 4000 เพื่อความแม่นยำ)",
        examples=[4000],
    )
    voice_minutes: int = Field(
        default=0,
        ge=0,
        description="สิทธิ์โทรฟรีทุกเครือข่าย (นาที/รอบบิล)",
        examples=[250],
    )
    wifi_included: bool = Field(
        default=True,
        description="สิทธิ์ใช้งาน WiFi ฟรีไม่จำกัดหรือไม่",
    )
    contract_months: int = Field(
        default=12,
        ge=0,
        description="ระยะเวลาสัญญาการใช้งานขั้นต่ำ (เดือน)",
        examples=[12],
    )
    early_termination_fee_thb: int | None = Field(
        default=None,
        ge=0,
        description="ค่าปรับกรณียกเลิกสัญญาก่อนกำหนด (บาท) ตามเงื่อนไขดอกจัน",
        examples=[1500],
    )
    excess_call_rate_thb_per_min: float = Field(
        default=1.5,
        ge=0,
        description="อัตราค่าโทรส่วนเกินทุกเครือข่าย (บาท/นาที)",
    )
    sms_rate_thb: float = Field(
        default=2.5,
        ge=0,
        description="อัตราค่าบริการ SMS (บาท/ข้อความ)",
    )


class PromoChunkMetadata(BaseModel):
    """Qdrant payload & registry metadata schema for a section-level promotion chunk."""

    model_config = ConfigDict(extra="forbid")

    # Identity & Version Control
    chunk_id: str = Field(
        ...,
        min_length=3,
        description="รหัสเฉพาะของ Chunk รูปแบบ {promo_id}::{section_type}",
        examples=["TRUE-5G-TOGETHER-499::fup_and_speed"],
    )
    promo_id: str = Field(
        ...,
        min_length=3,
        description="รหัสอ้างอิงหลักของแพ็กเกจ (Canonical Promotion ID)",
        examples=["TRUE-5G-TOGETHER-499"],
    )
    promo_name: str = Field(
        ...,
        min_length=2,
        description="ชื่อแพ็กเกจภาษาไทย/อังกฤษสำหรับแสดงผล",
        examples=["True 5G Together+ 499"],
    )
    brand: Brand = Field(
        ...,
        description="แบรนด์ผู้ให้บริการ: true หรือ dtac",
    )
    plan_tier: str = Field(
        ...,
        min_length=2,
        description="กลุ่มแพ็กเกจ เช่น postpaid_5g, postpaid_4g_legacy",
        examples=["postpaid_5g"],
    )
    lifecycle_status: LifecycleStatus = Field(
        ...,
        description="สถานะวงจรชีวิตแพ็กเกจ (จำกัด 3 ค่า: current_active, legacy_active, archived)",
    )
    doc_version: int = Field(
        default=1,
        ge=1,
        description="หมายเลขเวอร์ชันของเอกสารแพ็กเกจที่เพิ่มขึ้นทุกครั้งที่มีการอัปเดต",
    )
    effective_from: date = Field(
        ...,
        description="วันที่แพ็กเกจเริ่มมีผลบังคับใช้ (ISO YYYY-MM-DD)",
    )
    effective_to: date | None = Field(
        default=None,
        description="วันที่แพ็กเกจสิ้นสุดการสมัครใหม่หรือหมดอายุ (None หากยังเปิดขาย)",
    )
    ingested_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="วันเวลาที่นำเข้าหรือซิงก์ข้อมูลล่าสุด (UTC ISO 8601)",
    )

    # Section & Delta Sync SHA-256 Control
    section_type: SectionType = Field(
        ...,
        description=(
            "หมวดย่อยคงที่ 5 หมวด: overview, price_and_net, "
            "fup_and_speed, privileges, fineprint"
        ),
    )
    section_title: str = Field(
        ...,
        min_length=2,
        description="หัวข้อภาษาไทยของ Section นั้นๆ",
        examples=["ความเร็วและเงื่อนไข FUP"],
    )
    section_sha256: str = Field(
        ...,
        pattern=r"^[a-f0-9]{64}$",
        description="ค่าแฮช SHA-256 (64 ตัวอักษรฐานสิบหก) ของข้อความเฉพาะ Section นี้",
    )
    doc_sha256: str = Field(
        ...,
        pattern=r"^[a-f0-9]{64}$",
        description="ค่าแฮช SHA-256 ของไฟล์ต้นฉบับทั้งเอกสาร",
    )
    has_fineprint_asterisk: bool = Field(
        default=False,
        description="ระบุว่า Section นี้มีเงื่อนไขดอกจัน (*, **) แฝงอยู่หรือไม่",
    )

    # Numeric Specs & Fast Range Filter Field
    monthly_price_thb: int = Field(
        ...,
        gt=0,
        description="ราคาต่อเดือน (บาท) ระดับ Top-level เพื่อทำ Range Filter (±100–200 บาท) ใน Qdrant",
    )
    specs: PromoSpecs = Field(
        ...,
        description="รายละเอียดตัวเลขสเปกของแพ็กเกจสำหรับการเปรียบเทียบแบบมีโครงสร้าง",
    )

    # Citation & Provenance
    source_file: str = Field(
        ...,
        min_length=3,
        description="พาธสัมพัทธ์แบบ POSIX ของไฟล์ต้นทาง เช่น data/day1_baseline/true_5g_together_499.md",
    )
    source_url: str = Field(
        ...,
        min_length=8,
        description="ลิงก์หน้าโปรโมชันสาธารณะหรือ URL จำลองสำหรับอ้างอิง",
    )
    citation_label: str = Field(
        ...,
        min_length=3,
        description="ป้ายอ้างอิงมาตรฐานสำหรับให้ LLM ระบุในคำตอบ",
        examples=["[TRUE-5G-TOGETHER-499 | fup_and_speed | v1]"],
    )
    heading_anchor: str | None = Field(
        default=None,
        description="Anchor หรือชื่อ Section ภายในไฟล์ต้นทาง",
    )

    @model_validator(mode="after")
    def validate_consistency(self) -> PromoChunkMetadata:
        """Ensure top-level fields stay strictly consistent with nested specs and dates."""
        if self.monthly_price_thb != self.specs.monthly_price_thb:
            raise ValueError(
                "monthly_price_thb must match specs.monthly_price_thb "
                f"({self.monthly_price_thb} != {self.specs.monthly_price_thb})"
            )

        expected_chunk_id = f"{self.promo_id}::{self.section_type}"
        if self.chunk_id != expected_chunk_id:
            raise ValueError(
                f"chunk_id must follow '{{promo_id}}::{{section_type}}' format: "
                f"expected '{expected_chunk_id}', got '{self.chunk_id}'"
            )

        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot be earlier than effective_from")

        return self


def export_metadata_schema(output_path: Path = SCHEMA_EXPORT_PATH) -> Path:
    """Export PromoChunkMetadata JSON Schema (including PromoSpecs $defs) as UTF-8."""
    schema_dict = PromoChunkMetadata.model_json_schema()
    schema_dict["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema_dict["$id"] = "https://telecom-promo-rag.local/schemas/metadata_schema.json"
    schema_dict["x-project"] = "True/dtac Enterprise Promotion RAG"
    schema_dict["x-phase"] = "T1"
    schema_dict["x-required-sections"] = list(REQUIRED_SECTIONS)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(schema_dict, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return output_path


if __name__ == "__main__":
    exported = export_metadata_schema()

    # Smoke-test model instantiation with realistic Thai content
    sample_section_text = (
        "เมื่อใช้งานอินเทอร์เน็ต 5G เต็มสปีดครบ 40GB สามารถใช้งานต่อเนื่องที่ความเร็ว 4 Mbps ไม่จำกัด"
    )
    sample_doc_text = "True 5G Together+ 499\n" + sample_section_text
    sample_meta = PromoChunkMetadata(
        chunk_id="TRUE-5G-TOGETHER-499::fup_and_speed",
        promo_id="TRUE-5G-TOGETHER-499",
        promo_name="True 5G Together+ 499",
        brand="true",
        plan_tier="postpaid_5g",
        lifecycle_status="current_active",
        doc_version=1,
        effective_from=date(2026, 1, 1),
        effective_to=None,
        section_type="fup_and_speed",
        section_title="ความเร็วและเงื่อนไข FUP",
        section_sha256=compute_sha256(sample_section_text),
        doc_sha256=compute_sha256(sample_doc_text),
        has_fineprint_asterisk=False,
        monthly_price_thb=499,
        specs=PromoSpecs(
            monthly_price_thb=499,
            data_quota_gb=40.0,
            is_unlimited_data=True,
            max_speed_mbps=1000.0,
            fup_speed_mbps=4.0,
            fup_speed_kbps=4000,
            voice_minutes=250,
            wifi_included=True,
            contract_months=12,
            early_termination_fee_thb=1500,
        ),
        source_file="data/day1_baseline/true_5g_together_499.md",
        source_url="https://www.true.th/truemoveh/postpaid/5g-together-499",
        citation_label="[TRUE-5G-TOGETHER-499 | fup_and_speed | v1]",
        heading_anchor="fup_and_speed",
    )

    print(f"[OK] Exported JSON Schema to: {exported}")
    print(f"[OK] Validated sample chunk: {sample_meta.chunk_id}")
    print(f"[OK] Sample section SHA-256: {sample_meta.section_sha256}")
