import { useEffect, useState } from "react";
import { api } from "../api";
import { formatHours, formatNumber, formatPercent } from "../lib/format";
import type { AnalysisResult, Anomalies, Bottlenecks, Conformance } from "../types";
import { CaseLink, CaseList, SeverityBadge } from "./common";

type NotesFn = (p: { result: AnalysisResult<unknown> }) => React.ReactNode;

interface Props {
  processId: string;
  attributes: string[];
  onError: (e: unknown) => void;
  Notes: NotesFn;
}

export function BottleneckReport({ processId, attributes, onError, Notes }: Props) {
  const [segmentBy, setSegmentBy] = useState("");
  const [r, setR] = useState<AnalysisResult<Bottlenecks> | null>(null);
  useEffect(() => {
    api.bottlenecks(processId, segmentBy || undefined).then(setR).catch(onError);
  }, [processId, segmentBy, onError]);
  if (!r) return <p className="muted">กำลังวิเคราะห์คอขวด…</p>;
  const b = r.value;
  return (
    <div className="stack wide">
      <div className="card">
        <div className="card-head">
          <strong>ช่วงที่เคสรอนานที่สุด (median)</strong>
          <label className="small">
            แยกตาม{" "}
            <select value={segmentBy} onChange={(e) => setSegmentBy(e.target.value)}>
              <option value="">— ไม่แยก —</option>
              {attributes.map((a) => (
                <option key={a}>{a}</option>
              ))}
            </select>
          </label>
        </div>
        <p className="muted small">
          ถือว่าเป็นคอขวดเมื่อเวลารอ median เกิน {formatHours(b.threshold_hours)} (2 เท่าของเวลารอ median
          ทั้งกระบวนการ {formatHours(b.overall_median_wait_hours)})
        </p>
        <table className="table">
          <thead>
            <tr>
              <th>#</th>
              <th>ช่วง</th>
              <th className="num">เคส</th>
              <th className="num">รอ (median)</th>
              <th className="num">รอ (p90)</th>
              <th className="num">เวลารอรวม</th>
              <th>เคสที่รอนานสุด</th>
            </tr>
          </thead>
          <tbody>
            {b.transitions.map((t) => (
              <tr key={`${t.source}>${t.target}`}>
                <td>{t.rank}</td>
                <td>
                  {t.source} → {t.target}{" "}
                  {t.is_bottleneck && <span className="badge badge-warning">! คอขวด</span>}
                  {t.segments && (
                    <div className="muted small">
                      {t.segments.map((s) => `${s.segment}: ${formatHours(s.median_wait_hours)}`).join(" · ")}
                    </div>
                  )}
                </td>
                <td className="num">{formatNumber(t.case_count)}</td>
                <td className="num">{formatHours(t.median_wait_hours)}</td>
                <td className="num">{formatHours(t.p90_wait_hours)}</td>
                <td className="num">{formatHours(t.total_wait_hours)}</td>
                <td>
                  <CaseList ids={t.evidence_case_ids} max={3} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <strong>กลุ่มที่รอนานผิดสังเกต (segment hotspots)</strong>
        <p className="muted small">
          ช่วงที่โดยรวมอาจไม่ช้า แต่กลุ่มหนึ่งรอนานกว่ากลุ่มอื่นอย่างน้อย 2 เท่า — เป็นปัจจัยที่เกี่ยวข้อง
          ไม่ใช่สาเหตุที่ยืนยันแล้ว
        </p>
        {b.segment_hotspots.length === 0 ? (
          <p className="muted">ไม่พบ</p>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>ช่วง</th>
                <th>กลุ่ม</th>
                <th className="num">เคส</th>
                <th className="num">รอ (median)</th>
                <th className="num">กลุ่มอื่น</th>
                <th className="num">เท่า</th>
                <th>เคสตัวอย่าง</th>
              </tr>
            </thead>
            <tbody>
              {b.segment_hotspots.map((h) => (
                <tr key={`${h.source}>${h.target}:${h.attribute}=${h.segment}`}>
                  <td>
                    {h.source} → {h.target}
                  </td>
                  <td>
                    {h.attribute} = <strong>{h.segment}</strong>
                  </td>
                  <td className="num">{formatNumber(h.case_count)}</td>
                  <td className="num">{formatHours(h.median_wait_hours)}</td>
                  <td className="num">{formatHours(h.others_median_wait_hours)}</td>
                  <td className="num">{h.ratio == null ? "–" : `${formatNumber(h.ratio)}×`}</td>
                  <td>
                    <CaseList ids={h.evidence_case_ids} max={3} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card">
        <strong>เวลารอก่อนเริ่มแต่ละขั้นตอน</strong>
        <table className="table small">
          <tbody>
            {b.waiting_before_activity.map((a) => (
              <tr key={a.activity}>
                <td>{a.activity}</td>
                <td className="num">{formatHours(a.median_wait_hours)} (median)</td>
                <td className="num">{formatNumber(a.case_count)} เคส</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Notes result={r} />
    </div>
  );
}

const ANOMALY_TYPE: Record<string, string> = {
  long_cycle_time: "ใช้เวลานานผิดปกติ",
  repeated_activity: "ทำขั้นตอนซ้ำผิดปกติ",
};

export function AnomalyReport({ processId, onError, Notes }: Props) {
  const [r, setR] = useState<AnalysisResult<Anomalies> | null>(null);
  useEffect(() => {
    api.anomalies(processId).then(setR).catch(onError);
  }, [processId, onError]);
  if (!r) return <p className="muted">กำลังตรวจหาความผิดปกติ…</p>;
  const a = r.value;
  const iqr = a.statistics.cycle_time_iqr;
  return (
    <div className="stack wide">
      <div className="stats">
        <Stat label="เคสผิดปกติ" value={`${formatNumber(a.affected_cases)} / ${formatNumber(r.n_cases)}`} />
        {Object.entries(a.by_type).map(([t, n]) => (
          <Stat key={t} label={ANOMALY_TYPE[t] ?? t} value={formatNumber(n)} />
        ))}
        {iqr && <Stat label="Cycle time median" value={formatHours(iqr.median_hours)} />}
        {iqr && <Stat label="ขอบบน (Q3 + 1.5×IQR)" value={formatHours(iqr.upper_fence_hours)} />}
      </div>
      <table className="table">
        <thead>
          <tr>
            <th>เคส</th>
            <th>ประเภท</th>
            <th>ระดับ</th>
            <th>เหตุผล</th>
          </tr>
        </thead>
        <tbody>
          {a.anomalies.map((x, i) => (
            <tr key={`${x.case_id}-${x.type}-${x.activity ?? ""}-${i}`}>
              <td>
                <CaseLink id={x.case_id} />
              </td>
              <td>{ANOMALY_TYPE[x.type] ?? x.type}</td>
              <td>
                <SeverityBadge severity={x.severity} />
              </td>
              <td className="small">{x.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <Notes result={r} />
    </div>
  );
}

const DEVIATION: Record<string, string> = {
  unexpected_activity: "มีขั้นตอนนอก happy path",
  repeated_step: "ทำขั้นตอนซ้ำ",
  skipped_step: "ข้ามขั้นตอน",
  wrong_order: "ลำดับผิด",
};

export function ConformanceReport({ processId, onError, Notes }: Props) {
  const [r, setR] = useState<AnalysisResult<Conformance> | null>(null);
  useEffect(() => {
    api.conformance(processId).then(setR).catch(onError);
  }, [processId, onError]);
  if (!r) return <p className="muted">กำลังตรวจกฎ…</p>;
  const c = r.value;
  const m = c.reference_model;
  return (
    <div className="stack wide">
      <div className="card">
        <strong>กฎทางธุรกิจ</strong>
        <p className="muted small">
          {formatNumber(c.cases_violating_rules)} จาก {formatNumber(r.n_cases)} เคสละเมิดอย่างน้อย 1 กฎ
        </p>
        <table className="table">
          <thead>
            <tr>
              <th>กฎ</th>
              <th>ระดับ</th>
              <th className="num">เคสที่ละเมิด</th>
              <th>เคสที่ได้รับผลกระทบ</th>
            </tr>
          </thead>
          <tbody>
            {c.rules.map((rule) => (
              <tr key={rule.rule_id}>
                <td>
                  {rule.name}
                  <div className="muted small">
                    {rule.rule_id} · {rule.type}
                    {!rule.checked && " · ⚠ ตรวจไม่ได้ (ไม่มีข้อมูลผู้ทำงาน)"}
                  </div>
                  {rule.examples[0] && <div className="small">{rule.examples[0].reason}</div>}
                </td>
                <td>
                  <SeverityBadge severity={rule.severity} />
                </td>
                <td className="num">
                  {formatNumber(rule.violations)}{" "}
                  <span className="muted small">({formatPercent(rule.violation_rate)})</span>
                </td>
                <td>
                  <CaseList ids={rule.case_ids} max={8} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {m && (
        <div className="card">
          <strong>เทียบกับ happy path</strong>
          <div className="variant-seq" style={{ margin: "8px 0" }}>
            {m.happy_path.map((a) => (
              <span key={a} className="chip">
                {a}
              </span>
            ))}
          </div>
          <div className="stats">
            <Stat label="เคสที่ตรง happy path" value={formatPercent(m.conformance_rate)} />
            {Object.entries(m.deviations_by_type).map(([t, n]) => (
              <Stat key={t} label={DEVIATION[t] ?? t} value={`${formatNumber(n)} เคส`} />
            ))}
          </div>
          <table className="table small">
            <thead>
              <tr>
                <th>ความเบี่ยงเบน</th>
                <th>ขั้นตอน</th>
                <th className="num">เคส</th>
              </tr>
            </thead>
            <tbody>
              {m.top_deviations.map((d) => (
                <tr key={`${d.type}:${d.activity}`}>
                  <td>{DEVIATION[d.type] ?? d.type}</td>
                  <td>{d.activity}</td>
                  <td className="num">{formatNumber(d.cases)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small">
            เคสตัวอย่าง: <CaseList ids={m.examples_case_ids} />
          </p>
        </div>
      )}
      <Notes result={r} />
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
