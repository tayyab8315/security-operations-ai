"""Current deployment storage predicates. Legacy null records are opt-in compatible."""
from app.company.tenant import resolve_tenant
from app.core.config import get_settings
from sqlalchemy import or_


def deployment_id():
    return resolve_tenant().deployment_id


def record_allowed(value):
    return value == deployment_id() or (value is None and not get_settings().company_require_scoped_records)


def record_scope(model):
    current = model.deployment_id == deployment_id()
    return current if get_settings().company_require_scoped_records else or_(current, model.deployment_id.is_(None))


def vector_scope():
    from qdrant_client.models import Filter, FieldCondition, MatchValue, IsEmptyCondition, PayloadField
    current = FieldCondition(key="deployment_id", match=MatchValue(value=deployment_id()))
    if get_settings().company_require_scoped_records:
        return current
    return Filter(should=[current, IsEmptyCondition(is_empty=PayloadField(key="deployment_id"))])
