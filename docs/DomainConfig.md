# DomainConfig.md — การตั้งค่าโดเมน

ไฟล์ config บอกระบบว่า "ในโดเมนนี้ ข้อมูลแต่ละอย่างหมายถึงอะไร และต้องวัดอะไร"
**การเพิ่มโดเมนใหม่ = เขียนไฟล์ config ใหม่ ไม่ใช่เขียนโค้ดใหม่**

ตำแหน่งไฟล์: `backend/domain_config/<domain>/<process>.yaml`
ตอนโหลด ระบบจะ validate ด้วย Pydantic แล้วบันทึกลง `domain_profiles` / `kpi_definitions` / `business_rules` / `process_models`

---

## 1. โครงสร้างไฟล์ config

```yaml
domain: <ชื่อโดเมน>
process:
  name: <ชื่อกระบวนการ>
  description: <คำอธิบาย>
  case_label: <เรียก case ว่าอะไรในโดเมนนี้>      # ใช้ใน UI และคำตอบของ Agent
  source_timezone: Asia/Bangkok

field_mapping:          # คอลัมน์ในไฟล์ต้นทาง → ฟิลด์มาตรฐาน
  case_id: ...
  activity: ...
  timestamp: ...
  event_end_time: ...   # ไม่บังคับ
  resource_id: ...      # ไม่บังคับ

activities:             # รายการ activity มาตรฐาน + ชื่อดิบที่ map เข้ามา
  - name: ...
    aliases: [...]
    label_th: ...

start_activities: [...]
end_activities: [...]   # ใช้ตัดสินว่า case "จบแล้ว" หรือยัง

case_attributes: [...]  # attribute ที่ใช้แบ่งกลุ่ม/หาปัจจัย

kpis: [...]             # ดูหัวข้อ 2
business_rules: [...]   # ดูหัวข้อ 3
reference_model: ...    # ลำดับที่คาดหวัง
glossary: {...}         # คำศัพท์ให้ Agent ใช้อธิบาย
```

---

<a id="kpi"></a>
## 2. KPI แบบ Declarative

core มี **ชนิด KPI ทั่วไป** ชุดเดียว config แค่เลือกชนิดและใส่พารามิเตอร์

| `type` | พารามิเตอร์ | คำนวณอะไร |
|---|---|---|
| `duration_between` | `from`, `to`, `aggregate` (median/mean/p90) | เวลาจาก activity แรกที่เป็น `from` ถึง activity แรกที่เป็น `to` |
| `activity_duration` | `activity`, `aggregate` | เวลาทำงานของ activity (ต้องมี end time) |
| `waiting_before` | `activity`, `aggregate` | เวลารอก่อนเริ่ม activity |
| `case_rate_with_activity` | `activity` (หรือ list) | % เคสที่มี activity นั้น |
| `rework_rate` | `activities` (ไม่บังคับ) | % เคสที่มี activity ซ้ำ |
| `sla_compliance` | `from`, `to`, `max_duration` | % เคสที่ทำเสร็จภายในเวลา |
| `throughput` | `end_activity`, `per` (day/week) | จำนวนเคสที่ปิดต่อช่วงเวลา |
| `attribute_sum_per_case` | `attribute` | เช่น ต้นทุนต่อเคส (ถ้ามีข้อมูล) |

ทุก KPI มีฟิลด์ร่วม: `id`, `name`, `unit`, `target`, `warning_threshold`, `direction` (higher_is_better / lower_is_better), `include_incomplete`

---

## 3. Business Rules

ชนิดกฎทั่วไปที่ rule engine ใน core รองรับ:

| `type` | ความหมาย | ตัวอย่าง |
|---|---|---|
| `must_precede` | A ต้องเกิดก่อน B | ต้องยืนยันการจ่ายเงินก่อนส่งของ |
| `must_not_cooccur` | A และ B ห้ามอยู่ในเคสเดียวกัน | Cancelled กับ Delivered |
| `max_occurrences` | A เกิดได้ไม่เกิน n ครั้ง | Delivery Attempt ≤ 3 |
| `segregation_of_duties` | A และ B ต้องทำโดยคนละ resource | คนประเมินเครดิต ≠ คนอนุมัติ |
| `max_duration` | ช่วง A→B ต้องไม่เกิน t | (เหมือน SLA ระดับเคส) |

---

### Simulation (ไม่บังคับ, Phase 5 — ADR-017)

```yaml
simulation:
  replications: 30              # ค่าเริ่มต้น 30
  baseline_tolerance_pct: 10    # baseline ต้องคลาดจาก cycle time จริงไม่เกินนี้
  resource_pools:               # ขั้นตอนที่ resource ทำงานแยกกลุ่มกัน
    - { activity: Packing, partition_by: warehouse_id }
```

ไม่ใส่ส่วนนี้ก็ได้: ทุกขั้นตอนที่มีเวลาทำงานและ resource จะได้ pool เดียวรวมกัน

## 4. ตัวอย่างเต็ม: E-commerce Order-to-Delivery

```yaml
domain: ecommerce
process:
  name: Order-to-Delivery
  description: ตั้งแต่ลูกค้าสั่งซื้อจนได้รับสินค้า
  case_label: คำสั่งซื้อ
  source_timezone: Asia/Bangkok

field_mapping:
  case_id: order_id
  activity: event_name
  timestamp: event_start
  event_end_time: event_end
  resource_id: handled_by

activities:
  - { name: Order Placed,          aliases: [order_created, new_order], label_th: ลูกค้าสั่งซื้อ }
  - { name: Payment Confirmed,     aliases: [paid, payment_ok],         label_th: ยืนยันการชำระเงิน }
  - { name: Payment Failed,        aliases: [payment_error],            label_th: ชำระเงินไม่สำเร็จ }
  - { name: Inventory Allocated,   aliases: [stock_reserved],           label_th: จัดสรรสินค้าคงคลัง }
  - { name: Inventory Unavailable, aliases: [out_of_stock],             label_th: สินค้าไม่พอ }
  - { name: Backorder,             aliases: [],                         label_th: ค้างส่ง }
  - { name: Picking,               aliases: [pick_done, picked],        label_th: หยิบสินค้า }
  - { name: Packing,               aliases: [packed],                   label_th: บรรจุสินค้า }
  - { name: Ready to Ship,         aliases: [ready],                    label_th: พร้อมจัดส่ง }
  - { name: Handed to Carrier,     aliases: [shipped],                  label_th: ส่งมอบขนส่ง }
  - { name: Out for Delivery,      aliases: [ofd],                      label_th: กำลังนำส่ง }
  - { name: Delivery Attempt Failed, aliases: [failed_delivery],        label_th: ส่งไม่สำเร็จ }
  - { name: Delivered,             aliases: [complete],                 label_th: จัดส่งสำเร็จ }
  - { name: Cancelled,             aliases: [cancel],                   label_th: ยกเลิก }
  - { name: Returned,              aliases: [return, refund],           label_th: คืนสินค้า/คืนเงิน }

start_activities: [Order Placed]
end_activities: [Delivered, Cancelled, Returned]

case_attributes:
  - { name: order_value,       type: number }
  - { name: customer_segment,  type: category }
  - { name: payment_method,    type: category }
  - { name: shipping_provider, type: category }
  - { name: warehouse_id,      type: category }
  - { name: product_category,  type: category }
  - { name: sales_channel,     type: category }
  - { name: priority,          type: category }

kpis:
  - id: e2e_cycle_time
    name: End-to-End Cycle Time
    type: duration_between
    from: Order Placed
    to: Delivered
    aggregate: median
    unit: hours
    target: 48
    direction: lower_is_better
    include_incomplete: false

  - id: on_time_delivery
    name: On-Time Delivery Rate
    type: sla_compliance
    from: Order Placed
    to: Delivered
    max_duration: 72h
    unit: percent
    target: 95
    direction: higher_is_better

  - id: packing_wait
    name: เวลารอก่อนแพ็ก
    type: waiting_before
    activity: Packing
    aggregate: median
    unit: minutes

  - id: cancellation_rate
    name: Cancellation Rate
    type: case_rate_with_activity
    activity: Cancelled
    unit: percent
    direction: lower_is_better

  - id: failed_delivery_rate
    name: Failed Delivery Rate
    type: case_rate_with_activity
    activity: Delivery Attempt Failed
    unit: percent
    direction: lower_is_better

  - id: rework_rate
    name: Rework Rate
    type: rework_rate
    activities: [Picking, Packing]
    unit: percent
    direction: lower_is_better

business_rules:
  - id: pay_before_ship
    name: ต้องชำระเงินก่อนส่งมอบขนส่ง
    type: must_precede
    first: Payment Confirmed
    then: Handed to Carrier
    severity: high
  - id: no_deliver_after_cancel
    name: ยกเลิกแล้วห้ามจัดส่ง
    type: must_not_cooccur
    activities: [Cancelled, Delivered]
    severity: high
  - id: max_attempts
    name: พยายามส่งไม่เกิน 3 ครั้ง
    type: max_occurrences
    activity: Delivery Attempt Failed
    max: 3
    severity: medium

reference_model:
  type: sequence            # MVP: ลำดับเส้นตรง; ภายหลังรองรับ BPMN / Petri net
  happy_path:
    - Order Placed
    - Payment Confirmed
    - Inventory Allocated
    - Picking
    - Packing
    - Ready to Ship
    - Handed to Carrier
    - Out for Delivery
    - Delivered

glossary:
  carrier: บริษัทขนส่ง
  SLA: ส่งถึงลูกค้าภายใน 72 ชั่วโมงหลังสั่งซื้อ
```

---

## 5. ตัวอย่างเต็ม: Banking Loan Approval (โดเมนที่ 2)

สังเกตว่า **ใช้ชนิด KPI และชนิดกฎชุดเดียวกัน** กับ E-commerce ทุกตัว

```yaml
domain: banking
process:
  name: Loan Approval
  description: ตั้งแต่ยื่นคำขอสินเชื่อจนเบิกจ่าย
  case_label: คำขอสินเชื่อ
  source_timezone: Asia/Bangkok

field_mapping:
  case_id: application_no
  activity: step
  timestamp: started_at
  event_end_time: finished_at
  resource_id: officer_id

activities:
  - { name: Application Submitted, aliases: [submitted],  label_th: ส่งคำขอสินเชื่อ }
  - { name: Document Verification, aliases: [doc_check],  label_th: ตรวจสอบเอกสาร }
  - { name: Credit Assessment,     aliases: [scoring],    label_th: ประเมินเครดิต }
  - { name: Manual Review,         aliases: [manual],     label_th: ตรวจสอบโดยเจ้าหน้าที่ }
  - { name: Approval Decision,     aliases: [decision],   label_th: ตัดสินใจอนุมัติ }
  - { name: Rejected,              aliases: [declined],   label_th: ปฏิเสธ }
  - { name: Contract Preparation,  aliases: [contract],   label_th: จัดเตรียมสัญญา }
  - { name: Contract Signed,       aliases: [signed],     label_th: ลงนามสัญญา }
  - { name: Loan Disbursed,        aliases: [disbursed],  label_th: เบิกจ่ายสินเชื่อ }

start_activities: [Application Submitted]
end_activities: [Loan Disbursed, Rejected]

case_attributes:
  - { name: loan_amount,  type: number }
  - { name: loan_product, type: category }
  - { name: branch,       type: category }
  - { name: channel,      type: category }

kpis:
  - { id: processing_time, name: Application Processing Time, type: duration_between,
      from: Application Submitted, to: Loan Disbursed, aggregate: median, unit: days }
  - { id: approval_sla, name: SLA Compliance, type: sla_compliance,
      from: Application Submitted, to: Approval Decision, max_duration: 5d, unit: percent, target: 90 }
  - { id: rejection_rate, name: Rejection Rate, type: case_rate_with_activity,
      activity: Rejected, unit: percent }
  - { id: manual_review_rate, name: Manual Review Rate, type: case_rate_with_activity,
      activity: Manual Review, unit: percent }
  - { id: manual_review_time, name: Manual Review Time, type: activity_duration,
      activity: Manual Review, aggregate: median, unit: hours }
  - { id: rework_rate, name: Rework Rate, type: rework_rate,
      activities: [Document Verification], unit: percent }

business_rules:
  - { id: assess_before_decide, name: ต้องประเมินเครดิตก่อนตัดสินใจ, type: must_precede,
      first: Credit Assessment, then: Approval Decision, severity: high }
  - { id: sign_before_disburse, name: ต้องลงนามก่อนเบิกจ่าย, type: must_precede,
      first: Contract Signed, then: Loan Disbursed, severity: high }
  - { id: four_eyes, name: ผู้ประเมินกับผู้อนุมัติต้องเป็นคนละคน, type: segregation_of_duties,
      activities: [Credit Assessment, Approval Decision], severity: high }

reference_model:
  type: sequence
  happy_path: [Application Submitted, Document Verification, Credit Assessment,
               Approval Decision, Contract Preparation, Contract Signed, Loan Disbursed]
```

ไฟล์จริง: `backend/domain_config/banking/loan_approval.yaml` (เพิ่ม `direction` ให้ KPI เวลา/อัตรา, `glossary`
และ `simulation.resource_pools` ให้ Manual Review แยก pool ตามสาขา) · ข้อมูลจำลอง: `datasets/banking/` ·
เพิ่มโดเมนนี้โดย `git diff backend/core` ว่าง (Phase 6)

---

## 6. ขั้นตอนเพิ่มโดเมนใหม่ (Checklist)

1. [ ] สร้างโฟลเดอร์ `backend/domain_config/<domain>/`
2. [ ] เขียน `<process>.yaml` ตามโครงสร้างข้างบน
3. [ ] รัน `python scripts/validate_config.py <file>` (validate กับ Pydantic schema)
4. [ ] เตรียมข้อมูลจำลองใน `datasets/<domain>/`
5. [ ] อัปโหลด → ตรวจ Data Quality Report → ดู Process Map
6. [ ] ถาม Agent อย่างน้อย 5 คำถาม
7. [ ] ยืนยัน `git diff backend/core` ว่างเปล่า ✅

ถ้าข้อ 7 ไม่ผ่าน = ชนิด KPI/กฎใน core ยังไม่ทั่วไปพอ → เพิ่ม **ชนิดใหม่ที่ใช้ได้ทุกโดเมน** ไม่ใช่เพิ่ม `if domain ==`
