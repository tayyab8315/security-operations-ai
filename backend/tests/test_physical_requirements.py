import pytest
from app.schema_catalog.service import catalog_from_data
from app.text_to_sql.requirements import Requirements, semantic_requirement_errors, check_registered_requirements, validate_reviewed_repair


def catalog():
    return catalog_from_data({"tables": [
        {"name": "widgets", "primary_key": ["id"], "columns": [
            {"name": "id", "type": "INT"}, {"name": "price", "type": "INT"},
            {"name": "kind", "type": "TEXT"}]},
        {"name": "parts", "primary_key": ["widget_id", "line"], "columns": [
            {"name": "widget_id", "type": "INT"}, {"name": "line", "type": "INT"}],
         "foreign_keys": [{"columns": [{"column": "widget_id", "referenced_table": "widgets", "referenced_column": "id"}]}]},
        {"name": "events", "columns": [{"name": "value", "type": "INT"}]}
    ]})


def requirements(**kw):
    return Requirements(**({"outputs": None, "simple_metric": None, "percentage_outputs": [], "instructions": []} | kw))


def errs(r, sql):
    return semantic_requirement_errors(r, sql, catalog(), entity_rules={})


def measure(table, operation, columns, **kw):
    return dict(table=table, operation=operation, columns=columns, output_index=kw.pop("output_index",0), **kw)


def test_keyless_and_composite_rows_without_registered_entities():
    assert not errs(requirements(physical_aggregates=[measure("events","count",[])]), "SELECT COUNT(*) FROM events")
    r = requirements(physical_aggregates=[measure("parts","count",["widget_id","line"],distinct=True)])
    assert not errs(r,"SELECT COUNT(DISTINCT widget_id,line) FROM parts")
    assert errs(r,"SELECT COUNT(DISTINCT widget_id) FROM parts")
    assert errs(r,"SELECT COUNT(*) FROM parts")


def test_measure_and_grain_do_not_accept_wrong_column_or_fanout():
    r = requirements(physical_aggregates=[measure("widgets","sum",["price"],output_index=1)],
        physical_grouping={"dimensions":[{"table":"widgets","column":"kind"}]})
    good = "SELECT kind,SUM(price) FROM widgets GROUP BY kind"
    assert not errs(r,good)
    assert errs(r,good.replace("SUM(price)","SUM(id)"))
    assert errs(r,good.replace("SUM(price)","SUM(price)*2"))
    assert errs(r,good.replace("GROUP BY kind","GROUP BY id,kind"))
    bad = "SELECT w.kind,SUM(w.price) FROM widgets w JOIN parts p ON p.widget_id=w.id GROUP BY w.kind"
    assert errs(r,bad)
    assert errs(r,"SELECT kind,total FROM (SELECT kind,SUM(price) total FROM widgets GROUP BY kind) x")  # derived grouping is not yet proved


def test_unknown_or_unauthorized_physical_identifiers_fail():
    r = requirements(physical_aggregates=[measure("widgets","sum",["price"])])
    with pytest.raises(ValueError):
        check_registered_requirements(r,{},authorized_catalog={"widgets":{"columns":["id"]}})
    assert errs(r,"SELECT SUM(value) FROM events")
    review = dict(accepted=True,requirements_conflict=True,correction_reason="Incorrectly removed measure",
                  revised_requirements=requirements(instructions=["total price"]).model_dump())
    with pytest.raises(ValueError):
        validate_reviewed_repair(review,r,"SELECT SUM(price) FROM widgets",catalog())
