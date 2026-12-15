# Plan.md — แผนการพัฒนา

แผนนี้แบ่งงานเป็น 6 Phase ใช้เวลาประมาณ **12–16 สัปดาห์** (ปรับได้ตามเวลาว่างและประสบการณ์)
ความคืบหน้าจริงอัปเดตที่ [Status.md](Status.md) — ไฟล์นี้คือ "แผน" ไม่ใช่ "สถานะ"

---

## ภาพรวม

```
สัปดาห์   1-2        3-5           6-8            9-11           12-13          14-16
        ┌────────┐ ┌───────────┐ ┌────────────┐ ┌────────────┐ ┌────────────┐ ┌──────────────┐
        │ P1     │ │ P2        │ │ P3         │ │ P4         │ │ P5         │ │ P6           │
        │ ข้อมูล  │→│ Process   │→│ Analytics  │→│ Root Cause │→│ Simulation │→│ Productize + │
        │ พื้นฐาน │ │ Mining    │ │ Detection  │ │ AI Agent   │ │ What-if    │ │ โดเมนที่ 2    │
        └────────┘ └───────────┘ └────────────┘ └────────────┘ └────────────┘ └──────────────┘
        ◄──────────────────── MVP ─────────────────────►
```

> **MVP = จบ P1–P3 + Agent พื้นฐานจาก P4** — ได้ workflow ครบตั้งแต่อัปโหลดไฟล์จนถาม AI ได้
> ถ้าเวลาน้อย ให้ทำ MVP ให้เสร็จและดีก่อน ดีกว่ามีทุกฟีเจอร์แต่ไม่มีอันไหนใช้ได้จริง

---

## MVP Scope (ต้องมีในรุ่นแรก)

- [ ] อัปโหลด Event Log แบบ CSV
- [ ] ตรวจคุณภาพข้อมูล + รายงาน Data Quality
- [ ] จับคู่คอลัมน์แบบทั่วไป (Generic Field Mapping)
- [ ] ปรับชื่อ Activity ให้เป็นมาตรฐาน (Activity Normalization)
- [ ] Config ของกระบวนการ E-commerce
- [ ] Process Discovery ด้วย PM4Py
- [ ] Process Map + Variant Analysis
- [ ] คำนวณ Cycle Time และ Waiting Time
- [ ] KPI Dashboard พื้นฐาน
- [ ] ตรวจจับคอขวดแบบใช้กฎ (Rule-based)
- [ ] Conformance Checking พื้นฐาน
- [ ] AI Agent ที่เรียกใช้เครื่องมือวิเคราะห์
- [ ] คำตอบที่มีหลักฐานประกอบ

**หลัง MVP:** Root Cause Analysis, Anomaly Detection (ML), Simulation, Recommendation Tracking, ตรวจสอบโดเมนที่สอง, Database/API Connectors

---

## Phase 1 — พื้นฐานธุรกิจและข้อมูล (สัปดาห์ 1–2)

**เป้าหมาย:** รู้ชัดว่าจะสร้างอะไร ข้อมูลหน้าตาแบบไหน และมีข้อมูลจำลองให้ทดลอง

| งาน | รายละเอียด |
|---|---|
| ตั้งค่า repo | โครงสร้างโฟลเดอร์, `pyproject.toml`, ruff, pytest, `docker-compose.yml` (PostgreSQL) |
| Event Log Schema | นิยาม Pydantic model ของ event มาตรฐาน (ดู [DataModel](docs/DataModel.md)) |
| Database Schema | สร้างตารางหลักด้วย SQLAlchemy + Alembic migration แรก |
| ข้อมูลจำลอง E-commerce | สคริปต์สร้าง event log ที่ **ฝังปัญหาไว้ให้ค้นพบ** เช่น คลัง B แพ็กช้า, ขนส่งเจ้า C ส่งไม่สำเร็จบ่อย |
| Config E-commerce | ไฟล์ YAML: activities, KPIs, SLA, process model ที่คาดหวัง |
| กฎคุณภาพข้อมูล | รายการตรวจ: ฟิลด์หาย, timestamp ผิด, event ซ้ำ, ลำดับผิด |

**สิ่งส่งมอบ:** Product Spec, Data Dictionary, DB Schema, Synthetic Dataset, Demo Process Definition
**Definition of Done:** รัน `scripts/generate_ecommerce_data.py` ได้ไฟล์ CSV ที่ validate ผ่าน schema และ insert ลง DB ได้

---

## Phase 2 — ข้อมูลสากลและ Process Mining (สัปดาห์ 3–5)

**เป้าหมาย:** อัปโหลด CSV แล้วเห็น Process Map

| งาน | รายละเอียด |
|---|---|
| CSV Upload API | `POST /processes/{id}/imports` รับไฟล์ + mapping |
| Data Validation | ตรวจตามกฎ Phase 1 สร้าง `data_quality_summary` |
| Field Mapping | ผู้ใช้เลือกว่าคอลัมน์ไหนคือ case_id / activity / timestamp / resource |
| Activity Normalization | map ชื่อดิบ → ชื่อมาตรฐาน เช่น `"pick_done"`, `"Picked"` → `Picking` |
| จัดเก็บ Event Log | บันทึกลงตาราง `cases`, `events` พร้อม `source_record_id` (lineage) |
| เชื่อม PM4Py | แปลง DataFrame → PM4Py event log |
| Process Discovery | Directly-Follows Graph (DFG) + Inductive Miner |
| Variant Analysis | นับ variant, % เคส, เวลาเฉลี่ยต่อ variant |
| Process Map UI | หน้าแสดงแผนผังแบบโต้ตอบได้ (กรองตามความถี่) |

**สิ่งส่งมอบ:** Event Log Pipeline, Process Discovery Module, Process Map Visualization, Variant Analysis
**Definition of Done:** อัปโหลด CSV ข้อมูลจำลอง → เห็นแผนผัง + ตาราง variant บนหน้าเว็บ

---

## Phase 3 — Analytics และ Detection (สัปดาห์ 6–8)

**เป้าหมาย:** รู้ว่าอะไรช้า อะไรผิดปกติ อะไรผิดกฎ

| งาน | รายละเอียด |
|---|---|
| KPI Engine | คำนวณ KPI จาก config แบบ declarative (ดู [DomainConfig](docs/DomainConfig.md#kpi)) |
| Cycle / Waiting / Processing Time | แยกเวลารอกับเวลาทำงานให้ชัด (ดูตัวอย่างใน [Glossary](docs/Glossary.md)) |
| Performance Dashboard | KPI cards, แนวโน้มรายสัปดาห์, เปรียบเทียบตาม segment |
| Bottleneck Detection | กฎ: transition ที่เวลารอ median สูงสุด / เกิน threshold |
| Anomaly Detection (พื้นฐาน) | IQR บน cycle time, เคสที่ loop ซ้ำผิดปกติ |
| Conformance Checking | เทียบกับ process model ที่คาดหวัง + rule engine (เช่น "ห้ามส่งก่อนจ่ายเงิน") |
| หลักฐาน | ทุกผลลัพธ์แนบรายการเคสที่ได้รับผลกระทบ |

**สิ่งส่งมอบ:** KPI Dashboard, Bottleneck Report, Anomaly Report, Conformance Report
**Definition of Done:** ระบบค้นพบ "ปัญหาที่ฝังไว้" ในข้อมูลจำลองได้ครบ

---

## Phase 4 — Root Cause และ AI Agent (สัปดาห์ 9–11)

**เป้าหมาย:** ถามเป็นภาษาไทย/อังกฤษได้ และได้คำตอบที่มีหลักฐาน

| งาน | รายละเอียด |
|---|---|
| Case Group Comparison | เทียบเคสที่มีปัญหา vs ไม่มีปัญหา ตาม attribute |
| Factor Analysis | Decision tree / feature importance / สถิติเปรียบเทียบกลุ่ม |
| Tool Interface | ห่อฟังก์ชันวิเคราะห์เป็น tool ที่มี schema ชัดเจน |
| LangGraph Workflow | Orchestrator → เลือก tool → รัน → ตรวจหลักฐาน → อธิบาย |
| โหลดบริบทโดเมน | ดึง config, KPI, business rules ของกระบวนการที่เลือก |
| ควบคุมสิทธิ์ | inject `organization_id`, `process_id` จาก server เข้า tool |
| Answer Validator | ตรวจว่าตัวเลขในคำตอบมาจาก tool output จริง |
| ทดสอบกรณีข้อมูลไม่พอ | Agent ต้องตอบว่า "ข้อมูลไม่พอ" แทนการเดา |

**สิ่งส่งมอบ:** Root Cause Module, AI Process Intelligence Agent, Tool Execution Trace, คำตอบพร้อมหลักฐาน
**Definition of Done:** ผ่านชุดคำถามทดสอบใน [Evaluation](docs/Evaluation.md#agent-test-set)

---

## Phase 5 — Simulation และ Optimization (สัปดาห์ 12–13)

**เป้าหมาย:** ตอบคำถาม "ถ้า…จะเป็นอย่างไร"

| งาน | รายละเอียด |
|---|---|
| Baseline Simulation | SimPy model จาก process จริง: อัตรางานเข้า, เวลาบริการ, ทรัพยากร |
| สมมติฐานเวลาบริการ | fit distribution จากข้อมูลจริง (หรือใช้ empirical sampling) |
| ปรับ Resource Capacity | เปลี่ยนจำนวนพนักงาน/สถานี |
| Scenario Comparison | Baseline vs Alternative หลายรอบ (replications) พร้อมช่วงความเชื่อมั่น |
| Sensitivity Analysis | ผลเปลี่ยนแค่ไหนเมื่อพารามิเตอร์เปลี่ยน |

**สิ่งส่งมอบ:** Simulation Engine, Scenario Comparison UI, Optimization Report
**Definition of Done:** Baseline simulation ให้ cycle time ใกล้ข้อมูลจริง (คลาดเคลื่อนไม่เกินเกณฑ์ที่ตั้งใน Evaluation)

---

## Phase 6 — Productization และ Validation (สัปดาห์ 14–16)

**เป้าหมาย:** พร้อมโชว์ใน Portfolio และพิสูจน์ว่าใช้ได้หลายโดเมนจริง

| งาน | รายละเอียด |
|---|---|
| Workspace / Process Config UI | สร้างกระบวนการและตั้งค่าผ่านหน้าเว็บ |
| Recommendation Tracking | บันทึกคำแนะนำ ผู้รับผิดชอบ สถานะ KPI ก่อน/หลัง |
| ปรับ UX Dashboard | ให้คนไม่ใช่สาย tech อ่านเข้าใจ |
| Docker Deployment | `docker compose up` แล้วใช้ได้ทันที |
| Tests + CI | GitHub Actions รัน test + lint ทุก push |
| **โดเมนที่ 2: Banking** | ข้อมูลจำลอง + config Loan Approval — **ห้ามแก้ `core/`** |
| Documentation | API docs, screenshots, known limitations |
| Demo | วิดีโอหรือสไลด์ตาม [Demo.md](docs/Demo.md) |

**สิ่งส่งมอบ:** End-to-End Demo, Multi-Domain Validation, GitHub Repo, Technical Docs, Demo Video
**Definition of Done:** เพิ่มโดเมน Banking ได้โดย `git diff backend/core` ว่างเปล่า

---

## ความเสี่ยงและวิธีรับมือ

| ความเสี่ยง | ผลกระทบ | วิธีรับมือ |
|---|---|---|
| ขอบเขตใหญ่เกินเวลา | ไม่เสร็จสักอย่าง | ทำ MVP ให้จบก่อน ฟีเจอร์อื่นตัดได้ |
| PM4Py เรียนรู้ยาก | Phase 2 ล่าช้า | เริ่มจาก DFG ที่เขียนเองด้วย Pandas ก่อน แล้วค่อยใช้ PM4Py |
| ข้อมูลจำลองไม่สมจริง | ผลวิเคราะห์ไม่น่าสนใจ | ฝังปัญหาที่รู้คำตอบไว้ล่วงหน้า ใช้เป็น ground truth |
| LLM ตอบตัวเลขผิด | ความน่าเชื่อถือหาย | Answer Validator + กฎ R2 ใน CLAUDE.md |
| ตรรกะโดเมนรั่วเข้า core | เสียจุดขายหลัก | เช็คด้วย grep ใน CI + ทดสอบโดเมนที่สองให้เร็ว |
| ค่าใช้จ่าย LLM | งบบานปลาย | cache ผลลัพธ์, ใช้โมเดลเล็กกับงานจำแนกคำถาม |
