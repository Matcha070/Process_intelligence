import { useState } from "react";
import { api, ApiError } from "../api";
import { readCsvHeader } from "../lib/csvHeader";
import type { FieldMapping, ImportJob, Process } from "../types";

const FIELDS: { key: keyof FieldMapping; label: string; required: boolean }[] = [
  { key: "case_id", label: "Case ID (รหัสเคส)", required: true },
  { key: "activity", label: "Activity (ชื่อกิจกรรม)", required: true },
  { key: "timestamp", label: "Timestamp (เวลาเริ่ม)", required: true },
  { key: "event_end_time", label: "End time (เวลาจบ)", required: false },
  { key: "resource_id", label: "Resource (ผู้ทำ)", required: false },
  { key: "source_record_id", label: "Record ID (รหัสแถวต้นทาง)", required: false },
];

function guessMapping(columns: string[], suggested: FieldMapping | null): FieldMapping {
  const has = (c: string | null | undefined) => (c && columns.includes(c) ? c : "");
  const find = (...names: string[]) =>
    columns.find((c) => names.includes(c.toLowerCase())) ?? "";
  return {
    case_id: has(suggested?.case_id) || find("case_id", "case", "caseid"),
    activity: has(suggested?.activity) || find("activity", "event", "event_name", "step"),
    timestamp: has(suggested?.timestamp) || find("timestamp", "time", "start", "event_start"),
    event_end_time: has(suggested?.event_end_time) || find("end", "end_time", "event_end"),
    resource_id: has(suggested?.resource_id) || find("resource", "user", "handled_by"),
    source_record_id: find("source_event_id", "event_id", "record_id"),
  };
}

interface Props {
  process: Process;
  onImported: (job: ImportJob) => void;
}

export function UploadPanel({ process, onImported }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [columns, setColumns] = useState<string[]>([]);
  const [mapping, setMapping] = useState<FieldMapping | null>(null);
  const [overrides, setOverrides] = useState<{ raw: string; target: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function pick(f: File | null) {
    setFile(f);
    setError(null);
    if (!f) return;
    const cols = await readCsvHeader(f);
    setColumns(cols);
    setMapping(guessMapping(cols, process.field_mapping));
  }

  const missing = mapping ? FIELDS.filter((f) => f.required && !mapping[f.key]) : FIELDS;

  async function submit() {
    if (!file || !mapping) return;
    setBusy(true);
    setError(null);
    const clean: FieldMapping = {
      case_id: mapping.case_id,
      activity: mapping.activity,
      timestamp: mapping.timestamp,
      event_end_time: mapping.event_end_time || null,
      resource_id: mapping.resource_id || null,
      source_record_id: mapping.source_record_id || null,
    };
    const act = Object.fromEntries(
      overrides.filter((o) => o.raw.trim() && o.target).map((o) => [o.raw.trim(), o.target]),
    );
    try {
      onImported(await api.upload(process.id, file, clean, act));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
      if (e instanceof ApiError && e.status === 422) {
        // A failed import is still recorded; refresh the list.
        api.imports(process.id).then((jobs) => jobs[0] && onImported(jobs[0]));
      }
    } finally {
      setBusy(false);
    }
  }

  const activityNames = process.activities
    .map((a) => a.name)
    .filter((n) => !n.startsWith("UNMAPPED:"));

  return (
    <div className="card">
      <div className="card-head">
        <strong>อัปโหลด Event Log (CSV)</strong>
      </div>
      <input type="file" accept=".csv,text/csv" onChange={(e) => pick(e.target.files?.[0] ?? null)} />
      {mapping && (
        <>
          <h4>จับคู่คอลัมน์ (Field Mapping)</h4>
          <div className="grid2">
            {FIELDS.map((f) => (
              <label key={f.key} className="field">
                <span>
                  {f.label}
                  {f.required && <span className="req"> *</span>}
                </span>
                <select
                  value={mapping[f.key] ?? ""}
                  onChange={(e) => setMapping({ ...mapping, [f.key]: e.target.value })}
                >
                  <option value="">{f.required ? "— เลือกคอลัมน์ —" : "— ไม่มี —"}</option>
                  {columns.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </div>
          <h4>Map ชื่อกิจกรรมเพิ่มเติม (ไม่บังคับ)</h4>
          <p className="muted small">
            ชื่อที่อยู่ใน config แล้วจะถูก map อัตโนมัติ ชื่อที่ไม่รู้จักจะเข้าเป็น UNMAPPED:ชื่อเดิม
          </p>
          {overrides.map((o, i) => (
            <div key={i} className="row">
              <input
                placeholder="ชื่อดิบในไฟล์ เช่น pick_done"
                value={o.raw}
                onChange={(e) =>
                  setOverrides(overrides.map((x, j) => (j === i ? { ...x, raw: e.target.value } : x)))
                }
              />
              <span>→</span>
              <select
                value={o.target}
                onChange={(e) =>
                  setOverrides(
                    overrides.map((x, j) => (j === i ? { ...x, target: e.target.value } : x)),
                  )
                }
              >
                <option value="">— กิจกรรมมาตรฐาน —</option>
                {activityNames.map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
              <button className="link" onClick={() => setOverrides(overrides.filter((_, j) => j !== i))}>
                ลบ
              </button>
            </div>
          ))}
          <button className="link" onClick={() => setOverrides([...overrides, { raw: "", target: "" }])}>
            + เพิ่มการ map
          </button>
          <div className="actions">
            <button className="primary" disabled={busy || missing.length > 0} onClick={submit}>
              {busy ? "กำลังนำเข้า…" : "นำเข้าข้อมูล"}
            </button>
            {missing.length > 0 && (
              <span className="muted small">ต้องเลือก: {missing.map((m) => m.label).join(", ")}</span>
            )}
          </div>
        </>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
