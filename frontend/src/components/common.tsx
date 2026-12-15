import { createContext, useContext } from "react";
import type { KpiStatus, Severity } from "../types";

/** Opens the case timeline drawer; provided by App. */
export const CaseContext = createContext<(caseId: string) => void>(() => {});

export function CaseLink({ id }: { id: string }) {
  const open = useContext(CaseContext);
  return (
    <button className="case-link" onClick={() => open(id)} title="ดูไทม์ไลน์ของเคส">
      {id}
    </button>
  );
}

export function CaseList({ ids, max = 10 }: { ids: string[]; max?: number }) {
  if (!ids.length) return <span className="muted">–</span>;
  return (
    <span className="case-list">
      {ids.slice(0, max).map((id) => (
        <CaseLink key={id} id={id} />
      ))}
      {ids.length > max && <span className="muted small"> +{ids.length - max}</span>}
    </span>
  );
}

const STATUS: Record<NonNullable<KpiStatus>, { icon: string; label: string; cls: string }> = {
  on_target: { icon: "✓", label: "ตามเป้า", cls: "badge-completed" },
  warning: { icon: "!", label: "ใกล้เกินเป้า", cls: "badge-warning" },
  off_target: { icon: "✕", label: "ไม่ถึงเป้า", cls: "badge-error" },
};

/** Status always travels with an icon and a label, never color alone. */
export function StatusBadge({ status }: { status: KpiStatus }) {
  if (!status) return <span className="badge">ไม่มีเป้า</span>;
  const s = STATUS[status];
  return (
    <span className={`badge ${s.cls}`}>
      {s.icon} {s.label}
    </span>
  );
}

const SEVERITY: Record<Severity, { label: string; cls: string }> = {
  high: { label: "สูง", cls: "badge-error" },
  medium: { label: "กลาง", cls: "badge-warning" },
  low: { label: "ต่ำ", cls: "badge-info" },
};

export function SeverityBadge({ severity }: { severity: Severity }) {
  const s = SEVERITY[severity];
  return <span className={`badge ${s.cls}`}>{s.label}</span>;
}
