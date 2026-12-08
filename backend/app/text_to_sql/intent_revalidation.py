"""Candidate-blind intent revalidation; never consume the disputed SQL or verdict."""
from __future__ import annotations

import json


def candidate_blind_messages(original_messages, reference_context):
    """Extend a fresh extraction prompt with authorized historical references.

    The caller must construct original_messages using requirement_messages,
    not generation or review messages. No rejected SQL, previous contract,
    review reason, result, or proposed replacement is accepted as an input.
    """
    messages = [dict(message) for message in original_messages]
    messages[0]["content"] += (
        "\nIndependently re-evaluate the original request from scratch. "
        "Resolve genuine references using authorized historical context. "
        "Do not assume that any interpretation must change. "
        "Return the complete requirements supported by the original request; "
        "do not invent or remove constraints to make execution easier."
    )
    payload = json.loads(messages[-1]["content"])
    payload["reference_context"] = reference_context or {}
    messages[-1]["content"] = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return messages
