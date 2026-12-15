import { formatHours, formatNumber, formatPercent } from "../lib/format";
import type { AnalysisResult, Variants } from "../types";

export function VariantsTable({ result }: { result: AnalysisResult<Variants> }) {
  const { variants, total_variants, cases_covered_by_shown } = result.value;
  return (
    <div>
      <p className="muted">
        พบ {formatNumber(total_variants)} variant จาก {formatNumber(result.n_cases)} เคส · แสดง{" "}
        {variants.length} อันดับแรก ครอบคลุม{" "}
        {formatPercent(result.n_cases ? cases_covered_by_shown / result.n_cases : 0)} ของเคส
      </p>
      <table className="table">
        <thead>
          <tr>
            <th>#</th>
            <th>ลำดับกิจกรรม</th>
            <th className="num">เคส</th>
            <th className="num">สัดส่วน</th>
            <th className="num">เวลารวม (median)</th>
            <th className="num">เวลารวม (เฉลี่ย)</th>
            <th>เคสตัวอย่าง</th>
          </tr>
        </thead>
        <tbody>
          {variants.map((v) => (
            <tr key={v.rank}>
              <td>{v.rank}</td>
              <td>
                <div className="variant-seq">
                  {v.activities.map((a, i) => (
                    <span key={i} className={a.startsWith("UNMAPPED:") ? "chip chip-warn" : "chip"}>
                      {a}
                    </span>
                  ))}
                </div>
              </td>
              <td className="num">{formatNumber(v.n_cases)}</td>
              <td className="num">
                <div className="bar">
                  <div className="bar-fill" style={{ width: `${v.case_share * 100}%` }} />
                  <span>{formatPercent(v.case_share)}</span>
                </div>
              </td>
              <td className="num">{formatHours(v.median_duration_hours)}</td>
              <td className="num">{formatHours(v.mean_duration_hours)}</td>
              <td className="muted small">{v.example_case_ids.join(", ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
