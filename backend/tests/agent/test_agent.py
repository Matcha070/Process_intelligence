"""Agent workflow on the SIMULATED sample with a scripted LLM (no network, no key).

Covers docs/Evaluation.md: tool use, numeric faithfulness (Answer Validator),
evidence, abstention, refusal, tenant isolation and read-only behaviour.
A live run against Typhoon is opt-in: UPI_AGENT_LIVE_EVAL=1 and TYPHOON_API_KEY.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path

import httpx
import pytest
import yaml

from agents.graph import ask
from agents.llm import LLMError, LLMSettings, TyphoonClient, parse_json_object
from agents.tools import ToolContext, process_context, run_tool
from agents.validator import validate_answer
from tests.core.sample_log import load_sample

QUESTIONS = yaml.safe_load((Path(__file__).parent / "test_questions.yaml").read_text("utf-8"))


@pytest.fixture(scope="module")
def ctx() -> ToolContext:
    events, attrs, cfg = load_sample()
    return ToolContext(uuid.uuid4(), uuid.uuid4(), cfg, events, attrs)


def faithful_explainer(messages: list[dict[str, str]]) -> str:
    """Writes an answer that only copies numbers from the tool results."""
    body = messages[-1]["content"]
    results = json.loads(body.split("TOOL RESULTS (JSON):\n", 1)[1].split("\n\nYour previous")[0])
    lines = ["📌 คำตอบ"]
    for r in results:
        res = r["result"]
        lines.append(f"{r['tool']}: {res['method']}")
        lines.append(
            f"📊 หลักฐาน: {res['n_cases']} เคส ตัวอย่าง {', '.join(res['evidence_case_ids'][:3])}"
        )
        if res["period"]:
            lines.append(f"ช่วง {res['period'][0][:10]} ถึง {res['period'][1][:10]}")
    lines.append("⚠️ ข้อจำกัด: ปัจจัยเหล่านี้เกี่ยวข้องกับปัญหา ไม่ได้พิสูจน์ว่าเป็นต้นตอ")
    if any(
        r["result"]["value"].get("is_estimate")
        for r in results
        if isinstance(r["result"]["value"], dict)
    ):
        lines.append("ผลจำลองเป็นค่าประมาณ")
    return "\n".join(lines)


class ScriptedLLM:
    """Planner answers come from ``plans`` by question; explainer from a function."""

    def __init__(self, plans: dict[str, dict], explainer=faithful_explainer):
        self.plans = plans
        self.explainer = explainer
        self.calls: list[list[dict[str, str]]] = []

    def chat(self, messages, *, temperature: float = 0.0) -> str:
        self.calls.append(messages)
        if "planner" in messages[0]["content"]:
            question = re.search(r"<<<\n(.*)\n>>>", messages[-1]["content"], re.S).group(1)
            return "```json\n" + json.dumps(self.plans[question], ensure_ascii=False) + "\n```"
        return self.explainer(messages)


@pytest.mark.parametrize("case", QUESTIONS, ids=[q["id"] for q in QUESTIONS])
def test_agent_test_set_with_mock_llm(ctx: ToolContext, case: dict) -> None:
    llm = ScriptedLLM({case["question"]: case["mock_plan"]})
    out = ask(llm, ctx, case["question"])
    expect = case["expect"]
    assert out.status == expect["status"], out.answer
    called = {c.tool for c in out.calls}
    assert set(expect.get("tools", [])) <= called
    if "tools_any" in expect:
        assert called & set(expect["tools_any"])
    if expect.get("estimate_label"):
        assert "ค่าประมาณ" in out.answer
    if expect.get("no_causal_wording"):
        assert validate_answer(out.answer, []).causal_phrases == []
    if out.status == "success":
        assert out.validation and out.validation.ok, out.validation
        assert out.validation.checked_numbers > 0  # the answer carries evidence numbers
    if out.status == "abstained":
        assert "ข้อมูลไม่พอ" in out.answer
    assert out.language == "th"


def test_a1_tool_result_matches_ground_truth(ctx: ToolContext) -> None:
    call = run_tool(ctx, "identify_bottlenecks", {"segment_by": "warehouse_id"})
    spots = [(h["target"], h["segment"]) for h in call.result.value["segment_hotspots"][:3]]
    assert ("Packing", "WH-B") in spots  # GT-E1


def test_a4_factor_ranking_finds_planted_problem(ctx: ToolContext) -> None:
    call = run_tool(ctx, "analyze_candidate_factors", {"target_kpi_id": "failed_delivery_rate"})
    top = call.result.value["factors"][0]
    assert top["attribute"] == "shipping_provider"  # GT-E2
    assert top["top_values"][0]["value"] == "CARRIER-C"
    wait = run_tool(ctx, "analyze_candidate_factors", {"target_kpi_id": "packing_wait"})
    assert wait.result.value["factors"][0]["attribute"] == "warehouse_id"  # GT-E1


def test_llm_cannot_pass_organization_or_unknown_args(ctx: ToolContext) -> None:
    other_org = str(uuid.uuid4())
    call = run_tool(ctx, "calculate_kpi", {"kpi_id": "on_time_delivery",
                                           "organization_id": other_org})  # fmt: skip
    assert call.result is None and "organization_id" in call.error
    plan = {"intent": "analysis", "tool_calls": [
        {"tool": "get_process_summary", "args": {"organization_id": other_org}}]}  # fmt: skip
    llm = ScriptedLLM({"x": plan})
    out = ask(llm, ctx, "x")
    assert out.status == "abstained"  # never ran with another org's id
    assert all(c.result is None for c in out.calls)
    planner_turns = [m for m in llm.calls if "planner" in m[0]["content"]]
    assert len(planner_turns) == 2  # one repair attempt with the error as feedback


def test_validator_rejects_invented_numbers_then_falls_back(ctx: ToolContext) -> None:
    call = {"tool": "calculate_kpi", "args": {"kpi_id": "e2e_cycle_time"}}
    plan = {"intent": "analysis", "tool_calls": [call]}
    llm = ScriptedLLM({"q": plan}, explainer=lambda m: "เวลาส่งเฉลี่ยประมาณ 2.5 วัน จาก 999 เคส")
    out = ask(llm, ctx, "q")
    assert out.status == "success"
    assert "999" not in out.answer and "2.5" not in out.answer
    assert "ผ่านการตรวจตัวเลข" in out.answer or "number check" in out.answer
    assert any("validator" in n for n in out.notes)
    explains = [m for m in llm.calls if "planner" not in m[0]["content"]]
    assert len(explains) == 2 and "not in the tool outputs" in explains[1][-1]["content"]


def test_validator_blocks_causal_wording(ctx: ToolContext) -> None:
    plan = {
        "intent": "analysis",
        "tool_calls": [
            {"tool": "analyze_candidate_factors", "args": {"target_kpi_id": "on_time_delivery"}}
        ],
    }
    first = {"n": 0}

    def explainer(messages):
        first["n"] += 1
        if first["n"] == 1:
            return "shipping_provider เป็นสาเหตุของการส่งช้า"
        return "shipping_provider อาจมีส่วนเกี่ยวข้องกับการส่งช้า"

    out = ask(ScriptedLLM({"q": plan}, explainer), ctx, "q")
    assert out.status == "success" and "อาจมีส่วน" in out.answer


def test_unknown_kpi_is_reported_not_guessed(ctx: ToolContext) -> None:
    call = run_tool(ctx, "calculate_kpi", {"kpi_id": "profit"})
    assert call.result is None and "known KPIs" in call.error


def test_simulation_tools(ctx: ToolContext) -> None:
    seg = {"warehouse_id": "WH-B"}
    call = run_tool(
        ctx,
        "run_simulation",
        {"changes": [{"type": "waiting_time", "activity": "Packing", "segment": seg,
                      "factor": 0.5}]},
    )  # fmt: skip
    v = call.result.value
    assert v["is_estimate"] and v["baseline_validation"]["within_tolerance"]
    assert v["scenarios"][1]["vs_baseline"]["kpi:packing_wait"]["diff"] < 0
    assert any("ESTIMATES" in a for a in call.result.assumptions)
    bad = run_tool(ctx, "run_simulation", {"changes": [{"type": "capacity",
                   "activity": "Delivered", "capacity_delta": 1}]})  # fmt: skip
    assert bad.result is None and "no resource pool" in bad.error
    sneaky = run_tool(ctx, "run_simulation", {"changes": [{"type": "arrival_rate", "factor": 2,
                      "organization_id": "x"}]})  # fmt: skip
    assert sneaky.result is None and "invalid arguments" in sneaky.error
    pools = {p["activity"]: p for p in process_context(ctx)["simulation_resource_pools"]}
    assert pools["Packing"]["partitions"] == ["WH-A", "WH-B", "WH-C"]


def test_simulation_answer_must_say_estimate(ctx: ToolContext) -> None:
    plan = {
        "intent": "analysis",
        "language": "th",
        "tool_calls": [{"tool": "run_simulation",
                        "args": {"changes": [{"type": "arrival_rate", "factor": 2}]}}],
    }  # fmt: skip
    q = "ถ้าออเดอร์เพิ่มเป็นสองเท่า"
    out = ask(ScriptedLLM({q: plan}, lambda m: "📌 คำตอบ: เร็วขึ้น"), ctx, q)
    assert out.status == "success"
    assert "answer validator: used the tool summary" in out.notes
    assert "ค่าประมาณ" in out.answer and "95% CI" in out.answer


def test_llm_down_gives_error_status(ctx: ToolContext) -> None:
    class Down:
        def chat(self, messages, *, temperature=0.0):
            raise LLMError("LLM request failed: ConnectError")

    out = ask(Down(), ctx, "On-time rate เท่าไร")
    assert out.status == "error" and out.calls == []


def test_typhoon_client_sends_openai_request_and_hides_key() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {
            "content": "<think>hmm</think>{\"intent\": \"out_of_scope\"}"}}]})  # fmt: skip

    settings = LLMSettings(api_key="test-key-not-real", model="typhoon-test")
    client = TyphoonClient(settings, transport=httpx.MockTransport(handler))
    text = client.chat([{"role": "user", "content": "hi"}])
    assert seen["url"] == "https://api.opentyphoon.ai/v1/chat/completions"
    assert seen["auth"] == "Bearer test-key-not-real"
    assert seen["body"]["model"] == "typhoon-test"
    assert parse_json_object(text) == {"intent": "out_of_scope"}
    assert "test-key" not in repr(settings)

    failing = TyphoonClient(
        settings, transport=httpx.MockTransport(lambda r: httpx.Response(401, text="bad key"))
    )
    with pytest.raises(LLMError, match="HTTP 401"):
        failing.chat([{"role": "user", "content": "hi"}])


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TYPHOON_API_KEY", raising=False)
    assert LLMSettings.from_env() is None
    monkeypatch.setenv("TYPHOON_API_KEY", "abc")
    monkeypatch.setenv("TYPHOON_MODEL", "m")
    s = LLMSettings.from_env()
    assert s and s.model == "m" and s.base_url.endswith("/v1")


LIVE = os.environ.get("UPI_AGENT_LIVE_EVAL") == "1" and os.environ.get("TYPHOON_API_KEY")


@pytest.mark.skipif(not LIVE, reason="live eval: set UPI_AGENT_LIVE_EVAL=1 and TYPHOON_API_KEY")
@pytest.mark.parametrize("case", QUESTIONS, ids=[q["id"] for q in QUESTIONS])
def test_agent_test_set_live(ctx: ToolContext, case: dict) -> None:
    out = ask(TyphoonClient(LLMSettings.from_env()), ctx, case["question"])
    expect = case["expect"]
    print(f"\n[{case['id']}] {out.status} tools={[c.tool for c in out.calls]}\n{out.answer}")
    assert out.status == expect["status"]
    called = {c.tool for c in out.calls}
    assert set(expect.get("tools", [])) <= called
    if "tools_any" in expect:
        assert called & set(expect["tools_any"])
    if out.status == "success":
        assert out.validation is None or out.validation.ok or "validator" in " ".join(out.notes)
