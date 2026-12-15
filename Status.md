# Status.md — สถานะโปรเจกต์

> **อัปเดตล่าสุด:** 2026-12-15
> **Phase ปัจจุบัน:** Phase 6 — Productization และ Validation (Docker, CI, Banking เสร็จ · รอเลือก host เพื่อ deploy)
> **สถานะรวม:** 🟡 Phase 1–5 อยู่ใน main แล้ว · Phase 6 อยู่ใน PR ถัดไป

ไฟล์นี้ตอบ 3 คำถาม: **ทำอะไรไปแล้ว · กำลังทำอะไร · ต่อไปทำอะไร**
อัปเดตทุกครั้งที่จบงานหนึ่งชิ้น (ทั้งคนและ AI)

---

## สรุปความคืบหน้า

| Phase | ชื่อ | สถานะ | ความคืบหน้า |
|---|---|---|---|
| 0 | ออกแบบและเอกสาร | 🟢 เสร็จ | ██████████ 100% |
| 1 | พื้นฐานธุรกิจและข้อมูล | 🟢 เสร็จ | ██████████ 100% |
| 2 | ข้อมูลสากลและ Process Mining | 🟢 เสร็จ | ██████████ 100% |
| 3 | Analytics และ Detection | 🟢 เสร็จ | ██████████ 100% |
| 4 | Root Cause และ AI Agent | 🟡 รอทดสอบกับ Typhoon จริง | ████████░░ 80% |
| 5 | Simulation และ Optimization | 🟢 เสร็จ | ██████████ 100% |
| 6 | Productization และ Validation | 🟡 กำลังทำ | █████░░░░░ 50% |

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

**Phase 5**
- [x] Simulation Engine (`core/simulation/`, [ADR-017](docs/Decisions.md)): SimPy แบบ trace-driven — เล่นเวลาเข้าจริงซ้ำ, หยิบเคสจริงแบบ bootstrap (เส้นทาง + เวลารอ + เวลาทำงาน), resource pool อัตโนมัติ (capacity = จำนวนคนที่เคยทำ) แยกกลุ่มตาม config `simulation.resource_pools`
- [x] Scenario: เปลี่ยน capacity (+/− คน ต่อ pool), เวลาทำงาน, เวลารอ (ทั้งหมด / ขั้นตอน / กลุ่มเคส), อัตรางานเข้า; ตรวจ scenario ก่อนรัน (ขั้นตอนไม่มี pool, capacity < 1, กลุ่มที่ไม่มีจริง)
- [x] Scenario Comparison: 30 replications + 95% CI + ส่วนต่างจาก baseline พร้อม CI (common random numbers), KPI ชนิดเวลาจาก config วัดบน log จำลอง, utilization/คิวของแต่ละ pool
- [x] Sensitivity Analysis: ปรับทีละพารามิเตอร์ ±20% เรียงตามความแกว่งของ cycle time
- [x] **Definition of Done:** baseline median cycle time 29.5 ชม. เทียบข้อมูลจริง 29.49 ชม. คลาดเคลื่อน 0.04% (เกณฑ์ ≤ 10%) — `test_baseline_matches_data_within_tolerance`
- [x] API: `POST/GET /processes/{id}/simulations[/{scenario_id}]`, `POST .../simulations/compare`, `GET .../simulations/sensitivity`, `GET .../simulation/model`; ตาราง `simulation_scenarios` + `simulation_results` (migration 0005, RLS แบบ FORCE)
- [x] Agent: `run_simulation`, `compare_scenarios`, `simulation_sensitivity` — A5 "ถ้าเพิ่มสถานีแพ็ก 2 จุด" ตอบได้แล้ว; Answer Validator บังคับคำว่า "ค่าประมาณ" ในคำตอบที่ใช้ผลจำลอง (R6)
- [x] หน้าเว็บแท็บ "จำลองสถานการณ์": สร้าง scenario, บันทึก, เลือกหลายอันมาเปรียบเทียบ, ตาราง KPI ± CI + ส่วนต่าง + ป้าย "มีนัยสำคัญ", utilization ของ pool, กราฟ sensitivity, สมมติฐาน
- [x] Test: ใหม่ core 23 + API 3 + agent 2 — ทั้งหมด 150 ผ่าน, 10 ข้าม (live eval กับ Typhoon ที่ต้องใช้ key); ruff ผ่าน; `grep -rn "ecommerce\|banking" backend/core` ว่าง

**Phase 6** (ส่วนแรก)
- [x] **โดเมนที่ 2: Banking Loan Approval** — `backend/domain_config/banking/loan_approval.yaml` + `scripts/generate_banking_data.py` (200 เคส, seed 42, จำลอง) → `datasets/banking/`; **`git diff backend/core` ว่าง** (Definition of Done)
- [x] พบปัญหาที่ฝังไว้ครบ (`tests/core/test_banking_domain.py`, `tests/api/test_banking_api.py`): GT-B1 BR-07 Manual Review median 9.5 ชม. vs ~2.7 ชม. + เป็น segment hotspot อันดับ 1 (รอ 22.6 vs 7.6 ชม.), GT-B2 four-eyes เจอ 1/1 เคส (APP-00062) ไม่มี false positive, GT-B3 rework เอกสาร online 30.6% vs ~6%; root cause ของ rework ชี้ `channel` อันดับ 1; simulation baseline ผ่านเกณฑ์ ≤ 10%
- [x] Docker: `Dockerfile` image เดียว (build React + FastAPI ผ่าน `api.server`: เว็บ `/`, API `/api`, `/healthz`), `docker compose --profile app up -d --build` แล้วใช้ได้ทันทีพร้อมองค์กร "Demo (ข้อมูลจำลอง)" ที่มีทั้ง 2 โดเมน — [Deploy.md](docs/Deploy.md), [ADR-018](docs/Decisions.md)
- [x] แอปใน compose ต่อ DB ด้วย `upi_app` (ไม่ใช่ superuser, ไม่มี BYPASSRLS) → RLS ทำงานจริง (ทดสอบ: ต่อด้วย `upi_app` โดยไม่ตั้งองค์กรเห็น events 0 แถว); migration ยังรันด้วย owner
- [x] รหัสผ่านรวม HTTP Basic (`UPI_BASIC_AUTH_USER/PASSWORD`) ครอบทั้งเว็บและ API; เซิร์ฟเวอร์ไม่ยอมเริ่มถ้าไม่ตั้ง (ยกเว้น `UPI_ALLOW_NO_LOGIN=1` ที่ compose ใช้กับ port 127.0.0.1)
- [x] CI `.github/workflows/ci.yml`: ruff check + format, ตรวจ `backend/core` ไม่มีชื่อโดเมน, pytest กับ PostgreSQL 16, build frontend, build Docker image
- [x] test ที่ต้องใช้ DB ข้ามเองเมื่อไม่มี `TEST_DATABASE_URL` (เดิม error ใน test_agent/analytics/llm_settings/simulation API) — `tests/api/conftest.py`
- [x] Test: ทั้งหมด 169 ผ่าน, 10 ข้าม (live eval Typhoon); ruff ผ่าน; ภาพหน้าจอขนาด iPad ใน project files `phase6/`

## 🟡 กำลังทำ

- [ ] รันชุดคำถามกับ Typhoon จริง: `UPI_AGENT_LIVE_EVAL=1 TYPHOON_API_KEY=... pytest backend/tests/agent -k live -s` แล้วจด Tool Selection Accuracy (เกณฑ์ ≥ 90%) — ใส่ key ผ่านหน้าเว็บหรือ env ได้ (CI ไม่มี key)

## ⏭️ งานถัดไป (เรียงตามลำดับ)

1. [ ] Merge PR Phase 6 (ส่วนแรก)
2. [ ] เปิดจาก iPad: Matcha เลือก **คอมตัวเอง (Windows) + Tailscale** (2026-12-15) — ติดตั้ง Docker Desktop + Tailscale แล้วทำตาม [Deploy.md](docs/Deploy.md) หัวข้อ 2 (`tailscale serve`, ห้าม `funnel`)
3. [ ] ทดสอบ Agent กับ Typhoon จริง (ดู "กำลังทำ") รวมคำถามโดเมน Banking อย่างน้อย 5 ข้อ (DomainConfig.md ข้อ 6)
4. [ ] Phase 6 ที่เหลือ: Workspace/Process Config UI (`PUT /processes/{id}/config`), Recommendation Tracking, ปรับ UX ให้คนไม่ใช่สาย tech, API docs + known limitations, Demo ตาม [Demo.md](docs/Demo.md) — `generate_report` (A6) ยังใช้ summary + bottleneck แทน
5. [ ] Auth จริง (ADR-010) ก่อนให้หลายองค์กรใช้ — ตอนนี้รหัสผ่านรวมเห็นทุกองค์กร
6. [ ] (Phase 5 ต่อยอด ถ้าต้องการ) กะทำงาน/วันทำการของ resource, ข้อมูลจำนวนพนักงานจริงแทนการนับ resource id
7. [ ] (ค้าง) ตาราง `resources`; ตัวกรองช่วงวันที่ในหน้าเว็บ (API รองรับแล้ว)

**ที่เรียนรู้จากข้อมูลจำลอง:** GT-E2 และ GT-E5 ใช้ quota ตายตัวต่อกลุ่ม (ไม่ใช่สุ่มทีละเคส) เพราะที่ 200 เคสการสุ่มล้วน ๆ ทำให้ผลกลบกันได้ (เคยได้ CARRIER-B = CARRIER-C = 11.5%) · ยังไม่มีตาราง `resources` จึงเก็บชื่อผู้ทำไว้ใน `events.attributes.resource` · DB user ของ docker-compose เป็น superuser ซึ่งข้าม RLS ได้ — API จึงกรอง `organization_id` ใน query ทุกครั้งด้วย ไม่พึ่ง RLS อย่างเดียว; `scripts/load_events_to_db.py` ไม่ได้ตั้ง `app.current_org_id` จึงใช้ได้เฉพาะกับ superuser (ใช้ API แทนได้แล้ว)

## 🔴 ติดปัญหา / รอตัดสินใจ

| เรื่อง | ตัวเลือก | สถานะ |
|---|---|---|
| เลือก LLM provider สำหรับ Agent | Typhoon | ✅ ตัดสินแล้ว 2026-12-15 ([ADR-014](docs/Decisions.md)) |
| Typhoon API รองรับ function calling ไหม | ใช้ JSON plan แทน (ทำแล้ว) | ไม่บล็อก — ถ้ารองรับค่อยเปลี่ยนเพื่อความแม่นยำ |
| Frontend framework + Process Map | React (Vite) + React Flow | ✅ ตัดสินแล้ว 2026-12-15 ([ADR-009](docs/Decisions.md)) |
| Auth จริง | JWT เอง / Supabase Auth / Auth0 | ตอนนี้ใช้โหมด dev (header) + รหัสผ่านรวม HTTP Basic สำหรับ deploy (ADR-018) — ต้องเลือกก่อนให้หลายองค์กรใช้จริง ([ADR-010](docs/Decisions.md)); ช่องใส่ API key ยังไม่จำกัดเฉพาะ admin จนกว่าจะมี auth จริง ([ADR-016](docs/Decisions.md)) |
| Deploy ให้เปิดจาก iPad ได้ | Render / เครื่องตัวเอง + Tailscale / Fly.io / Railway / VPS | ✅ เลือกคอมตัวเอง + Tailscale 2026-12-15 (ADR-018) — รอติดตั้งบนคอม |
| License PM4Py (AGPL v3) | เปิดซอร์ส / ซื้อ license / ไม่ใช้ PM4Py | ต้องตัดสินก่อนใช้เชิงพาณิชย์ ([ADR-012](docs/Decisions.md)) |
| ข้อมูลจำลองมีทั้ง start และ end timestamp ไหม | มีทั้งสอง (แนะนำ) / มีแค่ start | แนะนำให้มีทั้งสองเพื่อแยก waiting vs processing time — ดู [ADR-004](docs/Decisions.md) |

## 📝 บันทึกการทำงาน (Log)

ใส่บรรทัดใหม่ไว้ **ด้านบนสุด** · รูปแบบ: `วันที่ — สิ่งที่ทำ — สิ่งที่เรียนรู้/ปัญหา`

- **2026-12-15** — Phase 6 (ส่วนแรก): โดเมน Banking, Docker image เดียว + compose, รหัสผ่านรวม, DB role ไม่ใช่ superuser, CI — เพิ่มโดเมนที่ 2 ได้โดยไม่แตะ `core/` เลย: KPI/กฎ/simulation ทุกชนิดที่ Banking ต้องการมีอยู่แล้ว; GT-B1 เห็นชัดที่ segment hotspot แต่ช่วงที่รอนานสุดโดยรวมคือรอลงนามสัญญา (~44 ชม.) ซึ่งเป็นฝั่งลูกค้า — แบบเดียวกับ WH-B ใน e-commerce; pip ใน docker build ต้องเชื่อ CA ของ proxy เฉพาะในเครื่องทดสอบนี้ (ไม่ได้ใส่ใน Dockerfile)

- **2026-12-15** — Phase 5: simulation engine, scenario comparison, sensitivity, API + แท็บจำลองสถานการณ์ + tools ของ Agent — ข้อมูลจำลองมีงานเข้าแค่ ~3 เคส/วัน พนักงานแพ็ก/หยิบว่างเกือบตลอด (utilization < 1%) เวลารอที่เห็นจึงไม่ได้มาจากคิว: "เพิ่มคนแพ็ก WH-B 2 คน" เปลี่ยน cycle time 0% ขณะที่ "ลดเวลารอก่อนแพ็ก WH-B ครึ่งหนึ่ง" ลด packing_wait ~22% และ cycle time ~2.6% (มีนัยสำคัญ) — ระบบเตือนเรื่องนี้ในผลเอง; sensitivity ชี้ว่าเวลารอก่อน Out for Delivery แกว่ง cycle time มากสุด (~19%)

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
