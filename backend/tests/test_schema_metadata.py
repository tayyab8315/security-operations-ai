"""Metadata authorization and catalog-derived counts."""
from types import SimpleNamespace

from app.agents import schema_metadata
from app.database.models import Role
from app.schema_catalog.service import load_catalog


def test_metadata_count_is_catalog_derived():
    catalog = load_catalog()
    response = schema_metadata.answer_metadata(Role.admin.value, "table_count", "roman_urdu", catalog=catalog)
    expected = len([n for n in catalog.table_names() if catalog.role_can_access_table(Role.admin, n)])
    assert response["data"] == [{"authorized_table_count": expected}]
    assert str(expected) in response["final_answer"]


def test_denied_before_catalog_load(monkeypatch):
    def must_not_load():
        raise AssertionError("unauthorized metadata access")
    monkeypatch.setattr(schema_metadata, "load_catalog", must_not_load)
    for role in (Role.guard, Role.client, Role.dispatcher):
        result = schema_metadata.answer_metadata(role.value, "table_list", "english")
        assert result["denial"] and result["data"] == []


def test_visible_columns_exclude_credentials():
    catalog = load_catalog()
    result = schema_metadata.answer_metadata(Role.admin.value, "column_list", "english", "users", catalog=catalog)
    assert result["data"]
    assert all(not any(word in row["column_name"].lower() for word in ("password", "token", "secret"))
               for row in result["data"])


def test_unknown_table_does_not_expose_catalog():
    catalog = load_catalog()
    result = schema_metadata.answer_metadata(Role.admin.value, "column_list", "english", "unknown_table", catalog=catalog)
    assert result["data"] == []
