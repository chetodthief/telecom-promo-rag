"""Phase T1 automated verification tests.

Validates:
1. Pydantic models (PromoSpecs, PromoChunkMetadata) & lifecycle/section constraints
2. SHA-256 deterministic normalization across CRLF/LF
3. metadata_schema.json UTF-8 export
4. SQLite registry creation & 3 required tables + CHECK constraints
5. Day 1 baseline & Day 2 update sample datasets (UTF-8, manifest alignment, 4 Delta Sync cases)
"""

from __future__ import annotations

import csv
import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.db import REQUIRED_TABLES, get_connection, init_db, verify_db_schema
from src.schema import (
    PROJECT_ROOT,
    REQUIRED_SECTIONS,
    PromoChunkMetadata,
    PromoSpecs,
    compute_sha256,
    export_metadata_schema,
)


def _parse_markdown_sections(md_path: Path) -> dict[str, str]:
    """Extract fixed section blocks marked by '## [<section_type>]' headings."""
    text = md_path.read_text(encoding="utf-8")
    sections: dict[str, list[str]] = {}
    current_key: str | None = None

    for line in text.splitlines():
        if line.startswith("## [") and "]" in line:
            key = line.split("[", 1)[1].split("]", 1)[0].strip()
            current_key = key
            sections[current_key] = []
        elif current_key is not None:
            sections[current_key].append(line)

    return {k: "\n".join(v).strip() for k, v in sections.items()}


def test_compute_sha256_normalizes_line_endings() -> None:
    unix_text = "บรรทัดแรก\nบรรทัดสอง\n"
    win_text = "  บรรทัดแรก\r\nบรรทัดสอง  \r\n"
    digest = compute_sha256(unix_text)
    assert len(digest) == 64
    assert digest == compute_sha256(win_text)


def test_schema_enforces_lifecycle_and_price_consistency() -> None:
    specs = PromoSpecs(
        monthly_price_thb=499,
        data_quota_gb=40.0,
        fup_speed_mbps=4.0,
        fup_speed_kbps=4000,
        voice_minutes=250,
        contract_months=12,
    )
    h = compute_sha256("เนื้อหาทดสอบ")

    valid = PromoChunkMetadata(
        chunk_id="TRUE-5G-TOGETHER-499::overview",
        promo_id="TRUE-5G-TOGETHER-499",
        promo_name="True 5G Together+ 499",
        brand="true",
        plan_tier="postpaid_5g",
        lifecycle_status="current_active",
        doc_version=1,
        effective_from=date(2026, 1, 1),
        section_type="overview",
        section_title="ภาพรวมแพ็กเกจ",
        section_sha256=h,
        doc_sha256=h,
        monthly_price_thb=499,
        specs=specs,
        source_file="data/day1_baseline/true_5g_together_499.md",
        source_url="https://www.true.th/truemoveh/postpaid/5g-together-499",
        citation_label="[TRUE-5G-TOGETHER-499 | overview | v1]",
    )
    assert valid.lifecycle_status == "current_active"

    # Reject invalid lifecycle status
    with pytest.raises(ValidationError):
        PromoChunkMetadata(
            **{
                **valid.model_dump(),
                "lifecycle_status": "deprecated",
            }
        )

    # Reject mismatched monthly_price_thb
    with pytest.raises(ValidationError):
        PromoChunkMetadata(
            **{
                **valid.model_dump(),
                "monthly_price_thb": 599,
            }
        )


def test_export_metadata_schema_utf8(tmp_path: Path) -> None:
    out_file = tmp_path / "metadata_schema.json"
    export_metadata_schema(out_file)
    raw = out_file.read_text(encoding="utf-8")
    parsed = json.loads(raw)

    assert "PromoSpecs" in parsed["$defs"]
    assert parsed["x-required-sections"] == list(REQUIRED_SECTIONS)
    assert "ค่าบริการรายเดือน" in raw  # verify Thai preserved with ensure_ascii=False


def test_sqlite_registry_init_and_constraints(tmp_path: Path) -> None:
    db_file = tmp_path / "test_registry.db"
    init_db(db_file)
    summary = verify_db_schema(db_file)

    assert tuple(summary.keys()) == REQUIRED_TABLES

    # Verify CHECK constraint rejects invalid lifecycle_status
    with get_connection(db_file) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO promotions (
                    promo_id, brand, promo_name, plan_tier, monthly_price_thb,
                    lifecycle_status, doc_version, doc_sha256, source_file, effective_from
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "BAD-1",
                    "true",
                    "Bad Plan",
                    "postpaid_5g",
                    499,
                    "invalid_status",
                    1,
                    "a" * 64,
                    "data/day1_baseline/bad.md",
                    "2026-01-01",
                ),
            )


def test_sample_datasets_utf8_manifest_and_day2_delta_cases() -> None:
    manifest_path = PROJECT_ROOT / "data" / "dataset_manifest.csv"
    assert manifest_path.exists()

    with manifest_path.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    day1_rows = [r for r in rows if r["batch"] == "day1_baseline"]
    day2_rows = [r for r in rows if r["batch"] == "day2_updates"]

    assert len(day1_rows) >= 8
    assert {r["day2_test_case"] for r in day2_rows} == {
        "unchanged",
        "new_promo",
        "partial_amend_fup",
        "expired_to_legacy",
    }

    # Verify every listed file exists, reads cleanly as UTF-8, and contains all 5 sections
    for row in rows:
        file_path = PROJECT_ROOT / row["file_path"]
        assert file_path.exists(), f"Missing dataset file: {row['file_path']}"
        if file_path.suffix == ".md":
            sections = _parse_markdown_sections(file_path)
            assert set(REQUIRED_SECTIONS).issubset(sections.keys()), (
                f"{row['file_path']} missing sections: {set(REQUIRED_SECTIONS) - set(sections.keys())}"
            )
            assert "*" in sections["fineprint"], f"{row['file_path']} missing asterisk fineprint"
        elif file_path.suffix == ".json":
            payload = json.loads(file_path.read_text(encoding="utf-8"))
            assert set(REQUIRED_SECTIONS).issubset(payload["sections"].keys())
            assert "*" in payload["sections"]["fineprint"]

    # Verify Day 2 partial_amend_fup changes ONLY fup_and_speed (4 sections identical!)
    d1_499 = _parse_markdown_sections(
        PROJECT_ROOT / "data" / "day1_baseline" / "true_5g_together_499.md"
    )
    d2_499 = _parse_markdown_sections(
        PROJECT_ROOT / "data" / "day2_updates" / "true_5g_together_499.md"
    )
    changed_sections = [
        sec
        for sec in REQUIRED_SECTIONS
        if compute_sha256(d1_499[sec]) != compute_sha256(d2_499[sec])
    ]
    assert changed_sections == ["fup_and_speed"]

    # Verify Day 2 unchanged has identical SHA-256 across all 5 sections
    d1_399 = _parse_markdown_sections(
        PROJECT_ROOT / "data" / "day1_baseline" / "true_5g_together_399.md"
    )
    d2_399 = _parse_markdown_sections(
        PROJECT_ROOT / "data" / "day2_updates" / "true_5g_together_399.md"
    )
    for sec in REQUIRED_SECTIONS:
        assert compute_sha256(d1_399[sec]) == compute_sha256(d2_399[sec])

    # Verify Day 2 expired_to_legacy changes lifecycle_status from current_active -> legacy_active
    d1_699 = json.loads(
        (PROJECT_ROOT / "data" / "day1_baseline" / "true_5g_max_speed_699.json").read_text(
            encoding="utf-8"
        )
    )
    d2_699 = json.loads(
        (PROJECT_ROOT / "data" / "day2_updates" / "true_5g_max_speed_699.json").read_text(
            encoding="utf-8"
        )
    )
    assert d1_699["lifecycle_status"] == "current_active"
    assert d2_699["lifecycle_status"] == "legacy_active"
    for sec in REQUIRED_SECTIONS:
        assert compute_sha256(d1_699["sections"][sec]) == compute_sha256(
            d2_699["sections"][sec]
        )
