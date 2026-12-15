# Status.md — สถานะโปรเจกต์

> **อัปเดตล่าสุด:** 2026-12-15
> **Phase ปัจจุบัน:** Phase 4 — Root Cause และ AI Agent (โค้ดครบ รอทดสอบกับ Typhoon จริง + review)
> **สถานะรวม:** 🟡 Phase 1–3 อยู่ใน PR 6 (รอ merge) · Phase 4 อยู่ใน PR ถัดไป (ต่อจาก PR 6)

ไฟล์นี้ตอบ 3 คำถาม: **ทำอะไรไปแล้ว · กำลังทำอะไร · ต่อไปทำอะไร**
อัปเดตทุกครั้งที่จบงานหนึ่งชิ้น (ทั้งคนและ AI)

---

## สรุปความคืบหน้า

| Phase | ชื่อ | สถานะ | ความคืบหน้า |
|---|---|---|---|
| 0 | ออกแบบและเอกสาร | 🟢 เสร็จ | ██████████ 100% |
| 1 | พื้นฐานธุรกิจและข้อมูล | 🟢 เสร็จ (รอ merge) | ██████████ 100% |
| 2 | ข้อมูลสากลและ Process Mining | 🟢 เสร็จ (รอ merge) | ██████████ 100% |
| 3 | Analytics และ Detection | 🟢 เสร็จ (รอ merge) | ██████████ 100% |
| 4 | Root Cause และ AI Agent | 🟡 รอทดสอบกับ Typhoon จริง | ████████░░ 80% |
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
- [x] Alembic migration แรก (organizations, processes, activities, cases, events) + RLS แบบ FORCE
- [x] กฎคุณภาพข้อมูล DQ-01..08 เป็นโค้ด (`backend/core/data_quality/`)

**Phase 2**
- [x] `core.config.DomainConfig` — Pydantic schema + loader ของไฟล์ YAML โดเมน
- [x] Field Mapping (`core/normalization/field_mapping.py`) และ Activity Normalization (exact → ไม่สนตัวพิมพ์/ช่องว่าง/`_` → `UNMAPPED:<ชื่อดิบ>`)
- [x] Data Validation → `data_quality_summary` (DQ-01..08 + 5 ตัวชี้วัด); เวลาไม่มี timezone อ่านตาม `source_timezone` แล้วเก็บ UTC
- [x] Migration 0002: `import_jobs` (RLS), `activity_mappings`, `events.import_job_id` (lineage), `processes.configuration`
- [x] จัดเก็บ Event Log: `POST /processes/{id}/imports` (CSV + field mapping + activity mapping) เก็บ `source_record_id`; อัปโหลดไฟล์ซ้ำจะข้าม event ที่มีอยู่แล้ว
- [x] Process Discovery: DFG ด้วย pandas (ความถี่ + เวลารอ median/mean/p90) `GET /processes/{id}/map`; Inductive Miner + token replay ด้วย PM4Py `GET /processes/{id}/model`
- [x] Variant Analysis `GET /processes/{id}/variants` (จำนวน, % เคส, เวลารวม median/mean, เคสตัวอย่าง)
- [x] ทุกผลวิเคราะห์คืน `AnalysisResult` (method, n_cases, period, assumptions, warnings, evidence_case_ids)
- [x] Frontend React (Vite) + React Flow: เลือกองค์กร/กระบวนการ, อัปโหลด + จับคู่คอลัมน์, ผลตรวจคุณภาพ, Process Map (slider กรองความถี่, สลับความถี่/เวลารอ), ตาราง Variant
- [x] Test: core 32 + API end-to-end 7 (รันเป็น role ที่ไม่ใช่ superuser เพื่อให้ RLS ทำงานจริง) — ทั้งหมด 58 ผ่าน; ทดสอบหน้าเว็บด้วย Playwright กับข้อมูลจำลอง 200 เคส

**Phase 3**
- [x] Config แบบมี type: KPI 8 ชนิด, business rule 5 ชนิด, reference model (`core/config/analytics_config.py`) — validate ว่าอ้างถึง activity ที่มีจริง
- [x] Cycle / Processing / Waiting time ต่อเคส (`core/analytics/timing.py`) ตรงกับตัวอย่างใน Glossary (540 = 55 + 485 นาที)
- [x] KPI Engine แบบ declarative (`core/analytics/kpi.py`): ค่ารวม + สถานะเทียบเป้า + แยกตาม segment + แนวโน้มรายวัน/สัปดาห์ (ตาม timezone ของ config)
- [x] Bottleneck Detection (`core/analytics/bottleneck.py`): transition ที่รอ median นานสุด + threshold + เวลารอก่อนแต่ละ activity + segment hotspots
- [x] Anomaly Detection (`core/anomaly_detection/`): IQR บน cycle time + activity ซ้ำผิดปกติ พร้อมระดับความรุนแรงและเหตุผล
- [x] Conformance (`core/conformance/`): must_precede, must_not_cooccur, max_occurrences, segregation_of_duties, max_duration + เทียบ happy path
- [x] API: `GET /processes/{id}/kpis[/{kpi_id}]`, `/bottlenecks`, `/anomalies`, `/conformance`, `/cases/{case_id}` (กรองช่วงวันที่เริ่มเคสด้วย `start`/`end`; ทุก query กรอง `organization_id`)
- [x] หน้าเว็บ: KPI Dashboard (การ์ด + แนวโน้ม + เปรียบเทียบตาม segment), รายงานคอขวด, ความผิดปกติ, การปฏิบัติตามกฎ; คลิกเลขเคสเพื่อดูไทม์ไลน์ (หลักฐาน)
- [x] **Definition of Done:** พบปัญหาที่ฝังไว้ครบ GT-E1..E6 (`test_ground_truth_phase3.py`): WH-B รอก่อนแพ็ก 208.7 นาที (hotspot อันดับ 1), CARRIER-C ส่งไม่สำเร็จ 12.5% vs ~2.6%, pay_before_ship เจอ 2/2 เคส, cycle time ยาวผิดปกติ recall 100%, re-pick สูงสุดใน fragile, สัปดาห์ 11.11 เวลารอก่อนแพ็ก 167.9 นาที + เคส 3 เท่า
- [x] Test: ทั้งหมด 91 ผ่าน (core + API end-to-end บน PostgreSQL 16)

**Phase 4**
- [x] เลือก LLM = Typhoon (OpenAI-compatible) — [ADR-014](docs/Decisions.md); key อ่านจาก env `TYPHOON_API_KEY` (ดู `.env.example`)
- [x] Root Cause (`core/root_cause/`, [ADR-015](docs/Decisions.md)): `case_outcomes` นิยามเคสที่มีปัญหาจาก KPI ใน config, `analyze_candidate_factors` (chi-square + Cramér's V / Mann-Whitney U, เรียงปัจจัยที่ p < 0.05 ก่อน), `compare_case_groups`
- [x] Tool Interface (`agents/tools.py`): 8 tools อ่านอย่างเดียว คืน `AnalysisResult`; พารามิเตอร์เป็น Pydantic `extra="forbid"` → LLM ส่ง `organization_id` ไม่ได้; ช่วงวันที่ตีความตาม timezone ของ process
- [x] LangGraph workflow (`agents/graph.py`): plan → run_tools → check_evidence → explain → validate → (เขียนใหม่ / คำตอบ template) + งดตอบเมื่อไม่มีข้อมูล, ปฏิเสธคำขอแก้ไข/ข้ามองค์กร/นอกขอบเขต
- [x] Answer Validator (`agents/validator.py`): ตัวเลขในคำตอบต้องมาจาก tool output + ห้ามคำเชิงสาเหตุ
- [x] API `POST /processes/{id}/agent/ask`, `GET /processes/{id}/agent/runs`; ตาราง `agent_runs` (migration 0003, RLS แบบ FORCE)
- [x] หน้าเว็บแท็บ "ถาม AI": ตัวอย่างคำถาม, สถานะคำตอบ, เคสหลักฐานคลิกดูไทม์ไลน์ได้, "ตัวเลขมาจากไหน" (tool trace)
- [x] ใส่ Typhoon key จากหน้าเว็บได้ (การ์ด "ตั้งค่า AI" ในแท็บถาม AI): เก็บแบบเข้ารหัสต่อองค์กร (ตาราง `llm_credentials`, migration 0004), แสดงแค่ 4 ตัวท้าย, มีปุ่มทดสอบการเชื่อมต่อ — [ADR-016](docs/Decisions.md)
- [x] ชุดคำถาม A1–A10 (`backend/tests/agent/test_questions.yaml`) ผ่านกับ LLM จำลอง; root cause เจอ GT-E2 (CARRIER-C) และ GT-E1 (WH-B) เป็นอันดับ 1

## 🟡 กำลังทำ

- [ ] รันชุดคำถามกับ Typhoon จริง: `UPI_AGENT_LIVE_EVAL=1 TYPHOON_API_KEY=... pytest backend/tests/agent -k live -s` แล้วจด Tool Selection Accuracy (เกณฑ์ ≥ 90%) — ใส่ key ผ่านหน้าเว็บหรือ env ได้ (CI ไม่มี key)

## ⏭️ งานถัดไป (เรียงตามลำดับ)

1. [ ] Merge PR 6 (Phase 1–3) → แล้ว merge PR Phase 4
2. [ ] ทดสอบ Agent กับ Typhoon จริง (ดู "กำลังทำ") ปรับ prompt ถ้าเลือก tool ผิด
3. [ ] Phase 5: Simulation (`run_simulation`, `compare_scenarios`) — ตอนนี้ Agent ตอบว่า "ยังไม่เปิดใช้" สำหรับ A5; `generate_report` (A6) ยังใช้ summary + bottleneck แทน
4. [ ] (ค้าง) `PUT /processes/{id}/config` สร้างเวอร์ชันใหม่ของ config ให้แก้ KPI/กฎได้จากหน้าเว็บ; ตาราง `resources`
5. [ ] (ค้าง) ตัวกรองช่วงวันที่ในหน้าเว็บ (API รองรับแล้ว)

**ที่เรียนรู้จากข้อมูลจำลอง:** GT-E2 และ GT-E5 ใช้ quota ตายตัวต่อกลุ่ม (ไม่ใช่สุ่มทีละเคส) เพราะที่ 200 เคสการสุ่มล้วน ๆ ทำให้ผลกลบกันได้ (เคยได้ CARRIER-B = CARRIER-C = 11.5%) · ยังไม่มีตาราง `resources` จึงเก็บชื่อผู้ทำไว้ใน `events.attributes.resource` · DB user ของ docker-compose เป็น superuser ซึ่งข้าม RLS ได้ — API จึงกรอง `organization_id` ใน query ทุกครั้งด้วย ไม่พึ่ง RLS อย่างเดียว; `scripts/load_events_to_db.py` ไม่ได้ตั้ง `app.current_org_id` จึงใช้ได้เฉพาะกับ superuser (ใช้ API แทนได้แล้ว)

## 🔴 ติดปัญหา / รอตัดสินใจ

| เรื่อง | ตัวเลือก | สถานะ |
|---|---|---|
| เลือก LLM provider สำหรับ Agent | Typhoon | ✅ ตัดสินแล้ว 2026-12-15 ([ADR-014](docs/Decisions.md)) |
| Typhoon API รองรับ function calling ไหม | ใช้ JSON plan แทน (ทำแล้ว) | ไม่บล็อก — ถ้ารองรับค่อยเปลี่ยนเพื่อความแม่นยำ |
| Frontend framework + Process Map | React (Vite) + React Flow | ✅ ตัดสินแล้ว 2026-12-15 ([ADR-009](docs/Decisions.md)) |
| Auth จริง | JWT เอง / Supabase Auth / Auth0 | ตอนนี้ใช้โหมด dev (header) — ต้องเลือกก่อน deploy ([ADR-010](docs/Decisions.md)); ช่องใส่ API key ยังไม่จำกัดเฉพาะ admin จนกว่าจะมี auth จริง ([ADR-016](docs/Decisions.md)) |
| Deploy ให้เปิดจาก iPad ได้ | Render / Fly.io / Railway / VPS | ยังไม่ได้ deploy — ตอนนี้รันได้เฉพาะบนเครื่อง |
| License PM4Py (AGPL v3) | เปิดซอร์ส / ซื้อ license / ไม่ใช้ PM4Py | ต้องตัดสินก่อนใช้เชิงพาณิชย์ ([ADR-012](docs/Decisions.md)) |
| ข้อมูลจำลองมีทั้ง start และ end timestamp ไหม | มีทั้งสอง (แนะนำ) / มีแค่ start | แนะนำให้มีทั้งสองเพื่อแยก waiting vs processing time — ดู [ADR-004](docs/Decisions.md) |

## 📝 บันทึกการทำงาน (Log)

ใส่บรรทัดใหม่ไว้ **ด้านบนสุด** · รูปแบบ: `วันที่ — สิ่งที่ทำ — สิ่งที่เรียนรู้/ปัญหา`

- **2026-12-15** — Phase 4: root cause, Agent (Typhoon + LangGraph), Answer Validator, API + แท็บถาม AI — order_value (ตัวเลข) เคยขึ้นอันดับ 1 ของ failed delivery ทั้งที่ p = 0.23 จึงเรียงปัจจัยที่ p < 0.05 ก่อน (CARRIER-C ขึ้นมา); มีเคสส่งไม่สำเร็จแค่ 10 เคส ผลจึงมีคำเตือน; validator ยอมให้เขียนสัดส่วน 0.75 เป็น 75% แต่ไม่ยอมแปลงหน่วยเอง (ชม. → วัน) เพราะถือเป็นการคำนวณ

- **2026-12-15** — Phase 3: KPI engine, bottleneck, anomaly, conformance + dashboard — ช่วงที่รอนานสุดโดยรวมคือฝั่งขนส่ง (รอ Out for Delivery ~14 ชม.) จึงต้องมี segment hotspot ถึงจะเห็น WH-B (ดู ADR-013); IQR ธง 21 เคส ครอบคลุม 7 เคสที่ > 5 เท่า median ครบ; `pydantic` ต้องใช้ alias `from` (`from_` ในโค้ด) และ `serialize_by_alias` เพื่อให้ config ที่เก็บใน DB ยังอ่านกลับได้

- **2026-12-15** — Phase 2: import pipeline, DQ-01..08, DFG/variants/Inductive Miner, API และหน้าเว็บ Process Map — ข้อมูลจำลองนำเข้า 1,820 แถวครบ, map ชื่อดิบ 100%, 14 variant (variant หลัก 75%); เวลารอใช้ start(ถัดไป) − end(ก่อนหน้า) และนับค่าติดลบเป็น 0; self-loop (เช่น Picking ซ้ำ) แสดงเป็นตัวเลข ↻ บน node แทนเส้น

- **2026-12-15** — ตั้งโครงสร้าง repo, tooling และ `Event` model — Event ปฏิเสธ timestamp ที่ไม่มี timezone และแปลงเป็น UTC เสมอ (R8); ฟิลด์เฉพาะโดเมนต้องอยู่ใน `attributes` เท่านั้น (ฟิลด์อื่นนอก schema ถูกปฏิเสธ)
- **2026-12-10** — สร้างชุดเอกสารเริ่มต้นจาก spec v2.0 — กำหนดกฎเหล็ก 8 ข้อใน CLAUDE.md และ KPI แบบ declarative เพื่อให้ core ไม่ผูกโดเมน

---

## วิธีอัปเดตไฟล์นี้

1. ย้ายงานจาก "งานถัดไป" → "กำลังทำ" เมื่อเริ่ม
2. ย้ายไป "ทำเสร็จแล้ว" และติ๊ก `[x]` เมื่อเสร็จ (ผ่าน test แล้ว)
3. อัปเดตตาราง % ของ Phase
4. เขียน log หนึ่งบรรทัด
5. ถ้าติดปัญหา ใส่ในตาราง 🔴 พร้อมตัวเลือกที่คิดไว้
