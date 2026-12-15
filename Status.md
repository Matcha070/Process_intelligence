# Status.md — สถานะโปรเจกต์

> **อัปเดตล่าสุด:** 2026-12-15
> **Phase ปัจจุบัน:** Phase 1 — พื้นฐานธุรกิจและข้อมูล
> **สถานะรวม:** 🟡 เริ่มเขียนโค้ดแล้ว

ไฟล์นี้ตอบ 3 คำถาม: **ทำอะไรไปแล้ว · กำลังทำอะไร · ต่อไปทำอะไร**
อัปเดตทุกครั้งที่จบงานหนึ่งชิ้น (ทั้งคนและ AI)

---

## สรุปความคืบหน้า

| Phase | ชื่อ | สถานะ | ความคืบหน้า |
|---|---|---|---|
| 0 | ออกแบบและเอกสาร | 🟢 เสร็จ | ██████████ 100% |
| 1 | พื้นฐานธุรกิจและข้อมูล | 🟡 กำลังทำ | ████░░░░░░ 40% |
| 2 | ข้อมูลสากลและ Process Mining | ⚪ ยังไม่เริ่ม | ░░░░░░░░░░ 0% |
| 3 | Analytics และ Detection | ⚪ ยังไม่เริ่ม | ░░░░░░░░░░ 0% |
| 4 | Root Cause และ AI Agent | ⚪ ยังไม่เริ่ม | ░░░░░░░░░░ 0% |
| 5 | Simulation และ Optimization | ⚪ ยังไม่เริ่ม | ░░░░░░░░░░ 0% |
| 6 | Productization และ Validation | ⚪ ยังไม่เริ่ม | ░░░░░░░░░░ 0% |

สัญลักษณ์: 🟢 เสร็จ · 🟡 กำลังทำ · 🔴 ติดปัญหา · ⚪ ยังไม่เริ่ม

---

## ✅ ทำเสร็จแล้ว

- [x] เอกสารข้อกำหนดโครงการ v2.0 (ภาษาไทย)
- [x] แตกเอกสารเป็นชุดไฟล์ README / CLAUDE / Plan / Status / Design / docs
- [x] ร่าง Universal Event Schema และ DB Schema ([DataModel](docs/DataModel.md))
- [x] ร่างรูปแบบไฟล์ config โดเมน E-commerce และ Banking ([DomainConfig](docs/DomainConfig.md))
- [x] ร่างรายการเครื่องมือของ Agent ([AgentDesign](docs/AgentDesign.md))
- [x] สร้าง repo + โครงสร้างโฟลเดอร์ตาม README
- [x] ตั้ง `pyproject.toml`, ruff, pytest, `docker-compose.yml` (PostgreSQL 16)
- [x] เขียน Pydantic model ของ `Event` + test validation (`backend/core/event_schema/`, 18 tests)
- [x] สคริปต์ข้อมูลจำลอง `scripts/generate_ecommerce_data.py` (200 เคส, seed 42) ฝัง GT-E1 ถึง GT-E6 + `datasets/ecommerce/ground_truth.json` บอกเคสที่ฝังและค่าที่วัดได้จริง
- [x] `backend/domain_config/ecommerce/order_to_delivery.yaml` (คัดจาก DomainConfig.md หัวข้อ 4)
- [x] `scripts/load_events_to_db.py` โหลด CSV ลงตาราง core ได้ (test `backend/tests/database/test_load_ecommerce_sample.py`)

## 🟡 กำลังทำ

- (ยังไม่มี)

## ⏭️ งานถัดไป (เรียงตามลำดับ)

1. [ ] Alembic migration แรก (ตาราง core: organizations, processes, cases, events, activities)

**ที่เรียนรู้จากข้อมูลจำลอง:** GT-E2 และ GT-E5 ใช้ quota ตายตัวต่อกลุ่ม (ไม่ใช่สุ่มทีละเคส) เพราะที่ 200 เคสการสุ่มล้วน ๆ ทำให้ผลกลบกันได้ (เคยได้ CARRIER-B = CARRIER-C = 11.5%) · ยังไม่มีตาราง `resources` จึงเก็บชื่อผู้ทำไว้ใน `events.attributes.resource` · test RLS ใน `test_migrations.py` ต้องใช้ DB user ที่เป็น superuser (เหมือน docker-compose)

## 🔴 ติดปัญหา / รอตัดสินใจ

| เรื่อง | ตัวเลือก | สถานะ |
|---|---|---|
| เลือก LLM provider สำหรับ Agent | Claude / OpenAI / โมเดล local | รอตัดสินใจ (ไม่บล็อกจนถึง Phase 4) |
| Frontend framework | React (Vite) หรือ Next.js | รอตัดสินใจ (ไม่บล็อกจนถึง Phase 2) |
| ไลบรารีวาด Process Map | React Flow / Cytoscape.js / ภาพจาก PM4Py (Graphviz) | รอตัดสินใจ |
| ข้อมูลจำลองมีทั้ง start และ end timestamp ไหม | มีทั้งสอง (แนะนำ) / มีแค่ start | แนะนำให้มีทั้งสองเพื่อแยก waiting vs processing time — ดู [ADR-004](docs/Decisions.md) |

## 📝 บันทึกการทำงาน (Log)

ใส่บรรทัดใหม่ไว้ **ด้านบนสุด** · รูปแบบ: `วันที่ — สิ่งที่ทำ — สิ่งที่เรียนรู้/ปัญหา`

- **2026-12-15** — ตั้งโครงสร้าง repo, tooling และ `Event` model — Event ปฏิเสธ timestamp ที่ไม่มี timezone และแปลงเป็น UTC เสมอ (R8); ฟิลด์เฉพาะโดเมนต้องอยู่ใน `attributes` เท่านั้น (ฟิลด์อื่นนอก schema ถูกปฏิเสธ)
- **2026-12-10** — สร้างชุดเอกสารเริ่มต้นจาก spec v2.0 — กำหนดกฎเหล็ก 8 ข้อใน CLAUDE.md และ KPI แบบ declarative เพื่อให้ core ไม่ผูกโดเมน

---

## วิธีอัปเดตไฟล์นี้

1. ย้ายงานจาก "งานถัดไป" → "กำลังทำ" เมื่อเริ่ม
2. ย้ายไป "ทำเสร็จแล้ว" และติ๊ก `[x]` เมื่อเสร็จ (ผ่าน test แล้ว)
3. อัปเดตตาราง % ของ Phase
4. เขียน log หนึ่งบรรทัด
5. ถ้าติดปัญหา ใส่ในตาราง 🔴 พร้อมตัวเลือกที่คิดไว้
