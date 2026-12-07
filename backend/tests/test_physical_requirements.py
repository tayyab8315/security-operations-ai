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
    assert not errs(r,"SELECT kind,total FROM (SELECT kind,SUM(price) total FROM widgets GROUP BY kind) x")


def test_unknown_or_unauthorized_physical_identifiers_fail():
    r = requirements(physical_aggregates=[measure("widgets","sum",["price"])])
    with pytest.raises(ValueError):
        check_registered_requirements(r,{},authorized_catalog={"widgets":{"columns":["id"]}})
    assert errs(r,"SELECT SUM(value) FROM events")
    review = dict(accepted=True,requirements_conflict=True,correction_reason="Incorrectly removed measure",
                  revised_requirements=requirements(instructions=["total price"]).model_dump())
    with pytest.raises(ValueError):
        validate_reviewed_repair(review,r,"SELECT SUM(price) FROM widgets",catalog())


def test_physical_explicit_root_predicates():
    r=requirements(physical_predicates=[
        {"table":"widgets","column":"kind","operator":"eq","value":"A"},
        {"table":"widgets","column":"price","operator":"gte","value":-5}])
    good="SELECT id FROM widgets WHERE kind='A' AND price>=-5"
    assert not errs(r,good)
    assert errs(r,good.replace("AND","OR"))
    assert errs(r,good.replace(">=-5",">=-4"))
    assert errs(r,good.replace("'A'","1"))
    assert errs(r,"SELECT w.id FROM widgets w LEFT JOIN parts p ON p.widget_id=w.id AND w.kind='A' AND w.price>=-5")
    assert not errs(r,"SELECT id FROM widgets WHERE 'A'=kind AND -5<=price")


def test_physical_nonnull_and_direct_existence():
    r=requirements(physical_predicates=[{"table":"events","column":"value","operator":"not_null"}])
    assert not errs(r,"SELECT value FROM events WHERE value IS NOT NULL")
    assert errs(r,"SELECT value FROM events")
    e=requirements(physical_existence=[{"root_table":"widgets","related_table":"parts","negated":True}])
    good="SELECT w.id FROM widgets w WHERE NOT EXISTS (SELECT 1 FROM parts p WHERE p.widget_id=w.id)"
    assert not errs(e,good)
    assert errs(e,good.replace("NOT EXISTS","EXISTS"))
    assert errs(e,good.replace("p.widget_id=w.id","p.line=w.id"))
    assert errs(e,good.replace("SELECT 1","SELECT COUNT(*)"))
    assert errs(e,good.replace("p.widget_id=w.id","p.widget_id=w.id AND p.line=1"))
    p=e.model_copy(update={"physical_existence":[e.physical_existence[0].model_copy(update={"negated":False})]})
    assert not errs(p,"SELECT DISTINCT w.id FROM widgets w JOIN parts p ON p.widget_id=w.id")
    assert errs(p,"SELECT DISTINCT w.id FROM widgets w LEFT JOIN parts p ON p.widget_id=w.id")


def test_count_physical_rows_accepts_nonnull_key_but_not_nullable_value():
    r=requirements(physical_aggregates=[measure("widgets","count",[])])
    assert not errs(r,"SELECT COUNT(id) FROM widgets")
    assert errs(r,"SELECT COUNT(price) FROM widgets")
    assert errs(r,"SELECT COUNT(w.id) FROM widgets w JOIN parts p ON p.widget_id=w.id")


def test_repaired_physical_obligation_must_be_authorized():
    revised=requirements(physical_predicates=[{"table":"widgets","column":"price","operator":"gt","value":0}])
    review=dict(accepted=True,requirements_conflict=True,correction_reason="Fixture",
        revised_requirements=revised.model_dump())
    with pytest.raises(ValueError):
        validate_reviewed_repair(review,None,"SELECT id FROM widgets WHERE price>0",catalog(),
                                authorized_catalog={"widgets":{"columns":["id"]}})


def test_plain_count_does_not_prove_conditional_count():
    r=requirements(physical_aggregates=[measure("widgets","count",["id"])])
    assert not errs(r,"SELECT COUNT(id) FROM widgets")
    assert errs(r,"SELECT COUNT(CASE WHEN price>10 THEN id END) FROM widgets")
    rows=requirements(physical_aggregates=[measure("widgets","count",[])])
    assert errs(rows,"SELECT COUNT(CASE WHEN price>10 THEN id END) FROM widgets")


def test_row_count_equivalence_left_join_and_complete_distinct_identity():
    r=requirements(physical_aggregates=[measure("parts","count",[],output_index=1)])
    good="SELECT w.id,COUNT(p.line) FROM widgets w LEFT JOIN parts p ON w.id=p.widget_id GROUP BY w.id"
    assert not errs(r,good)
    assert errs(r,good.replace("COUNT(p.line)","COUNT(*)"))
    r=requirements(physical_aggregates=[measure("widgets","count",[])])
    assert not errs(r,"SELECT COUNT(DISTINCT w.id) FROM widgets w JOIN parts p ON p.widget_id=w.id")
    assert errs(r,"SELECT COUNT(DISTINCT w.kind) FROM widgets w JOIN parts p ON p.widget_id=w.id")


def test_direct_projection_cte_measure_not_deduplicated_source():
    r=requirements(physical_aggregates=[measure("widgets","sum",["price"])])
    good="WITH x AS (SELECT price AS cost FROM widgets) SELECT SUM(cost) FROM x"
    assert not errs(r,good)
    assert errs(r,good.replace("SELECT price AS","SELECT DISTINCT price AS"))
    assert errs(r,good.replace("SELECT price AS","SELECT price*2 AS"))


def test_root_comparison_proves_nonnull_without_extra_filter():
    r=requirements(physical_predicates=[{"table":"widgets","column":"price","operator":"not_null"}])
    assert not errs(r,"SELECT id FROM widgets WHERE price > (SELECT AVG(price) FROM widgets)")
    assert errs(r,"SELECT id FROM widgets WHERE price > 10 OR kind='A'")
    assert errs(r,"SELECT id FROM widgets WHERE COALESCE(price,100)>10")
    assert errs(r,"SELECT id FROM widgets WHERE price <=> NULL")


def test_self_join_grouping_requires_projected_role():
    cat=catalog_from_data({"tables":[{"name":"staff","primary_key":["id"],"columns":[{"name":"id","type":"INT"},{"name":"manager_id","type":"INT"}],"foreign_keys":[{"columns":[{"column":"manager_id","referenced_table":"staff","referenced_column":"id"}]}]}]})
    r=requirements(physical_grouping={"dimensions":[{"table":"staff","column":"id","output_index":0}]})
    good="SELECT m.id,COUNT(s.id) FROM staff s JOIN staff m ON s.manager_id=m.id GROUP BY m.id"
    assert not semantic_requirement_errors(r,good,cat,entity_rules={})
    assert semantic_requirement_errors(r,good.replace("GROUP BY m.id","GROUP BY s.id"),cat,entity_rules={})
    ambiguous=requirements(physical_grouping={"dimensions":[{"table":"staff","column":"id"}]})
    assert semantic_requirement_errors(ambiguous,good,cat,entity_rules={})
