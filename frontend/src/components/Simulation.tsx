import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { formatDateTime, formatHours, formatNumber, formatValue } from "../lib/format";
import type {
  AnalysisResult,
  ChangeType,
  Ci,
  Diff,
  SavedSimulation,
  ScenarioChange,
  ScenarioIn,
  SimComparison,
  SimModel,
  SimSensitivity,
} from "../types";
import { CaseList } from "./common";

interface Props {
  processId: string;
  onError: (e: unknown) => void;
  Notes: (p: { result: AnalysisResult<unknown> }) => React.ReactNode;
}

const TYPES: [ChangeType, string][] = [
  ["capacity", "เพิ่ม/ลดจำนวนคน (capacity)"],
  ["waiting_time", "ปรับเวลารอก่อนขั้นตอน"],
  ["service_time", "ปรับเวลาทำงานของขั้นตอน"],
  ["arrival_rate", "ปรับปริมาณงานเข้า"],
];

interface Row {
  type: ChangeType;
  activity: string; // "" = all activities
  segAttr: string;
  segValue: string;
  amount: number; // capacity: +/- people; others: % change
}

const newRow = (type: ChangeType = "waiting_time"): Row => ({
  type,
  activity: "",
  segAttr: "",
  segValue: "",
  amount: type === "capacity" ? 1 : -20,
});

function toChange(r: Row, model: SimModel): ScenarioChange {
  const segment = r.segAttr && r.segValue ? { [r.segAttr]: r.segValue } : {};
  if (r.type === "capacity") {
    const part = model.resource_pools.find((p) => p.activity === r.activity)?.partition_by;
    return {
      type: "capacity",
      activity: r.activity,
      segment: part && r.segValue ? { [part]: r.segValue } : {},
      capacity_delta: r.amount,
    };
  }
  const factor = Math.round((1 + r.amount / 100) * 1000) / 1000;
  if (r.type === "arrival_rate") return { type: "arrival_rate", factor };
  return { type: r.type, activity: r.activity || null, segment, factor };
}

function describe(r: Row): string {
  if (r.type === "capacity") {
    return `${r.activity}${r.segValue ? ` [${r.segValue}]` : ""} ${r.amount > 0 ? "+" : ""}${r.amount} คน`;
  }
  const what =
    r.type === "arrival_rate" ? "งานเข้า" : r.type === "waiting_time" ? "เวลารอ" : "เวลาทำงาน";
  const where = r.type === "arrival_rate" ? "" : ` ${r.activity || "ทุกขั้นตอน"}`;
  const seg = r.segValue ? ` [${r.segAttr}=${r.segValue}]` : "";
  return `${what}${where}${seg} ${r.amount > 0 ? "+" : ""}${r.amount}%`;
}

/** Build what-if scenarios, run them, compare with the baseline (rule R6: estimates). */
export function Simulation({ processId, onError, Notes }: Props) {
  const [model, setModel] = useState<SimModel | null>(null);
  const [rows, setRows] = useState<Row[]>([newRow()]);
  const [name, setName] = useState("");
  const [saved, setSaved] = useState<SavedSimulation[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [result, setResult] = useState<AnalysisResult<SimComparison> | null>(null);
  const [sens, setSens] = useState<AnalysisResult<SimSensitivity> | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    setModel(null);
    setResult(null);
    setSens(null);
    api.simModel(processId).then(setModel).catch(onError);
    api
      .simulations(processId)
      .then((s) => {
        setSaved(s);
        if (s[0]) setResult(s[0].result);
      })
      .catch(onError);
  }, [processId, onError]);

  const poolActivities = useMemo(
    () => [...new Set((model?.resource_pools ?? []).map((p) => p.activity))],
    [model],
  );

  if (!model) return <p className="muted">กำลังสร้างแบบจำลองจากข้อมูล…</p>;

  const update = (i: number, patch: Partial<Row>) =>
    setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  async function run() {
    if (!model) return;
    const scenario: ScenarioIn = {
      name: name.trim() || rows.map(describe).join(", ").slice(0, 200),
      changes: rows.map((r) => toChange(r, model)),
    };
    setBusy("run");
    try {
      const s = await api.runSimulation(processId, scenario);
      setSaved([s, ...saved]);
      setResult(s.result);
      setName("");
    } catch (e) {
      onError(e);
    } finally {
      setBusy(null);
    }
  }

  async function compare() {
    const chosen = saved.filter((s) => picked.includes(s.scenario_id));
    setBusy("compare");
    try {
      setResult(
        await api.compareScenarios(
          processId,
          chosen.map((s) => ({ name: s.name, changes: s.changes })),
        ),
      );
    } catch (e) {
      onError(e);
    } finally {
      setBusy(null);
    }
  }

  async function sensitivity() {
    setBusy("sens");
    try {
      setSens(await api.sensitivity(processId, 20));
    } catch (e) {
      onError(e);
    } finally {
      setBusy(null);
    }
  }

  const valid = rows.every(
    (r) =>
      (r.type !== "capacity" || (r.activity && r.amount !== 0)) &&
      (r.type === "capacity" || r.amount > -100),
  );

  return (
    <div className="stack wide">
      <div className="estimate-banner">
        ⚠ ผลจำลองเป็น <strong>ค่าประมาณ</strong> จากแบบจำลองที่เรียนรู้จากข้อมูลจริง ({formatNumber(model.n_cases)} เคส)
        ไม่ใช่ผลที่วัดได้จริง — ดูสมมติฐานใต้ผลลัพธ์ทุกครั้ง
      </div>

      <div className="card">
        <div className="card-head">
          <strong>สร้างสถานการณ์ (What-if)</strong>
          <span className="muted small">
            ทรัพยากรที่เปลี่ยนจำนวนได้:{" "}
            {model.resource_pools
              .map((p) => `${p.activity}${p.partition !== "*" ? ` [${p.partition}]` : ""} ${p.capacity} คน`)
              .join(" · ") || "ไม่มี (ข้อมูลไม่มี resource หรือเวลาสิ้นสุด)"}
          </span>
        </div>
        {rows.map((r, i) => {
          const pool = model.resource_pools.find((p) => p.activity === r.activity);
          const partitions =
            r.type === "capacity" && pool?.partition_by
              ? model.resource_pools.filter((p) => p.activity === r.activity).map((p) => p.partition)
              : [];
          return (
            <div className="sim-row" key={i}>
              <select
                value={r.type}
                onChange={(e) => update(i, newRow(e.target.value as ChangeType))}
                aria-label="ชนิดการเปลี่ยนแปลง"
              >
                {TYPES.map(([t, label]) => (
                  <option key={t} value={t} disabled={t === "capacity" && !poolActivities.length}>
                    {label}
                  </option>
                ))}
              </select>
              {r.type !== "arrival_rate" && (
                <select
                  value={r.activity}
                  onChange={(e) => update(i, { activity: e.target.value, segValue: "" })}
                  aria-label="ขั้นตอน"
                >
                  {r.type === "capacity" ? (
                    <option value="">— เลือกขั้นตอน —</option>
                  ) : (
                    <option value="">ทุกขั้นตอน</option>
                  )}
                  {(r.type === "capacity" ? poolActivities : model.activities).map((a) => (
                    <option key={a} value={a}>
                      {a}
                    </option>
                  ))}
                </select>
              )}
              {r.type === "capacity" && partitions.length > 0 && (
                <select
                  value={r.segValue}
                  onChange={(e) => update(i, { segValue: e.target.value })}
                  aria-label="กลุ่ม"
                >
                  <option value="">ทุก {pool?.partition_by}</option>
                  {partitions.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              )}
              {(r.type === "waiting_time" || r.type === "service_time") && (
                <>
                  <select
                    value={r.segAttr}
                    onChange={(e) => update(i, { segAttr: e.target.value, segValue: "" })}
                    aria-label="เฉพาะกลุ่มเคส"
                  >
                    <option value="">ทุกเคส</option>
                    {Object.keys(model.segments).map((a) => (
                      <option key={a} value={a}>
                        เฉพาะ {a}
                      </option>
                    ))}
                  </select>
                  {r.segAttr && (
                    <select
                      value={r.segValue}
                      onChange={(e) => update(i, { segValue: e.target.value })}
                      aria-label="ค่า"
                    >
                      <option value="">— เลือก —</option>
                      {model.segments[r.segAttr].map((v) => (
                        <option key={v} value={v}>
                          {v}
                        </option>
                      ))}
                    </select>
                  )}
                </>
              )}
              <label className="sim-amount">
                <input
                  type="number"
                  value={r.amount}
                  step={r.type === "capacity" ? 1 : 10}
                  onChange={(e) => update(i, { amount: Number(e.target.value) })}
                />
                {r.type === "capacity" ? "คน" : "%"}
              </label>
              <button className="link" onClick={() => setRows(rows.filter((_, j) => j !== i))} disabled={rows.length === 1}>
                ลบ
              </button>
            </div>
          );
        })}
        <div className="actions">
          <button className="link" onClick={() => setRows([...rows, newRow()])} disabled={rows.length >= 6}>
            + เพิ่มการเปลี่ยนแปลง
          </button>
          <input
            placeholder="ชื่อสถานการณ์ (ไม่บังคับ)"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={200}
          />
          <button className="primary" onClick={run} disabled={!valid || busy !== null}>
            {busy === "run" ? "กำลังจำลอง…" : `จำลอง (${model.default_replications} รอบ)`}
          </button>
        </div>
        <p className="muted small">
          ตัวอย่าง: เวลารอ −50% = เหลือครึ่งหนึ่ง · งานเข้า +100% = เพิ่มเป็น 2 เท่า
        </p>
      </div>

      {saved.length > 0 && (
        <div className="card">
          <div className="card-head">
            <strong>สถานการณ์ที่บันทึกไว้</strong>
            <button
              onClick={compare}
              disabled={picked.length < 1 || picked.length > 4 || busy !== null}
            >
              {busy === "compare" ? "กำลังเปรียบเทียบ…" : `เปรียบเทียบที่เลือก (${picked.length}/4)`}
            </button>
          </div>
          <table className="table small">
            <tbody>
              {saved.map((s) => {
                const d = s.result.value.scenarios[1]?.vs_baseline?.median_cycle_hours;
                return (
                  <tr key={s.scenario_id}>
                    <td>
                      <input
                        type="checkbox"
                        checked={picked.includes(s.scenario_id)}
                        onChange={(e) =>
                          setPicked(
                            e.target.checked
                              ? [...picked, s.scenario_id]
                              : picked.filter((x) => x !== s.scenario_id),
                          )
                        }
                        aria-label={`เลือก ${s.name}`}
                      />
                    </td>
                    <td>
                      <button className="link" onClick={() => setResult(s.result)}>
                        {s.name}
                      </button>
                    </td>
                    <td className="muted">{s.result.value.scenarios[1]?.changes.join(" · ")}</td>
                    <td className="num">{d ? <DiffText d={d} unit="hours" /> : "–"}</td>
                    <td className="muted">{formatDateTime(s.created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {result && <ComparisonView result={result} Notes={Notes} />}

      <div className="card">
        <div className="card-head">
          <strong>ความอ่อนไหว (Sensitivity ±20%)</strong>
          <button onClick={sensitivity} disabled={busy !== null}>
            {busy === "sens" ? "กำลังคำนวณ…" : sens ? "คำนวณใหม่" : "วิเคราะห์"}
          </button>
        </div>
        <p className="muted small">
          ปรับพารามิเตอร์ทีละตัว ±20% แล้วดูว่า cycle time (มัธยฐาน) ที่จำลองได้เปลี่ยนแค่ไหน —
          ตัวที่แกว่งมากคือจุดที่ควรสนใจ
        </p>
        {sens && <SensitivityView result={sens} />}
        {sens && <Notes result={sens} />}
      </div>
    </div>
  );
}

const METRICS: [string, string][] = [
  ["median_cycle_hours", "Cycle time (มัธยฐาน)"],
  ["p90_cycle_hours", "Cycle time (P90)"],
  ["mean_queue_hours_per_case", "เวลาต่อคิวทรัพยากร / เคส"],
  ["throughput_cases_per_day", "เคสต่อวัน"],
];

function fmt(v: number | null | undefined, unit: string | null): string {
  if (unit === "hours") return formatHours(v);
  if (unit === "count") return formatNumber(v);
  return formatValue(v, unit);
}

function CiText({ c, unit }: { c: Ci; unit: string | null }) {
  return (
    <>
      <strong>{fmt(c.mean, unit)}</strong>
      {c.ci95_low != null && (
        <div className="muted small">
          95% CI {fmt(c.ci95_low, unit)} – {fmt(c.ci95_high, unit)}
        </div>
      )}
    </>
  );
}

function DiffText({ d, unit }: { d: Diff; unit: string | null }) {
  if (d.diff == null) return <span className="muted">–</span>;
  const sign = d.diff > 0 ? "+" : d.diff < 0 ? "−" : "±";
  return (
    <span>
      {sign}
      {fmt(Math.abs(d.diff), unit)}
      {d.pct_change != null && ` (${d.pct_change > 0 ? "+" : ""}${formatNumber(d.pct_change)}%)`}{" "}
      <span className={`badge ${d.significant ? "badge-info" : ""}`}>
        {d.significant ? "ต่างอย่างมีนัยสำคัญ" : "ไม่ต่างชัดเจน"}
      </span>
    </span>
  );
}

function ComparisonView({
  result,
  Notes,
}: {
  result: AnalysisResult<SimComparison>;
  Notes: Props["Notes"];
}) {
  const v = result.value;
  const bv = v.baseline_validation;
  const rows: [string, string, string | null][] = [
    ...METRICS.map(([k, l]) => [k, l, k === "throughput_cases_per_day" ? "count" : "hours"] as [string, string, string | null]),
    ...v.kpis.map((k) => [`kpi:${k.id}`, k.name, k.unit] as [string, string, string | null]),
  ].filter(([k]) => v.scenarios[0].metrics[k]);
  const base = v.scenarios[0];
  return (
    <div className="card">
      <div className="card-head">
        <strong>ผลเปรียบเทียบกับ Baseline (ค่าประมาณ)</strong>
        <span className="muted small">
          {v.replications} รอบ × {formatNumber(v.simulated_cases_per_replication)} เคส · seed {v.seed}
        </span>
      </div>
      <div className="stats">
        <div className="stat">
          <div className="stat-value">{formatHours(bv.actual_median_cycle_hours)}</div>
          <div className="stat-label">Cycle time จริง (มัธยฐาน)</div>
        </div>
        <div className="stat">
          <div className="stat-value">{formatHours(bv.simulated_median_cycle_hours)}</div>
          <div className="stat-label">Baseline ที่จำลองได้</div>
        </div>
        <div className="stat">
          <div className="stat-value">{formatNumber(bv.error_pct)}%</div>
          <div className="stat-label">
            คลาดเคลื่อน{" "}
            <span className={`badge ${bv.within_tolerance ? "badge-completed" : "badge-warning"}`}>
              {bv.within_tolerance ? `✓ ≤ ${bv.tolerance_pct}%` : `! เกิน ${bv.tolerance_pct}%`}
            </span>
          </div>
        </div>
      </div>
      <div className="table-scroll">
        <table className="table">
          <thead>
            <tr>
              <th>ตัวชี้วัด</th>
              {v.scenarios.map((s) => (
                <th key={s.name}>
                  {s.name === "baseline" ? "Baseline (ปัจจุบัน)" : s.name}
                  {s.changes.length > 0 && <div className="muted small">{s.changes.join(" · ")}</div>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([key, label, unit]) => (
              <tr key={key}>
                <td>{label}</td>
                {v.scenarios.map((s) => (
                  <td key={s.name}>
                    <CiText c={s.metrics[key]} unit={unit} />
                    {s.vs_baseline?.[key] && (
                      <div className="small">
                        <DiffText d={s.vs_baseline[key]} unit={unit} />
                      </div>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {base.resource_pools.length > 0 && (
        <>
          <h4>ทรัพยากร: จำนวน และ % เวลาที่ไม่ว่าง (utilization)</h4>
          <table className="table small">
            <thead>
              <tr>
                <th>ขั้นตอน [กลุ่ม]</th>
                {v.scenarios.map((s) => (
                  <th key={s.name} className="num">
                    {s.name === "baseline" ? "Baseline" : s.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {base.resource_pools.map((p, i) => (
                <tr key={`${p.activity}-${p.partition}`}>
                  <td>
                    {p.activity}
                    {p.partition !== "*" && ` [${p.partition}]`}
                  </td>
                  {v.scenarios.map((s) => {
                    const q = s.resource_pools[i];
                    return (
                      <td key={s.name} className="num">
                        {q.capacity} คน · {formatNumber((q.utilization.mean ?? 0) * 100)}%
                        {q.mean_queue_hours.mean ? ` · คิว ${formatHours(q.mean_queue_hours.mean)}` : ""}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {result.evidence_case_ids.length > 0 && (
        <p className="small">
          เคสจริงที่การเปลี่ยนแปลงนี้เกี่ยวข้อง: <CaseList ids={result.evidence_case_ids} />
        </p>
      )}
      <Notes result={result} />
    </div>
  );
}

function SensitivityView({ result }: { result: AnalysisResult<SimSensitivity> }) {
  const rows = result.value.parameters;
  const max = Math.max(...rows.map((r) => r.swing ?? 0), 0) || 1;
  return (
    <table className="table small">
      <tbody>
        {rows.map((r) => (
          <tr key={r.parameter}>
            <td>{r.parameter}</td>
            <td style={{ width: "50%" }}>
              <div className="bar">
                <div className="bar-fill" style={{ width: `${((r.swing ?? 0) / max) * 100}%` }} />
                <span>
                  แกว่ง {formatHours(r.swing)} ({formatNumber(r.swing_pct_of_baseline)}%)
                </span>
              </div>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
