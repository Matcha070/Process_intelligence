import type {
  AgentAnswer,
  AnalysisResult,
  Anomalies,
  Bottlenecks,
  CaseDetail,
  Conformance,
  Dfg,
  FieldMapping,
  ImportJob,
  Kpi,
  LlmSettings,
  Organization,
  Process,
  SavedSimulation,
  ScenarioIn,
  SimComparison,
  SimModel,
  SimSensitivity,
  Template,
  Variants,
} from "./types";

const BASE = "/api";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly detail: unknown,
  ) {
    super(message);
  }
}

// Dev auth: the org id travels in a header (UPI_AUTH_MODE=dev on the server).
let orgId: string | null = null;
export function setOrg(id: string | null): void {
  orgId = id;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (orgId) headers.set("X-Organization-Id", orgId);
  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  const body = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
  if (!res.ok) {
    const detail = body?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : typeof detail?.message === "string"
          ? detail.message
          : `HTTP ${res.status}`;
    throw new ApiError(message, res.status, detail);
  }
  return body as T;
}

const json = (data: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});

export const api = {
  organizations: () => request<Organization[]>("/dev/organizations"),
  createOrganization: (name: string) =>
    request<Organization>("/dev/organizations", json({ name })),
  templates: () => request<Template[]>("/domain-templates"),
  processes: () => request<Process[]>("/processes"),
  process: (id: string) => request<Process>(`/processes/${id}`),
  createProcess: (templateId: string, name?: string) =>
    request<Process>("/processes", json({ template_id: templateId, name: name || undefined })),
  imports: (pid: string) => request<ImportJob[]>(`/processes/${pid}/imports`),
  upload: (
    pid: string,
    file: File,
    mapping: FieldMapping,
    activityMapping: Record<string, string>,
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("field_mapping", JSON.stringify(mapping));
    if (Object.keys(activityMapping).length) {
      form.append("activity_mapping", JSON.stringify(activityMapping));
    }
    return request<ImportJob>(`/processes/${pid}/imports`, { method: "POST", body: form });
  },
  map: (pid: string) => request<AnalysisResult<Dfg>>(`/processes/${pid}/map`),
  variants: (pid: string, topN = 20) =>
    request<AnalysisResult<Variants>>(`/processes/${pid}/variants?top_n=${topN}`),
  kpis: (pid: string, groupBy?: string) =>
    request<AnalysisResult<Kpi>[]>(
      `/processes/${pid}/kpis?trend=week${groupBy ? `&group_by=${encodeURIComponent(groupBy)}` : ""}`,
    ),
  bottlenecks: (pid: string, segmentBy?: string) =>
    request<AnalysisResult<Bottlenecks>>(
      `/processes/${pid}/bottlenecks?top_n=8${segmentBy ? `&segment_by=${encodeURIComponent(segmentBy)}` : ""}`,
    ),
  anomalies: (pid: string, k = 1.5) =>
    request<AnalysisResult<Anomalies>>(`/processes/${pid}/anomalies?k=${k}`),
  conformance: (pid: string) => request<AnalysisResult<Conformance>>(`/processes/${pid}/conformance`),
  llmSettings: () => request<LlmSettings>("/settings/llm"),
  saveLlmSettings: (apiKey: string, model?: string) =>
    request<LlmSettings>("/settings/llm", {
      ...json({ api_key: apiKey, model: model || undefined }),
      method: "PUT",
    }),
  deleteLlmSettings: () => request<LlmSettings>("/settings/llm", { method: "DELETE" }),
  testLlm: () =>
    request<{ ok: boolean; model: string; message: string }>("/settings/llm/test", {
      method: "POST",
    }),
  ask: (pid: string, question: string) =>
    request<AgentAnswer>(`/processes/${pid}/agent/ask`, json({ question })),
  simModel: (pid: string) => request<SimModel>(`/processes/${pid}/simulation/model`),
  simulations: (pid: string) => request<SavedSimulation[]>(`/processes/${pid}/simulations`),
  runSimulation: (pid: string, scenario: ScenarioIn) =>
    request<SavedSimulation>(`/processes/${pid}/simulations`, json(scenario)),
  compareScenarios: (pid: string, scenarios: ScenarioIn[]) =>
    request<AnalysisResult<SimComparison>>(
      `/processes/${pid}/simulations/compare`,
      json({ scenarios }),
    ),
  sensitivity: (pid: string, deltaPct = 20) =>
    request<AnalysisResult<SimSensitivity>>(
      `/processes/${pid}/simulations/sensitivity?delta_pct=${deltaPct}`,
    ),
  caseDetail: (pid: string, caseId: string) =>
    request<CaseDetail>(`/processes/${pid}/cases/${encodeURIComponent(caseId)}`),
};
