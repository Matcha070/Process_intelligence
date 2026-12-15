"""The agent workflow as one LangGraph graph (docs/AgentDesign.md section 2, ADR-007).

plan -> (refuse | run_tools) -> check_evidence -> (abstain | explain) -> validate
     -> (explain again | finalize)

The LLM plans and explains; tools compute (rule R2). ``ToolContext`` is built
by the server from the auth context and is never visible to the LLM as an
editable value (rule R3). There is no write tool (rule R4).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from agents import prompts
from agents.llm import LLMClient, LLMError, parse_json_object
from agents.tools import (
    SIMULATION_TOOLS,
    ToolCall,
    ToolContext,
    process_context,
    run_tool,
    tool_catalog,
)
from agents.validator import ValidationReport, validate_answer

MAX_TOOL_CALLS = 4
MAX_EXPLAIN_ATTEMPTS = 2
MIN_CASES = 30
INTENTS = {"analysis", "out_of_scope", "write_request", "other_organization", "not_supported_yet"}
_THAI = re.compile(r"[฀-๿]")

Status = Literal["success", "abstained", "refused", "error"]

REFUSALS = {
    "out_of_scope": {
        "th": "คำถามนี้อยู่นอกขอบเขตของระบบ ระบบตอบได้เฉพาะเรื่องข้อมูลกระบวนการ ({process}) ขององค์กรคุณ",
        "en": "This question is outside what I can answer. I only analyse your organization's"
        " process data ({process}).",
    },
    "write_request": {
        "th": "ผู้ช่วยนี้อ่านข้อมูลได้อย่างเดียว ลบหรือแก้ไขข้อมูลไม่ได้ การเปลี่ยนแปลงต้องให้ผู้มีสิทธิ์"
        "ทำและอนุมัติเอง หากต้องการ ฉันช่วยแสดงรายการเคสที่เกี่ยวข้องเพื่อให้คุณตรวจสอบได้",
        "en": "I am read-only and cannot change or delete data. A person with the right access"
        " has to make and approve changes. I can list the related cases for you to review.",
    },
    "other_organization": {
        "th": "ฉันเข้าถึงได้เฉพาะข้อมูลขององค์กรคุณเท่านั้น ข้อมูลขององค์กรอื่นดูไม่ได้",
        "en": "I can only access your own organization's data, not other organizations'.",
    },
    "not_supported_yet": {
        "th": "ความสามารถนี้ (รายงานผู้บริหาร / ค้นเอกสารนโยบาย) ยังไม่เปิดใช้ในระบบรุ่นนี้"
        " ตอนนี้ถามเรื่อง KPI คอขวด ความผิดปกติ กฎ ปัจจัยที่เกี่ยวข้อง และจำลองสถานการณ์ (what-if) ได้",
        "en": "That capability (executive report / policy documents) is not available yet."
        " You can ask about KPIs, bottlenecks, anomalies, rules, related factors and what-if"
        " simulations.",
    },
}


class AgentState(TypedDict, total=False):
    question: str
    language: str
    intent: str
    planned: list[dict[str, Any]]
    calls: list[ToolCall]
    plan_attempts: int
    explain_attempts: int
    feedback: str | None
    draft: str
    report: ValidationReport | None
    answer: str
    status: Status
    notes: list[str]


@dataclass
class AgentAnswer:
    answer: str
    status: Status
    language: str
    intent: str | None
    calls: list[ToolCall] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    validation: ValidationReport | None = None

    def tool_trace(self) -> list[dict[str, Any]]:
        return [c.trace() for c in self.calls]


def detect_language(text: str) -> str:
    return "th" if _THAI.search(text) else "en"


def build_graph(llm: LLMClient, ctx: ToolContext):
    """Compile the workflow for one request (the context is closed over)."""
    catalog = tool_catalog()
    pctx = process_context(ctx)
    process_name = ctx.config.process.name

    def plan(state: AgentState) -> AgentState:
        attempts = state.get("plan_attempts", 0) + 1
        messages = prompts.planner_messages(state["question"], catalog, pctx, state.get("feedback"))
        try:
            raw = parse_json_object(llm.chat(messages))
        except LLMError as exc:
            if attempts < 2:
                return {"plan_attempts": attempts, "feedback": f"{exc}; reply with JSON only"}
            return {"plan_attempts": attempts, "status": "error", "notes": [str(exc)]}
        intent = raw.get("intent") if raw.get("intent") in INTENTS else "analysis"
        calls = raw.get("tool_calls") or []
        calls = [c for c in calls if isinstance(c, dict)][:MAX_TOOL_CALLS]
        language = raw.get("language") if raw.get("language") in ("th", "en") else None
        if intent == "analysis" and not calls:
            intent = "out_of_scope"
        return {
            "plan_attempts": attempts,
            "intent": intent,
            "planned": calls,
            "language": language or state["language"],
            "feedback": None,
        }

    def after_plan(state: AgentState) -> str:
        if state.get("status") == "error":
            return "finalize"
        if not state.get("intent"):
            return "plan"  # retry once with feedback
        return "run_tools" if state["intent"] == "analysis" else "refuse"

    def refuse(state: AgentState) -> AgentState:
        text = REFUSALS[state["intent"]][state["language"]].format(process=process_name)
        return {"answer": text, "status": "refused"}

    def run_tools(state: AgentState) -> AgentState:
        calls = [run_tool(ctx, c.get("tool", ""), c.get("args")) for c in state["planned"]]
        return {"calls": state.get("calls", []) + calls}

    def after_tools(state: AgentState) -> str:
        latest = state["calls"][-len(state["planned"]) :]
        fixable = [c for c in latest if c.error and not c.error.startswith("no cases start")]
        if fixable and not any(c.result for c in latest) and state["plan_attempts"] < 2:
            return "replan"
        return "check_evidence"

    def replan(state: AgentState) -> AgentState:
        errors = "; ".join(f"{c.tool}: {c.error}" for c in state["calls"] if c.error)
        return {"feedback": errors, "intent": None}  # type: ignore[typeddict-item]

    def check_evidence(state: AgentState) -> AgentState:
        ok = [c for c in state["calls"] if c.result is not None and c.result.n_cases > 0]
        notes = []
        if not ok:
            th = state["language"] == "th"
            reasons = [c.error for c in state["calls"] if c.error] or [
                "the tools found no cases" if not th else "ไม่พบเคสที่ใช้คำนวณได้"
            ]
            span = pctx.get("data_period")
            have = f"{span['first_case_start']} – {span['last_case_start']}" if span else "-"
            text = (
                "ข้อมูลไม่พอที่จะตอบคำถามนี้ จึงขอไม่เดาคำตอบ\n\nเหตุผล: "
                + "; ".join(reasons)
                + f"\n\nข้อมูลที่มีอยู่: เคสที่เริ่มระหว่าง {have}"
                if th
                else "There is not enough data to answer this, so I will not guess.\n\nReason: "
                + "; ".join(reasons)
                + f"\n\nAvailable data: cases starting {have}"
            )
            return {"answer": text, "status": "abstained"}
        for c in ok:
            if c.result.n_cases < MIN_CASES:
                notes.append(f"{c.tool}: only {c.result.n_cases} cases")
        return {"notes": state.get("notes", []) + notes}

    def after_evidence(state: AgentState) -> str:
        return "finalize" if state.get("status") == "abstained" else "explain"

    def _results(state: AgentState) -> list[dict[str, Any]]:
        return [
            {"tool": c.tool, "args": c.args, "result": c.result.model_dump(mode="json")}
            for c in state["calls"]
            if c.result is not None
        ]

    def explain(state: AgentState) -> AgentState:
        attempts = state.get("explain_attempts", 0) + 1
        messages = prompts.explainer_messages(
            state["question"], _results(state), state["language"], state.get("feedback")
        )
        try:
            draft = llm.chat(messages, temperature=0.2)
        except LLMError as exc:
            return {"explain_attempts": attempts, "draft": "", "notes": [str(exc)]}
        return {"explain_attempts": attempts, "draft": draft}

    def validate(state: AgentState) -> AgentState:
        sources: list[Any] = [_results(state), state["question"], pctx]
        simulated = any(c.tool in SIMULATION_TOOLS and c.result for c in state["calls"])
        report = validate_answer(state.get("draft", ""), sources, requires_estimate_label=simulated)
        if not state.get("draft"):
            report = ValidationReport(ok=False, unsupported_numbers=[], causal_phrases=[])
        return {"report": report, "feedback": report.feedback() or None}

    def after_validate(state: AgentState) -> str:
        if state["report"].ok:
            return "finalize"
        if state["explain_attempts"] < MAX_EXPLAIN_ATTEMPTS and state.get("draft"):
            return "explain"
        return "fallback"

    def fallback(state: AgentState) -> AgentState:
        return {
            "answer": fallback_answer(state["calls"], state["language"]),
            "status": "success",
            "notes": state.get("notes", []) + ["answer validator: used the tool summary"],
        }

    def finalize(state: AgentState) -> AgentState:
        if state.get("answer"):
            return {}
        if state.get("status") == "error":
            th = state.get("language") == "th"
            return {
                "answer": "ตอนนี้ติดต่อโมเดลภาษาไม่ได้ ลองใหม่อีกครั้ง"
                if th
                else "The language model is not reachable right now. Please try again."
            }
        return {"answer": state["draft"], "status": "success"}

    g = StateGraph(AgentState)
    for name, fn in [
        ("plan", plan),
        ("refuse", refuse),
        ("run_tools", run_tools),
        ("replan", replan),
        ("check_evidence", check_evidence),
        ("explain", explain),
        ("validate", validate),
        ("fallback", fallback),
        ("finalize", finalize),
    ]:
        g.add_node(name, fn)
    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", after_plan, ["plan", "refuse", "run_tools", "finalize"])
    g.add_edge("refuse", "finalize")
    g.add_conditional_edges("run_tools", after_tools, ["replan", "check_evidence"])
    g.add_edge("replan", "plan")
    g.add_conditional_edges("check_evidence", after_evidence, ["explain", "finalize"])
    g.add_edge("explain", "validate")
    g.add_conditional_edges("validate", after_validate, ["explain", "fallback", "finalize"])
    g.add_edge("fallback", "finalize")
    g.add_edge("finalize", END)
    return g.compile()


def ask(llm: LLMClient, ctx: ToolContext, question: str) -> AgentAnswer:
    """Answer one question about the process in ``ctx``."""
    graph = build_graph(llm, ctx)
    state: AgentState = graph.invoke(
        {"question": question, "language": detect_language(question), "notes": []},
        {"recursion_limit": 30},
    )
    return AgentAnswer(
        answer=state.get("answer", ""),
        status=state.get("status", "error"),
        language=state.get("language", "en"),
        intent=state.get("intent"),
        calls=state.get("calls", []),
        notes=state.get("notes", []),
        validation=state.get("report"),
    )


def _scalar_lines(value: Any, prefix: str = "", depth: int = 0) -> list[str]:
    lines: list[str] = []
    if isinstance(value, dict) and depth < 2:
        for k, v in value.items():
            if isinstance(v, str | int | float | bool) or v is None:
                lines.append(f"{prefix}{k}: {v}")
            elif isinstance(v, dict):
                lines += _scalar_lines(v, prefix + f"{k}.", depth + 1)
    return lines


def _simulation_lines(value: dict[str, Any]) -> list[str]:
    lines = []
    for sc in value.get("scenarios", []):
        m = sc["metrics"]["median_cycle_hours"]
        line = (
            f"{sc['name']}: median_cycle_hours {m['mean']} "
            f"(95% CI {m['ci95_low']} – {m['ci95_high']})"
        )
        d = sc.get("vs_baseline", {}).get("median_cycle_hours")
        if d and d.get("diff") is not None:
            line += f", vs baseline {d['diff']} ({d['pct_change']}%)"
            line += " significant" if d["significant"] else " not significant"
        lines.append(line)
    for p in value.get("parameters", [])[:5]:
        lines.append(f"{p['parameter']}: swing {p['swing']} ({p['swing_pct_of_baseline']}%)")
    return lines


def fallback_answer(calls: list[ToolCall], language: str) -> str:
    """Deterministic answer from the tool outputs when the LLM text fails validation."""
    th = language == "th"
    out = [
        "📌 สรุปจากผลคำนวณโดยตรง (คำอธิบายจากโมเดลภาษาไม่ผ่านการตรวจตัวเลข)"
        if th
        else "📌 Summary straight from the tool results (the model's wording failed the"
        " number check)"
    ]
    for c in calls:
        if c.result is None:
            continue
        r = c.result
        out.append(f"\n🔧 {c.tool}")
        if c.tool in SIMULATION_TOOLS:
            out.append(
                "⚠️ ผลจำลองเป็นค่าประมาณจากแบบจำลอง ไม่ใช่ผลจริง"
                if th
                else "⚠️ Simulation results are estimates from a model, not measured outcomes"
            )
            out += [f"- {line}" for line in _simulation_lines(r.value)]
            out += [f"- {a}" for a in r.assumptions[:4]]
        else:
            out += [f"- {line}" for line in _scalar_lines(r.value)[:12]]
        period = f"{r.period[0]:%Y-%m-%d} – {r.period[1]:%Y-%m-%d}" if r.period else "-"
        out.append(f"📊 n_cases = {r.n_cases} · {period} · {r.method}")
        if r.evidence_case_ids:
            out.append("   " + ", ".join(r.evidence_case_ids[:5]))
        for w in r.warnings[:3]:
            out.append(f"⚠️ {w}")
    return "\n".join(out)
