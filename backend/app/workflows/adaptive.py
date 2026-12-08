"""Risk-based routing for pure social acts and independently confirmed metrics.
No phrase-to-SQL mapping, no cached business answers and no authorization here.
"""
import json
import re
from pydantic import BaseModel, ConfigDict
from app.semantic_layer.metrics import get_metrics
from app.llm.prompt_registry import compose_prompt

_SOCIAL = {
    "english": {"hi":"greeting","hello":"greeting","hey":"greeting","good morning":"greeting",
                "good evening":"greeting","thanks":"thanks","thank you":"thanks","bye":"farewell","goodbye":"farewell"},
    "roman_urdu": {"salam":"greeting","assalam o alaikum":"greeting","assalamualaikum":"greeting",
                   "assalam o alikum":"greeting","shukriya":"thanks","allah hafiz":"farewell"},
    "urdu": {"سلام":"greeting","السلام علیکم":"greeting","شکریہ":"thanks","اللہ حافظ":"farewell"},
}


def pure_social(text, *, pending=False):
    # Full utterance matching only; never strip substantive words or
    # intercept a possible clarification answer.
    if pending or not isinstance(text,str):
        return None
    normalized=re.sub(r"\s+"," ",text.strip().casefold()).rstrip("!?.؟۔").strip()
    for language, acts in _SOCIAL.items():
        if normalized in acts:
            return language,acts[normalized]
    return None


class MetricConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: str | None


def eligible_metric(intent, context, metadata):
    if not intent.simple_metric or intent.simple_metric not in get_metrics():
        return None
    # Router filters may redundantly describe the registered metric's own
    # eligibility. The independent original-request confirmation decides
    # whether any *extra* condition exists; never rely on the router alone.
    if (intent.dimensions or intent.date_range
            or context.get("previous_questions") or context.get("previous_clarification")
            or context.get("conversation_context")):
        return None
    if not set(get_metrics()[intent.simple_metric]["required_tables"]).issubset(metadata):
        return None
    return intent.simple_metric


def metric_confirmation_messages(original_question, *, reference_context=None):
    # Do not disclose the router's metric guess to the independent confirmer.
    return [{"role":"system","content":compose_prompt("database.metric_confirmation")},
        {"role":"user","content":json.dumps({"original_question":original_question,
         "registered_metrics":get_metrics(),"reference_context":reference_context or {}},ensure_ascii=False,separators=(",",":"))}]
