"""Active LLM schema is domain-neutral; old internal contracts still parse."""
import json
import pytest
from pydantic import ValidationError

from app.text_to_sql.requirements import GenericRequirements, Requirements, SYSTEM, generic_payload
from app.text_to_sql.joint_planning import JointPlan
from app.text_to_sql.recovery import Reconciliation


def test_active_wire_schemas_exclude_legacy_business_fields():
    for model in (GenericRequirements, JointPlan, Reconciliation):
        schema=json.dumps(model.model_json_schema()).casefold()
        for term in ("guard_counts","guard_population","GuardCount".casefold()):
            assert term not in schema
    assert "legacy guard" not in SYSTEM.casefold()
    assert "former employees" not in SYSTEM.casefold()


def test_legacy_compatibility_does_not_leak_to_active_prompts():
    wire={"outputs":["count"],"simple_metric":None,"percentage_outputs":[],"instructions":[]}
    generic=GenericRequirements.model_validate(wire)
    compat=Requirements.model_validate(generic.model_dump())
    assert generic_payload(compat)==generic.model_dump()
    with pytest.raises(ValidationError):
        GenericRequirements.model_validate({**wire,"guard_population":"employed"})
    legacy=Requirements.model_validate({**wire,"guard_population":"employed"})
    with pytest.raises(ValueError):
        generic_payload(legacy)


def test_registry_is_versioned_and_immutable():
    from dataclasses import FrozenInstanceError
    from hashlib import sha256
    from app.llm.prompt_registry import PROMPTS, compose_prompt, get_prompt, prompt_manifest

    assert set(PROMPTS) == {"routing.intent", "database.requirements", "database.schema_selection"}
    for entry in prompt_manifest():
        spec = get_prompt(entry["prompt_id"])
        assert entry["version"] == 1
        assert entry["template_sha256"] == sha256(spec.template.encode("utf-8")).hexdigest()
        assert compose_prompt(spec.prompt_id) == spec.template
        assert "template" not in entry and "company_rules" not in entry
        with pytest.raises(FrozenInstanceError):
            spec.version = 2
    with pytest.raises(TypeError):
        PROMPTS["unknown"] = None
    with pytest.raises(KeyError):
        get_prompt("unknown")


def test_company_rules_are_composed_per_request_without_leaking(monkeypatch):
    from types import SimpleNamespace
    from app.llm.prompt_registry import compose_prompt, prompt_manifest
    from app.workflows import intent
    from app.text_to_sql import schema_selection

    def profile(name):
        return SimpleNamespace(prompt_rules=SimpleNamespace(
            routing="\nROUTING_" + name, schema_selection="\nSCHEMA_" + name),
            entity_rules={}, public_context=lambda: {"company": name})

    current = [profile("A")]
    monkeypatch.setattr(intent, "get_company_profile", lambda: current[0])
    monkeypatch.setattr(schema_selection, "get_company_profile", lambda: current[0])
    before = prompt_manifest()
    assert intent.routing_system() == compose_prompt("routing.intent") + "\nROUTING_A"
    assert schema_selection.selection_system() == compose_prompt("database.schema_selection") + "\nSCHEMA_A"
    assert json.loads(intent.classify_input("Question", "Question", None))["company_context"] == {"company": "A"}
    current[0] = profile("B")
    assert intent.routing_system() == compose_prompt("routing.intent") + "\nROUTING_B"
    assert schema_selection.selection_system() == compose_prompt("database.schema_selection") + "\nSCHEMA_B"
    assert json.loads(intent.classify_input("Question", "Question", None))["company_context"] == {"company": "B"}
    assert prompt_manifest() == before


def test_generic_prompt_registry_keeps_shared_rules_and_legacy_fields_out():
    from app.llm.prompt_registry import PROMPTS, INTERPRETATION_RULES
    from app.workflows.interpretation import INTERPRETATION_RULES as compatibility_rules

    assert compatibility_rules == INTERPRETATION_RULES
    for spec in PROMPTS.values():
        assert INTERPRETATION_RULES in spec.template
        for term in ("guard_counts", "guard_population", "role_id = 3", "active guards"):
            assert term not in spec.template.casefold()
