# Design.md — การออกแบบระบบ

เอกสารนี้อธิบายว่าระบบประกอบด้วยอะไร แต่ละส่วนทำงานร่วมกันอย่างไร และทำไมออกแบบแบบนี้
รายละเอียดเชิงลึกแยกไว้ใน `docs/` (ลิงก์อยู่ท้ายแต่ละหัวข้อ)

---

## 1. แนวคิดหลัก: แยก "สิ่งที่เหมือนกันทุกธุรกิจ" ออกจาก "สิ่งที่ต่างกัน"

ทุกกระบวนการธุรกิจ ไม่ว่าจะส่งของ อนุมัติสินเชื่อ หรือรับผู้ป่วย มีโครงสร้างเดียวกัน:

> **เคส (Case)** หนึ่งเคส เดินผ่าน **กิจกรรม (Activity)** หลายขั้น แต่ละขั้นเกิดที่ **เวลา (Timestamp)** หนึ่ง โดย **ผู้ทำ (Resource)** คนหนึ่ง

| | E-commerce | Banking | Hospital |
|---|---|---|---|
| Case | คำสั่งซื้อ | คำขอสินเชื่อ | การเข้ารักษา |
| Activity | Picking, Packing | Credit Assessment | Triage |
| Resource | พนักงานคลัง | เจ้าหน้าที่สินเชื่อ | พยาบาล |
| KPI ตัวอย่าง | On-time delivery | Approval rate | Waiting time |

ดังนั้น **โค้ดคำนวณเขียนครั้งเดียว** (เวลาระหว่างกิจกรรม, อัตราเคสที่มีกิจกรรม X, ฯลฯ)
ส่วน "Picking คืออะไร" หรือ "On-time หมายถึงภายในกี่ชั่วโมง" อยู่ในไฟล์ config ของแต่ละโดเมน

---

## 2. สถาปัตยกรรม 4 ชั้น

```mermaid
flowchart TB
    subgraph L1["① User & Workspace Layer"]
        UI[Web UI: Dashboard / Process Map / Chat]
        API[FastAPI + Auth + RBAC]
    end
    subgraph L2["② Domain Configuration Layer"]
        CFG[Domain Profile · Field Mapping · Activity Mapping<br/>KPI Definitions · Business Rules · SLA · Reference Model]
    end
    subgraph L3["③ Universal Core Engine"]
        ING[Ingestion & Validation]
        NORM[Normalization]
        PD[Process Discovery]
        AN[Performance Analytics]
        BN[Bottleneck & Anomaly]
        CC[Conformance]
        RC[Root Cause]
        SIM[Simulation]
    end
    subgraph L4["④ AI Agent Layer"]
        ORC[Orchestrator - LangGraph]
        TOOLS[Analytical Tools]
        RAG[RAG: SOP / Policy / SLA docs]
    end
    DB[(PostgreSQL)]

    UI --> API
    API --> L2
    API --> L3
    API --> ORC
    ORC --> TOOLS --> L3
    ORC --> RAG
    L2 -. config .-> L3
    L3 --> DB
    L2 --> DB
```

| ชั้น | หน้าที่ | ห้ามทำ |
|---|---|---|
| ① User & Workspace | Login, จัดการองค์กร, อัปโหลดไฟล์, Dashboard, แชทกับ Agent | คำนวณ KPI เอง |
| ② Domain Config | เก็บความหมายเฉพาะโดเมน: ชื่อกิจกรรม, KPI, กฎ, SLA | มีโค้ดวิเคราะห์ |
| ③ Universal Core | คำนวณทุกอย่างแบบ deterministic จาก event + config | รู้จักชื่อโดเมนหรือ activity ใด ๆ แบบ hard-code |
| ④ AI Agent | เข้าใจคำถาม → เลือก tool → อธิบายผล | คำนวณตัวเลขเอง, เขียนข้อมูลโดยไม่ได้รับอนุมัติ |

---

## 3. การไหลของข้อมูล

### 3.1 นำเข้าข้อมูล (Import Pipeline)

```
CSV/Excel ─► [1 อ่านไฟล์] ─► [2 Field Mapping] ─► [3 Validate] ─► [4 Normalize Activity] ─► [5 บันทึก DB]
                              case_id=order_no     ฟิลด์หาย?        "pick_ok" → Picking      cases, events
                              activity=status      เวลาผิด?          แปลงเป็น UTC             + source_record_id
                              timestamp=ts         event ซ้ำ?
                                                       │
                                                       ▼
                                              Data Quality Report
```

- เก็บ **ค่าดิบ + mapping** ไว้เสมอ เพื่อย้อนกลับไปดูแหล่งที่มาได้ (Data Lineage)
- event ที่ไม่ผ่าน validate ไม่ทิ้งเงียบ ๆ แต่นับและแสดงในรายงาน

### 3.2 วิเคราะห์ (Analysis Pipeline)

```
ผู้ใช้/Agent ขอวิเคราะห์
      │
      ▼
สร้าง analysis_run (status=running, parameters)
      │
      ▼
โหลด events (กรอง org_id + process_id + ช่วงเวลา) ─► DataFrame
      │
      ▼
ฟังก์ชันใน core/ (pure function: DataFrame + config → AnalysisResult)
      │
      ▼
บันทึก analysis_results ─► คืนผลให้ UI / Agent
```

ทุกการวิเคราะห์ถูกบันทึกเป็น `analysis_run` → ตรวจย้อนหลังได้ว่าตัวเลขมาจากการรันครั้งไหน พารามิเตอร์อะไร

### 3.3 AI Agent ตอบคำถาม

```
คำถาม → โหลดบริบท (org, process, config) → จำแนกคำถาม → เลือก tool → รัน tool
     → ได้ผลแบบมีโครงสร้าง + หลักฐาน → ตรวจว่าพอตอบไหม → อธิบายเป็นภาษาธุรกิจ
     → (ถ้ามี) เสนอคำแนะนำ / simulation → ผู้ใช้อนุมัติ
```

รายละเอียด: [docs/AgentDesign.md](docs/AgentDesign.md)

---

## 4. โมดูลหลักทั้ง 10

| # | โมดูล | Input | Output | เทคโนโลยี | อยู่ใน MVP |
|---|---|---|---|---|---|
| 1 | Data Connection & Event Log | CSV/Excel | Event Log ที่ validate แล้ว + Quality Report | Pandas, Pydantic | ✅ |
| 2 | Domain & Process Config | การตั้งค่าจากผู้ใช้ / YAML | Config ที่บอกวิธีตีความข้อมูล | Pydantic, JSONB | ✅ (E-commerce) |
| 3 | Process Discovery | Event Log | Process Map, Variants | PM4Py | ✅ |
| 4 | Performance Analytics | Event Log + KPI defs | ค่า KPI, แนวโน้ม | Pandas, SQL | ✅ (พื้นฐาน) |
| 5 | Bottleneck & Anomaly | Event Log + KPI | รายการคอขวด/ผิดปกติ + หลักฐาน | IQR, Isolation Forest | ✅ (rule-based) |
| 6 | Conformance Checking | Event Log + Reference Model + Rules | จุดเบี่ยงเบน + เคสที่กระทบ | PM4Py, Rule Engine | ✅ (พื้นฐาน) |
| 7 | Root Cause Analysis | กลุ่มเคสปัญหา vs ปกติ | ปัจจัยที่เกี่ยวข้อง + ข้อจำกัด | scikit-learn, stats | ❌ |
| 8 | Simulation & Optimization | Baseline + สมมติฐาน | เปรียบเทียบสถานการณ์ | SimPy | ❌ |
| 9 | AI Agent | คำถามภาษาธรรมชาติ | คำตอบ + หลักฐาน + trace | LangGraph, LLM | ✅ (พื้นฐาน) |
| 10 | Recommendation Tracking | ข้อค้นพบ | คำแนะนำ, สถานะ, KPI ก่อน/หลัง | PostgreSQL | ❌ |

---

## 5. ทำให้ Core ไม่ผูกโดเมนได้อย่างไร (สำคัญที่สุด)

**วิธี: KPI แบบ Declarative** — แทนที่จะเขียนฟังก์ชัน `calculate_delivery_time()` ให้เขียน **ชนิด KPI ทั่วไป** ไม่กี่แบบ แล้วให้ config ระบุพารามิเตอร์

| ชนิด KPI (ใน core) | ความหมาย | E-commerce ใช้เป็น | Banking ใช้เป็น |
|---|---|---|---|
| `duration_between` | เวลาจาก activity A ถึง B | Order Placed → Delivered | Application Submitted → Loan Disbursed |
| `activity_duration` | เวลาทำงานของ activity X | Packing | Manual Review |
| `case_rate_with_activity` | % เคสที่มี activity X | Cancelled | Manual Review |
| `rework_rate` | % เคสที่ activity ใดซ้ำ | Re-picking | Document Verification ซ้ำ |
| `sla_compliance` | % เคสที่ `duration_between` ≤ เป้า | ส่งภายใน 72 ชม. | อนุมัติภายใน 5 วัน |
| `throughput` | จำนวนเคสที่ปิดต่อช่วงเวลา | คำสั่งซื้อ/วัน | คำขอ/สัปดาห์ |

ตัวอย่าง config และรายการเต็ม: [docs/DomainConfig.md](docs/DomainConfig.md)

**การพิสูจน์:** เมื่อเพิ่มโดเมน Banking ใน Phase 6 ต้องไม่มีการแก้ไฟล์ใน `backend/core/` เลย

---

## 6. ความปลอดภัยและการแยกข้อมูล (Multi-tenancy)

| ชั้น | มาตรการ |
|---|---|
| ฐานข้อมูล | ทุกตารางข้อมูลมี `organization_id` + PostgreSQL Row-Level Security |
| API | ดึง `organization_id` จาก token เท่านั้น ไม่รับจาก request body |
| สิทธิ์ | RBAC (admin / analyst / viewer) + สิทธิ์ระดับ process |
| Agent | tool ได้รับ org/process จาก server context; LLM เปลี่ยนค่านี้ไม่ได้ |
| Agent | read-only โดยค่าเริ่มต้น; SQL tool (ถ้ามี) ใช้ DB role ที่อ่านได้อย่างเดียว + จำกัดตาราง |
| RAG | กรอง vector search ด้วย org_id ห้ามดึงเอกสารข้ามองค์กร |
| Audit | บันทึก `agent_runs` (input, tool trace, output) และการกระทำสำคัญ |
| ไฟล์ | เก็บไฟล์อัปโหลดแยก path ตาม org, ไม่เปิด public |

---

## 7. API (ร่าง)

| Method | Path | หน้าที่ |
|---|---|---|
| `POST` | `/processes` | สร้างกระบวนการ (เลือก domain + template) |
| `PUT` | `/processes/{id}/config` | อัปเดต config (สร้างเวอร์ชันใหม่) |
| `POST` | `/processes/{id}/imports` | อัปโหลด CSV + field mapping |
| `GET` | `/imports/{id}` | สถานะ + Data Quality Report |
| `GET` | `/processes/{id}/map` | Process Map (nodes, edges, ความถี่, เวลา) |
| `GET` | `/processes/{id}/variants` | รายการ variant |
| `GET` | `/processes/{id}/kpis` | ค่า KPI (รับ filter ช่วงเวลา/segment) |
| `POST` | `/processes/{id}/analyses` | สั่งวิเคราะห์ (bottleneck, conformance, ...) |
| `GET` | `/analyses/{run_id}` | ผลการวิเคราะห์ |
| `POST` | `/processes/{id}/simulations` | สร้างและรัน scenario (บันทึก) |
| `GET` | `/processes/{id}/simulations[/{scenario_id}]` | scenario ที่บันทึกไว้ + ผล |
| `POST` | `/processes/{id}/simulations/compare` | เทียบ 1–4 scenario กับ baseline (ไม่บันทึก) |
| `GET` | `/processes/{id}/simulations/sensitivity` | sensitivity ±delta% |
| `GET` | `/processes/{id}/simulation/model` | pool/capacity และกลุ่มที่ baseline เรียนรู้ได้ |
| `POST` | `/agent/chat` | ถาม Agent (stream คำตอบ + tool trace) |
| `GET/POST` | `/recommendations` | จัดการคำแนะนำ |

---

## 8. ประเด็นทางวิศวกรรมที่ต้องระวัง

| ประเด็น | วิธีจัดการที่เลือก |
|---|---|
| Event log ไม่มี end timestamp | ใช้เวลาระหว่าง event ติดกันเป็น "transition time" และ **ระบุสมมติฐานในผลลัพธ์** ว่าแยก waiting/processing ไม่ได้ |
| Event เรียงผิด / ซ้ำ | sort ตาม (case_id, timestamp, lifecycle order); ซ้ำ = case+activity+timestamp+resource เดียวกัน → นับในรายงานแล้วตัดออก |
| เคสที่ยังไม่จบ | KPI แต่ละตัวระบุใน config ว่า `include_incomplete: true/false` |
| Timezone | config ระบุ `source_timezone`; เก็บ UTC; แสดงผลตาม timezone ขององค์กร |
| ไม่มี event ≠ ไม่เกิดขึ้น | รายงานเป็น "ไม่พบ event" ไม่ใช่ "ถูกข้าม" ถ้าแหล่งข้อมูลอาจบันทึกไม่ครบ |
| เทียบ KPI ข้ามโดเมน | ห้าม — KPI ผูกกับ process_id |
| เวอร์ชัน config / model | `domain_profiles`, `process_models`, `kpi_definitions` มี version; `analysis_run` บันทึกเวอร์ชันที่ใช้ |
| ตัวอย่างน้อย | แสดง `n_cases` เสมอ; เตือนเมื่อ n < 30 |

---

## เอกสารที่เกี่ยวข้อง

- [docs/DataModel.md](docs/DataModel.md) — Event schema, DB schema, data dictionary
- [docs/DomainConfig.md](docs/DomainConfig.md) — รูปแบบ config + ตัวอย่าง 2 โดเมน
- [docs/AgentDesign.md](docs/AgentDesign.md) — Agent, tools, guardrails
- [docs/Decisions.md](docs/Decisions.md) — เหตุผลของการตัดสินใจสำคัญ
