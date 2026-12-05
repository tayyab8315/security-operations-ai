from types import SimpleNamespace
from app.auth.permissions import catalog_index_from_data, check_column_access, check_table_access
from app.database.models import Role


def index():
    data = {"tables":[{"name":"machines","columns":[
        {"name":"id","sensitive":{"sensitive":True,"category":"unreviewed"}},
        {"name":"state","sensitive":{"sensitive":True,"category":"unreviewed"}},
        {"name":"api_key","sensitive":{"sensitive":True,"category":"password/credential"}}]}]}
    profile = SimpleNamespace(role_table_groups={"admin":["machines"],"client":["machines"]},
        column_grants={"admin":{"machines":["id","state","api_key"]},"client":{"machines":["id"]}})
    return catalog_index_from_data(data,profile)


def test_reviewed_column_grants_deny_by_default_even_for_admin():
    i = index()
    assert check_column_access(Role.admin,"machines","state",i).allowed
    assert not check_column_access(Role.client,"machines","state",i).allowed
    assert not check_column_access(Role.admin,"machines","api_key",i).allowed
    assert not check_column_access(Role.admin,"machines","nonexistent",i).allowed
    assert not check_table_access(Role.guard,"machines",i).allowed


def test_legacy_unreviewed_column_not_implicitly_allowed():
    i=index()
    i.column_grants=None
    assert not check_column_access(Role.admin,"machines","state",i).allowed


def test_credential_table_cannot_be_counted_or_read():
    i=index()
    i.tables.add("api_tokens")
    i.role_groups["admin"].add("api_tokens")
    i.column_grants["admin"]["api_tokens"]=["id"]
    assert not check_table_access(Role.admin,"api_tokens",i).allowed
