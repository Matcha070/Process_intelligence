# AgentDesign.md — การออกแบบ AI Agent

---

## 1. หลักการเดียวที่สำคัญที่สุด

> **LLM ตีความและอธิบาย — Tool คำนวณ**

LLM เก่งเรื่องเข้าใจคำถามและอธิบายเป็นภาษาคน แต่ **ไม่น่าเชื่อถือเรื่องตัวเลข**
ดังนั้นตัวเลขทุกตัวในคำตอบ (KPI, จำนวนเคส, เปอร์เซ็นต์, เวลา) ต้องมาจากผลของ tool เท่านั้น

```
❌ ผู้ใช้: "เวลาส่งเฉลี่ยเท่าไร"  →  LLM: "ประมาณ 2 วันครับ"           (เดา)
✅ ผู้ใช้: "เวลาส่งเฉลี่ยเท่าไร"  →  calculate_kpi("e2e_cycle_time")
                                 →  {"value": 41.5, "unit": "hours", "n_cases": 1873, ...}
                                 →  LLM: "มัธยฐาน 41.5 ชม. จาก 1,873 คำสั่งซื้อ (1–30 พ.ย.)"
```

---

## 2. ลำดับการทำงาน

```mermaid
flowchart TD
    Q[ผู้ใช้ส่งคำถาม] --> CTX[โหลดบริบท<br/>org · process · config · KPI · rules]
    CTX --> CLS[จำแนกประเภทคำถาม]
    CLS --> PLAN[Orchestrator วางแผน: ต้องใช้ tool อะไร]
    PLAN --> RUN[รัน tool - deterministic<br/>org_id/process_id ถูก inject จาก server]
    RUN --> CHECK{หลักฐานพอไหม?<br/>n_cases พอ? มี warning?}
    CHECK -- ไม่พอ --> ABSTAIN[บอกว่าข้อมูลไม่พอ + ต้องการอะไรเพิ่ม]
    CHECK -- พอ --> EXPLAIN[อธิบายผล + ความไม่แน่นอน + ข้อจำกัด]
    EXPLAIN --> VAL[Answer Validator<br/>ตัวเลขทุกตัวต้องอยู่ใน tool output]
    VAL --> REC{ต้องเสนอคำแนะนำ/simulation?}
    REC -- ใช่ --> DRAFT[ร่างคำแนะนำ → รอผู้ใช้อนุมัติ]
    REC -- ไม่ --> OUT[ตอบผู้ใช้ + แสดง tool trace]
    DRAFT --> OUT
```

---

## 3. ประเภทคำถาม → Tool ที่ใช้

| ประเภท | ตัวอย่างคำถาม | Tool หลัก |
|---|---|---|
| ภาพรวม | "สรุปกระบวนการเดือนนี้" | `get_process_summary`, `calculate_kpi` |
| KPI | "On-time rate เท่าไร" | `calculate_kpi` |
| เส้นทาง | "variant ไหนช้าที่สุด" | `get_process_variants` |
| คอขวด | "ขั้นไหนรอนานที่สุด" | `identify_bottlenecks` |
| ความผิดปกติ | "มีเคสแปลก ๆ ไหม" | `detect_anomalies` |
| กฎ/SLA | "เคสไหนผิด SLA" | `check_conformance` |
| สาเหตุ | "ทำไมส่งช้า" | `compare_case_groups`, `analyze_candidate_factors` |
| What-if | "ถ้าเพิ่มคนแพ็ก 2 คน" | `run_simulation`, `compare_scenarios` |
| รายงาน | "ทำสรุปให้ผู้บริหาร" | `generate_report` |
| นโยบาย | "SOP บอกว่าต้องส่งภายในกี่วัน" | `search_documents` (RAG) |

---

## 4. รายการ Tools

ทุก tool รับ `context` (org_id, process_id, user_id) จาก server — **LLM ส่งค่านี้เองไม่ได้**
ทุก tool คืน `AnalysisResult` (ดูหัวข้อ 4 ใน [CLAUDE.md](../CLAUDE.md))

| Tool | พารามิเตอร์ที่ LLM กำหนดได้ | คืนค่า |
|---|---|---|
| `get_process_summary` | period | จำนวนเคส, activity, variant, KPI หลัก |
| `calculate_kpi` | kpi_id, period, segment_by? | ค่า KPI (+ แยกตาม segment) |
| `get_process_variants` | period, top_n, sort_by | รายการ variant + ความถี่ + เวลา |
| `identify_bottlenecks` | period, top_n | transition/activity ที่รอนานสุด + เคสตัวอย่าง |
| `detect_anomalies` | period, method | เคสผิดปกติ + เหตุผล + ระดับความรุนแรง |
| `check_conformance` | period, rule_ids? | การละเมิดกฎ/โมเดล + เคสที่กระทบ |
| `compare_case_groups` | group_a_filter, group_b_filter, metrics | สถิติเปรียบเทียบสองกลุ่ม |
| `analyze_candidate_factors` | target (เช่น "late_delivery"), attributes | ปัจจัยเรียงตามความสัมพันธ์ + วิธี + ข้อจำกัด |
| `run_simulation` | changes (capacity, service_time, waiting_time, arrival_rate), period | KPI ที่ประมาณ + สมมติฐาน + ช่วงความเชื่อมั่น (ADR-017) |
| `compare_scenarios` | scenarios (2–4 ชุด changes) | ตารางเปรียบเทียบกับ baseline |
| `simulation_sensitivity` | delta_pct (10/20/30) | พารามิเตอร์ที่ทำให้ cycle time แกว่งมากสุด |
| `generate_report` | period, audience | โครงรายงานที่อ้างอิง analysis_run_id |
| `search_documents` | query | ข้อความจาก SOP/นโยบาย (เฉพาะขององค์กรนี้) |

### ตัวอย่าง output ของ tool

```json
{
  "value": [
    {"from": "Packing", "to": "Handed to Carrier", "median_wait_hours": 4.1, "p90_wait_hours": 9.8, "n_cases": 1820}
  ],
  "method": "median waiting time per transition, top 1",
  "n_cases": 1873,
  "period": ["2026-11-01T00:00:00Z", "2026-11-30T23:59:59Z"],
  "filters": {},
  "assumptions": ["waiting time = start(next) - end(prev)"],
  "warnings": ["53 cases excluded: incomplete"],
  "evidence_case_ids": ["ORD-0192", "ORD-0441", "ORD-0877"],
  "analysis_run_id": "run_8f2c"
}
```

---

## 5. บทบาท (Roles)

ไม่จำเป็นต้องเป็น LLM แยกตัว — เป็น **node ใน LangGraph กราฟเดียว** ที่มี prompt และชุด tool ต่างกัน

| บทบาท | หน้าที่ | Tools |
|---|---|---|
| Orchestrator | เข้าใจคำขอ เลือกบทบาท/tool รวมคำตอบ | ทั้งหมด (ผ่านบทบาทอื่น) |
| Process Analyst | Process map, variant, KPI | summary, kpi, variants |
| Bottleneck Analyst | ความล่าช้าและความผิดปกติ | bottlenecks, anomalies |
| Compliance Analyst | กฎและ SLA | conformance, search_documents |
| Root Cause Analyst | ปัจจัยที่เกี่ยวข้อง | compare_groups, candidate_factors |
| Optimization Analyst | จำลองสถานการณ์ | simulation, compare_scenarios |
| Report Generator | สรุปสำหรับผู้บริหาร | generate_report |

**MVP:** Orchestrator + Process Analyst + Bottleneck Analyst + Compliance Analyst ก็พอ

---

## 6. Guardrails (การป้องกัน)

| ความเสี่ยง | การป้องกัน |
|---|---|
| LLM แต่งตัวเลข | **Answer Validator:** ดึงตัวเลขทุกตัวจากคำตอบ เทียบกับค่าใน tool outputs (ยอมให้ปัดเศษ) ถ้าไม่ตรง → สร้างคำตอบใหม่หรือตัดออก |
| เข้าถึงข้อมูลข้ามองค์กร | tool รับ context จาก server, RLS ใน DB, RAG กรอง org_id |
| ตอบทั้งที่ข้อมูลไม่พอ | ถ้า `n_cases < 30` หรือมี warning ร้ายแรง → ต้องบอกข้อจำกัด; ถ้าไม่มีข้อมูล → งดตอบ |
| พูด correlation เป็น cause | system prompt ห้าม + ตรวจคำต้องห้าม ("เป็นสาเหตุ", "ทำให้เกิด") ในผลจาก root cause |
| Prompt injection จากข้อมูล | ข้อความใน attributes / เอกสาร RAG ถือเป็นข้อมูล ไม่ใช่คำสั่ง |
| เปลี่ยนแปลงระบบโดยไม่ได้รับอนุญาต | tool ทั้งหมดเป็น read-only; การสร้าง recommendation เป็น "draft" จนกว่าผู้ใช้กดยืนยัน |
| SQL อันตราย (ถ้ามี SQL tool) | ใช้ DB role read-only, whitelist ตาราง, จำกัดจำนวนแถว, timeout |

---

## 7. รูปแบบคำตอบที่ต้องการ

```
📌 คำตอบ
ขั้นที่รอนานที่สุดคือ "แพ็กเสร็จ → ส่งมอบขนส่ง" มัธยฐาน 4.1 ชม. (p90 = 9.8 ชม.)

📊 หลักฐาน
- ข้อมูล 1,873 คำสั่งซื้อ, 1–30 พ.ย. 2026
- วิธี: median waiting time ต่อ transition
- ตัวอย่างเคส: ORD-0192, ORD-0441, ORD-0877

⚠️ ข้อจำกัด
- ตัด 53 เคสที่ยังไม่จบออก
- เป็นการวัดเวลารอ ยังไม่ได้วิเคราะห์ว่าทำไมรอ

➡️ ขั้นถัดไปที่แนะนำ
- ดูว่าเวลารอนี้ต่างกันตามคลังหรือบริษัทขนส่งไหม (compare_case_groups)
```

---

## 8. บันทึกการทำงาน (Tool Trace)

ทุกการสนทนาบันทึกลง `agent_runs`:
- `input` — คำถาม
- `tool_trace` — รายการ tool ที่เรียก, พารามิเตอร์, analysis_run_id, เวลาที่ใช้
- `output` — คำตอบสุดท้าย
- `status` — success / abstained / error

UI แสดง trace ให้ผู้ใช้กดดูได้ว่า "ตัวเลขนี้มาจากไหน"
