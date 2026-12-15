# Universal Process Intelligence Platform

> แพลตฟอร์ม AI สำหรับ **Process Mining** — ดูว่ากระบวนการทำงานจริงในองค์กรเป็นอย่างไร ติดขัดตรงไหน และควรปรับปรุงอะไร
> โดยใช้ข้อมูลเหตุการณ์ (Event Log) จากระบบที่มีอยู่แล้ว ใช้ได้กับทุกอุตสาหกรรม

**สถานะ:** 🟡 ระยะออกแบบ (Phase 0) — ยังไม่เริ่มเขียนโค้ด · ดูรายละเอียดที่ [Status.md](Status.md)

---

## อธิบายสั้น ๆ ให้คนทั่วไปเข้าใจ

ลองนึกถึงร้านค้าออนไลน์ ทุกคำสั่งซื้อจะผ่านขั้นตอน เช่น *สั่งซื้อ → จ่ายเงิน → หยิบของ → แพ็ก → ส่ง → ลูกค้าได้รับ*
ระบบของร้านบันทึกไว้ว่าแต่ละขั้นตอน "เกิดขึ้นเมื่อไร" แต่ไม่มีใครเอาข้อมูลพวกนี้มาต่อกันให้เห็นภาพรวม

แพลตฟอร์มนี้จะ:

1. **อ่าน log** ของทุกคำสั่งซื้อ แล้ววาดออกมาเป็นแผนผังว่ากระบวนการจริงไหลอย่างไร (ไม่ใช่ที่คิดว่าควรเป็น)
2. **วัดผล** ว่าแต่ละขั้นใช้เวลาเท่าไร รอนานที่ไหน ผิด SLA กี่เคส
3. **หาจุดคอขวดและความผิดปกติ** พร้อมหลักฐานว่าเคสไหนบ้าง
4. **หาปัจจัยที่เกี่ยวข้อง** เช่น "ส่งช้าเกิดบ่อยกับขนส่งเจ้า A ที่คลัง B" (บอกเป็นความสัมพันธ์ ไม่ฟันธงว่าเป็นสาเหตุ)
5. **จำลองสถานการณ์** เช่น "ถ้าเพิ่มสถานีแพ็กอีก 2 จุด จะเร็วขึ้นเท่าไร"
6. **ให้ถาม AI เป็นภาษาธรรมชาติ** ได้ — โดย AI ไม่เดาตัวเลขเอง ตัวเลขทุกตัวมาจากเครื่องมือคำนวณ

และเพราะแกนหลักไม่ผูกกับอีคอมเมิร์ซ จึงเอาไปใช้กับ **การอนุมัติสินเชื่อ, รับผู้ป่วย, เคลมประกัน, รับสมัครงาน** ฯลฯ ได้ด้วยการตั้งค่า ไม่ต้องเขียนโค้ดใหม่

## หลักการออกแบบในประโยคเดียว

```
แกนวิเคราะห์สากล 1 ชุด  +  ชั้นตั้งค่าโดเมน  +  AI Agent ที่เข้าใจบริบทโดเมน
(Universal Core Engine)   (Domain Config)      (Domain-Aware Agents)
```

## วิธีอ่านเอกสารชุดนี้

| ถ้าคุณอยากรู้ว่า… | อ่านไฟล์ |
|---|---|
| โปรเจกต์คืออะไร (ไฟล์นี้) | `README.md` |
| ตอนนี้ทำถึงไหนแล้ว อะไรต้องทำต่อ | [Status.md](Status.md) |
| แผนงานทั้งหมดแบ่งเป็นช่วงอย่างไร | [Plan.md](Plan.md) |
| ระบบออกแบบอย่างไร มีส่วนประกอบอะไร | [Design.md](Design.md) |
| กฎสำหรับ AI ผู้ช่วยเขียนโค้ด (Claude Code) | [CLAUDE.md](CLAUDE.md) |
| ศัพท์ Process Mining + ตัวอย่างคำนวณ | [docs/Glossary.md](docs/Glossary.md) |
| โครงสร้างข้อมูลและฐานข้อมูล | [docs/DataModel.md](docs/DataModel.md) |
| วิธีตั้งค่าโดเมนใหม่ (E-commerce, Banking) | [docs/DomainConfig.md](docs/DomainConfig.md) |
| AI Agent ทำงานอย่างไร มีเครื่องมืออะไร | [docs/AgentDesign.md](docs/AgentDesign.md) |
| วัดผลและทดสอบอย่างไร | [docs/Evaluation.md](docs/Evaluation.md) |
| ทำไมถึงตัดสินใจแบบนี้ (บันทึกการตัดสินใจ) | [docs/Decisions.md](docs/Decisions.md) |
| สคริปต์สาธิตระบบ | [docs/Demo.md](docs/Demo.md) |

**มือใหม่แนะนำลำดับนี้:** README → Glossary → Design → Plan → Status

## เทคโนโลยีหลัก

| ส่วน | เครื่องมือ |
|---|---|
| Backend | Python, FastAPI, Pydantic |
| ประมวลผลข้อมูล | Pandas, NumPy, SQL |
| ฐานข้อมูล | PostgreSQL (+ JSONB) |
| Process Mining | PM4Py |
| ML / สถิติ | scikit-learn |
| Simulation | SimPy |
| AI Agent | LangGraph + LLM ที่รองรับ Tool Calling |
| Frontend | React (Vite) + React Flow |
| Infra | Docker, GitHub Actions |

## โครงสร้าง Repository (เป้าหมาย)

```
universal-process-intelligence/
├── backend/
│   ├── api/                 # FastAPI routes
│   ├── core/                # แกนสากล — ห้ามมีตรรกะเฉพาะโดเมน
│   │   ├── event_schema/
│   │   ├── normalization/
│   │   ├── process_discovery/
│   │   ├── analytics/
│   │   ├── anomaly_detection/
│   │   ├── conformance/
│   │   ├── root_cause/
│   │   └── simulation/
│   ├── domain_config/       # ไฟล์ตั้งค่าแต่ละโดเมน (YAML)
│   │   ├── ecommerce/
│   │   └── banking/
│   ├── agents/              # LangGraph workflow + tools
│   ├── database/            # models, migrations
│   └── tests/
├── frontend/
├── datasets/                # ข้อมูลจำลอง (synthetic) เท่านั้น
│   ├── ecommerce/
│   └── banking/
├── docs/
├── scripts/
├── docker/
├── README.md
└── docker-compose.yml
```

## วิธีติดตั้ง (จะเติมเมื่อมีโค้ด)

```bash
# ตัวอย่างที่วางแผนไว้ — ยังใช้ไม่ได้จนกว่าจะจบ Phase 1
git clone <repo-url>
cd universal-process-intelligence
cp .env.example .env
docker compose up -d
```

## ข้อจำกัดที่ต้องรู้

- ข้อมูลใน `datasets/` เป็น **ข้อมูลจำลอง** ทั้งหมด ผลวิเคราะห์จึงไม่ใช่หลักฐานว่าธุรกิจจริงดีขึ้น
- ผล Simulation คือ **ค่าประมาณภายใต้สมมติฐาน** ไม่ใช่คำรับประกัน
- Root Cause Analysis รายงาน **ความสัมพันธ์ (correlation)** ไม่ใช่ **สาเหตุ (causation)**
- ระบบไม่ตัดสินใจหรือเปลี่ยนการทำงานจริงเอง — ต้องมีคนอนุมัติเสมอ

## ที่มาของเอกสาร

สรุปและแตกออกมาจาก *เอกสารข้อกำหนดโครงการ v2.0* ([docs/ProductSpec_v2.0_TH.txt](docs/ProductSpec_v2.0_TH.txt)) — ถ้าเนื้อหาในชุดนี้ขัดกับเอกสารต้นฉบับ ให้ยึดต้นฉบับ แล้วบันทึกความต่างไว้ใน [docs/Decisions.md](docs/Decisions.md)
