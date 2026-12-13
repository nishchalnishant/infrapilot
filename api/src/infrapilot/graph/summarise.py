"""summarise node: plain-English plan summary plus a cost from the static price table.

The LLM sees only the parsed plan (counts and resource addresses), never the user's
request, so text in the request can't steer the summary. The cost is never asked of the
LLM. If the call fails or returns junk, a deterministic summary is used: a flaky
provider must not fail a request that already has a good plan.
"""

import logging
from collections.abc import Callable

from infrapilot.graph.state import GraphState
from infrapilot.llm import LLMClient
from infrapilot.pricing import monthly_cost_usd

log = logging.getLogger(__name__)

SCHEMA = {
    "type": "object",
    "properties": {"summary": {"type": "string"}},
    "required": ["summary"],
    "additionalProperties": False,
}
SYSTEM = (
    "You summarise a Terraform plan for a person who must approve it. Use only the plan "
    "JSON you are given. Two or three plain sentences: what will be added, changed or "
    "destroyed. Do not mention prices. Do not invent anything that is not in the plan."
)
MAX_SUMMARY_CHARS = 600


def fallback_summary(state: GraphState, cost: float | None) -> str:
    plan = state["plan"]
    text = (
        f"This plan will add {plan['add']}, change {plan['change']} and destroy "
        f"{plan['destroy']} resource(s)"
    )
    addresses = [r["address"] for r in plan["resources"]]
    if addresses:
        text += f": {', '.join(addresses)}"
    text += "."
    if cost is not None:
        text += f" Estimated cost: about ${cost:.0f} per month."
    return text


def make_summarise(llm: LLMClient) -> Callable[[GraphState], GraphState]:
    def summarise(state: GraphState) -> GraphState:
        cost = monthly_cost_usd(str(state["resource_type"]), state["resource"])
        summary = None
        try:
            out = llm.complete_json(
                system=SYSTEM,
                user=f"Plan JSON: {state['plan']}",
                schema=SCHEMA,
                schema_name="plan_summary",
            )
            text = out.get("summary")
            if isinstance(text, str) and text.strip():
                summary = text.strip()[:MAX_SUMMARY_CHARS]
        except Exception:  # noqa: BLE001 - any provider failure falls back, by design
            log.warning("summarise: LLM failed, using deterministic summary", exc_info=True)
        return {"summary": summary or fallback_summary(state, cost), "cost_usd_month": cost}

    return summarise
