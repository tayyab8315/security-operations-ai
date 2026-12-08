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
