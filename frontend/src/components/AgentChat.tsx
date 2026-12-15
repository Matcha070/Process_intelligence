import { useState } from "react";
import { api, ApiError } from "../api";
import type { AgentAnswer, AgentStatus } from "../types";
import { CaseList } from "./common";
import { LlmSettingsCard } from "./LlmSettingsCard";

const EXAMPLES = [
  "ขั้นตอนไหนมีเวลารอนานที่สุด",
  "ปัจจัยอะไรเกี่ยวข้องกับการส่งช้า",
  "เคสไหนผิดกฎบ้าง",
  "On-time rate ของปี 2019",
  "ถ้าลดเวลารอก่อนแพ็กที่ WH-B ลงครึ่งหนึ่งจะเป็นยังไง",
];

const STATUS: Record<AgentStatus, { label: string; cls: string }> = {
  success: { label: "✓ ตอบจากผลคำนวณ", cls: "badge-completed" },
  abstained: { label: "! ข้อมูลไม่พอ — งดตอบ", cls: "badge-warning" },
  refused: { label: "✕ นอกขอบเขต / ไม่อนุญาต", cls: "badge-info" },
  error: { label: "✕ ผิดพลาด", cls: "badge-error" },
};

interface Turn {
  question: string;
  answer?: AgentAnswer;
  error?: string;
}

/** Ask the agent; every number in the answer comes from a tool shown in the trace. */
export function AgentChat({ processId }: { processId: string }) {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(true);

  async function send(q: string) {
    const text = q.trim();
    if (!text || busy) return;
    setBusy(true);
    setQuestion("");
    setTurns((t) => [...t, { question: text }]);
    try {
      const answer = await api.ask(processId, text);
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, answer } : x)));
    } catch (e) {
      const error = e instanceof ApiError ? e.message : String(e);
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, error } : x)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack agent">
      <LlmSettingsCard onChange={(s) => setReady(s.configured)} />
      <div className="card">
        <form
          className="agent-form"
          onSubmit={(e) => {
            e.preventDefault();
            void send(question);
          }}
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="ถามเกี่ยวกับกระบวนการนี้ เช่น ขั้นไหนรอนานที่สุด"
            maxLength={2000}
            aria-label="คำถาม"
          />
          <button type="submit" disabled={busy || !ready || !question.trim()}>
            {busy ? "กำลังวิเคราะห์…" : "ถาม"}
          </button>
        </form>
        <div className="agent-examples">
          {EXAMPLES.map((q) => (
            <button
              key={q}
              className="chip"
              disabled={busy || !ready}
              onClick={() => void send(q)}
            >
              {q}
            </button>
          ))}
        </div>
        <p className="muted small">
          AI อธิบายผล ส่วนตัวเลขทุกตัวมาจากเครื่องมือคำนวณ (ตรวจซ้ำก่อนแสดง) · อ่านข้อมูลอย่างเดียว
        </p>
      </div>
      {turns
        .slice()
        .reverse()
        .map((t, i) => (
          <div className="card" key={turns.length - i}>
            <div className="agent-q">🙋 {t.question}</div>
            {!t.answer && !t.error && <p className="muted">กำลังวิเคราะห์…</p>}
            {t.error && <p className="error">{t.error}</p>}
            {t.answer && <AnswerView a={t.answer} />}
          </div>
        ))}
    </div>
  );
}

function AnswerView({ a }: { a: AgentAnswer }) {
  const s = STATUS[a.status];
  const evidence = Array.from(new Set(a.results.flatMap((r) => r.result.evidence_case_ids)));
  return (
    <>
      <span className={`badge ${s.cls}`}>{s.label}</span>
      <div className="agent-answer">{a.answer}</div>
      {evidence.length > 0 && (
        <div className="small">
          <span className="muted">เคสหลักฐาน: </span>
          <CaseList ids={evidence} max={8} />
        </div>
      )}
      {a.tool_trace.length > 0 && (
        <details className="small">
          <summary>ตัวเลขมาจากไหน ({a.tool_trace.length} เครื่องมือ)</summary>
          <table className="table small">
            <thead>
              <tr>
                <th>เครื่องมือ</th>
                <th>พารามิเตอร์</th>
                <th>วิธี</th>
                <th className="num">เคส</th>
                <th className="num">ms</th>
              </tr>
            </thead>
            <tbody>
              {a.tool_trace.map((t, i) => (
                <tr key={i}>
                  <td>
                    <code>{t.tool}</code>
                  </td>
                  <td>
                    <code>{JSON.stringify(t.args)}</code>
                  </td>
                  <td>{t.error ? <span className="error">{t.error}</span> : t.method}</td>
                  <td className="num">{t.n_cases ?? "–"}</td>
                  <td className="num">{t.duration_ms}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {a.notes.length > 0 && <p className="muted">{a.notes.join(" · ")}</p>}
          {a.model && <p className="muted">โมเดล: {a.model}</p>}
        </details>
      )}
    </>
  );
}
