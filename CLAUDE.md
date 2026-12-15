# CLAUDE.md — คู่มือสำหรับ AI ผู้ช่วยเขียนโค้ด

ไฟล์นี้คือ "กฎของบ้าน" ที่ Claude Code (หรือ AI ผู้ช่วยตัวอื่น) ต้องอ่านก่อนทำงานในโปรเจกต์นี้
คนก็อ่านได้เช่นกัน — มันคือสรุปข้อตกลงทางเทคนิคที่สำคัญที่สุด

---

## 1. โปรเจกต์นี้คืออะไร (3 บรรทัด)

- แพลตฟอร์ม **Process Mining + AI Agent** ที่วิเคราะห์ Event Log เพื่อหาภาพกระบวนการจริง คอขวด ความผิดปกติ และจำลองการปรับปรุง
- **Domain-agnostic:** แกนหลักใช้ได้ทุกโดเมน ความต่างของแต่ละโดเมนอยู่ใน config เท่านั้น
- โดเมนสาธิตแรก: **E-commerce Order-to-Delivery** · โดเมนที่สองเพื่อพิสูจน์: **Banking Loan Approval**

รายละเอียดเต็มอยู่ที่ [Design.md](Design.md) และ [Plan.md](Plan.md)

## 2. ก่อนเริ่มงานทุกครั้ง

1. อ่าน [Status.md](Status.md) — ดูว่าอยู่ Phase ไหน งานถัดไปคืออะไร มีอะไรติดอยู่
2. ถ้างานแตะเรื่องข้อมูล อ่าน [docs/DataModel.md](docs/DataModel.md)
3. ถ้างานแตะ Agent อ่าน [docs/AgentDesign.md](docs/AgentDesign.md)
4. ถ้าจะตัดสินใจเชิงสถาปัตยกรรมที่ยังไม่มีบันทึก ให้ถามผู้ใช้ก่อน แล้วบันทึกใน [docs/Decisions.md](docs/Decisions.md)

## 3. กฎเหล็ก (ห้ามละเมิด)

| # | กฎ | ทำไม |
|---|---|---|
| R1 | **ห้ามมีตรรกะเฉพาะโดเมนใน `backend/core/`** เช่น `if domain == "ecommerce"` หรือชื่อ activity อย่าง `"Delivered"` ที่ hard-code | แกนต้องใช้ได้ทุกโดเมน ความต่างต้องอยู่ใน `domain_config/` |
| R2 | **LLM ห้ามคำนวณหรือเดาตัวเลข** ค่า KPI, จำนวนเคส, เปอร์เซ็นต์ ต้องมาจาก tool ที่คำนวณแบบ deterministic | ป้องกัน hallucination ตัวเลขผิด = ความน่าเชื่อถือหาย |
| R3 | **ทุก query ต้องกรองด้วย `organization_id`** และ Agent มีสิทธิ์เท่ากับผู้ใช้ที่ถาม `organization_id` มาจาก auth context ฝั่ง server ไม่ใช่จาก LLM | แยกข้อมูล tenant |
| R4 | **Agent เป็น read-only โดยค่าเริ่มต้น** การเปลี่ยนแปลงใด ๆ ต้องมีคนอนุมัติ | ความปลอดภัย |
| R5 | **ห้ามเรียก correlation ว่า cause** ในข้อความผลลัพธ์ ใช้คำว่า "ปัจจัยที่เกี่ยวข้อง / อาจมีส่วน" | ความถูกต้องทางสถิติ |
| R6 | **ผล simulation ต้องแนบสมมติฐานเสมอ** และระบุว่าเป็นค่าประมาณ | ไม่ทำให้ผู้ใช้เข้าใจผิด |
| R7 | **ห้ามใช้ข้อมูลจริงของบุคคล** ใน `datasets/` ใช้ข้อมูลจำลองและระบุว่าจำลอง | ความเป็นส่วนตัว |
| R8 | **เวลาทั้งหมดเก็บเป็น UTC** (`timestamptz`) แปลง timezone ตอน import ตาม config | ป้องกันบั๊ก timezone |

## 4. ข้อตกลงการเขียนโค้ด

**Python**
- Python 3.11+, ใส่ type hints ทุกฟังก์ชันสาธารณะ
- ใช้ Pydantic สำหรับ schema ของ API, config และผลลัพธ์จาก tool
- Format/lint: `ruff format` และ `ruff check`
- ทดสอบ: `pytest` — ฟังก์ชันใน `core/` ต้องมี unit test ที่ใช้ event log เล็ก ๆ ซึ่งคำนวณคำตอบด้วยมือได้
- ฟังก์ชันวิเคราะห์ควรเป็น **pure function** รับ DataFrame + config คืนผลลัพธ์แบบมีโครงสร้าง (ไม่แตะ DB โดยตรง)

**ผลลัพธ์จากเครื่องมือวิเคราะห์** ต้องมีรูปแบบนี้เสมอ (ดู [docs/AgentDesign.md](docs/AgentDesign.md))
```python
class AnalysisResult(BaseModel):
    value: Any                 # ผลลัพธ์หลัก
    method: str                # วิธีที่ใช้คำนวณ
    n_cases: int               # จำนวนเคสที่ใช้
    period: tuple[datetime, datetime] | None
    filters: dict              # ตัวกรองที่ใช้
    assumptions: list[str]     # สมมติฐาน เช่น "ไม่มี end timestamp ใช้เวลาระหว่าง event แทน"
    warnings: list[str]        # คำเตือนคุณภาพข้อมูล
    evidence_case_ids: list[str]  # ตัวอย่างเคสที่เป็นหลักฐาน (จำกัดจำนวน)
```

**ฐานข้อมูล**
- ใช้ migration (Alembic) ทุกครั้งที่แก้ schema ห้ามแก้ DB ด้วยมือ
- ฟิลด์สำคัญเป็นคอลัมน์ relational; JSONB ใช้กับ `attributes` และ `configuration` เท่านั้น

**Git**
- Commit เล็ก ๆ ข้อความบอกว่าทำอะไร เช่น `feat(core): add waiting time calculation`
- แก้โค้ดเดิมให้ diff เล็กที่สุด ไม่ rewrite ทั้งไฟล์ถ้าไม่จำเป็น

## 5. คำสั่งที่ใช้บ่อย (จะใช้ได้หลัง Phase 1)

```bash
docker compose up -d              # เปิด PostgreSQL + backend
cd backend && UPI_AUTH_MODE=dev uvicorn api.main:app --reload   # API ที่ :8000
set -a && . ./.env && set +a      # โหลด TYPHOON_API_KEY ฯลฯ จาก .env (ไม่มี key = แท็บถาม AI ตอบ 503)
cd frontend && npm install && npm run dev                          # เว็บที่ :5173 (proxy /api → :8000)
pytest backend/tests -q           # รัน test ทั้งหมด
pytest backend/tests/core -q      # รันเฉพาะแกน
ruff check backend && ruff format backend
alembic upgrade head              # อัปเดต schema
python scripts/generate_ecommerce_data.py --cases 200   # สร้างข้อมูลจำลองชุดเล็ก
python scripts/generate_banking_data.py --cases 200     # ข้อมูลจำลองโดเมนที่ 2 (Loan Approval)
docker compose --profile app up -d --build              # ทั้งระบบใน container ที่ :8000 พร้อมข้อมูลตัวอย่าง (docs/Deploy.md)
```

## 6. วิธีทำงาน

1. **ทดสอบกับข้อมูลชุดเล็กก่อนเสมอ** (เช่น 50–200 เคส) ก่อนรันกับชุดใหญ่
2. เขียน test ก่อนหรือพร้อมกับโค้ดสำหรับทุกฟังก์ชันคำนวณ
3. ทำทีละงานตาม [Plan.md](Plan.md) — อย่าข้ามไปทำฟีเจอร์หลัง MVP ก่อน MVP เสร็จ
4. **จบงานแต่ละชิ้นต้องอัปเดต [Status.md](Status.md):** ติ๊กงานที่เสร็จ, เขียนสิ่งที่เรียนรู้/ปัญหา, ระบุงานถัดไป
5. ถ้าเจอสิ่งที่ spec ไม่ได้ระบุ ให้เลือกทางที่ปลอดภัยกว่า แล้วบันทึกใน Decisions.md

## 7. เช็คลิสต์ก่อนบอกว่า "เสร็จ"

- [ ] `pytest` ผ่าน
- [ ] `ruff check` ไม่มี error
- [ ] ไม่มี `if domain ==` หรือชื่อ activity ฮาร์ดโค้ดใน `core/` (`grep -rn "ecommerce\|banking" backend/core` ต้องว่าง)
- [ ] query ใหม่มีการกรอง `organization_id`
- [ ] อัปเดต Status.md แล้ว
