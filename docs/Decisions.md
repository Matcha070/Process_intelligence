# Decisions.md — บันทึกการตัดสินใจ (ADR)

ทุกครั้งที่ตัดสินใจเรื่องสำคัญทางสถาปัตยกรรม ให้บันทึกที่นี่ เพื่อให้คนที่มาอ่านทีหลัง (รวมถึงตัวเองในอีก 3 เดือน) รู้ว่า **ทำไม**

**รูปแบบ:** บริบท → การตัดสินใจ → เหตุผล → ผลที่ตามมา
**สถานะ:** ✅ ยอมรับ · 🟡 เสนอ (รอยืนยัน) · ❌ ยกเลิก

---

## ADR-001: แยก Core Engine ออกจาก Domain Config ✅

- **บริบท:** ต้องการให้แพลตฟอร์มใช้ได้หลายอุตสาหกรรม
- **การตัดสินใจ:** `backend/core/` ห้ามมีตรรกะเฉพาะโดเมน ความต่างทั้งหมดอยู่ใน `domain_config/`
- **เหตุผล:** เป็นจุดขายหลักของโปรเจกต์; ถ้ามี `if domain ==` สักจุด ข้ออ้าง "domain-agnostic" จะไม่จริง
- **ผลที่ตามมา:** ต้องออกแบบชนิด KPI/กฎให้ทั่วไปพอ ซึ่งยากกว่าเขียนเฉพาะโดเมน แต่พิสูจน์ได้ด้วยโดเมนที่ 2

## ADR-002: LLM ไม่คำนวณตัวเลข ✅

- **บริบท:** LLM อาจสร้างตัวเลขที่ฟังดูถูกแต่ผิด
- **การตัดสินใจ:** ตัวเลขทุกตัวมาจาก tool deterministic + Answer Validator ตรวจซ้ำ
- **เหตุผล:** ความน่าเชื่อถือของระบบวิเคราะห์ขึ้นกับตัวเลขที่ถูกต้อง 100%
- **ผลที่ตามมา:** ต้องออกแบบ tool ให้ครอบคลุมคำถามที่พบบ่อย; คำถามที่ไม่มี tool รองรับ Agent ต้องงดตอบ

## ADR-003: KPI แบบ Declarative (ชนิดทั่วไป + พารามิเตอร์) 🟡

- **บริบท:** แต่ละโดเมนมี KPI ต่างกัน แต่ไม่อยากเขียนโค้ดใหม่ทุกโดเมน
- **การตัดสินใจ:** core มีชนิด KPI ทั่วไป (`duration_between`, `case_rate_with_activity`, `sla_compliance`, ...) config แค่เลือกชนิดและใส่พารามิเตอร์ (ดู [DomainConfig](DomainConfig.md))
- **ทางเลือกอื่นที่พิจารณา:** (ก) เขียน KPI เป็น SQL ใน config — ยืดหยุ่นแต่เสี่ยง injection และยากต่อการ validate; (ข) เขียน Python plugin ต่อโดเมน — ขัด ADR-001
- **ผลที่ตามมา:** KPI แปลก ๆ บางตัวอาจทำไม่ได้ในรุ่นแรก → เพิ่มชนิดใหม่ที่ใช้ได้ทุกโดเมนเมื่อจำเป็น

## ADR-004: ข้อมูลจำลองมีทั้ง start และ end timestamp 🟡

- **บริบท:** การแยก waiting time กับ processing time ต้องมีเวลาจบของแต่ละ activity
- **การตัดสินใจ:** ข้อมูลจำลองสร้าง `event_start` และ `event_end`; แต่ core ต้อง **รองรับกรณีมีแค่ timestamp เดียว** ด้วย (โดยระบุสมมติฐานในผลลัพธ์)
- **เหตุผล:** โชว์ความสามารถเต็มในเดโม แต่ยังใช้กับข้อมูลจริงที่ไม่สมบูรณ์ได้
- **ผลที่ตามมา:** ต้องมี test ทั้งสองกรณี

## ADR-005: เก็บเวลาเป็น UTC ✅

- **การตัดสินใจ:** DB ใช้ `timestamptz` เก็บ UTC; config ระบุ `source_timezone`; แสดงผลตาม timezone ขององค์กร
- **เหตุผล:** ป้องกันบั๊ก timezone/DST ซึ่งทำให้ duration ผิดแบบหาสาเหตุยาก

## ADR-006: PostgreSQL + JSONB เฉพาะส่วนที่ยืดหยุ่น ✅

- **การตัดสินใจ:** ฟิลด์หลักเป็น relational; JSONB ใช้กับ `attributes` และ `configuration` เท่านั้น
- **เหตุผล:** query ฟิลด์หลักเร็วและมี index; attributes ต่างกันทุกโดเมนจึงต้องยืดหยุ่น
- **ทางเลือกอื่น:** เก็บทุกอย่างเป็น JSON (MongoDB) — ยืดหยุ่นแต่ query เชิงวิเคราะห์และ RLS ยากกว่า

## ADR-007: Agent roles เป็น node ในกราฟเดียว 🟡

- **การตัดสินใจ:** ใช้ LangGraph กราฟเดียว แต่ละบทบาทเป็น node ที่มี prompt + tool subset ของตัวเอง
- **เหตุผล:** ลดค่าใช้จ่าย LLM และความซับซ้อน; multi-agent แยกจริงไม่จำเป็นในรุ่นแรก

## ADR-008: Reference model รุ่นแรกเป็น "ลำดับเส้นตรง + กฎ" 🟡

- **การตัดสินใจ:** MVP ใช้ happy path แบบลำดับ + business rules; รองรับ BPMN/Petri net ภายหลัง
- **เหตุผล:** ผู้ใช้ส่วนใหญ่ไม่มีโมเดล BPMN; ลำดับ + กฎครอบคลุมกรณีที่พบบ่อย และอธิบายง่าย
- **ผลที่ตามมา:** conformance แบบ token-based replay ของ PM4Py ใช้ได้เมื่อแปลง happy path เป็น Petri net อย่างง่าย

## ADR-009: Frontend เป็น React (Vite) + React Flow ✅

- **บริบท:** Phase 2 ต้องมีหน้า Process Map ที่โต้ตอบได้ และ backend เป็น FastAPI อยู่แล้ว
- **การตัดสินใจ:** SPA ด้วย React + Vite (TypeScript) ใน `frontend/` วาดแผนผังด้วย React Flow (`@xyflow/react`) จัด layout ด้วย dagre — Matcha เลือกเมื่อ 2026-12-15
- **เหตุผล:** ไม่ต้องใช้ SSR (เป็น dashboard ภายใน) จึงไม่ต้องมีเซิร์ฟเวอร์ Node เพิ่ม; React Flow ทำ node เป็น React component ได้ ปรับแต่งง่าย
- **ผลที่ตามมา:** dev server ของ Vite proxy `/api/*` ไป FastAPI (`:8000`); production เสิร์ฟไฟล์ static หลัง reverse proxy เดียวกับ API

## ADR-010: Auth ชั่วคราวโหมด dev (header `X-Organization-Id`) 🟡

- **บริบท:** API ต้องรู้ `organization_id` ของผู้เรียก (R3) แต่ยังไม่ได้เลือกระบบ auth
- **การตัดสินใจ:** `UPI_AUTH_MODE=dev` อ่าน org id จาก header (ใช้ในเครื่องเท่านั้น) ค่าอื่น = ทุก endpoint ของ tenant ตอบ 401; endpoint `/dev/organizations` มีเฉพาะโหมด dev
- **เหตุผล:** ทำ Phase 2 ต่อได้โดยไม่ล็อกการเลือก auth; ค่าเริ่มต้นปลอดภัย (ปิด)
- **ผลที่ตามมา:** org id ยังไม่ได้มาจาก token จริง — ต้องเลือก auth (JWT เอง / Supabase / Auth0) ก่อน deploy ใด ๆ; ทุก request ตั้ง `app.current_org_id` (RLS) **และ** กรอง `organization_id` ใน query เอง เพราะ DB user ของ docker-compose เป็น superuser ที่ข้าม RLS

## ADR-011: เก็บ snapshot ของ domain config ใน `processes.configuration` 🟡

- **บริบท:** การนำเข้าต้องใช้ field mapping, alias ของ activity, timezone และ start/end activities จาก config
- **การตัดสินใจ:** ตอนสร้าง process จาก template จะ validate YAML ด้วย `core.config.DomainConfig` แล้วเก็บผลเป็น JSONB ใน `processes.configuration` (+ `config_version`); alias ถูกเขียนลง `activity_mappings` ด้วย
- **เหตุผล:** ทำให้ process ไม่ผูกกับไฟล์ YAML ที่อาจเปลี่ยนภายหลัง; ตาราง `domain_profiles`/`process_templates` ยังไม่จำเป็นใน MVP
- **ผลที่ตามมา:** `PUT /processes/{id}/config` (สร้างเวอร์ชันใหม่) ยังไม่ทำ; ย้ายไปตาราง config ที่มีเวอร์ชันเมื่อทำ KPI engine (Phase 3)

## ADR-012: DFG เขียนเองด้วย pandas + Inductive Miner จาก PM4Py 🟡

- **การตัดสินใจ:** Process Map ใช้ DFG ที่คำนวณเองด้วย pandas (ความถี่ + เวลารอต่อเส้นทาง) ส่วน Inductive Miner + token replay ใช้ PM4Py (`GET /processes/{id}/model`)
- **เหตุผล:** ตาม Plan (ความเสี่ยง "PM4Py เรียนรู้ยาก") — DFG ตรวจด้วยมือได้ง่ายและคุมนิยามเวลารอได้เอง
- **ผลที่ตามมา:** ⚠️ PM4Py เป็น **AGPL v3** — ถ้าจะให้บริการเชิงพาณิชย์โดยไม่เปิดซอร์ส ต้องซื้อ license หรือแยก/ถอด PM4Py ออก ควรตัดสินใจก่อน Phase 6

## ADR-013: นิยามเชิงตัวเลขของ Phase 3 (KPI, คอขวด, ความผิดปกติ, conformance) 🟡

- **บริบท:** spec บอกแค่ "IQR", "transition ที่รอนาน", "rule engine" — ต้องกำหนดรายละเอียดให้ผลตรวจซ้ำได้
- **การตัดสินใจ:**
  - KPI แต่ละชนิดแปลงเป็น "ค่าสังเกต" (ต่อเคส หรือต่อ event สำหรับ `waiting_before`/`activity_duration`) แล้วใช้ตัวรวมเดียวกันกับค่ารวม, ค่าแยกตาม segment และแนวโน้มรายสัปดาห์ (สัปดาห์เริ่มวันจันทร์ ตาม `source_timezone`, จัดตามวันที่เคสเริ่ม) — ตัวเลขสามมุมจึงตรงกันเสมอ
  - `duration_between`/`sla_compliance` = เวลาเริ่มของ `from` ตัวแรก ถึงเวลาจบของ `to` ตัวแรก; เคสที่ยังไม่ถึง `to` ไม่นับ (เว้นแต่ `include_incomplete`)
  - คอขวด = เรียง transition ตาม median เวลารอ, ตัด transition ที่พบในเคส < 5% (อย่างน้อย 3 เคส); ธง "คอขวด" เมื่อ median > 2 เท่าของ median เวลารอทั้งกระบวนการ (ปรับได้ด้วย `threshold_hours`)
  - **Segment hotspot** = (transition, attribute = ค่า) ที่ median เวลารอ ≥ 2 เท่าของเคสอื่นในช่วงเดียวกัน และมากกว่าอย่างน้อย 15 นาที — เพิ่มเพราะ GT-E1 (WH-B รอก่อนแพ็ก) ไม่ติดอันดับเมื่อดูภาพรวม (ช่วงขนส่งรอนานกว่าโดยธรรมชาติ) เป็น "ปัจจัยที่เกี่ยวข้อง" ไม่ใช่สาเหตุ (R5); การจัดอันดับปัจจัยเชิงสถิติจริงเป็นงาน Phase 4
  - ความผิดปกติ: Tukey fence บน cycle time (Q3 + 1.5×IQR = กลาง, Q3 + 3×IQR = สูง; quantile แบบ linear ของ pandas) และ activity ที่ซ้ำในเคสเกิน fence ของ activity นั้นเอง (และเกิน 1 ครั้ง)
  - Conformance: กฎ 5 ชนิดตาม DomainConfig + เทียบ happy path (ADR-008) แยกเป็น ขั้นตอนนอก path / ทำซ้ำ / ข้ามขั้น (เฉพาะช่วงระหว่างขั้นแรกกับขั้นสุดท้ายที่เคสไปถึง) / ลำดับผิด; ยังไม่ใช้ token replay ของ PM4Py (เลี่ยงพึ่ง AGPL เพิ่ม)
- **ผลที่ตามมา:** ตรวจเจอ GT-E1..E6 ครบ (`backend/tests/core/test_ground_truth_phase3.py`); IQR ให้ precision ต่ำ (21 เคสถูกธง เทียบ 7 เคสที่ > 5 เท่า median) — ยอมรับได้สำหรับ "พื้นฐาน" ถ้าต้องการน้อยลงให้เพิ่ม `k`

## ADR-014: LLM provider = Typhoon (OpenAI-compatible API) ✅

- **บริบท:** Phase 4 ต้องมี LLM สำหรับ Agent; ผู้ใช้หลักถามเป็นภาษาไทย
- **การตัดสินใจ:** Matcha เลือก **Typhoon** (2026-12-15) เรียกผ่าน `POST {TYPHOON_BASE_URL}/chat/completions` (ค่าเริ่มต้น `https://api.opentyphoon.ai/v1`, โมเดล `typhoon-v2.5-30b-a3b-instruct`) ด้วย httpx เอง ไม่ผูก SDK
  - key อ่านจาก env `TYPHOON_API_KEY` เท่านั้น (ห้าม commit, ไม่เก็บใน DB, ไม่ส่งกลับใน API/log); ไม่มี key → `/agent/ask` ตอบ 503
  - **ไม่พึ่ง native function calling:** planner ให้ LLM ตอบ JSON (intent + tool_calls) แล้ว server ตรวจด้วย Pydantic (`extra="forbid"`) — ใช้ได้กับทุกโมเดล OpenAI-compatible เพราะยังยืนยันไม่ได้ว่า API ของ Typhoon รองรับ `tools` หรือไม่
  - Workflow เป็น LangGraph กราฟเดียว (ADR-007): plan → run_tools → check_evidence → explain → validate (ลองเขียนใหม่ 1 ครั้ง) → ถ้ายังไม่ผ่านใช้คำตอบแบบ template จากผล tool ตรง ๆ
  - Answer Validator: ตัวเลขทุกตัวในคำตอบต้องตรงกับค่าใน tool output / คำถาม / บริบท (ยอมให้ปัดเศษ และเขียนสัดส่วน 0–1 เป็น %) + ห้ามคำเชิงสาเหตุ (R5)
  - `agent_runs.tool_trace` เป็น JSONB (ข้อยกเว้นเพิ่มจาก attributes/configuration เพราะรูปร่างตาม tool catalog)
- **เหตุผล:** โมเดลไทยโดยตรง, API แบบ OpenAI-compatible สลับ provider ได้ด้วย env (`TYPHOON_BASE_URL`, `TYPHOON_MODEL`)
- **ผลที่ตามมา:** ส่งคำถาม + ชื่อ KPI/attribute + ผลสรุปของ tool ออกไปยังบริการภายนอก (ไม่ส่ง event log ดิบ) — ต้องคำนึงเมื่อใช้ข้อมูลจริง; CI ใช้ LLM จำลอง, รันกับ Typhoon จริงได้ด้วย `UPI_AGENT_LIVE_EVAL=1`

## ADR-015: Root cause = สถิติความสัมพันธ์ ไม่ใช่ decision tree 🟡

- **บริบท:** Plan ระบุ "decision tree / feature importance / สถิติเปรียบเทียบกลุ่ม"
- **การตัดสินใจ:** เคสที่มีปัญหานิยามจาก KPI ใน config (`case_outcomes`): rate KPI ใช้เงื่อนไขของ KPI; duration KPI ใช้ target ถ้ามี (lower_is_better) ไม่งั้นใช้ 25% ที่ช้าสุด จากนั้นวัดทุก case attribute — category: chi-square + Cramér's V + อัตราปัญหาต่อค่า (rate ratio เทียบเคสอื่น), number: Mann-Whitney U + rank-biserial; เรียงปัจจัยที่ p < 0.05 ก่อน แล้วตาม effect size
- **เหตุผล:** อธิบายได้ ตรวจด้วยมือได้ ไม่ต้องเพิ่ม scikit-learn; ที่ 200 เคส decision tree overfit ง่าย
- **ผลที่ตามมา:** ไม่แก้ multiple testing (ระบุใน assumptions); ไม่จับ interaction ระหว่าง attribute — ถ้าต้องการค่อยเพิ่ม tree ภายหลัง

## ADR-016: ใส่ Typhoon API key จากหน้าเว็บ (ต่อองค์กร, เข้ารหัส) 🟡

- **บริบท:** Matcha ใช้ iPad แก้ `.env` ไม่ได้ จึงขอช่องใส่ key ในเว็บ (2026-12-15)
- **การตัดสินใจ:**
  - ตาราง `llm_credentials` (1 แถวต่อองค์กร, RLS แบบ FORCE, migration 0004) เก็บ key ที่เข้ารหัสด้วย Fernet; key ของเซิร์ฟเวอร์มาจาก `UPI_SECRET_KEY` หรือสร้างอัตโนมัติครั้งแรกที่ `UPI_SECRET_KEY_FILE` (ค่าเริ่มต้น `~/.upi/secret.key`, สิทธิ์ 600)
  - API ไม่ส่ง key กลับเลย: `GET /settings/llm` บอกแค่ว่ามี key ไหม มาจากไหน และ 4 ตัวท้าย; มี `PUT` / `DELETE` / `POST /settings/llm/test`
  - ลำดับการเลือก key: key ขององค์กร → `TYPHOON_API_KEY` ใน env → ไม่มีเลยตอบ 503
  - ตั้งได้แค่ชื่อโมเดล **ตั้ง base URL จากเว็บไม่ได้** เพื่อไม่ให้ key ถูกส่งไปเซิร์ฟเวอร์อื่น (กัน SSRF/ขโมย key)
  - **สิทธิ์:** ยังไม่มีระบบผู้ใช้/role (ADR-010) ตอนนี้ใครถือ header ขององค์กรก็ถือเป็น admin ขององค์กรนั้น — เมื่อมี auth จริงต้องจำกัดให้ role admin เท่านั้น
- **ผลที่ตามมา:** ถ้า secret key ของเซิร์ฟเวอร์หาย/เปลี่ยน key ที่เก็บไว้จะอ่านไม่ได้ (API บอกให้ใส่ใหม่); ช่องนี้ใช้ได้เมื่อเว็บรันอยู่บนเครื่องที่ iPad เปิดถึง (ยังไม่มีการ deploy)

## ADR-017: Simulation แบบ trace-driven ด้วย SimPy 🟡

- **บริบท:** Plan Phase 5 ให้ทำ baseline simulation (SimPy) ที่ cycle time ใกล้ข้อมูลจริง ≤ 10% และเปลี่ยน capacity / เวลา / อัตรางานเข้าได้ โดย core ต้องไม่รู้จักโดเมน (R1)
- **การตัดสินใจ:**
  - **Trace-driven / empirical sampling:** แต่ละเคสจำลองหยิบเคสจริงมาหนึ่งเคสแบบสุ่มคืน (bootstrap) แล้วใช้ลำดับขั้นตอน เวลารอก่อนแต่ละขั้น และเวลาทำงานของเคสนั้น (ไม่ fit distribution) — เก็บความสัมพันธ์ เช่น WH-B รอนานกว่า โดยไม่ต้องเขียน model เอง; การมาถึงเล่นซ้ำเวลาจริง (arrival_rate ×f = บีบเวลาเข้า)
  - **Resource pool:** ขั้นตอนที่มีทั้งเวลาทำงาน (end − start > 0) และ resource id ได้ pool อัตโนมัติ capacity = จำนวน resource ที่เคยทำขั้นนั้น; แยก pool ตาม case attribute ได้ผ่าน config `simulation.resource_pools[].partition_by` (e-commerce: Picking/Packing แยกตาม `warehouse_id`)
  - **เวลารอที่เห็นในข้อมูล = delay ที่ไม่ได้มาจากคิวของ pool** แล้วคิวของ pool บวกเพิ่ม; การเพิ่มคนจึงลดได้แค่ส่วนคิว — ถ้า utilization ต่ำ ระบบเตือนว่าเพิ่มคนแทบไม่ช่วย
  - ทำซ้ำ 30 รอบ (ตั้งใน config) รายงาน 95% CI (t-distribution); ทุก scenario ใช้ **common random numbers** (รอบที่ r หยิบเคสชุดเดียวกัน) ส่วนต่างจึงมาจากการเปลี่ยนแปลงล้วน ๆ และมี CI ของส่วนต่าง
  - KPI ชนิดเวลา (duration_between, activity_duration, waiting_before, sla_compliance) วัดบน log จำลองด้วยนิยามเดิมจาก config
  - ตาราง `simulation_scenarios` + `simulation_results` (migration 0005, RLS แบบ FORCE); `parameters` และ `result_data` เป็น JSONB แบบเดียวกับ `configuration` (รูปร่างคุมด้วย Pydantic `ScenarioChange` / `AnalysisResult`)
  - Agent มี `run_simulation`, `compare_scenarios`, `simulation_sensitivity` (อ่านอย่างเดียว ไม่บันทึก); Answer Validator บังคับให้คำตอบที่ใช้ผลจำลองเขียนว่าเป็น "ค่าประมาณ" (R6)
- **ผลที่ตามมา:** baseline ตรงข้อมูลแทบเสมอ (เพราะเล่นเคสจริงซ้ำ) — เกณฑ์ ≤ 10% จึงเป็นเงื่อนไขขั้นต่ำ ไม่ใช่หลักฐานว่าทำนายสถานการณ์ใหม่ได้แม่น; ไม่มีกะทำงาน/วันหยุด, คิวแบบ FIFO, สัดส่วนเส้นทางไม่เปลี่ยนตาม scenario; สร้างเส้นทางใหม่ที่ไม่เคยเกิดขึ้นไม่ได้

## ADR-018: Deploy เป็น image เดียว + รหัสผ่านรวม (HTTP Basic) จนกว่าจะมี auth จริง 🟡

- **บริบท:** Phase 6 ต้อง `docker compose up` แล้วใช้ได้ และเปิดจาก iPad ได้ แต่ยังไม่มีระบบ login (ADR-010: องค์กรมาจาก header) และ DB user ของ compose เดิมเป็น superuser ซึ่งข้าม RLS
- **การตัดสินใจ:**
  - Dockerfile เดียว (multi-stage: build React → Python 3.12) เสิร์ฟผ่าน `api.server`: เว็บที่ `/`, API ที่ `/api`, `/healthz` ไม่ต้องใส่รหัส — host ทั่วไปรันได้เป็นเซอร์วิสเดียว
  - ทุก request (ยกเว้น `/healthz`) ต้องผ่าน HTTP Basic เมื่อตั้ง `UPI_BASIC_AUTH_USER/PASSWORD`; **เซิร์ฟเวอร์ไม่ยอมเริ่มถ้าไม่ตั้ง** เว้นแต่ `UPI_ALLOW_NO_LOGIN=1` (compose ตั้งให้ เพราะผูก port กับ 127.0.0.1)
  - compose สร้าง role `upi_app` (NOSUPERUSER NOBYPASSRLS) ให้แอปใช้; migration ยังรันด้วย owner (`MIGRATION_DATABASE_URL`)
  - `UPI_SEED_DEMO=1` โหลดข้อมูลจำลองทั้ง 2 โดเมนผ่าน API ในโปรเซส (ผ่าน validation/RLS ชุดเดียวกับการอัปโหลดจริง) รันซ้ำได้
- **เหตุผล:** ปิดช่องที่ใครก็เข้าถึงข้อมูลและช่องใส่ key ได้ ด้วยของที่ทำได้ทันทีโดยไม่ต้องรอเลือกผู้ให้บริการ auth; image เดียวทำให้ไม่ผูกกับ host ใด
- **ทางเลือกอื่นที่พิจารณา:** nginx แยก container (ต้องจัดการ config/htpasswd เพิ่ม และ host บางเจ้าคิดเงินต่อเซอร์วิส), ทำ JWT auth เลย (ADR-010 ยังไม่ได้เลือก)
- **Host (Matcha เลือก 2026-12-15):** รันบนคอมตัวเองด้วย docker compose แล้วเข้าจาก iPad ผ่าน `tailscale serve` (เฉพาะ tailnet ของตัวเอง ห้ามใช้ funnel) — ไม่ออกอินเทอร์เน็ตสาธารณะ ฟรี และไม่ติดข้อจำกัด RAM/DB หมดอายุของแพ็กฟรี
- **ผลที่ตามมา:** ทุกคนที่รู้รหัสเดียวกันเห็นทุกองค์กรและเลือกองค์กรใดก็ได้ — ใช้ได้กับเดโมส่วนตัว/ทีมเล็กเท่านั้น; ก่อนให้หลายบริษัทใช้จริงต้องทำ auth จริง (ADR-010) แล้วเอา dev header ออก

---

## ยังไม่ตัดสินใจ (Open Questions)

| คำถาม | ตัวเลือก | ต้องตัดสินก่อน |
|---|---|---|
| Vector DB สำหรับ RAG | pgvector / Chroma / Qdrant | Phase 4 (แนะนำ pgvector — ใช้ DB เดิม) |
| Auth | สร้างเอง (JWT) / Supabase Auth / Auth0 | ก่อนให้หลายองค์กรใช้จริง (ตอนนี้ใช้โหมด dev + รหัสผ่านรวมตาม ADR-018) |
| License ของ PM4Py (AGPL) | เปิดซอร์ส / ซื้อ license / ไม่ใช้ PM4Py | Phase 6 |

## วิธีเพิ่ม ADR ใหม่

คัดลอกบล็อกนี้ แล้วใส่เลขถัดไป:

```markdown
## ADR-0XX: <ชื่อเรื่อง> 🟡

- **บริบท:** ปัญหาหรือสถานการณ์คืออะไร
- **การตัดสินใจ:** เลือกทำอะไร
- **เหตุผล:** ทำไม
- **ทางเลือกอื่นที่พิจารณา:** (ถ้ามี)
- **ผลที่ตามมา:** ข้อดี/ข้อเสีย/สิ่งที่ต้องทำต่อ
```
