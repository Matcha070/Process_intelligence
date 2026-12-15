import { useEffect, useState } from "react";
import { api } from "../api";
import { formatNumber, formatValue, unitLabel } from "../lib/format";
import type { AnalysisResult, Kpi } from "../types";
import { CaseList, StatusBadge } from "./common";
import { TrendChart } from "./TrendChart";

interface Props {
  processId: string;
  attributes: string[];
  onError: (e: unknown) => void;
  Notes: (p: { result: AnalysisResult<unknown> }) => React.ReactNode;
}

export function KpiDashboard({ processId, attributes, onError, Notes }: Props) {
  const [groupBy, setGroupBy] = useState("");
  const [kpis, setKpis] = useState<AnalysisResult<Kpi>[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => {
    setKpis(null);
    api
      .kpis(processId, groupBy || undefined)
      .then((ks) => {
        setKpis(ks);
        setSelected((cur) => cur ?? ks[0]?.value.kpi_id ?? null);
      })
      .catch(onError);
  }, [processId, groupBy, onError]);

  if (!kpis) return <p className="muted">กำลังคำนวณ KPI…</p>;
  if (!kpis.length) return <p className="muted">config ของกระบวนการนี้ยังไม่มี KPI</p>;
  const current = kpis.find((k) => k.value.kpi_id === selected) ?? kpis[0];
  const k = current.value;
  const maxSeg = Math.max(...(k.segments ?? []).map((s) => s.value ?? 0), 0) || 1;

  return (
    <div className="stack wide">
      <div className="filters">
        <label>
          เปรียบเทียบตาม
          <select value={groupBy} onChange={(e) => setGroupBy(e.target.value)}>
            <option value="">— ไม่แยก —</option>
            {attributes.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
        </label>
        <span className="muted small">แนวโน้มรายสัปดาห์ตามวันที่เคสเริ่ม</span>
      </div>

      <div className="kpi-grid">
        {kpis.map(({ value: v, n_cases }) => (
          <button
            key={v.kpi_id}
            className={`kpi-card ${v.kpi_id === k.kpi_id ? "active" : ""}`}
            onClick={() => setSelected(v.kpi_id)}
          >
            <div className="kpi-name">{v.name}</div>
            <div className="kpi-value">{formatValue(v.value, v.unit)}</div>
            <div className="kpi-meta">
              <StatusBadge status={v.status} />
              {v.target != null && <span className="muted small">เป้า {formatValue(v.target, v.unit)}</span>}
            </div>
            {v.trend && <TrendChart points={v.trend} unit={unitLabel(v.unit)} target={v.target} compact height={44} />}
            <div className="muted small">{formatNumber(n_cases)} เคส</div>
          </button>
        ))}
      </div>

      <div className="card">
        <div className="card-head">
          <strong>{k.name}</strong>
          <StatusBadge status={k.status} />
        </div>
        <h4>แนวโน้มรายสัปดาห์ {k.target != null && <span className="muted small">(เส้นประ = เป้า)</span>}</h4>
        {k.trend && <TrendChart points={k.trend} unit={unitLabel(k.unit)} target={k.target} />}
        <details className="small">
          <summary>ดูเป็นตาราง</summary>
          <table className="table small">
            <thead>
              <tr>
                <th>สัปดาห์เริ่ม</th>
                <th className="num">ค่า</th>
                <th className="num">เคส</th>
              </tr>
            </thead>
            <tbody>
              {k.trend?.map((t) => (
                <tr key={t.period_start}>
                  <td>{t.period_start}</td>
                  <td className="num">{formatValue(t.value, k.unit)}</td>
                  <td className="num">{t.n_cases}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>

        {k.segments && k.segments.length > 0 && (
          <>
            <h4>แยกตาม {k.group_by}</h4>
            <table className="table">
              <thead>
                <tr>
                  <th>{k.group_by}</th>
                  <th>ค่า</th>
                  <th className="num">เคส</th>
                  <th>สถานะ</th>
                </tr>
              </thead>
              <tbody>
                {k.segments.map((s) => (
                  <tr key={s.segment}>
                    <td>{s.segment}</td>
                    <td>
                      <div className="bar">
                        <div className="bar-fill" style={{ width: `${((s.value ?? 0) / maxSeg) * 100}%` }} />
                        <span>{formatValue(s.value, k.unit)}</span>
                      </div>
                    </td>
                    <td className="num">{formatNumber(s.n_cases)}</td>
                    <td>
                      <StatusBadge status={s.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="muted small">ความต่างระหว่างกลุ่มเป็นความสัมพันธ์ ไม่ได้บอกว่าเป็นสาเหตุ</p>
          </>
        )}
        <p className="small">
          เคสที่เป็นหลักฐาน: <CaseList ids={current.evidence_case_ids} />
        </p>
      </div>
      <Notes result={current} />
    </div>
  );
}
