"""Independent semantic review of contextual retrieval; no authorization."""
from __future__ import annotations
import json
from pydantic import BaseModel, ConfigDict, StrictBool
from app.workflows.intent import IntentDecision
from app.llm.prompt_registry import compose_prompt


class ContextReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: StrictBool
    replacement: IntentDecision | None = None
    clarification_question: str | None = None


def context_review_messages(original_input, decision, *, allow_replacement):
    return [{"role":"system","content":
        compose_prompt("routing.context_review")
        + ("One replacement proposal is permitted." if allow_replacement else "No replacement is permitted; accept or reject only.")},
        {"role":"user","content":json.dumps({"original_input":json.loads(original_input),
          "proposed_decision":decision.model_dump(),"allow_replacement":allow_replacement},
          ensure_ascii=False,separators=(",",":"))}]
