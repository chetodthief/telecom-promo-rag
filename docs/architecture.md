# สถาปัตยกรรมระบบ True/dtac Enterprise Promotion RAG

เอกสารนี้อธิบายสถาปัตยกรรมเป้าหมายของระบบ **True/dtac Enterprise Promotion RAG** ซึ่งวางรากฐาน Schema, SQLite Registry และชุดข้อมูลทดสอบไว้ครบถ้วนตั้งแต่เฟส **T1** เพื่อรองรับการเชื่อมต่อ Qdrant Vector DB และ LangGraph ในเฟสถัดไป

---

## 1. หลักการออกแบบหลัก (Core Architectural Invariants)

| หัวข้อ | ข้อกำหนดบังคับ | เหตุผลทางวิศวกรรม |
|---|---|---|
| **Lifecycle Status** | จำกัด 3 ค่าเท่านั้น: `current_active`, `legacy_active`, `archived` | ป้องกันการนำแพ็กเกจเก่าที่ปิดขายแล้วมาตอบผิดว่าเป็นแพ็กปัจจุบัน แต่ยังเก็บ `legacy_active` ไว้เปรียบเทียบอัปเกรดได้ |
| **Section-level Chunking** | แบ่งเอกสารทุกแพ็กเกจเป็น 5 หมวดคงที่: `overview`, `price_and_net`, `fup_and_speed`, `privileges`, `fineprint` | ป้องกันข้อความสเปกและเงื่อนไขดอกจัน (`*`, `**`) ถูกตัดขาดกลางประโยค และทำให้ซิงก์เฉพาะส่วนที่แก้ได้ |
| **SHA-256 Delta Sync** | คำนวณ SHA-256 ระดับ Section เทียบกับตาราง `chunk_states` ใน SQLite | ลดค่าใช้จ่าย Embedding และหลีกเลี่ยงการ Re-index ทั้งก้อนเมื่อมีการปรับแก้เฉพาะจุด (เช่น ความเร็ว FUP) |
| **Vector Store Portability** | เตรียมคอนฟิกผ่าน `.env` (`QDRANT_MODE=local` → `./qdrant_db` หรือ `docker` → `QDRANT_URL`) | พัฒนาและทดสอบบน Windows 11 ได้ทันทีโดยไม่ต้องรัน Docker และสลับขึ้น Container/Production ได้โดยไม่แก้โค้ด |

---

## 2. แผนผังที่ 1: Delta Sync & Partial Update Flow (SHA-256 ระดับ Section Chunk)

เมื่อมีชุดข้อมูลอัปเดตรายวัน (เช่น `data/day2_updates/`) ระบบ Ingestion จะแตกไฟล์เป็น 5 Section คงที่ คำนวณ `compute_sha256()` และตัดสินใจแยกเป็น **4 กรณีหลัก** โดยบันทึกสถานะลง SQLite (`data/registry.db`) และปรับปรุงเวกเตอร์/Payload ใน Qdrant แบบประหยัดต้นทุนที่สุด

```mermaid
flowchart TD
    A["รับไฟล์แพ็กเกจ Day N<br/>(Markdown / JSON, UTF-8)"] --> B["แยกเนื้อหาเป็น 5 Fixed Sections<br/>overview | price_and_net | fup_and_speed | privileges | fineprint"]
    B --> C["คำนวณ SHA-256 ระดับ Section<br/>และระดับ Document"]
    C --> D["ตรวจสอบสถานะเดิมใน SQLite<br/>(ตาราง promotions และ chunk_states)"]

    D --> E{"เปรียบเทียบรายการแพ็กเกจและ<br/>section_sha256"}

    E -->|"กรณี 1: มีอยู่ใน Registry<br/>และ section_sha256 เท่าเดิม"| F1["SKIP<br/>ไม่ต้อง Re-embed / ไม่แตะ Qdrant"]
    F1 --> L1["บันทึก sync_logs (action = skip)"]

    E -->|"กรณี 2: แพ็กเกจหรือ Section ใหม่<br/>(New Promo)"| F2["NEW<br/>สร้าง Embedding ครบ 5 Sections<br/>Qdrant upsert(point_id, vector, payload)"]
    F2 --> U2["INSERT promotions & chunk_states<br/>(lifecycle_status = current_active)"]
    U2 --> L2["บันทึก sync_logs (action = new)"]

    E -->|"กรณี 3: แพ็กเกจเดิม แต่บาง Section<br/>มี section_sha256 เปลี่ยน (เช่น FUP)"| F3["PARTIAL UPSERT<br/>Re-embed เฉพาะ Section ที่เปลี่ยน<br/>Qdrant upsert เฉพาะ point_id เดิม"]
    F3 --> U3["UPDATE section_sha256 & doc_version<br/>(Section อื่นที่เหมือนเดิมถูก Skip)"]
    U3 --> L3["บันทึก sync_logs (action = partial_upsert)"]

    E -->|"กรณี 4: ปิดการขาย / หายจาก Catalog ปัจจุบัน<br/>(Expired / Removed)"| F4["EXPIRED / REMOVED<br/>ไม่ Re-embed!<br/>เรียก Qdrant set_payload อัปเดต<br/>lifecycle_status = legacy_active หรือ archived"]
    F4 --> U4["UPDATE promotions & chunk_states<br/>(lifecycle_status + effective_to)"]
    U4 --> L4["บันทึก sync_logs (action = expired_to_legacy / archived)"]

    L1 --> Z["จบกระบวนการ Delta Sync<br/>สถานะ SQLite และ Qdrant ตรงกัน 100%"]
    L2 --> Z
    L3 --> Z
    L4 --> Z
```

---

## 3. แผนผังที่ 2: LangGraph Dual-Retrieval Compare Flow

เมื่อผู้ใช้งานสอบถามข้อมูล ระบบจะจัดเส้นทางคำถาม (Router) แยกเป็น 2 เส้นทางหลัก เพื่อไม่ให้แพ็กเกจเก่า (`legacy_active`) ปนเข้าไปในคำตอบทั่วไป แต่สามารถดึงแพ็กเกจเก่ามาเปรียบเทียบความคุ้มค่ากับแพ็กเกจปัจจุบันในช่วงราคาใกล้เคียง (±100–200 บาท) ได้อย่างแม่นยำ

```mermaid
flowchart TD
    Q["คำถามจากผู้ใช้ / พนักงานขาย<br/>(ภาษาไทย)"] --> R{"LangGraph Router Node<br/>จำแนกเจตนาคำถาม (Intent)"}

    R -->|"GENERAL_QA<br/>ถามโปรโมชันปัจจุบัน / เงื่อนไข / FUP"| G1["Qdrant Filtered Search<br/>Filter: lifecycle_status == 'current_active'<br/>(+ brand / price ถ้าระบุ)"]
    G1 --> G2["ดึง Chunks ที่เกี่ยวข้อง<br/>และแนบ fineprint ดอกจัน (*) อัตโนมัติ"]
    G2 --> G3["Answer Synthesis Node<br/>สรุปคำตอบ + ตารางสเปก + Citation"]
    G3 --> OUT["ส่งคำตอบพร้อมแหล่งอ้างอิง<br/>[promo_id | section_type | doc_version]"]

    R -->|"COMPARE_UPGRADE<br/>เปรียบเทียบโปรเดิมเพื่อเสนออัปเกรด"| C0["Entity & Price Extractor<br/>สกัดรหัส/ชื่อโปรเดิม และราคาเดิม (P_old)"]

    C0 --> SA["สาย A: ค้นหาแพ็กเกจเดิมของลูกค้า<br/>Qdrant Filter:<br/>lifecycle_status == 'legacy_active'<br/>(หรือระบุ promo_id เดิม)"]
    C0 --> SB["สาย B: ค้นหาแพ็กเกจอัปเกรดปัจจุบัน<br/>Qdrant Filter:<br/>lifecycle_status == 'current_active'<br/>AND monthly_price_thb อยู่ในช่วง P_old ± 100..200 บาท"]

    SA --> J["Dual-Context Join & Comparator Node<br/>เทียบสเปกแบบ Side-by-Side:<br/>ราคา | โควต้า 5G | ความเร็ว FUP | โทรฟรี | สัญญา 12 เดือน | ดอกจัน (*)"]
    SB --> J

    J --> C2["Upgrade Recommendation Node<br/>ชี้จุดคุ้มค่าที่เพิ่ม + แจ้งเงื่อนไขสัญญา/ดอกจันครบถ้วน + Citation"]
    C2 --> OUT
```

---

## 4. โครงสร้างข้อมูลและตารางจัดเก็บ (Storage Architecture)

### 4.1 SQLite Metadata & State Registry (`data/registry.db`)
กำหนด DDL ไว้ใน `src/init_db.sql` และสร้าง/ตรวจสอบผ่าน `src/db.py` ประกอบด้วย 3 ตาราง:
1. **`promotions`**: เก็บข้อมูลหลักระดับแพ็กเกจ (`promo_id`, `brand`, `monthly_price_thb`, `lifecycle_status`, `doc_version`, `doc_sha256`, `effective_from`, `effective_to`)
2. **`chunk_states`**: เก็บสถานะระดับ Section (`chunk_id`, `promo_id`, `section_type`, `section_sha256`, `qdrant_point_id`, `lifecycle_status`, `is_deleted`) สำหรับทำ SHA-256 Delta Sync และชี้เป้า `set_payload`
3. **`sync_logs`**: เก็บประวัติการซิงก์ทุกครั้ง (`run_id`, `action`, `old_sha256`, `new_sha256`, `old_status`, `new_status`, `detail`) เพื่อการตรวจสอบย้อนหลัง (Auditability)

### 4.2 Qdrant Vector DB Configuration (เตรียมพร้อมสำหรับเฟสถัดไป)
สลับโหมดผ่านไฟล์ `.env` (ดูตัวอย่างใน `.env.example`):
- **Local Mode (ค่าเริ่มต้นสำหรับพัฒนาบน Windows 11):** `QDRANT_MODE=local`, `QDRANT_LOCAL_PATH=./qdrant_db`
- **Docker / Server Mode (Production):** `QDRANT_MODE=docker`, `QDRANT_URL=http://localhost:6333`
