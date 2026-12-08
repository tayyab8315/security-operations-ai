"""Tool-free company conversation with independent scope and identity review."""
import json
from app.llm.prompt_registry import compose_prompt

from app.core.errors import AppError
from app.workflows import intent
from app.workflows.context import previous_user_questions
from app.company.registry import get_company_profile

def approved_facts():
    profile = get_company_profile()
    return {
        "identity": profile.identity,
        "capabilities": profile.capabilities["english"],
        "limitations": "Only authorized company operations and workplace drafts; no unrelated general knowledge, external search, sending messages, record changes, private secrets or invented capabilities.",
    }


def respond(workflow, state):
    language = state["detected_language"]
    route = state.get("route")
    act = state.get("social_act") or "acknowledgement"
    raw = state.get("raw_question") or state.get("resolved_question") or ""
    # No private result rows or assistant history; only bounded prior user turns.
    payload = {"original_question": raw, "resolved_question": state.get("resolved_question", raw),
               "previous_user_questions": previous_user_questions(state)[-4:],
               "route": route, "social_act_hint": act, "approved_facts": approved_facts(),
               "response_language": intent.language_name(language)}
    system = (
compose_prompt("response.conversation")
    )
    try:
        draft = workflow._llm_text(task="response", system=system,
                                   user=json.dumps(payload, ensure_ascii=False))
        if not draft or len(draft) > 1200:
            raise ValueError("invalid conversational draft")
        # Use the shared telemetry path when running inside the real workflow.
        gateway_call=getattr(workflow,"_gateway_call",None)
        if gateway_call is None:
            workflow._llm_calls += 1
            gateway_call=workflow.gateway.chat
        review = gateway_call(task="verification", structured=True, messages=[
            {"role": "system", "content": (
compose_prompt("response.conversation_review"))},
            {"role": "user", "content": json.dumps({**payload, "draft": draft}, ensure_ascii=False)},
        ])
        if json.loads(review["choices"][0]["message"]["content"]).get("accepted") is True:
            return draft
    except (AppError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        pass
    # A fixed fallback is a safety boundary, never the normal response path.
    if route == "out_of_scope":
        return intent.scope_reply(language)
    # If generation/review fails, do not return an unchecked classifier
    # label as if it answered the original question.
    if getattr(getattr(workflow,"settings",None),"adaptive_execution_enabled",False):
        return intent.scope_reply(language, unavailable=True)
    if act == "identity":
        return {"roman_urdu": "Main ek AI assistant hun; mera koi gender nahi hai.",
                "urdu": "میں ایک AI اسسٹنٹ ہوں؛ میری کوئی جنس نہیں ہے۔"}.get(language, "I am an AI assistant, not a person; I do not have a gender.")
    if act in ("capabilities", "greeting_and_capabilities"):
        return intent.capabilities(language)
    return intent.social_fallback(act, language)
