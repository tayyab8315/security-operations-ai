"""One structured planning call for a standalone or resolved nonmetric data request.
The SQL candidate still needs independent original-intent review and all
deterministic checks. Ambiguity or malformed planning falls back to the
separate full requirements and selection workflow.
"""
from pydantic import BaseModel, ConfigDict
from app.text_to_sql.requirements import GenericRequirements, Requirements, SYSTEM as REQUIREMENTS_SYSTEM, check_registered_requirements
from app.text_to_sql.schema_selection import Selection, selection_messages, resolve_selection
from app.text_to_sql.retry_policy import required_physical_tables
from app.company.entity_rules import get_entity_rules


class JointPlan(BaseModel):
    model_config=ConfigDict(extra="forbid")
    requirements: GenericRequirements
    selection: Selection


def joint_messages(question, metadata, definitions, *, symbolic_enabled, **context):
    messages=selection_messages(question,metadata,definitions,symbolic_enabled=symbolic_enabled,**context)
    messages[0]["content"] += ("\nIn the SAME response, extract requirements independently from the original question "
        "before selecting schema. Output an object with requirements and selection. "
        "Use null simple_metric in both for this dynamic planning route. Do not output SQL.\n"
        + REQUIREMENTS_SYSTEM)
    return messages


def check_joint(plan,catalog,metadata):
    req,selection=Requirements.model_validate(plan.requirements.model_dump()),plan.selection
    check_registered_requirements(req,authorized_catalog=metadata)
    if (selection.needs_clarification or req.simple_metric is not None or selection.simple_metric is not None
            ):
        raise ValueError("Ambiguous or registered metric needs separate planning")
    if not (req.outputs or req.entity_counts or req.entity_population or req.entity_existence or req.physical_aggregates
            or req.physical_predicates or req.physical_grouping or req.physical_existence or req.instructions):
        raise ValueError("Empty joint requirements")
    linked=resolve_selection(selection,catalog,metadata)
    required=required_physical_tables(req)
    rules=get_entity_rules()
    names={x.entity_id for x in [*req.entity_counts,*req.entity_existence]}
    if req.entity_population:
        names.add(req.entity_population)
    for name in names:
        rule=rules[name]
        required.add(rule.table)
        if rule.related:
            required.add(rule.related.table)
    if not required.issubset(linked.tables):
        raise ValueError("Joint selection omits required tables")
    if req.outputs is not None and selection.explicit_projection_count not in (None,len(req.outputs)):
        raise ValueError("Joint projection mismatch")
