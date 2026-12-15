import { useEffect, useState } from "react";
import { api } from "../api";
import { formatDateTime } from "../lib/format";
import type { CaseDetail } from "../types";

/** Side panel with one case's timeline: the evidence behind any result. */
export function CaseDrawer({
  processId,
  caseId,
  onClose,
}: {
  processId: string;
  caseId: string;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<CaseDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    setDetail(null);
    setError(null);
    api.caseDetail(processId, caseId).then(setDetail).catch((e) => setError(String(e.message ?? e)));
  }, [processId, caseId]);

  return (
    <aside className="drawer" role="dialog" aria-label={`เคส ${caseId}`}>
      <div className="card-head">
        <strong>เคส {caseId}</strong>
        <button onClick={onClose}>ปิด</button>
      </div>
      {error && <p className="error">{error}</p>}
      {!detail && !error && <p className="muted">กำลังโหลด…</p>}
      {detail && (
        <>
          <div className="attrs">
            {Object.entries(detail.attributes).map(([k, v]) => (
              <span key={k} className="chip">
                {k}: {String(v)}
              </span>
            ))}
          </div>
          <ol className="timeline">
            {detail.events.map((e, i) => (
              <li key={i}>
                <strong>{e.activity}</strong>
                <div className="muted small">
                  {formatDateTime(e.timestamp)}
                  {e.event_end_time && e.event_end_time !== e.timestamp && ` – ${formatDateTime(e.event_end_time)}`}
                  {e.resource && ` · ${e.resource}`}
                </div>
              </li>
            ))}
          </ol>
        </>
      )}
    </aside>
  );
}
