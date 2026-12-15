import { formatNumber, formatPercent } from "../lib/format";
import type { ImportJob } from "../types";

const METRIC_LABELS: Record<string, string> = {
  missing_field_rate: "ฟิลด์ขั้นต่ำหาย",
  invalid_timestamp_rate: "timestamp ผิด",
  duplicate_event_rate: "event ซ้ำ",
  mapping_coverage: "map ชื่อกิจกรรมได้",
  case_completeness: "เคสสมบูรณ์",
};

export function DataQualityCard({ job }: { job: ImportJob }) {
  const s = job.data_quality_summary;
  return (
    <div className="card">
      <div className="card-head">
        <strong>ผลนำเข้า: {job.source_filename ?? "ไฟล์"}</strong>
        <span className={`badge badge-${job.status}`}>{job.status}</span>
      </div>
      {job.error_message && <p className="error">{job.error_message}</p>}
      {s && (
        <>
          <div className="stats">
            <Stat label="แถวทั้งหมด" value={formatNumber(s.total_rows)} />
            <Stat label="นำเข้าได้" value={formatNumber(s.imported_rows)} />
            <Stat label="ถูกปฏิเสธ" value={formatNumber(s.rejected_rows)} />
            {s.already_imported_rows ? (
              <Stat label="มีอยู่แล้ว (ข้าม)" value={formatNumber(s.already_imported_rows)} />
            ) : null}
            <Stat label="เคส" value={formatNumber(s.total_cases)} />
          </div>
          <div className="stats">
            {Object.entries(s.metrics).map(([k, v]) => (
              <Stat key={k} label={METRIC_LABELS[k] ?? k} value={formatPercent(v)} />
            ))}
          </div>
          {s.issues.length > 0 && (
            <table className="table small">
              <thead>
                <tr>
                  <th>รหัส</th>
                  <th>ระดับ</th>
                  <th>ปัญหา</th>
                  <th className="num">จำนวน</th>
                  <th>ตัวอย่าง</th>
                </tr>
              </thead>
              <tbody>
                {s.issues.map((i) => (
                  <tr key={i.code}>
                    <td>{i.code}</td>
                    <td>
                      <span className={`badge badge-${i.level}`}>{i.level}</span>
                    </td>
                    <td>{i.description}</td>
                    <td className="num">{formatNumber(i.count)}</td>
                    <td className="muted">{i.examples.slice(0, 3).join("; ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {Object.keys(s.unmapped_activities).length > 0 && (
            <p className="muted small">
              กิจกรรมที่ยังไม่ได้ map:{" "}
              {Object.entries(s.unmapped_activities)
                .map(([k, v]) => `${k} (${v})`)
                .join(", ")}{" "}
              — เพิ่มการ map ได้ตอนอัปโหลดครั้งถัดไป
            </p>
          )}
          <p className="muted small">เวลาในไฟล์ที่ไม่มี timezone อ่านเป็น {s.source_timezone} แล้วเก็บเป็น UTC</p>
        </>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="stat">
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
    </div>
  );
}
