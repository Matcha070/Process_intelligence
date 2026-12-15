import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, setOrg } from "./api";
import { AgentChat } from "./components/AgentChat";
import { CaseDrawer } from "./components/CaseDrawer";
import { CaseContext } from "./components/common";
import { DataQualityCard } from "./components/DataQualityCard";
import { KpiDashboard } from "./components/KpiDashboard";
import { ProcessMap } from "./components/ProcessMap";
import { AnomalyReport, BottleneckReport, ConformanceReport } from "./components/Reports";
import { Simulation } from "./components/Simulation";
import { UploadPanel } from "./components/UploadPanel";
import { VariantsTable } from "./components/VariantsTable";
import { formatDateTime, formatNumber } from "./lib/format";
import type { AnalysisResult, Dfg, ImportJob, Organization, Process, Template, Variants } from "./types";

type Tab =
  | "import"
  | "map"
  | "variants"
  | "kpis"
  | "bottlenecks"
  | "anomalies"
  | "conformance"
  | "simulation"
  | "agent";

const ANALYTICS_TABS: [Tab, string][] = [
  ["kpis", "KPI Dashboard"],
  ["bottlenecks", "คอขวด"],
  ["anomalies", "ความผิดปกติ"],
  ["conformance", "การปฏิบัติตามกฎ"],
  ["simulation", "จำลองสถานการณ์"],
  ["agent", "ถาม AI"],
];
const ORG_KEY = "upi.orgId";

export default function App() {
  const [orgs, setOrgs] = useState<Organization[]>([]);
  const [orgId, setOrgId] = useState<string | null>(localStorage.getItem(ORG_KEY));
  const [templates, setTemplates] = useState<Template[]>([]);
  const [processes, setProcesses] = useState<Process[]>([]);
  const [processId, setProcessId] = useState<string | null>(null);
  const [process, setProcess] = useState<Process | null>(null);
  const [jobs, setJobs] = useState<ImportJob[]>([]);
  const [tab, setTab] = useState<Tab>("import");
  const [dfg, setDfg] = useState<AnalysisResult<Dfg> | null>(null);
  const [variants, setVariants] = useState<AnalysisResult<Variants> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openCase, setOpenCase] = useState<string | null>(null);

  const fail = useCallback(
    (e: unknown) => setError(e instanceof ApiError ? e.message : String(e)),
    [],
  );

  useEffect(() => {
    api.organizations().then(setOrgs).catch(fail);
    api.templates().then(setTemplates).catch(fail);
  }, []);

  useEffect(() => {
    setOrg(orgId);
    if (orgId) localStorage.setItem(ORG_KEY, orgId);
    setProcessId(null);
    if (!orgId) return;
    api
      .processes()
      .then((ps) => {
        setProcesses(ps);
        if (ps.length) setProcessId(ps[0].id);
      })
      .catch(fail);
  }, [orgId]);

  const loadProcess = useCallback(async (pid: string) => {
    setError(null);
    const [p, js] = await Promise.all([api.process(pid), api.imports(pid)]);
    setProcess(p);
    setJobs(js);
    if (p.event_count) {
      const [m, v] = await Promise.all([api.map(pid), api.variants(pid, 25)]);
      setDfg(m);
      setVariants(v);
    } else {
      setDfg(null);
      setVariants(null);
    }
  }, []);

  useEffect(() => {
    setProcess(null);
    setDfg(null);
    setVariants(null);
    setOpenCase(null);
    if (processId) loadProcess(processId).catch(fail);
  }, [processId, loadProcess, fail]);

  const labels = useMemo(
    () => Object.fromEntries((process?.activities ?? []).map((a) => [a.name, a.label])),
    [process],
  );

  const analyticsProps = {
    processId: process?.id ?? "",
    attributes: process?.case_attributes ?? [],
    onError: fail,
    Notes,
  };

  async function newOrg() {
    const name = prompt("ชื่อองค์กร (สำหรับทดลองในเครื่อง)", "Demo Org");
    if (!name) return;
    const org = await api.createOrganization(name).catch(fail);
    if (org) {
      setOrgs([...orgs, org]);
      setOrgId(org.id);
    }
  }

  async function newProcess(templateId: string) {
    if (!templateId) return;
    const t = templates.find((x) => x.id === templateId);
    const name = prompt("ชื่อกระบวนการ", t?.process_name ?? "");
    if (name === null) return;
    const p = await api.createProcess(templateId, name).catch(fail);
    if (p) {
      setProcesses([...processes, p]);
      setProcessId(p.id);
      setTab("import");
    }
  }

  async function imported(job: ImportJob) {
    if (processId) await loadProcess(processId).catch(fail);
    if (job.status === "completed") setTab("map");
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">Universal Process Intelligence</div>
        <label>
          องค์กร
          <select value={orgId ?? ""} onChange={(e) => setOrgId(e.target.value || null)}>
            <option value="">— เลือก —</option>
            {orgs.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
        </label>
        <button className="link" onClick={newOrg}>
          + องค์กร
        </button>
        {orgId && (
          <>
            <label>
              กระบวนการ
              <select value={processId ?? ""} onChange={(e) => setProcessId(e.target.value || null)}>
                <option value="">— เลือก —</option>
                {processes.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
            <select value="" onChange={(e) => newProcess(e.target.value)}>
              <option value="">+ กระบวนการใหม่จาก template…</option>
              {templates.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.process_name} ({t.domain})
                </option>
              ))}
            </select>
          </>
        )}
      </header>

      {error && <div className="banner-error">{error}</div>}
      {!orgId && <p className="empty">เลือกหรือสร้างองค์กรเพื่อเริ่มต้น (โหมดพัฒนา)</p>}
      {orgId && !process && processes.length === 0 && (
        <p className="empty">ยังไม่มีกระบวนการ — สร้างจาก template ที่แถบด้านบน</p>
      )}

      {process && (
        <main>
          <div className="process-head">
            <h2>{process.name}</h2>
            <span className="muted">
              {process.description} · {formatNumber(process.case_count)} เคส ·{" "}
              {formatNumber(process.event_count)} events
            </span>
          </div>
          <nav className="tabs">
            <button className={tab === "import" ? "active" : ""} onClick={() => setTab("import")}>
              นำเข้าข้อมูล
            </button>
            <button
              className={tab === "map" ? "active" : ""}
              disabled={!dfg}
              onClick={() => setTab("map")}
            >
              Process Map
            </button>
            <button
              className={tab === "variants" ? "active" : ""}
              disabled={!variants}
              onClick={() => setTab("variants")}
            >
              Variants
            </button>
            {ANALYTICS_TABS.map(([id, label]) => (
              <button
                key={id}
                className={tab === id ? "active" : ""}
                disabled={!dfg}
                onClick={() => setTab(id)}
              >
                {label}
              </button>
            ))}
          </nav>

          {tab === "import" && (
            <div className="stack">
              <UploadPanel process={process} onImported={imported} />
              {jobs[0] && <DataQualityCard job={jobs[0]} />}
              {jobs.length > 1 && (
                <div className="card">
                  <strong>ประวัติการนำเข้า</strong>
                  <table className="table small">
                    <tbody>
                      {jobs.map((j) => (
                        <tr key={j.id}>
                          <td>{formatDateTime(j.created_at)}</td>
                          <td>{j.source_filename}</td>
                          <td>
                            <span className={`badge badge-${j.status}`}>{j.status}</span>
                          </td>
                          <td className="num">{formatNumber(j.rows_imported)} แถว</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
          {tab === "map" && dfg && (
            <>
              <ProcessMap result={dfg} labels={labels} />
              <Notes result={dfg} />
            </>
          )}
          {tab === "variants" && variants && (
            <>
              <VariantsTable result={variants} />
              <Notes result={variants} />
            </>
          )}
          <CaseContext.Provider value={setOpenCase}>
            {dfg && tab === "kpis" && <KpiDashboard {...analyticsProps} />}
            {dfg && tab === "bottlenecks" && <BottleneckReport {...analyticsProps} />}
            {dfg && tab === "anomalies" && <AnomalyReport {...analyticsProps} />}
            {dfg && tab === "conformance" && <ConformanceReport {...analyticsProps} />}
            {dfg && tab === "simulation" && (
              <Simulation processId={process.id} onError={fail} Notes={Notes} />
            )}
            {dfg && tab === "agent" && <AgentChat processId={process.id} />}
          </CaseContext.Provider>
          {openCase && (
            <CaseDrawer processId={process.id} caseId={openCase} onClose={() => setOpenCase(null)} />
          )}
        </main>
      )}
    </div>
  );
}

/** Method, assumptions and warnings travel with every result (rules R2, R6). */
function Notes({ result }: { result: AnalysisResult<unknown> }) {
  return (
    <details className="notes">
      <summary>วิธีคำนวณและสมมติฐาน</summary>
      <p>
        <strong>วิธี:</strong> {result.method}
      </p>
      {result.period && (
        <p>
          <strong>ช่วงข้อมูล:</strong> {formatDateTime(result.period[0])} –{" "}
          {formatDateTime(result.period[1])}
        </p>
      )}
      <ul>
        {result.assumptions.map((a) => (
          <li key={a}>{a}</li>
        ))}
        {result.warnings.map((w) => (
          <li key={w} className="warn">
            ⚠ {w}
          </li>
        ))}
      </ul>
      {result.evidence_case_ids.length > 0 && (
        <p className="small">เคสตัวอย่าง: {result.evidence_case_ids.join(", ")}</p>
      )}
    </details>
  );
}
