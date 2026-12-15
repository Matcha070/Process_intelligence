# DataModel.md — โมเดลข้อมูลและฐานข้อมูล

---

## 1. Universal Event Schema

### ฟิลด์ขั้นต่ำ (ไม่มีไม่ได้)

| ฟิลด์ | ชนิด | ความหมาย |
|---|---|---|
| `case_id` | string | ตัวระบุหนึ่ง case |
| `activity` | string | ชื่อกิจกรรม (หลัง normalize) |
| `timestamp` | datetime (UTC) | เวลาที่ event เกิด/เริ่ม |

### ฟิลด์ที่แนะนำ

| ฟิลด์ | ชนิด | ความหมาย |
|---|---|---|
| `event_id` | string | ตัวระบุ event |
| `organization_id` | uuid | องค์กรเจ้าของข้อมูล (tenant) |
| `process_id` | uuid | กระบวนการ |
| `event_end_time` | datetime (UTC) | เวลาจบ (ถ้ามี) — ทำให้แยก waiting/processing ได้ |
| `lifecycle` | `start` / `complete` | ใช้เมื่อแหล่งข้อมูลบันทึกเริ่มและจบเป็นคนละแถว |
| `resource_id` | string | ผู้ทำ |
| `resource_type` | string | `person` / `team` / `machine` / `system` |
| `department` | string | แผนก |
| `status` | string | สถานะ ณ event |
| `channel` | string | ช่องทาง |
| `priority` | string | ความสำคัญ |
| `attributes` | object | ข้อมูลเพิ่มเติมเฉพาะโดเมน |

### ตัวอย่าง event หลัง normalize

```json
{
  "event_id": "EVT-001",
  "organization_id": "ORG-001",
  "process_id": "PROC-001",
  "case_id": "CASE-001",
  "activity": "Payment Confirmed",
  "timestamp": "2026-12-10T10:30:00Z",
  "resource_id": "PAYMENT-SERVICE",
  "attributes": {
    "amount": 2500,
    "payment_method": "credit_card"
  }
}
```

### Pydantic model (ร่าง)

```python
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator

class Event(BaseModel):
    case_id: str = Field(min_length=1)
    activity: str = Field(min_length=1)
    timestamp: datetime                       # ต้องมี timezone
    event_end_time: datetime | None = None
    lifecycle: Literal["start", "complete"] | None = None
    resource_id: str | None = None
    resource_type: str | None = None
    attributes: dict[str, Any] = {}

    @model_validator(mode="after")
    def check_times(self):
        if self.timestamp.tzinfo is None:
            raise ValueError("timestamp ต้องมี timezone")
        if self.event_end_time and self.event_end_time < self.timestamp:
            raise ValueError("event_end_time ต้องไม่ก่อน timestamp")
        return self
```

---

## 2. กฎคุณภาพข้อมูล (Data Quality Rules)

| รหัส | ตรวจอะไร | ระดับ | การจัดการ |
|---|---|---|---|
| DQ-01 | ฟิลด์ขั้นต่ำหาย | error | ไม่นำเข้าแถวนั้น, นับในรายงาน |
| DQ-02 | timestamp แปลงไม่ได้ | error | ไม่นำเข้า |
| DQ-03 | timestamp อยู่ในอนาคต / ก่อนปี 2000 | warning | นำเข้า แต่ติดธง |
| DQ-04 | event ซ้ำ (case+activity+timestamp+resource เดียวกัน) | warning | เก็บแถวแรก ตัดที่เหลือ |
| DQ-05 | end < start | error | ไม่นำเข้า |
| DQ-06 | activity ไม่อยู่ใน mapping | warning | นำเข้าเป็น `UNMAPPED:<ชื่อดิบ>` |
| DQ-07 | case มี event เดียว | info | รายงาน |
| DQ-08 | case ไม่มี activity เริ่มต้น/สิ้นสุดตาม config | info | ถือว่าไม่สมบูรณ์ |

**ตัวชี้วัดในรายงาน:** Missing Field Rate, Invalid Timestamp Rate, Duplicate Event Rate, Mapping Coverage, Case Completeness

---

## 3. Database Schema

### แผนภาพความสัมพันธ์ (ตารางหลัก)

```mermaid
erDiagram
    organizations ||--o{ users : has
    organizations ||--o{ processes : owns
    domains ||--o{ processes : categorizes
    processes ||--o{ cases : contains
    processes ||--o{ activities : defines
    processes ||--o{ kpi_definitions : measures
    processes ||--o{ business_rules : enforces
    processes ||--o{ process_models : references
    processes ||--o{ import_jobs : receives
    cases ||--o{ events : has
    activities ||--o{ events : typed_as
    resources ||--o{ events : performs
    processes ||--o{ analysis_runs : analyzed_by
    analysis_runs ||--o{ analysis_results : produces
    analysis_runs ||--o{ anomalies : finds
    analysis_runs ||--o{ root_cause_findings : finds
    processes ||--o{ simulation_scenarios : simulates
    simulation_scenarios ||--o{ simulation_results : produces
    processes ||--o{ recommendations : suggests
    recommendations ||--o{ recommendation_outcomes : measured_by
```

### รายการตาราง

**กลุ่มองค์กรและผู้ใช้**

| ตาราง | ฟิลด์สำคัญ |
|---|---|
| `organizations` | id, name, created_at |
| `users` | id, organization_id, name, email, role, created_at |

**กลุ่มโดเมนและ config**

| ตาราง | ฟิลด์สำคัญ |
|---|---|
| `domains` | id, name, description |
| `domain_profiles` | id, organization_id, domain_id, configuration (JSONB), created_at, updated_at |
| `processes` | id, organization_id, domain_id, name, description, status, created_at |
| `process_templates` | id, domain_id, name, description, template_configuration (JSONB) |
| `activities` | id, process_id, normalized_name, description |
| `activity_mappings` | id, process_id, source_activity_name, normalized_activity_id |
| `kpi_definitions` | id, process_id, name, description, calculation_definition (JSONB), unit, target_value, warning_threshold |
| `business_rules` | id, process_id, name, rule_definition (JSONB), severity, enabled |
| `process_models` | id, process_id, model_type, model_definition, version |

**กลุ่มข้อมูลเหตุการณ์**

| ตาราง | ฟิลด์สำคัญ |
|---|---|
| `data_sources` | id, organization_id, process_id, source_type, source_name, configuration, created_at |
| `import_jobs` | id, organization_id, process_id, data_source_id, status, data_quality_summary (JSONB), created_at |
| `cases` | id, organization_id, process_id, external_case_id, attributes (JSONB), created_at |
| `events` | id, organization_id, process_id, case_id, activity_id, timestamp, event_end_time, resource_id, attributes (JSONB), source_record_id |
| `resources` | id, organization_id, process_id, external_resource_id, name, resource_type, attributes |

**กลุ่มผลวิเคราะห์**

| ตาราง | ฟิลด์สำคัญ |
|---|---|
| `analysis_runs` | id, organization_id, process_id, analysis_type, parameters, status, created_at |
| `analysis_results` | id, analysis_run_id, result_type, result_data, created_at |
| `anomalies` | id, process_id, analysis_run_id, anomaly_type, severity, evidence, affected_case_count |
| `root_cause_findings` | id, process_id, analysis_run_id, finding, evidence, method, limitations |
| `simulation_scenarios` | id, organization_id, process_id, name, parameters (JSONB: changes), created_by, created_at |
| `simulation_results` | id, organization_id, scenario_id, replications, seed, baseline_error_pct, within_tolerance, result_data (JSONB: AnalysisResult รวม assumptions) |
| `recommendations` | id, process_id, finding_id, description, expected_impact, status, owner_id |
| `recommendation_outcomes` | id, recommendation_id, measurement_period, before_metrics, after_metrics, observed_outcome |
| `agent_runs` | id, organization_id, process_id, user_id, input, tool_trace, output, status, created_at |

### หมายเหตุการออกแบบ

- ทุกตารางข้อมูลมี `organization_id` → ใช้แยก tenant + เปิด **Row-Level Security**
- **Index ที่ต้องมี:** `events(organization_id, process_id, case_id, timestamp)`, `events(activity_id)`, `cases(organization_id, process_id, external_case_id)`
- JSONB ใช้กับ `attributes` และ `configuration` เท่านั้น — ฟิลด์ที่ query บ่อย (เช่น warehouse_id) ควรพิจารณาแยกเป็นคอลัมน์หรือ typed attribute
- เก็บ `source_record_id` ทุก event → ตามรอยกลับไปไฟล์ต้นฉบับได้
- ตาราง config (`kpi_definitions`, `process_models`, `domain_profiles`) ต้องมี **version** และ `analysis_runs.parameters` เก็บเวอร์ชันที่ใช้
- กำหนดนโยบายเก็บรักษาและลบข้อมูล (retention) ต่อองค์กร

### ตัวอย่าง RLS (PostgreSQL)

```sql
ALTER TABLE events ENABLE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON events
  USING (organization_id = current_setting('app.current_org_id')::uuid);

-- ใน backend ตั้งค่าทุก request:
-- SET LOCAL app.current_org_id = '<org id จาก token>';
```
