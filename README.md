# True/dtac Enterprise Promotion RAG (Phase T1)

ระบบ **Enterprise Promotion RAG** สำหรับจัดการและสืบค้นข้อมูลแพ็กเกจโทรคมนาคม **True** และ **dtac** โดยออกแบบให้รองรับวงจรชีวิตแพ็กเกจ (Lifecycle Management), การซิงก์ข้อมูลแบบ **Delta Sync ระดับ Section ด้วย SHA-256** และการเปรียบเทียบแพ็กเกจเดิมกับแพ็กเกจอัปเกรดผ่าน **LangGraph Dual-Retrieval Compare Flow**

> **สถานะปัจจุบัน (Phase T1 — Foundation):** วางโครงสร้างโปรเจกต์, Metadata Schema (Pydantic v2), SQLite State Registry, เอกสารสถาปัตยกรรม (Mermaid) และชุดข้อมูลจำลองภาษาไทยครบทั้ง Day 1 Baseline และ Day 2 Updates (ยังไม่เชื่อม Qdrant/LangGraph/UI จริงในเฟสนี้)

---

## กติกาหลักด้านสถาปัตยกรรมที่รองรับครบตั้งแต่เฟส T1

1. **Lifecycle Status 3 ค่าคงที่:** `current_active`, `legacy_active`, `archived`
2. **Delta Sync ระดับ Section Chunk ด้วย SHA-256 (4 กรณี):**
   - `skip`: เนื้อหาไม่เปลี่ยน ข้ามการ re-embed
   - `new`: แพ็กเกจ/section ใหม่ ทำ embed และ upsert ลง Qdrant
   - `partial_upsert`: แก้ไขเฉพาะบาง section (เช่น ปรับความเร็ว FUP) ทำ re-embed และ upsert เฉพาะ section ที่เปลี่ยน
   - `expired_to_legacy` / `archived`: แพ็กเกจปิดขายหรือหมดอายุ อัปเดต metadata ด้วย `set_payload` โดยไม่ต้อง re-embed
3. **Section-level Chunking 5 หมวดคงที่:** `overview`, `price_and_net`, `fup_and_speed`, `privileges`, `fineprint` (เก็บเงื่อนไขดอกจัน `*` ครบถ้วน)
4. **LangGraph Dual-Retrieval Compare Flow (สำหรับเฟสถัดไป):**
   - `GENERAL_QA`: ค้นหาเฉพาะ `lifecycle_status = "current_active"`
   - `COMPARE_UPGRADE`: ค้นหาคู่ขนาน สาย A (`legacy_active` แพ็กเดิมลูกค้า) + สาย B (`current_active` ช่วงราคาใกล้เคียง ±100–200 บาท)

รายละเอียดแผนผังสถาปัตยกรรมทั้งหมดอ่านได้ที่ [docs/architecture.md](docs/architecture.md)

---

## โครงสร้างโฟลเดอร์เฟส T1

```text
telecom-promo-rag/
├── .env.example                 # ตัวอย่างตัวแปรระบบ (LLM, Embedding, Qdrant Local/Docker, SQLite)
├── .gitignore                   # ป้องกัน .env, .venv/, qdrant_db/, data/*.db และไฟล์แคช
├── pyproject.toml               # คอนฟิกโปรเจกต์สำหรับ uv และ dependencies เฟส T1
├── metadata_schema.json         # JSON Schema ที่ export จาก src/schema.py (UTF-8)
├── README.md                    # คู่มือโปรเจกต์ภาษาไทย
├── docs/
│   └── architecture.md          # เอกสารสถาปัตยกรรม + แผนผัง Mermaid 2 แผนผัง
├── src/
│   ├── __init__.py
│   ├── schema.py                # Pydantic models (PromoSpecs, PromoChunkMetadata) + compute_sha256
│   ├── init_db.sql              # DDL สร้างตาราง promotions, chunk_states, sync_logs
│   └── db.py                    # สร้างและตรวจสอบฐานข้อมูล SQLite (data/registry.db)
├── data/
│   ├── dataset_manifest.csv     # ทะเบียนรวมชุดข้อมูล Day 1 และ Day 2 พร้อมคอลัมน์ day2_test_case
│   ├── day1_baseline/           # ชุดข้อมูลตั้งต้น 10 แพ็กเกจ (True/dtac, 399–699 บาท, .md/.json)
│   └── day2_updates/            # ชุดข้อมูลอัปเดต Day 2 ครบ 4 เคสทดสอบ Delta Sync
└── tests/
    └── test_t1_foundation.py    # ชุดทดสอบอัตโนมัติสำหรับ Schema, SQLite, UTF-8 และข้อมูลจำลอง
```

---

## วิธีติดตั้งและรันทดสอบเฟส T1 (Windows 11 + uv)

```powershell
# 1. สร้าง .venv และติดตั้ง dependencies ด้วย uv
uv sync

# 2. ทดสอบ Schema และ export ไฟล์ metadata_schema.json (UTF-8)
uv run python src/schema.py

# 3. สร้างและตรวจสอบฐานข้อมูล SQLite (data/registry.db) ทั้ง 3 ตาราง
uv run python src/db.py

# 4. รันชุดทดสอบอัตโนมัติ (ตรวจสอบ Schema, DB, UTF-8 และ Day 1/Day 2 Dataset)
uv run pytest -v
```

---

## หมายเหตุด้านความปลอดภัยและข้อมูล
- ข้อมูลแพ็กเกจทั้งหมดใน `data/` เป็น **ข้อมูลจำลองเพื่อการพัฒนาและทดสอบระบบ** ไม่มีข้อมูลส่วนบุคคล (PII) และไม่มีการเก็บ API Key ในโค้ด
- ไฟล์รันไทม์อย่าง `.env`, `.venv/`, `qdrant_db/` และ `data/registry.db` ถูกกันออกจาก Git ด้วย `.gitignore` เรียบร้อยแล้ว
